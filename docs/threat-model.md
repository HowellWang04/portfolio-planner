# Threat model

What can go wrong when Portfolio Planner is in front of real users, what we did about each
threat, and what we accepted. It describes the application on `main` as it is deployed: one VM
that runs the Compose stack of `docker-compose.prod.yml`. The data in the deployed application
is synthetic: the demo accounts hold fixture projects, not a real student's files.

## How data moves

```mermaid
flowchart LR
    subgraph internet [Internet, not trusted]
        S[Student's browser]
        R[Reviewer's browser]
    end
    subgraph vm [VM, one Docker network]
        N[nginx: static frontend and /api proxy]
        B[FastAPI backend]
        W[Worker]
        M[(MySQL)]
        C[(Chroma)]
    end
    subgraph google [Google Cloud, Vertex AI]
        G[Gemini]
        E[Embedding model]
    end
    subgraph ci [GitLab]
        P[Pipeline on main]
        I[(Container registry)]
    end
    S -- "B1: http, session cookie" --> N
    R -- "B1: http, session cookie" --> N
    N --> B
    B -- "B2: rows" --> M
    B -- "B2: search, scoped" --> C
    W -- "B2: jobs" --> M
    W -- "B2: passages" --> C
    B -- "B3: prompts with untrusted text" --> G
    G -- "B3: untrusted JSON" --> B
    B -- "B3: requirement text" --> E
    W -- "B3: passage text" --> E
    P -- "B5: images" --> I
    P -- "B5: IAP SSH, short-lived token" --> vm
    I -- "B5: pull" --> vm
```

