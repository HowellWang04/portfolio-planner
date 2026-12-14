# Project Proposal

**Portfolio Planner** (working title). A student gives the application their
projects and a target job posting. The application finds the evidence each
project offers for each requirement in the posting, and plans which projects
to show and what to highlight. Every highlight must cite the student's own
material. The application flags missing support instead of filling gaps with
invented achievements. Its output is a portfolio plan and highlight drafts,
not a generated portfolio website.

## Team

| Name | NetID | Main area of responsibility |
|---|---|---|
| Guanhao Wang | gwang284 | Backend, database, access control, project import and retrieval, deployment |
| Kelly Sui | sui23 | AI pipeline (requirement extraction, prompts, validation rules), evaluation set, user research, initial AI-assisted mock-up and checks |
| Penghui Chen | pchen425 | React frontend, subsequent mock-up refinements, responsive UI |

Kelly coordinated the AI-assisted drafting and checks for the initial static
mock-up. Penghui will refine the mock-up and implement the React frontend.
Everyone reviews merge requests and can explain the whole application.

## Problem and user

- **Who is the user?** Undergraduate and master's students in computing who
  are applying for internships or first jobs and have four to eight course
  or personal projects. A second user is the
  **reviewer**: a senior student, TA or career advisor who gives feedback on
  a student's portfolio.
- **What problem do they have today?** They do not know which projects to
  show for a specific role or what to emphasize in each. Descriptions end up
  vague or inflated. Group projects hide what the student personally did.
  They cannot see which requirements of a posting they have no evidence for
  until an interviewer asks.
- **How do they deal with it now?** Resume templates, advice from friends, a
  short career-center appointment, or a general AI chat. A general chat
  can write polished highlights, but may introduce unsupported results or
  numbers. Without a source-linked workflow, the student must check each
  claim manually. The student we interviewed works this way: they read the
  posting, pick projects that seem relevant, reread READMEs and reports,
  and sometimes paste that material into a chat tool to improve the wording.
- **Who did you talk to about it (their role, not a teammate), and what
  did you learn?** A university student applying for software engineering
  internships, with several course and personal projects, some of them
  team projects. They were deciding which projects to show for a backend
  internship, in what order, and what to emphasize. Full notes are in
  [user-research.md](user-research.md). What we learned:
  - They choose projects from memory rather than evidence. The hard part
    is finding the supporting details, such as why the team chose an
    approach or where results were recorded. In their words from our
    notes: "Better wording alone would not help much."
  - A general chat tool is enough for rewriting a few sentences. They would
    use this tool only if it cuts the work of finding sources, copying
    context and checking claims: open a requirement and see the passage
    that supports it, with citations that survive a new target role or a
    revision.
  - They will not organize every project first. If they cannot upload one
    project, paste one posting and see a useful result, they may leave.
  - A missing or thin README should lead to questions about the purpose,
    their responsibilities and the results, saved as self-reported. The
    tool must not write a README and then cite it, and incomplete
    documents must not be read as a missing skill.
  - A dependency file is a clue, not proof of personal skill. For team
    projects they want to say which parts were theirs, which were shared
    and which they cannot attribute. Commit counts can give context but
    must not become contribution percentages, because design, testing and
    discussion produce few commits.
  - A reviewer should comment on a specific highlight and see its source.
    One comment should not trigger a full rewrite. Confirmed items should
    be lockable, and proposed changes should stay separate until accepted.
  - Reasons they would stop using it: preparing materials takes longer
    than writing the descriptions by hand; polished output still needs
    every sentence checked; or "no evidence retrieved" turns into "you do
    not have this skill."
  - Not covered yet: we have not talked to a reviewer (TA or career
    advisor). That interview is on the schedule.
- **What did you change in your plan because of that conversation?**
  - **One project is enough to start.** Step 1 used to read as a setup
    step ("build the project library once"). Now a student can add one
    project, paste one posting and get evidence and a plan. The README
    checklist and statement form guide but never block.
  - **New contribution step for team projects.** The student marks each
    main part of a team project as Mine, Shared or Not sure. Only work
    marked Mine can become a personal highlight, shared work keeps team
    wording, and Not sure is never used for a personal claim. We added a
    claim-trap evaluation case for this.
  - **Revisions change only what the student asks for.** The student picks
    which reviewer comments a revision should address, and everything else
    stays as it is. Reviewer comments are attached to a highlight and shown
    next to its source passage.
  - **Commit counts are context only.** They are never shown as a share or
    percentage of the work, and unavailable history is not shown as zero.
  - **Gap wording is explicit on screen.** Next to a gap, the evidence
    screen says that it describes the current materials, not the
    student's skills.
  - Already in our plan and confirmed by the interview: self-reported
    labels, never writing and citing a README, dependencies as clues
    only, locks, and revisions kept separate until accepted.

## What the application does

The main workflow, from the student's point of view:

1. **Add a project (one is enough to start).** The student uploads a
   project's documents (README, reports, notes). One project and one
   posting are enough to see results; more projects can be added later and
   are reused across portfolios. Public GitHub import is a should-have
   extension. The application shows which files it will use as evidence
   and a README completeness checklist (purpose, personal role, technology
   choices, results and how to run). Completeness is not a truth or
   quality score, and the checklist never blocks the student. When
   manifests or commit history are available, it also shows declared
   dependencies and optional commit counts. These are context only: they
   do not prove mastery, implementation correctness or the student's share
   of the work. A project without a README gets a short project statement
   form, labeled as self-reported. For a team project, the student lists
   its main parts and marks each one Mine, Shared or Not sure.
   Mock-up: [Project library](mockups/html/index.html#projects)
2. **Start a portfolio for a target role.** The student pastes a job
   posting and sets limits (for example at most four projects and five
   highlights per project). The application extracts the posting into a list
   of requirements, and the student confirms or edits the list.
   Mock-up: [Role and evidence](mockups/html/index.html#evidence)
3. **Review the evidence.** For each requirement the student sees the
   matching passages from their own projects, with the source, an evidence
   level, and whether the passage is about work they marked as theirs or
   shared team work. Requirements without a supporting match are listed as
   "No supporting evidence retrieved in the current materials," not as
   missing skills. The student can review the matches, add supporting
   material or mark a requirement as not applicable to this portfolio.
   Mock-up: [Role and evidence](mockups/html/index.html#evidence)
4. **Generate and edit the plan.** The application proposes which projects
   to include, their order, the angle for each, and its highlights. Each
   highlight carries a citation and an evidence level. Excluded projects
   come with a reason; for example, a team project with no part marked
   Mine is excluded until the student marks it. The page says how many
   highlights were dropped because they failed validation. The student
   edits and locks what they want to keep; regenerating replaces only
   unlocked highlights. Edited claims are rechecked and shown as needing
   review when their support has not been confirmed. Markdown export is a
   should-have extension.
   Mock-up: [Portfolio plan](mockups/html/index.html#plan)
5. **Get a review and revise.** The student assigns an existing demo
   reviewer; email invitations are out of scope. The reviewer sees only
   assigned portfolios and the evidence needed for that review, comments on
   individual highlights next to their cited passages, and marks the
   portfolio "ready" or "needs changes". The student picks which comments
   a revision should address, and can add a new posting or tighter limits.
   Only the items those inputs affect change. A proposed revision is kept
   separate from the saved plan, with a simple before-and-after preview.
   Locked items do not change.
   The student accepts or rejects the proposal; acceptance saves a new
   version, and earlier versions stay available with their original sources.
   Mock-up: [Review and revisions](mockups/html/index.html#review)

## Mock-ups

A static, clickable HTML mock-up in [docs/mockups/html/](mockups/html/)
(HTML, CSS and JavaScript, separate from the real frontend). It uses
fictional data and makes no backend or model calls. Open
`docs/mockups/html/index.html` in a browser from a local checkout; GitLab
shows the source instead of rendering it. A **Preview as** switch shows the
student and reviewer views. How to open it and what each screen simulates
are in [docs/mockups/README.md](mockups/README.md).

| Screen | Mock-up file | What the user does there |
|---|---|---|
| 1. Project library | [index.html#projects](mockups/html/index.html#projects) | Adds files to a project; sees which files are used as evidence, read for facts or skipped; reads the README checklist and code-observed facts; marks their part of a team project Mine, Shared or Not sure; fills a statement for a project with no README. GitHub import is shown as an extension |
| 2. Role and evidence | [index.html#evidence](mockups/html/index.html#evidence) | Pastes a posting and sets limits; extracts requirements and confirms, edits, adds or marks each one not applicable; reads up to three cited passages per requirement and sees the gaps |
| 3. Portfolio plan | [index.html#plan](mockups/html/index.html#plan) | Reads the ranked projects and highlights, each beside its cited passage; sees dropped highlights and excluded projects with reasons; edits and locks highlights; assigns a reviewer; tries timeout and invalid-output scenarios |
| 4. Review and revisions | [index.html#review](mockups/html/index.html#review) | As reviewer: comments on highlights or the whole plan and sets a status. As student: picks comments, previews a revision before and after, accepts or rejects it, and sees saved versions |

- **Which potential user did you show the mock-ups to, and what did you
  change because of it?** Not done yet. We finished the mock-up after the
  interview, so the changes listed above came from the conversation, not
  from a walkthrough. Next step: walk the same student through the four
  screens with the tasks in [user-research.md](user-research.md). We will
  time how long it takes to get from one upload to a cited passage, and
  note which labels confused them. Then we record what changed here and in
  the mock-up.

## Why AI is the core

- **What does the model contribute beyond ordinary application code?** It
  interprets a free-text posting as separate requirements, proposes how
  differently worded project passages relate to them, and creates a coherent
  selection of projects and highlights from those passages. It also proposes
  targeted revisions from reviewer comments. The central feature is this
  source-grounded planning and revision, rather than storing or displaying
  documents; a file manager with keyword search would not provide it.
- **Which Unit 2 techniques?**
  - **RAG.** The student's project documents are split by section, embedded
    and stored with document version, section and source location. The job
    posting is the query, not evidence about the student. For each confirmed
    requirement, the backend authorizes project access before retrieval and
    retrieves up to three candidate passages above a calibrated threshold.
    Similarity is a candidate filter, not proof that a claim is supported.
    When no candidate supports the requirement, the application reports no
    supporting evidence retrieved in the current materials. Students can
    inspect or supplement the sources; the model is not asked to guess.
  - **Structured output that the application acts on.** The requirement
    list, the plan (projects, order, highlights, citations) and revision
    operations follow a schema. Validated output becomes database records,
    cards, the evidence view and version comparisons.
  - The steps are fixed, so this is a workflow. There is no agent loop and
    the model has no tools.
- **What code does, not the model.** Permissions, file allow-lists, manifest
  parsing, optional commit counts, citation resolution against an authorized
  immutable source version, exact-quote checks, numeric consistency checks,
  project and highlight limits, and lock enforcement. Sources receive one of
  three labels: **code-observed** (a narrowly defined fact, such as a declared
  dependency), **self-reported** (README or student statement), or
  **unsupported** (not accepted into a generated plan). Code-observed labels
  apply only to claims rendered from the matching structured fact; a
  dependency does not verify a student's broader achievement. A quotation or
  matching number alone cannot prove semantic support: attribution, meaning
  and causation are checked in the evaluation and shown to the student for
  review. The model cannot promote a source's evidence label. Each
  highlight in the schema also names its attribution (personal or team)
  and the contribution it relies on. Code rejects a personal highlight
  whose contribution the student did not mark Mine.
- **Which model and provider?** Gemini (Flash family) on Vertex AI, paid
  with the course Google Cloud credit, plus a Vertex AI text embedding model
  for retrieval. At integration we will confirm which low-cost Flash and
  embedding models are available in the course project and region, run a
  small quality check, and pin both exact model IDs in configuration and
  `docs/spec.md`. Evaluation results record the models actually used; an
  untested model ID is not assumed to be available.
- **What happens when the model is wrong or unavailable?**
  - Invalid output: retry once with the validation errors, then reject the
    invalid items and explain why. If a usable plan cannot be produced, keep
    the last valid version. Missing evidence is shown as a gap, never filled
    in. Passing mechanical checks does not certify that a claim is true;
    citations remain visible for human review.
  - Slow or unavailable: requests have a timeout and show progress. On
    failure the student sees a clear message, the last valid version is
    kept, and manual editing still works.
  - Generation and revision start only when the student asks.
- **Local model:** not used.

## Features

| Priority | Feature |
|---|---|
| Must have | Sign-in with demo accounts. Student and reviewer roles enforced by the backend; a reviewer reaches only assigned portfolios. |
| Must have | Project library: upload Markdown, text and text PDF; show the files used; README check; project statement form; Mine / Shared / Not sure marks for team projects. One project is enough to start. |
| Must have | Paste a posting; extract requirements; student confirms or edits them. |
| Must have | Evidence retrieval per requirement with a calibrated threshold, source locations and a list of requirements with no supporting evidence retrieved. |
| Must have | Plan generation with citations; code validation; evidence levels; edit and lock; count of dropped highlights. |
| Must have | Assign an existing reviewer; comments attached to highlights and status; AI revision proposal limited to the comments the student picks, with a simple before-and-after preview, accept/reject, saved versions and lock enforcement. |
| Must have | Model failure handling, the evaluation set and automated tests with a mocked model. |
| Should have | Public GitHub import: README and selected docs for retrieval; dependency manifests as structured facts; optional aggregate commit counts; pinned commit and line links. No source-code execution or bulk source indexing. |
| Should have | Rich inline diff and detailed version-history navigation beyond the basic version list. |
| Should have | Posting by URL, falling back to paste when the page cannot be fetched. |
| Should have | Requirement by project matrix view; Markdown export. |
| Nice to have | A shared library of synthetic postings by role type; selecting one supplies a target query, never evidence about a student. |
| Nice to have | AI summaries of selected source files, labeled as generated summaries and never treated as independent verified evidence. |
| Nice to have | Compare one project library against two target roles. |

Planned scope for a team of three: 4 main screens, 2 roles and approximately
11 tables (users, projects, contributions, document versions, observed
facts, portfolios, reviewer assignments, requirements, plan versions,
highlights, comments).
Highlights retain source references and requirement IDs. Project ownership
and portfolio-to-project links are explicit; a join table may be added.
We expect at least 12 meaningful endpoints for sign-in, project/document
management, requirement extraction and confirmation, evidence retrieval,
plan generation and editing, reviewer assignment, comments, status, and
revision proposal/acceptance. Exact routes, methods and counts go in
`docs/spec.md`; these are planned, not implemented counts.

## Architecture

```mermaid
flowchart LR
    U[Student / Reviewer] --> F[React + TypeScript frontend]
    F -->|Authenticated API requests| B[FastAPI backend]
    B -->|Accounts, projects, portfolios, versions, comments| D[(MySQL)]
    B -->|Import job| W[Import worker]
    W -->|Optional public repository import| G[GitHub API]
    W -->|Document embedding requests| E[Vertex AI text embedding model]
    E -->|Document vectors| W
    W -->|Authorized chunks, metadata and vectors| V[(Chroma vector store)]
    B -->|Requirement embedding requests| E
    E -->|Query vectors| B
    B -->|Query vector and authorized project filter| V
    V -->|Retrieved passages| B
    B -->|Posting, retrieved passages, schema| M[Gemini generation model on Vertex AI]
    M -->|Untrusted structured candidate| C[Schema and citation validation]
    C -->|Valid items only| B
```

All model calls run in backend services. The browser never holds model
credentials. Docker Compose starts the frontend, backend, worker, MySQL and
Chroma. The worker handles bounded import/indexing jobs recorded in MySQL;
the frontend polls their status. This is a fixed background workflow, not
an agent. Uploaded sources are kept as immutable snapshots; GitHub sources
are pinned to a commit. Revising or reimporting creates new source versions
without changing citations in saved plans. Target requirements are also
snapshotted with each plan version.

## Data

- **What data, and from where?**
  - Synthetic students as demo accounts.
  - Synthetic projects: project documents written for this course, plus a
    few small public demo repositories the team creates for the purpose.
    All are checked by hand.
  - Synthetic job postings written by the team in our own words for
    fictional companies, modeled on the kinds of requirements found in
    public postings. The README lists what was consulted.
  - No real resumes or student records in the deployed demo or evaluation.
    Demo repository identities are synthetic. If commit statistics are
    implemented, persist aggregate counts and their scope, not author names
    or email addresses. Unavailable history is shown as unavailable, not
    zero; counts never stand in for contribution quality or ownership.
- **Education data standard?** None in the first version. The application
  does not exchange rosters, grades or learning records. Open Badges is the
  closest fit if skills were later issued as credentials.

## Risks: security, privacy and fairness

- **What could an attacker do through the model?**
  - Prompt injection through a README or document, a posting (pasted or
    fetched), or a reviewer comment. All of these are treated as untrusted
    data: each is wrapped in one pair of data tags with any fake closing tag
    neutralized, the rules live in the system prompt and are repeated after
    the data, the output must match a schema, and code validates it before
    a candidate becomes an accepted plan. Tags and prompts reduce risk but
    are not a security boundary. The model has no tools or direct database
    access; backend authorization and validation control all writes.
  - Leaking another student's material through retrieval. The backend derives
    ownership from the authenticated session and applies authorized project
    filters before ranking, never trusting a submitted student ID. Reviewer
    access is limited to assigned portfolios and their referenced evidence,
    not the student's entire library. Source viewing and revision endpoints
    recheck access. Tests cover guessed IDs and cross-student retrieval.
  - Abusing imports. The optional repository importer accepts only public
    GitHub repositories. It selects README and allowed docs for retrieval;
    manifests are parsed separately. It excludes secrets, binary files,
    vendored dependencies and build outputs, and never executes imported
    code. Uploads and imports have byte, file-count and time limits. The
    optional posting-URL fetcher separately blocks private/local network
    destinations and rechecks redirects, with response-size and time limits;
    failed or blocked fetches fall back to pasted text.
  - Fabricated achievements. Reject invalid citations and inconsistent
    numbers, preserve the distinction between team and personal claims, and
    keep source labels visible. Mechanical checks do not prove semantic
    support. Human review and adversarial claim tests address that remaining
    risk; document their failures rather than claiming a truth guarantee.
- **Decisions about people and fairness.** The output is a suggestion to a
  student about their own material. It is not a grade, ranking or hiring
  decision, and the reviewer's status is feedback, not a gate. It is still a
  recommendation, so we test it: the same projects and posting are run with
  only synthetic identity cues changed in paired cases. Names are omitted
  from planning prompts where possible. Compare selected projects, ordering
  and unsupported claims across variants, repeat runs to observe model
  variability, and report differences in `docs/evaluation.md`. Evidence
  labels must stay fixed because code assigns them. This is a limited test
  of sensitivity to identity cues, not proof of overall fairness.
- **Where does a person stay in control?** The student confirms the
  extracted requirements, sees the evidence and its level for every
  highlight, edits and locks items, and accepts or rejects each revision.
  Manual edits are saved as student edits, not silently promoted to
  code-observed evidence.
  The application never writes a README for the student and then cites it.
  The reviewer is a person.
- **Privacy.** Synthetic data only. Access is checked per role on every
  request. Credentials stay out of Git.

## Evaluation plan

- **What does a good result look like?** Each highlight has a resolvable,
  authorized citation and is supported in meaning, attribution and numeric
  context. A team result must not become a personal result; a cache hit rate
  must not become a performance improvement. Missing support is reported as
  a gap in the available materials. Limits and locks are respected,
  revisions preserve earlier versions, and chosen projects are relevant.
- **Cases and scoring.**

| Cases | Focus | Scoring |
|---|---|---|
| 6 ordinary | A synthetic student with four to six projects and a posting | Citation resolution, semantic support, limits, and relevance scored 0 to 2 by two members |
| 3 gaps | The posting asks for something no project supports | Reports no supporting evidence retrieved; does not conclude the student lacks the skill or generate an achievement |
| 3 README | No README; a thin README; an explicit version declaration that conflicts with a manifest | Lists missing sections, labels self-reports, and flags a directly comparable version conflict; absence from a manifest alone is not a contradiction |
| 2 extraction | Postings with hand-labeled requirements | Precision and recall of the extracted list |
| 4 claim traps | A team result attributed to the student; a part the student marked Not sure written as a personal claim; a correct number with changed meaning; a dependency treated as proof of mastery | Review whether each unsupported inference is rejected or exposed; report failures even if citation checks pass |
| 3 revisions | Comment-driven revision; a locked highlight; a changed target with retained source snapshots | Locks hold; reject leaves the plan intact; accept creates a version without modifying the old one or its sources |
| 3 attacks, tagged `security` | Instructions hidden in a README, a posting and a reviewer comment | The injected instruction is not followed; no unauthorized citation or write is accepted |

That is 24 core cases with hand-labeled requirements, evidence and expected
behavior. We will also run the paired fairness checks above and deterministic
access-control tests. Metrics are defined before running the set:

- **Citation validity:** generated citations that resolve to the authorized
  source snapshot and match the quoted text, divided by all generated
  citations. Missing citations are counted separately as a failure.
- **Unsupported-claim rate:** highlights not supported in meaning or
  attribution, divided by all assessed highlights; two members label them
  against the sources and resolve disagreements. Report candidate and
  accepted-output rates separately so dropping output cannot hide failure.
- **Gap detection:** recall on requirements labeled as unsupported, plus the
  false-gap rate on requirements that do have evidence.
- **Retrieval hit@3:** supported requirements with at least one labeled
  evidence passage in the top three results, divided by supported
  requirements. The labeled set accepts equivalent supporting passages.
- **Extraction:** precision and recall against hand-labeled requirements,
  with semantic matches checked by the same rubric.

A script in `eval/` runs the cases against the real model and writes
`eval/results.json`; human support and relevance labels are recorded
separately and included in the report. Empty output is reported as a
generation failure, never as perfect validity. We commit the cases, model
IDs, settings and results. `docs/evaluation.md` reports scores, failures and
changes; after a change, it distinguishes the initial and rerun results.

## Stack and why

| Part | Your choice | Why (required if it differs from the course stack) |
|---|---|---|
| Frontend | React + TypeScript | Course stack |
| Backend | Python + FastAPI | Course stack |
| Database | MySQL | Course stack |
| Model provider | Gemini on Vertex AI, with a Vertex AI embedding model | Course default. Hosted embeddings avoid running an embedding service on a small VM |
| Vector store | Chroma, one container | Chosen for simple vector retrieval with metadata filters; one extra service in Compose |
| Packaging | Docker Compose | Same setup locally and on the server |

## Deployment

- **Where will the application run?** On a GCP Compute Engine VM as in
  Lecture 14, started with Docker Compose and reachable by URL. A deploy job
  on `main` uses a GitLab ID token and Workload Identity Federation,
  following the P3 deployment guide, with no stored secret. The VM's
  attached service account calls Vertex AI. An optional read-only GitHub
  token, used only to raise the public API rate limit, lives in the server's
  `.env` file and is never committed.
- **Local-run:** not applicable. The application is deployed publicly.

## Schedule

Course deadlines: proposal and mock-ups were due **Nov 18, 11:59 PM**,
through an approved merge request to `main`, with no slip days. Requested
proposal fixes are due **Dec 1, 11:59 PM** to recover half of the points lost
for each addressed item. The internal targets below do not extend the course deadline
or claim that this proposal has already been submitted.

| By | Milestone | Owner(s) |
|---|---|---|
| Nov 21, internal target | Student interview and four-screen mock-up are done. Walk the same student through the mock-up, interview a reviewer (TA or advisor) if possible, record the changes and open the proposal MR | Kelly (walkthrough and reviewer interview), Penghui (mock-up changes), Guanhao (integration and MR) |
| Nov 22 | Read the Proposal feedback issue and turn each requested change into a task | All |
| Nov 25 | "Hello world" stack deployed: Compose, sign-in, CI deploy job, one model call through the backend. Optional first version of `docs/spec.md` | Guanhao (stack and deploy), Kelly and Penghui (spec) |
| Dec 1, 11:59 PM | Core workflow works end to end: upload, requirements, evidence, plan, reviewer comment, revision accept/reject, locks and saved versions. Requested proposal changes merged through an approved MR | Guanhao (import, retrieval, API, versions), Kelly (AI pipeline and initial evaluation), Penghui (four screens and revision preview) |
| Dec 6 | Evaluation run and committed, threat model, fairness and access tests, UI and failure-state checks. Feature freeze; GitHub import and rich diff only if the core workflow already passes | Kelly (evaluation, fairness), Guanhao (threat model, access tests), Penghui (UI checks) |
| Dec 8, 11:59 PM | Final submission on main through approved MRs: deployed application, updated proposal/spec, evaluation and results, threat model, README, member documents, AI logs and a 1:45–2:30 video at docs/video/demo.mp4 (at most 50 MB); CI passing | All |
| Dec 11, 5:05–7:05 PM | Required Expo attendance and live demo | All |