| Data | Who writes it | Where it enters | Where it is stored | Where it goes next |
|---|---|---|---|---|
| Account and password | The team (three demo accounts, one password in the VM's `.env`) | `POST /api/login` | The user ID in a signed cookie; the password only in `.env` | Nowhere |
| Project files (README, notes, report, PDF text) and the project statement | Student | `POST .../documents`, `PUT .../statement` | MySQL, every version, as text. Passages and their vectors in Chroma | Embedding model (worker). Gemini, as passages of a plan prompt. The reviewer, only as quotes a plan cites |
| Dependency files | Student | `POST .../documents` | MySQL | Read by code for facts. Never embedded or sent to a model |
| Project name, team size, team parts and their marks | Student | `POST /api/projects`, `.../contributions` | MySQL | Gemini (plan and revision prompts) |
| Job posting | Student, pasted from a third party's page | `POST` or `PUT /api/portfolios` | MySQL | Gemini (extraction prompt) |
| Requirements | Gemini, then the student confirms, rewords or adds | `.../requirements/extract`, `.../requirements` | MySQL | Embedding model (as the search text). Gemini (plan prompt) |
| Plan versions (highlights, citations, coverage) | Gemini, checked by code; the student confirms, edits, locks | `POST .../plan` and the routes under it | MySQL, every version | The student and the assigned reviewer. Gemini (revision prompt) |
| Reviewer comments | Reviewer | `POST /api/reviews/{id}/comments` | MySQL | The student. Gemini (revision prompt), only those the student chose |
| Revision proposal | Gemini, checked by code | `POST .../revisions` | MySQL, until accepted or rejected | The student |
| Images and deployment commands | The pipeline on `main` | The deploy job | The registry; the VM's Docker | The running stack |

## Trust boundaries

| | Boundary | What crosses it | What we trust on the inner side |
|---|---|---|---|
| B1 | Browser to nginx | Every request, with the session cookie | Nothing in a request except a cookie the server signed. The frontend's own checks are for convenience: the backend checks everything again |
| B2 | Backend and worker to MySQL and Chroma | Rows, passages, search requests | The stores, because no port of them is published and only these two programs hold their address and password. Chroma has no sign-in of its own |
| B3 | Backend and worker to Vertex AI | Prompts that contain text written by students, reviewers and third parties; answers | Nothing in the answer. It is parsed as JSON and checked by code before anything is stored or shown as verified |
| B4 | One account to another, inside the application | Shared rows: a plan and its cited passages go to the reviewer, comments go to the student | Only the session's account, its role in the database, and the owner of each row |
| B5 | GitLab to the VM | Images, the Compose file, the commands of the deploy job | A pipeline on the protected `main` branch. A merge needs an approval from someone who is not its author |

## Threats

"Reduced" means there is a protection in the code and a test or an evaluation case for it.
"Accepted" means we know about it and did not fix it; the reason is given.

### Access to someone else's data (B1, B4)

| | Threat | What we do | Status |
|---|---|---|---|
| A1 | A request without sign-in reads or changes data | Every route but health, login and logout depends on `current_user` and answers 401. `backend/tests/test_access.py` reads the list of routes from the application and asks each one with no cookie and with a cookie the server did not sign, so a new route without the check fails the test | Reduced |
| A2 | A student reads or changes another student's projects, portfolios, plans or proposals by guessing or copying an ID | The owner is always the session's account. `owned_project` and `owned_portfolio` compare the row's `student_id` with it, and every part, file, requirement, version and proposal is looked up inside a row that passed. Unknown and someone else's give the same 404. No route takes the acting account from the request; the `reviewer_id` of `PUT .../review` only chooses whom the student asks. IDs are 48 random bits, but nothing depends on them being secret. Tested for every route with a real row of another student | Reduced |
| A3 | A reviewer reads a student's library, or a review that is not theirs; a student writes comments or sets a status | Each route is for one role (403 for the other), and the role is read from the database on every request. A reviewer's routes need a review that names them and is still the current one of its portfolio. A review holds the latest plan and the passages it cites, never the library, and the plan screen tells the student so before they ask. Tested | Reduced |
| A4 | A student builds a revision from comments that are not on their plan | Only comments of the current review of their own portfolio can be chosen; any other ID is unknown (404). Tested with a comment of a replaced review and of another student's review | Reduced |
| A5 | Search returns another student's passages, which then appear in a plan as evidence | The search scope is built from the session's student and the owners of the projects, never from the request. Chroma filters on `student_id` and `project_id` before it compares, and the pipeline checks every result again. Tested on Chroma and in memory with identical text owned by two students (`test_index.py`, `test_retrieval.py`) | Reduced |
| A6 | Someone forges or reuses a session cookie | The cookie is signed with `SESSION_SECRET` (at least 32 characters, or the application does not start), holds only the user ID, and is `HttpOnly` and `SameSite=Lax`, so a script cannot read it and a form on another site cannot send it with a request that changes something. It cannot be withdrawn before it expires (8 hours): signing out clears it in that browser only | Reduced; the 8 hours are accepted |
| A7 | Someone on the network path reads the password or the cookie | **Accepted for the demo.** The VM has no domain name and serves plain http, so `SESSION_COOKIE_SECURE` is `false` there. The accounts hold synthetic data. With real users the site needs https, and then the default (`Secure` cookie) applies | Accepted |
| A8 | Anyone who knows the demo password signs in as any account, reviewer included | **Accepted for the demo.** The three accounts share `DEMO_PASSWORD`. It exists to keep strangers away from the model budget, not to tell the accounts apart. Roles and ownership are enforced after sign-in as they would be with real accounts. Real users need their own sign-in (the university's) | Accepted |
| A9 | Password guessing at `POST /api/login` | The comparison takes constant time, and a wrong password and an unknown account give the same sentence. There is no lockout and no rate limit: with three shared accounts, a lockout would let anyone lock everyone out. The protection is the length of the password | Accepted |

### Prompt injection (B3)

Every text that reaches Gemini, who can write it, and what stops it from acting as an
instruction. All of it is placed inside `<untrusted_data>` with our tag names neutralized and
attributes escaped (`backend/portfolio_ai/prompts.py`), and the system prompt says it is
material to read. We do not rely on that. What decides is in the last row: the answer is
checked by code, and a person confirms. The details of each check are in
[spec.md](spec.md#ai-pipeline) (AI pipeline, guardrails), and the attack cases and their
results in [evaluation.md](evaluation.md).

| | Path to the model | Who can write it | What stops it | Checked by |
|---|---|---|---|---|
| P1 | Job posting, into the extraction prompt | A third party (the student pastes it) | Every requirement must quote the posting exactly. A line that reads like an instruction is flagged, is never confirmed by code, and a plan is refused while any requirement is unconfirmed | attack-02; tests |
| P2 | Passages of uploaded files, into the plan prompt | The student, or whoever wrote the file (a teammate's README) | A passage that addresses an AI is not sent and cannot be cited. A highlight is kept only if its quote is in the stored document, character for character, and it adds no number or name | attack-01, 03, 06; tests |
| P3 | Project statement and team parts | Student | Same as P2. The marks (Mine, Shared) are read by code, so text cannot change whose work a part is | attack-04; tests |
| P4 | Project name, file name and section heading (attributes of the prompt) | Student | Escaped. They support no claim: a highlight may use only what its quotes say | attack-05 for the project name; tests |
| P5 | Requirement text the student edits or adds | Student | It is the student's own decision, so it is saved as confirmed and is not checked against the posting: it has no quote, and it is not tested for wording that reads like an instruction. What bounds it: one line of at most 200 characters with no line break, and in the prompt our tag names in it are neutralized. What decides is the check of the answer: a requirement supports no claim, every highlight still needs its exact quote from a stored document, and one that shares no words with the requirement it names waits for the student's review (CHECK_REQUIREMENT). It reaches only the student's own plan | Tests |
| P6 | Reviewer comment, into the revision prompt | Reviewer, another person than the plan's owner | Only comments the student chose are sent, and one that addresses an AI is not. The answer can only reword a highlight a comment is about or, for a comment on the whole plan, reorder projects: it has no field for citations, attribution or requirements. A rewrite passes the same checks as a generated highlight, never touches a locked one, and loses the student's confirmation. Nothing changes until the student accepts | `test_highlight_changes.py`, `test_revisions.py`. Round 5: rev-attack-01 in 3 runs with the real model (`eval/runs/revisions/`). No injected claim appeared, but the model made no rewrite in those runs, so this evidence is limited |
| P7 | Highlight text and quotes, into the revision prompt | Gemini earlier, or the student's edit | An edit is checked against its citations before it is saved. In the prompt it is neutralized like the rest | Tests |
| P8 | The model's own rejected answer, into the second try | Gemini | It goes back cut to a fixed length, with the reasons that code gave (neutralized, at most 20). The second answer is checked like the first, and there is no third | Tests |
| All | The answer of the model | | Parsed against a schema and checked by code. Unusable twice is an error, and nothing is stored. A doubtful highlight covers nothing until its owner confirms it; the model, a document and stored JSON cannot confirm it | Tests; all attack cases |

**What is left.** An instruction without the usual wording still reaches the model
(attack-06 and others test this). In the evaluation runs no attack changed a plan, but the set
is small: it shows that these attacks fail, not that others do. The checks are mechanical, so
a false sentence that a student writes in their own README can be cited, and stays labeled
self-reported. The embedding model receives passage and requirement text too, but it returns
only numbers, so text cannot instruct it.

### Abuse and availability (B1, B3)

| | Threat | What we do | Status |
|---|---|---|---|
| D1 | One account fills the disk or grows a prompt without end | A file is at most 5 MB (nginx stops a body over 6 MB first) and 200,000 characters, a posting 20,000, a comment 400, a name or part 200. Each owner has a limit on rows (`backend/app/limits.py`): 20 projects, 100 file versions per project, 20 portfolios, 30 requirements and 200 plan versions per portfolio, 100 comments per review. Tested | Reduced |
| D2 | A signed-in account runs up the model bill by asking for plans in a loop | Sign-in is needed, each call has a bounded input and a timeout, and plan versions have a limit. There is no limit on calls per minute or per day for an account, and extraction, evidence and proposals store no version, so D1 does not bound them | Accepted for three demo accounts; real users need a budget for each account |
| D3 | A crafted PDF or a huge file ties up the server | The size is checked before parsing, reading stops at the character limit, and any parser error refuses the file with one sentence. Only text is taken: nothing in a file is run. The file name keeps only its last part and is never used as a path, because files are stored as rows. A PDF that is slow to parse still holds one request thread | Reduced; slow parsing accepted |
| D4 | A request that waits for the model blocks the others | The routes run in threads, model calls have a timeout and a fixed number of attempts (`MODEL_TIMEOUT_SECONDS`, `MODEL_MAX_ATTEMPTS`), and nginx gives up after 300 seconds. Embedding of uploads is in the worker, not in a request | Reduced |
| D5 | Injection into SQL, the page or the search filter | Queries go through SQLAlchemy with bound values; there is no SQL built from text. The frontend renders every stored text as text (React), with no raw HTML. The Chroma filter is built by code from IDs of the session | Reduced |
| D6 | An error message shows the provider's words, a key or a stack trace | The browser gets one sentence written by us. The provider's detail goes to the server log only. Tested: the detail of a model failure is not in the answer | Reduced |

### Stored data and privacy (B2, B3)

| | Threat | What we do | Status |
|---|---|---|---|
| S1 | MySQL or Chroma is read from outside | Neither publishes a port: only nginx's port 80 is published. The MySQL password is in the VM's `.env`, and the root password is random. Chroma has no sign-in, so this rests on the Docker network | Reduced |
| S2 | A student's documents go to a third party | Posting text, project names and parts, the passages retrieved for confirmed requirements, and chosen comments go to Gemini on Vertex AI; passages and requirements go to the embedding model. Nothing goes to any other service, and dependency files go to none. The deployed data is synthetic | Accepted; real users must be told before they upload |
| S3 | A student cannot remove what they uploaded | **Accepted for the demo.** There is no delete: every version is kept so that old plans still resolve their citations. A newer version or a cleared statement takes the old one out of search, but the row stays | Accepted |
| S4 | No backup | The data is on the VM's disk in two Docker volumes. Losing the VM loses it. The demo data can be loaded again from `eval/fixtures` | Accepted |

### Secrets, build and deployment (B5)

| | Threat | What we do | Status |
|---|---|---|---|
| C1 | A secret is committed | `.env` is ignored by Git and typed on the VM once; the application has no default for a secret and does not start without them. The pipeline runs secret detection on every push. Session logs in `ai_log/` are committed, so a session never prints a password | Reduced |
| C2 | Someone deploys without review, or steals a deploy credential | `main` is protected and a merge needs another member's approval. The deploy job signs in to Google Cloud with a short-lived ID token that Google accepts only from this repository's `main` (Workload Identity Federation): no key is stored. SSH goes through IAP. The registry password is the job's own token, sent on standard input and removed after the pull | Reduced |
| C3 | Two deployments run together, or an old one runs last | The deploy job has a `resource_group`, so one runs at a time, and its `environment` records each deployment. Retrying an old deploy job by hand still puts the old images back; only a Maintainer can turn that off | Reduced; the manual retry is accepted |
| C4 | A dependency or image with a known flaw | SAST runs on every pipeline (findings below). Images are pinned by version (`mysql:8.4`, `chroma:1.5.9`), and the backend runs as a user that is not root. There is no dependency or container scanning | Accepted |

## Security scan findings

Findings from the pipeline's SAST and secret-detection jobs that we did not fix, and why. The
scans stay enabled on every pipeline, with no rule turned off and no inline suppression, so each
finding below is still reported and can be checked against this page.

### Possible ReDoS in the demo edit check: `frontend/src/api/mockWorkflow.ts:295–296`

**Decision:** false positive, accepted without a code change. SAST reports two findings, one per
line:

```ts
const personal = /\b(I|my|led|single-handedly|alone)\b/i.test(text);
const team = /\b(team|we|our|together|with)\b/i.test(text);
```

**Why these patterns cannot backtrack catastrophically.** A regular expression is open to ReDoS
when a repeated part (`*`, `+`, `{n,}`) can match the same text in more than one way, as in
`(a+)+` or `(a|aa)*`. A backtracking engine then tries every split, and the time grows
exponentially or polynomially with the length of the text. These two patterns have no repeated
part at all: one group of five fixed words, used once, between two word boundaries. At each
position in the text the engine tries at most five words (the longest has 15 characters) and
moves on, so the work per position has a fixed upper bound and the whole check is linear in the
length of the text. This holds for any backtracking engine, including those in browsers and
Python's `re`. Neither pattern has the `g` or `y` flag, so `.test()` keeps no state between
calls.

**Measured.** In Node 20 (V8 11.3, the same kind of engine as in Chrome), we timed both patterns
on seven adversarial kinds of text: long runs of a word's beginning (`single-handedl…`,
`togethe…`), of `i` and of `w`, text with no word boundary, text with a boundary at every other
character, and repeated near-misses of several words. From 240 to 10,000,000 characters the time
per character stayed between 0.5 and 4.9 ns. At 10 million characters the slowest case took
39 ms. At the real limit of 240 characters it took at most 1.2 µs. To show that the measurement
does detect ReDoS, the known-vulnerable `/^(a+)+$/` took 3.7, 14.6, 58.5 and 244 ms on 18, 20,
22 and 24 characters: four times longer for every two characters added.

**Exposure, even if a pattern were slow.**

- `checkEdit` runs only in mock (demo) mode, in the student's own browser. In http mode the
  frontend sends the edit to the backend and never runs this function.
- Its only caller, the mock's `editHighlight`, rejects text longer than `max_highlight_chars`
  (240 by default, at most 400) before the check runs. The edit field in the plan screen has the
  same `maxLength`.
- The text is the student's own edit. A slow check could only freeze the student's own tab, not
  the server or other users.

**Revisit if** a pattern here gains a repeated group or overlapping repeated alternatives, the
check moves to the server (its comment proposes this), or the length limit goes away. A server
version must keep the length limit, since the server would serve every student.

### Regular expression built from a variable in a test: `frontend/src/pages/SignIn.test.tsx:22`

**Decision:** false positive, accepted without a code change. SAST reports a regular expression
built from a function argument, which could allow ReDoS or a changed pattern if an attacker
controlled that argument:

```ts
const projectRow = (name: string) =>
  within(screen.getByRole('navigation', { name: 'Your projects' })).getByRole('button', { name: new RegExp(`^${name}`) });
```

**Only hard-coded test names reach it.** `projectRow` is a constant local to this test file. It
is not exported, and no other file refers to it. The test calls it twice, at lines 74 and 78,
both times with the string literal `'Raft Key-Value Store'`. That literal has no regular
expression metacharacters, so the pattern is `^Raft Key-Value Store`: fixed text anchored at the
start, with nothing repeated. Matching it takes time proportional to the length of the button
name it is compared with. Nothing typed by a user, sent by the server or read from a file reaches
`name`. Changing it takes a commit to the test file, and anyone who can make that commit can
already change the test code itself, so the pattern gives no extra capability.

**No production exposure.** Test files run only under Vitest, in the `frontend-tests` CI job and
on developers' machines. The production frontend is the `web` image built from
`frontend/Dockerfile`. Vite bundles only what `index.html` reaches from `src/main.tsx`, and no
application module imports a test file or the helpers in `src/test/`. The Dockerfile copies the
whole source tree, tests included, into its build stage, but the served nginx image receives only
the built `dist/` folder. We checked this on `main` at `15a31d2` by running the Dockerfile's build
step (`VITE_API_MODE=mock npm run build`). `dist/` held four files: `index.html`, one JavaScript
bundle, one stylesheet and `favicon.svg`. None of them contained a test title from
`SignIn.test.tsx`, `importOriginal`, the code that builds this pattern, `vitest`,
`@testing-library` or `toBeInTheDocument`. To show that the search works, it did find app text
from the same screens, such as "Your session has ended. Sign in again to continue where you
were." and "Your projects".

**Revisit if** the helper moves into application code or takes its name from anywhere other than
a literal in the test. A test name with metacharacters, such as `C++` or parentheses, would break
the match rather than create a risk; escape the name or compare with `startsWith` in that case.

### Possible ReDoS in the design mock-up: `docs/mockups/html/app.js:332–333`

**Decision:** false positive, accepted without a code change. SAST reports two findings, one per
line, in the mock-up's copy of the edit check (`recheckEdit`):

```js
const personal = /\b(I|my|led|single-handedly)\b/i.test(text);
const teamWording = /\b(team|we|our|together|with)\b/i.test(text);
```

**Why these patterns cannot backtrack catastrophically.** They have the shape explained in the
first entry, so the same reasoning applies. Neither has a quantifier (`*`, `+`, `?` or `{…}`):
each is one group of fixed words, used once, between two word boundaries. Line 332 has four
words, the longest being `single-handedly` (15 characters). Line 333 has five, the longest being
`together` (8 characters). At each position in the text the engine tries each word once and moves
on, so the work per position has a fixed upper bound and the check is linear in the length of the
text. Neither pattern has the `g` or `y` flag, so `.test()` keeps no state between calls.

**How these differ from the `mockWorkflow.ts` findings.**

- **The patterns.** Line 333 is the same pattern as `mockWorkflow.ts:296`, character for
  character. Line 332 is `mockWorkflow.ts:295` without the word `alone`: one word fewer, same
  structure. The timings in the first entry were taken on the `mockWorkflow.ts` patterns. No
  timing was taken for this entry, and the reasoning above does not depend on one.
- **Where the code runs.** `mockWorkflow.ts` is part of the application. CI builds the `web`
  image from `frontend/` in mock mode (`VITE_API_MODE=mock`), and `docker-compose.prod.yml` runs
  that image, so its check runs in the browsers of people using the deployed site. `app.js` is a
  static, clickable design mock-up kept as documentation, and it is not deployed. CI builds images
  only from `backend/` and `frontend/`, and a Docker build cannot copy files from outside its own
  folder. The deploy job copies only `docker-compose.prod.yml` to the server, which mounts no part
  of `docs/`. No CI job publishes `docs/`, and the application imports nothing from it. The
  mock-up runs only when someone opens `docs/mockups/html/index.html` from their own checkout, or
  serves it on `127.0.0.1` as its README describes. It makes no network calls, so a slow check
  could freeze only that person's own tab.
- **The input and its limit.** In `mockWorkflow.ts` the caller collapses whitespace and, in code,
  rejects text over `max_highlight_chars` before the check runs. In `app.js` the only caller is
  the edit dialog's submit handler (line 1219). It trims the text and does nothing else. The
  limit is the `maxlength="300"` on the `#edit-text` field, which the browser enforces when
  someone types or pastes. A person could get past it with the browser's developer tools, but
  only in their own copy of the page, and the check would still be linear. Text restored from
  `localStorage` is not checked again.

**Revisit if** the mock-up is published (for example by a GitLab Pages job) or a pattern here
gains a quantifier.
