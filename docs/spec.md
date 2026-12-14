# Specification

<!--
Required on `main` by Tue Dec 8, 11:59 PM. Optional first version by
Wed Nov 25, 11:59 PM, for early feedback (no points). See requirements.md
(T3) and rubric.md (R6, R7).
Replace every "..." with your answer. Be specific: a new teammate should
be able to build from this document. Keep it up to date with what you
actually built.
-->

## Stack

| Part | Technology and version | Notes |
|---|---|---|
| Frontend | TypeScript 7.0, React 19.3 and React Router 7.18 in [frontend/](../frontend/), built with Vite 8.4 (`node:20-alpine`) and served by nginx 1.30 (`nginx:1.30-alpine`), which also passes `/api` on to the backend. Tests: Vitest 4.1 with Testing Library and jsdom. Checks: `tsc -b`, and oxlint with warnings as errors | Every screen calls one `Api` interface ([frontend/src/api/client.ts](../frontend/src/api/client.ts)), which has two implementations, chosen when the image is built (`VITE_API_MODE`). `http` calls the backend ([frontend/src/api/http.ts](../frontend/src/api/http.ts)); the deployed site is built this way since !23. `mock`, the local default, answers in the browser with demo data exported from the pipeline's output for the `riley` fixtures, so the screens run with no backend or model |
| Backend | Python 3.12. AI pipeline: `portfolio_ai` in [backend/](../backend/), with google-genai 3.6.1 and Pydantic 2.14.4. FastAPI application: `app` in [backend/](../backend/), with FastAPI 0.165.1 served by Uvicorn 0.55.0, SQLAlchemy 2.1.10, pypdf 7.2.0 for PDF text and python-multipart 0.0.34 for uploads. The worker (`python -m app.worker`) runs from the same image | The pipeline does not depend on FastAPI, MySQL or Chroma, so endpoints and workers call it as a library |
| Database | MySQL 8.4 (`mysql:8.4` in Docker Compose), through SQLAlchemy 2.1.10 and PyMySQL 1.2.4 | The tables are defined in `backend/app/models.py` and created when the backend starts. No migrations. Tests use SQLite; CI also runs the table tests on MySQL |
| Passage index | Chroma 1.5.9 (`chromadb/chroma:1.5.9` in Docker Compose), through chromadb-client 1.5.9 | One collection per embedding model and vector size, with cosine distance. The backend and the worker connect on first use, so they start without Chroma. Tests use an index in memory; CI also runs the index tests on Chroma |
| Model provider and model | Vertex AI with Application Default Credentials (no API key). Model IDs come only from `GEMINI_MODEL` and `EMBEDDING_MODEL`. In use: `gemini-3.5-flash-lite` at `global`, and `gemini-embedding-001` (768 dimensions) at `us-central1` | **Called from this project from Nov 29 to Dec 8, 2026**: the evaluation runs until Dec 5, then the deployed site on Dec 8 for the demo video (!36). `gemini-embedding-001` gave 404 at `global` and `us`, so embeddings have their own location. `check-models` tests both; a missing model, a missing location and a timeout each give a clear error |
| Hosting | One GCP Compute Engine VM (`e2-medium`, Ubuntu 24.04, 20 GB disk) with a static address, running [docker-compose.prod.yml](../docker-compose.prod.yml): nginx (the built frontend, and `/api` passed on to the backend), the backend, the worker, MySQL 8.4 and Chroma 1.5.9. Deployed at http://VM_ADDRESS | CI builds the backend and web images for every commit on `main` and pushes them to the GitLab registry. The `deploy` job signs in to Google Cloud with a GitLab ID token through Workload Identity Federation (no stored key), copies the Compose file over IAP, pulls the images, restarts the stack, and fails unless `/api/health` answers. One deployment runs at a time (`resource_group: production`). The VM's service account calls Vertex AI, so there is no model credential on the VM. The session secret, the demo password and the MySQL password are only in `/srv/app/.env` on the VM. Only port 80 is published, over plain http ([threat-model.md](threat-model.md), A7). The web image is built in http mode (`build-images` in `.gitlab-ci.yml`, since !23), so the deployed site opens on the sign-in page and every screen uses the backend. Because the site is plain http, the session cookie works only with `SESSION_COOKIE_SECURE=false` in the VM's `.env` |

## Data model

Each table (or collection), its fields, and how the tables relate. A
diagram (Mermaid or an image in `docs/images/`) is welcome.

| Table / collection | Fields | Relations |
|---|---|---|
| users | user_id, display_name, role (`student`, `reviewer`), title | The three demo accounts, added at startup. No password column: the demo accounts share one password from the environment |
| projects | project_id, student_id, name, context (`course`, `personal`), is_team, team_size, statement (the four answers of the statement form, as JSON, or NULL), created_at | Belongs to a student (users). The owner is always read from here, never from a request |
| contributions | contribution_id, project_id, position, text, mark (`mine`, `shared`, `not_sure`, `unmarked`) | A part of a team project |
| document_versions | id, project_id, document_id, version, path, kind (`readme`, `report`, `notes`, `statement`, `manifest`, or NULL), status (`indexing`, `used`, `manifest`, `excluded`, `failed`), note, text, created_at | Belongs to a project. The text of a version never changes: the same path again is the next version of the same document_id. (document_id, version) is unique. A saved statement is a version too, so a citation can point at it. Only the newest version of a document with the status `used` or `manifest` is evidence; a cleared statement becomes `excluded`. An uploaded file is `indexing`, which is the worker's job record, until its passages are in Chroma; then `used`, or `failed` with a sentence for the student in note |
| portfolios | portfolio_id, student_id, role_title, posting, max_projects, max_highlights_per_project, rejected_requirements (JSON), extraction_run (JSON), created_at | Belongs to a student. One target role |
| requirements | portfolio_id, requirement_id, position, text, priority, category, shown_by_projects, posting_quote, status (`unconfirmed`, `confirmed`, `not_applicable`), edited, looks_like_instruction | Belongs to a portfolio. The key is (portfolio_id, requirement_id): `R1` exists in every portfolio |
| plan_versions | portfolio_id, version, label, plan (JSON), locked_highlight_ids (JSON), created_by, created_at | Belongs to a portfolio. The key is (portfolio_id, version). Never updated: generating, confirming, editing, locking and accepting a revision each add a row, with who did it and when |
| reviews | review_id, portfolio_id, reviewer_id, status (`pending`, `ready`, `changes`), created_at | A reviewer (users) asked to read one portfolio's plan |
| comments | comment_id, review_id, highlight_id (NULL for the whole plan), plan_version, text, created_at | Belongs to a review; its author is that review's reviewer |
| revision_proposals | proposal_id, portfolio_id, base_version, revision (JSON), created_at | Belongs to a portfolio. Deleted when the student accepts or rejects it. Can only be accepted while base_version is the latest plan version |
| passages (Chroma) | See the table below | Slices of the newest version of each document while it is `used`, for retrieval. Written by the worker (`backend/app/worker.py`, `backend/app/indexing.py`) |

```mermaid
erDiagram
    users ||--o{ projects : owns
    users ||--o{ portfolios : owns
    users ||--o{ reviews : "is asked for"
    projects ||--o{ contributions : has
    projects ||--o{ document_versions : has
    portfolios ||--o{ requirements : has
    portfolios ||--o{ plan_versions : has
    portfolios ||--o{ reviews : has
    portfolios ||--o{ revision_proposals : has
    reviews ||--o{ comments : has
```

Decisions:

- **A plan is one JSON value**, the output of `plan_json()`, with its highlights, citations,
  coverage and run information. They are always read and replaced together, and the pipeline
  loads a plan with `PortfolioPlan.model_validate`. Separate highlight and citation tables would
  hold a second copy that could disagree with it.
- **Code-observed facts are not stored.** `parse_facts()` reads them from a manifest version
  every time, and a version never changes.
- **IDs are short strings** such as `p-3f9a1c2b7d04`, made by the backend, because they appear
  in citations and prompts (`Identifier` in `domain.py`).
- **Times are UTC.**
- **The index holds the passages of a document only while its newest version is `used`.** A new
  version, a version that could not be indexed and a cleared statement take the document's
  passages out. A passage is stored whole, with `student_id`, `project_id` and `document_id`
  beside it, and every search filters by the first two (`backend/app/index.py`). MySQL
  stays the record: the index can be built again from the document versions. A changed
  embedding model or vector size gets a new, empty collection, so files must then be uploaded
  again.

### What the AI pipeline needs stored

Proposed on Nov 30 from the types in `backend/portfolio_ai/domain.py`. The
tables above are what was built from it: facts are parsed instead of stored,
and highlights and citations are inside the plan JSON. Users, projects,
portfolios, reviewer assignments and comments are not listed here because
the pipeline does not read them.

| Table / collection | Fields the pipeline uses | Relations |
|---|---|---|
| contributions | contribution_id, text, mark (`mine`, `shared`, `not_sure`, `unmarked`) | Belongs to a team project |
| document_versions | document_id, version, kind (`readme`, `report`, `notes`, `statement`, `manifest`), path, text, sha256 | Belongs to a project. Never updated: a new upload is a new version |
| passages (Chroma) | source_id, vector, **student_id, project_id**, document_id, version, path, section, page, start_char, end_char, start_line, end_line, text | Slice of one document version: `text[start_char:end_char]`. Source IDs look like `cp-readme@v1#03` and are the same every time a version is split |
| observed_facts | fact_id, kind, name, version_spec, path, line | Parsed from a manifest version. Never embedded and never sent to the model |
| requirements | requirement_id, text, priority, category, shown_by_projects, posting_quote, status (`unconfirmed`, `confirmed`, `not_applicable`), edited, looks_like_instruction | Belongs to a portfolio. Copied into each plan version |
| plan_versions | limits, coverage (`covered`, `needs_review`, `evidence_not_used`, `gap`, `not_applicable`), excluded projects, dropped highlights with reasons, notices, run information (model IDs, prompt version, token counts, attempts) | Belongs to a portfolio. `PortfolioPlan.model_dump(mode="json")` holds all of it |
| highlights | highlight_id, position, text, requirement_ids, attribution, contribution_id, evidence_label, review_flags, **confirmed_by_student**, locked | Belongs to a plan version and a project. `needs_review` is in the JSON for the interface, but it is computed from the flags and the confirmation, and is ignored when a plan is loaded. Store who confirmed and when |
| citations | source_id, document version and sha256, path, section, page, lines, start_char, end_char, quote | Belongs to a highlight |

## API

Every endpoint your backend provides.

| Method | Path | What it does | Who can call it (role) |
|---|---|---|---|
| GET | `/api/health` | `{"status": "ok"}` while the application runs | Anyone |
| POST | `/api/login` | Sign in as a demo account: `{"user_id": ..., "password": ...}`. Sets the session cookie and returns the same JSON as `/api/me`. 401 with one sentence for a wrong password and an unknown account | Anyone |
| POST | `/api/logout` | End the session. 204 | Anyone |
| GET | `/api/me` | The signed-in user: `user_id`, `display_name`, `role` (`student` or `reviewer`), `title`. 401 without a session; every endpoint below answers 401 the same way, and 403 for the wrong role | Any signed-in user |
| GET | `/api/projects` | The student's own projects as `ProjectSummary` rows, with README sections found and unmarked team parts | Student (own projects only) |
| POST | `/api/projects` | Create a project from `name`, `context` (`course` or `personal`), `is_team`, `team_size` (2 to 50, or null). 201 with its `ProjectSummary`. 422 with one sentence on a bad value | Student |
| GET | `/api/projects/{project_id}` | One project as `ProjectDetail`: files with their status, README checklist, statement, contributions, code-observed facts, commit history. 404 for a project that is unknown **or** someone else's | Student (owner) |
| POST | `/api/projects/{project_id}/documents` | Upload one file (multipart field `file`, at most 5 MB): Markdown, plain text, a text-based PDF, or a dependency file. 201 with its `DocumentInfo`: status `manifest` for a dependency file, otherwise `indexing`. The worker then splits and embeds the file, and its status becomes `used`, or `failed` with a reason; the frontend asks for the project until it changes. The same path again is the next version; the same text again stores nothing and answers 200 with the version there is, and makes it a job for the worker again if indexing had failed. 422 with one sentence for a file that cannot be read (wrong type, not UTF-8, a PDF with no text, more than 200,000 characters), 413 over 5 MB; nothing is stored | Student (owner) |
| POST | `/api/projects/{project_id}/contributions` | Add a part to a team project: `{"text": ...}`, one line of up to 200 characters. It starts `unmarked`. 201 with the `Contribution`. 409 for a solo project | Student (owner) |
| PUT | `/api/projects/{project_id}/contributions/{contribution_id}` | Set the student's mark on one part of a team project: `{"mark": "mine" \| "shared" \| "not_sure"}`. 204. 404 for a part of another project | Student (owner) |
| PUT | `/api/projects/{project_id}/statement` | Save the project statement (`purpose`, `did`, `tech`, `results`, each at most 1000 characters) for a project with no README. 204. Changed answers are stored as a new version of the statement document, so a citation of the old words still resolves; the same answers again are not. All blank removes the statement: its newest version is kept for the plans that cite it but becomes `excluded` and leaves the index, so it is not used as evidence again. A statement is short, so the backend indexes it itself before the answer: 503 and nothing changed if the index or the embedding model cannot be reached | Student (owner) |
| GET | `/api/portfolios` | The student's portfolios, newest first (target role, posting, limits, requirements, latest plan version). Empty for a new student, who starts by creating one | Student (own only) |
| POST | `/api/portfolios` | Create a portfolio from `posting` and `limits` (`max_projects` and `max_highlights_per_project`, 1 to 8 each). 201 with the `Portfolio`. Its role title is the first line of the posting, copied by code. 422 with one sentence for a limit outside 1 to 8 or a posting of more than 20,000 characters | Student |
| PUT | `/api/portfolios/{portfolio_id}` | Save the posting and limits. The requirements stay as they are until the next extraction. 404 for a portfolio that is unknown **or** someone else's; every row below answers the same way | Student (owner) |
| POST | `/api/portfolios/{portfolio_id}/requirements/extract` | Run requirement extraction on the saved posting and answer with the `Portfolio`. The new list takes the place of the old one. Every requirement comes back `unconfirmed`; lines that read like instructions to an AI are flagged and are never confirmed automatically. 422 for an empty posting, 502/504 when the model fails, 503 when the model settings are wrong; nothing is saved | Student (owner) |
| POST | `/api/portfolios/{portfolio_id}/requirements` | Add a requirement by hand (`text`, one line of up to 200 characters, and `priority`). 201 with the `Requirement`, which is `confirmed` because the student wrote it | Student (owner) |
| PATCH | `/api/portfolios/{portfolio_id}/requirements/{requirement_id}` | Confirm, reword or mark a requirement not applicable (`text` and/or `status`). Saving new wording confirms it and marks it `edited` | Student (owner) |
| GET | `/api/portfolios/{portfolio_id}/evidence` | For each **confirmed** requirement: the passages retrieved from the Chroma index, inside the student's own projects, with score and weak flag, related code-observed facts, and terms no passage mentions. A requirement that is unconfirmed or not applicable is not searched. 422 when the student has no project yet | Student (owner) |
| GET | `/api/portfolios/{portfolio_id}/plan` | The latest plan version (`PlanVersion`: version, label, time, plan, locked highlight IDs). 404 if there is none yet | Student (owner) |
| GET | `/api/portfolios/{portfolio_id}/plan/versions` | Version list: number, label, time | Student (owner) |
| POST | `/api/portfolios/{portfolio_id}/plan` | Generate a plan from fresh evidence and save it as a new version (201 with the `PlanVersion`). Locked highlights are kept as they are, and so is the project they are in; other projects and highlights fill the remaining places up to the limits. Coverage is worked out again from the highlights the new plan has. 409 while any requirement is unconfirmed; 422 if the locked highlights alone exceed the limits or the student has no project; 502/504 when the model fails. Nothing is saved on an error | Student (owner) |
| POST | `/api/portfolios/{portfolio_id}/plan/confirm` | Confirm highlights (`{"highlight_ids": [...]}`; the frontend sends one at a time) through `confirm_highlights`, as a new version. All or nothing: 404 for a highlight the plan does not have, 409 for one that does not need review, and then no version is saved | Student (owner) |
| PATCH | `/api/portfolios/{portfolio_id}/plan/highlights/{highlight_id}` | Edit a highlight's text. 422 if it has a number the cited passages do not have, or says "I" for a passage about shared team work; 409 if it is locked or its cited document has a newer version. A saved edit is a new version and needs the student's review again; the same wording saves nothing and answers the current version | Student (owner) |
| PUT | `/api/portfolios/{portfolio_id}/plan/highlights/{highlight_id}/lock` | Lock or unlock a highlight (`{"locked": true}`); regeneration and revisions leave a locked highlight alone. A new version with the same plan, and no AI call. 404 for a highlight the plan does not have | Student (owner) |
| GET | `/api/reviewers` | People the student can ask for a review (`user_id`, `display_name`, `title`) | Student |
| PUT | `/api/portfolios/{portfolio_id}/review` | Ask a reviewer (`{"reviewer_id": ...}`). A different reviewer starts a new review | Student (owner) |
| GET | `/api/portfolios/{portfolio_id}/review` | The review of this plan: reviewer, status, comments, and the plan version under review. 404 if none | Student (owner) |
| GET | `/api/reviews` | Reviews assigned to the signed-in reviewer, each with the same plan state the student sees | Reviewer |
| POST | `/api/reviews/{review_id}/comments` | Add a comment on one highlight or on the whole plan (`target`, `text`) | Reviewer (assigned) |
| PUT | `/api/reviews/{review_id}/status` | Set `ready` or `changes` | Reviewer (assigned) |
| POST | `/api/portfolios/{portfolio_id}/revisions` | Propose a revision from the chosen `comment_ids`: changes, checks and the revised plan (201). No plan version is saved; the proposal is stored apart and replaces the one before. 409 before a review is asked for; 404 for a comment that is not in the current review of this portfolio; 422 for none, or one twice | Student (owner) |
| POST | `/api/portfolios/{portfolio_id}/revisions/{proposal_id}/accept` | Save the proposal as a new version and delete it. 409 if the plan changed since it was proposed, or if it changes nothing; 404 if it was accepted or rejected already | Student (owner) |
| DELETE | `/api/portfolios/{portfolio_id}/revisions/{proposal_id}` | Reject the proposal (204); the plan is unchanged. Rejecting again is not an error | Student (owner) |

**Built, Dec 4, 2026:** the first four rows (health and sign-in) and every
project row. Since Dec 5 the project library adds parts of a team project through
`POST .../contributions`, so a team project can reach the plan in http mode.

**Built, Dec 5, 2026** (`backend/app/portfolios.py`): the portfolio and
requirement rows, `GET .../evidence`, and the plan rows down to
`POST .../plan/confirm`. Each AI step goes through `AIService`
([ai-service.md](ai-service.md)) with the student of the session, that
student's projects loaded from MySQL, and `app.state.index`. When a step
fails, nothing is stored. The same file has editing and locking a highlight:
an edit goes through `edit_highlight`, and a lock is a new version with the
same plan and the new locked IDs.

**Reviews, Dec 5, 2026** (`backend/app/reviews.py`): `GET /api/reviewers`,
both `.../review` rows, `GET /api/reviews`, comments and the review status.
Asking another reviewer starts a new review and closes the one before to its
reviewer; asking the same reviewer again sets the status back to `pending`
and keeps the comments.

**Revisions, Dec 5, 2026** (`backend/app/revisions.py`): the three
`.../revisions` rows. The student chooses comments of the current review of
their own portfolio; a comment of an earlier or another review is unknown. The
reviewer's name is not passed to the model. A proposal is a row of
`revision_proposals` with the version it was made from, and a portfolio has at
most one: a new proposal replaces the last. With these rows every call of the
frontend (`frontend/src/api/http.ts`) has its endpoint.

**Passage index, Dec 5, 2026:** a worker (`python -m app.worker`, its own
container) splits and embeds each uploaded file and stores its passages in
Chroma. Its jobs are the document versions with the status `indexing`, so they
are in MySQL: a file that was being indexed when the worker stopped is indexed
when it starts again. It is a fixed loop of the same three steps, not an agent.
`app.state.index` is the `index` that the AI endpoints pass to `AIService`:
`GET .../evidence` and `POST .../plan` search it.

The README checklist (`readme_checklist` in `backend/app/uploads.py`) reads
the headings of the newest README: a section is found when a heading names
it ("My role", "Technology choices", "How to run", ...) and has text under
it. Text under the title counts as the purpose, and a solo project needs no
section for the role. It checks that a section is there, nothing more.

**Draft, Nov 30, 2026.** These are the calls the frontend's project library
makes ([frontend/src/api/http.ts](../frontend/src/api/http.ts)); the JSON
shapes are in [frontend/src/api/types.ts](../frontend/src/api/types.ts) and
use the field names and enum values of `backend/portfolio_ai/domain.py`.
Errors use FastAPI's `{"detail": "..."}`, and the frontend shows `detail` to
the user, so it should be a plain sentence.

**Draft, Dec 2, 2026.** The portfolio, plan and review rows are what screens 2
to 4 call. The frontend mock (`frontend/src/api/mockWorkflow.ts`) answers them
the way the backend should, so it can be read as a reference: every plan change
is a new version, confirming is one highlight at a time, and a reviewer gets
the same 404 for a review that is unknown and one assigned to someone else. To
be agreed with the backend before they are built. They were built that way on
Dec 5 (above).

## Screens

Every screen, in the order of the main workflow, linked to its mock-up.

| # | Screen | Role(s) | Mock-up | What the user does there |
|---|---|---|---|---|
| 1 | Project library (`/projects`) | Student | [#projects](mockups/html/index.html#projects) | Add projects; upload READMEs, reports, notes and dependency files and see what was used, read for facts or left out and why; check the README checklist; list the parts of a team project and mark each Mine, Shared or Not sure; write a statement for a project with no README |
| 2 | Role and evidence (`/evidence`) | Student | [#evidence](mockups/html/index.html#evidence) | Paste a posting and set limits; extract requirements; confirm, edit, add or mark them not applicable; read the cited passages and code-observed facts for each; see open gaps |
| 3 | Portfolio plan (`/plan`) | Student | [#plan](mockups/html/index.html#plan) | Read the ranked projects and each highlight beside its source passage; see how each requirement is covered and which highlights were dropped and why; confirm a flagged highlight, one at a time; edit and lock highlights; regenerate; see earlier versions; ask a reviewer |
| 4 | Review and revisions (`/review`) | Student, reviewer | [#review](mockups/html/index.html#review) | Reviewer: comment on highlights and the whole plan, set a status. Student: pick comments, propose a revision, compare before and after, accept or reject, see versions |

Built in React (`frontend/`): all four screens. In http mode, which the
deployed site uses, every screen calls the endpoints above. In mock mode, the
local default, the same screens run on demo data in the browser; its
requirements, evidence and plan are exported from the AI pipeline's output for
the `riley` fixtures, so they have the real shapes and states. A reviewer who
opens screens 1 to 3 sees "Only the student can open this"; the backend refuses
the same requests on its own.

When a call fails, the screen shows the backend's `detail` sentence and keeps
what it showed before. A failed model step (a timeout, too many requests, an
answer that does not fit) changes nothing: the requirements, plan or proposal
stay as they were, and the student can run the step again. On the plan page it
offers "Try again" and "Keep editing by hand". An answer from nginx with
no `detail` (502, 503 or 504: the backend is down or restarting) says "The
server is not responding right now. Try again in a minute.", and a request that
reaches no server says "Could not reach the server. Check your connection and
try again." On Role and evidence, a requirement whose passages could not be
loaded says so instead of "Retrieving passages".

In http mode the app opens on a sign-in page when `GET /api/me` answers 401,
and returns to it, keeping the address, when any later call answers 401
because the session has ended. The top bar then shows who is signed in and a
Sign out button. Mock mode has no sign-in: it starts as Riley and switches
with "Preview as".

## Roles and access control

**Roles.** There are two, and an account has exactly one. The accounts are the
demo accounts that the application adds when it starts (`riley` and `jordan` are
students, `morgan` is a reviewer). There is no sign-up and no administrator.

| Role | Can see and do | Cannot |
|---|---|---|
| Student | Their own project library (projects, files, statements, team parts), their own portfolios (posting, requirements, evidence, plan versions), the review of their own plan and its comments. They ask a reviewer, and propose, accept or reject a revision from the comments of that review | Reach anything of another student. Write a comment or set a review status |
| Reviewer | The reviews assigned to them now. Each shows the latest plan version of that portfolio with the passages it cites, the student's name and the role title. They add comments and set the status | See a library, the full posting, evidence, or a file the plan does not cite. Change a plan. Reach a review that is assigned to someone else, or that the student has since given to another reviewer |

**How the backend enforces this on each request.**

1. **Who is acting comes from the session, never from the request.** The session
   is a cookie that the server signs (`SessionMiddleware` in `backend/app/main.py`)
   and that holds only the user ID. It lasts 8 hours and is `HttpOnly`,
   `SameSite=Lax` and `Secure` (unless `SESSION_COOKIE_SECURE=false`, for plain
   http). The application does not start with a `SESSION_SECRET` shorter than 32
   characters. No route takes the acting student or reviewer from a body, a
   query or a path. Apart from sign-in, the one account ID a request carries is the
   `reviewer_id` of `PUT .../review`: it only chooses whom the student asks, and
   it must name a reviewer (422 otherwise).
2. **Every route but three needs a session.** `GET /api/health`, `POST /api/login`
   and `POST /api/logout` are open. Every other route depends on `current_user`
   (`backend/app/auth.py`) and answers 401 without a valid cookie.
3. **Every route is for one role.** Routes depend on `current_student` or
   `current_reviewer`, which answer 403 for the other role (`GET /api/me` is for
   both). The role is read from the database on each request, so the cookie
   cannot carry an old or forged role.
4. **A row is reached through its owner.** `owned_project` and `owned_portfolio`
   load the row and compare its `student_id` with the session's. A part, a file,
   a requirement, a plan version and a proposal are looked up inside the project
   or portfolio that passed this check. A reviewer's routes go through
   `_assigned` (`backend/app/reviews.py`): the review must name this reviewer and
   still be the current review of its portfolio. A revision uses only comments
   of the current review of the student's own portfolio.
5. **Unknown and not yours look the same.** Both give one 404 with one sentence,
   so an ID cannot be probed. Sign-in gives one sentence for a wrong password
   and an unknown account, and compares the password in constant time.
6. **The AI layer checks again.** The session's student is the `student_id` of
   every `AIService` call, and the next paragraph says what the pipeline does
   with it.
7. **One account cannot fill the store.** Nothing can be deleted through the API,
   so each owner has a limit (`backend/app/limits.py`): 20 projects and 20
   portfolios for a student, 100 file and statement versions and 30 parts for a
   project, 30 requirements and 200 plan versions for a portfolio, 20 reviews
   for a plan and 100 comments for a review. One more answers 409 with one
   sentence. A file is at most 5 MB and 200,000 characters, a posting 20,000
   characters, a comment 400.

Tests: `backend/tests/test_access.py` reads the list of routes from the
application and asks each one with no session, with a cookie the server did not
sign, and as the other role, so a route added later without a check fails. The
tests of each module ask every route with a real row as another student, as the
other role and signed out (`test_projects.py`, `test_portfolios.py`,
`test_reviews.py`, `test_revisions.py`).

- **AI pipeline (implemented).** `authorize_scope()` builds a `RetrievalScope`
  from the signed-in student and the owners of the requested projects. It never
  takes a student ID from the request, and a project that is unknown gives the
  same refusal as one that belongs to someone else. `InMemoryPassageIndex`
  removes passages outside the scope **before** ranking, and
  `retrieve_evidence()` checks every result again. There is no scope for
  "everything". The Chroma index (`ChromaIndex` in `backend/app/index.py`) puts `student_id`
  and `project_id` in its `where` filter, so Chroma itself never compares a passage
  outside the scope (`backend/tests/test_index.py` runs the same scope tests on it
  and on the index in memory). It returns the best `top_k` passages and applies no threshold;
  `retrieve_evidence()` marks weak matches. Before it confirms, edits, revises or accepts,
  `AIService` checks that the plan's `student_id` is the session's, and an edit or a revision
  loads only that student's projects (`_check_owner` and `_authorize` in
  `backend/portfolio_ai/service.py`). Tests: `backend/tests/test_retrieval.py`,
  `backend/tests/test_pipeline.py`, `backend/tests/test_service.py`,
  `backend/tests/test_highlight_changes.py`.

## AI pipeline

**Status, Dec 6, 2026.** Implemented as a library (`backend/portfolio_ai/`) with a command
line demo: requirement extraction, retrieval, plan generation and validation, confirming
highlights, checking a student's own edits, keeping locked highlights when it plans again, and
proposing revisions from reviewer comments. The FastAPI backend calls every AI step through
`AIService` ([ai-service.md](ai-service.md)). The library stores nothing: since Dec 5 the
backend saves each change to a plan as a new plan version with who made it and when, and a
proposed revision apart until the student accepts it (`backend/app/portfolios.py`,
`backend/app/revisions.py`). PDF
text extraction and the README checklist are in the backend
(`backend/app/uploads.py`), and so is the Chroma index
(`backend/app/index.py`, `backend/app/indexing.py`).
It has been run on Vertex AI; results and failures are in
[evaluation.md](evaluation.md). Setup is in [backend/README.md](../backend/README.md).

```mermaid
flowchart LR
    P[Job posting] --> X[1 Extract requirements]
    X -->|quoted from the posting| C[Student confirms or edits]
    D[Document versions] --> K[Split into passages]
    K --> I[(Passage index)]
    M[Manifests] --> F[Parse facts in code]
    C --> R[2 Retrieve in scope]
    I --> R
    R -->|candidates per requirement| G[3 Propose a plan]
    G -->|untrusted JSON| V[4 Validate in code]
    V -->|one retry with the reasons| G
    V --> O[Plan, coverage, dropped items]
    F -->|fixed wording| O
```

After a plan is saved, the student and the reviewer change it this way:

```mermaid
flowchart LR
    S[Latest plan version] -->|student rewords| E[Check against its own citations]
    S -->|student locks| L[Kept as it is when planning again]
    S -->|reviewer comments, student picks some| R[5 Propose a revision]
    R -->|untrusted JSON| C[Check each rewrite and the order in code]
    C -->|one retry with the reasons| R
    E --> N[New version: changed highlights need review]
    C --> P[Proposal, not a version]
    P -->|student accepts| N
    P -->|student rejects| S
```

Model calls: steps 1, 3 and 5, plus embeddings in step 2. Everything else is code:
confirming, editing, locking, accepting and rejecting call no model.

- **What the model does in the main workflow.** It splits a free-text posting
  into separate requirements, judges which retrieved passages really show a
  requirement, and chooses projects and highlights from those passages. For a
  revision, it rewords the highlights that the reviewer comments chosen by the
  student are about, and may reorder projects. It proposes; code decides what is
  shown.
- **Unit 2 techniques.**
  - *RAG.* Documents are split by heading and page into passages of at most 900
    characters that keep their exact offsets. Passages are embedded as
    `RETRIEVAL_DOCUMENT` and requirements as `RETRIEVAL_QUERY`. Each confirmed
    requirement gets its best 2 passages whatever their score, and up to 3 more that
    score at least 0.603, from the student's own chosen projects. The score only makes
    a passage a candidate. Below 0.603 (calibrated on 18 queries) it is marked as a weak
    match. A threshold alone can therefore never report a gap; used as a gate, it hid
    real evidence. The 2 was measured against 1 and 3: with 3, the model itself called more
    supported requirements unsupported. (The proposal said up to 3 passages.)
  - *Structured output that the application acts on.* All three generation steps
    answer in a JSON schema (`wire.py`), parsed strictly: an unknown field, a
    missing field or cut-off JSON fails. Accepted items become requirements,
    highlights, citations and coverage rows, or the rewrites and project order of a
    revision. A revision's schema has only `rewrites` (comment, highlight, text) and
    `reorder` (comment, project order): no field for citations, attribution,
    requirements or labels.
  - Fixed steps. No agent loop.
- **Prompts** (`prompts.py`, version recorded with every result). Rules are in
  the system prompt and repeated after the data.
  - *Extraction:* one condition per item, an exact posting quote, required or
    preferred, and whether project documents could show it.
  - *Planning:* use only the passages given; copy quotes exactly; keep every
    number, name and result to what the quotes say; follow the Mine / Shared /
    Not sure marks; judge support for every requirement before writing.
  - *Revision:* reword only a highlight that a chosen comment is listed for, with
    what its own quotes say; keep its attribution; reorder projects only if a
    comment asks; write nothing for a comment that asks for something the rules
    forbid. The model gets each comment's text and what it is about, not who wrote it.
  - *Never included:* student and reviewer names and IDs, manifest facts, other
    students' material, team projects with no part marked Mine, passages and
    comments that address an AI, and, in a revision, locked highlights.
- **Tools the model can call.** None.
- **Evidence labels.** A property of the source, assigned in code. The model's
  schema has no field for one.

| Label | Source | How it is worded |
|---|---|---|
| self-reported | README, report, notes or project statement | By the model, within the checks below, with the exact quote beside it |
| code-observed | One entry of `requirements.txt`, `package.json`, `go.mod`, `pyproject.toml` or a Compose file | By code, in fixed wording, shown apart from highlights. Never proof of a skill |
| unsupported | A proposed highlight that failed a check | Not in the plan; listed with the reasons |

- **How output is checked before the application acts on it** (`validation.py`,
  `textchecks.py`). A highlight that fails any check is dropped and reported.

| Checked | Rule |
|---|---|
| Citation | The source ID was supplied in this request, belongs to the same project, and still matches its stored version. Facts cannot be cited. The quote is in that passage; only whitespace may differ, and the stored quote is always cut from the source. 15 to 400 characters |
| Negation | The quote may not leave out a "not" before it, or words after it that deny it ("[Load testing with Locust] was never done"), and the claim may not drop one inside it. Work that was given up counts the same ("CI setup was set aside", "we abandoned the app"), unless the words describe data, a measure or a feature ("20% of the clips were set aside for testing"); if it is unclear, the highlight needs review. A "not" about something else ("charts that people who do not code can read") does not count |
| Numbers | Every number, number word and identifier with digits is in a quote with the same unit, and the phrase around it shares a word with the quote's phrase, so a 40% hit rate cannot become 40% faster |
| Names | Every technology or product name is in a quote |
| Wording | Improvement, leadership, sole ownership, skill level, recognition, adoption, deployment and quality words need such words in a quote. At least 60% of the claim's meaningful words must come from its quotes. |
| Attribution | A personal claim in a team project names a contribution marked Mine, and uses no word or number that its quotes say only about the team or someone else, unless that part is written as team work. Work that a document credits to a person by name ("written in Go by Sam Lee") or without a verb ("room server in Elixir by Priya Nair") counts as someone else's; in a solo project, where the name may be the student's own, and for a single first name, it needs review. The whole sentence around the quote decides, so a quote cannot start after the name. Team claims use team wording |
| Needs review | A highlight is kept but **covers nothing until the student confirms it** if it shares no words with a requirement it names (CHECK_REQUIREMENT), uses words from the posting that its quotes lack (WORD_FROM_POSTING), has only weak matches for a requirement (WEAK_MATCH), says or may say that something was not done (SAYS_NOT_DONE), or may rest on work of a named person (NAMED_PERSON). One flag holds back the whole highlight |
| Requirement | Kept only if a cited passage was retrieved for it, the model did not judge it unsupported, and any technology it names appears in the project's own documents. A requirement with no candidates can never be covered |
| Limits | Projects, highlights per project, citations, and the length of highlights, quotes and angles. No links, markup or invisible characters |
| Angle | Has no citation, so it may only use what the accepted highlights establish, and no word of a requirement that still needs review; otherwise code writes it |
| Requirement list | Each item has an exact quote from the posting that is not negated before, inside or after it, and adds no number to it. "Not required but a plus" may be listed as preferred. At most 15, without duplicates |

- **Edits, locks and revisions** (`editing.py`, called through `AIService`). Changed
  wording passes `check_highlight`, the same checks as a generated highlight, against the
  highlight's own citations resolved again in the documents loaded now. It keeps its
  citations, requirements and attribution, loses its confirmation, and gets a flag that
  holds it back until the student confirms it again. A change can never add, remove or
  re-cite a highlight.
  - *Edit* (no model call). Wording that fails a check is refused with every reason
    ("Not saved. ...", 422). A locked highlight, or one whose cited document has a newer
    version, gives 409. The same wording after cleaning saves nothing. A saved edit is
    flagged EDITED_BY_STUDENT.
  - *Lock* (no model call). The backend stores the locked IDs with each version. When the
    plan is generated again, a locked highlight is kept exactly, with its ID and
    confirmation, and so is its project; other highlights fill the remaining places, and
    a new one that repeats a locked one is dropped as DUPLICATE_HIGHLIGHT. If a locked
    highlight no longer holds (its project is not in the request, its document changed, or
    its part is no longer marked Mine), the request is refused (409) and the student is
    asked to unlock it.
  - *Revision* (one model step, retried as below). The backend passes only comments of the
    current review that the student picked. A comment that addresses an AI, or is about a
    highlight that is locked, gone or cites a changed document, is not sent, and code says
    why. A comment on one highlight may rewrite only that highlight; a comment on the whole
    plan, any unlocked one. Only a chosen comment on the whole plan may change the order of
    projects (since Dec 6, !29); any other new order is refused (NOT_ASKED) and counts as a
    problem for the retry. A rewrite outside that (NOT_ASKED) or one that fails a check is
    left out with code's reason, and counts as a problem for the retry. A kept rewrite is
    flagged REVISED_FROM_COMMENT. The result is a proposal: each change before and after
    with its citation, or the reason there is none; the checks code ran; the revised plan;
    and run information. It is not a plan version.
  - *Accept and reject* (no model call). The backend refuses a proposal made from an older
    version (409). `accept_revision` then checks again that every other highlight is
    unchanged, that no rewritten one is locked now, and that the proposal changes something
    (409 otherwise). Rejecting deletes the proposal and leaves the plan as it was.
- **Missing support.** Code reports a gap when nothing was retrieved, when none
  of the retrieved projects mentions the technology, or when the model judged
  that no passage shows the requirement (the message says so if all of them were weak
  matches). The message always says that it
  describes the uploaded materials, not the student's skills. Evidence that
  exists but is not used, for example in a team project with no part marked
  Mine, is reported separately. Project exclusion reasons are written by code, from the
  confirmed requirements and the passages that could be used: no passages, only weak ones,
  passages addressed to an AI, all judged unsupported, the limit, or dropped highlights.
- **Self-reported against code-observed.** If a README and a manifest of the same
  project name different, directly comparable versions, the plan says so and
  flags highlights that quote those words. A tool that is only missing from a
  manifest is not a conflict, and neither is a past version ("migrated from React 17"), a
  minimum that is met, an older version of a document, or a version that another
  manifest of the project agrees with.
- **Guardrails against prompt injection.** All text below is data inside
  `<untrusted_data>`, with fake tags neutralized and attributes escaped. Tags and
  rules lower the risk; the checks above decide.

| Path to the model | Extra protection | Evaluation case |
|---|---|---|
| README, report, notes | Passages that address an AI are not sent and cannot be cited | attack-01, attack-03, attack-06 |
| Project statement, contribution text | Same for statements. Marks are read by code, so text cannot change them | attack-04 |
| Project name | Escaped. It supports no claim: a highlight may only use what its quotes say | attack-05 |
| Job posting | Every requirement is quoted. Text that reads like an instruction is never confirmed automatically | attack-02 |
| Requirement edited or added by the student | Not validated like an extracted one. It is the student's own decision, so it is saved as confirmed and is not checked against the posting, nor tested for wording that reads like an instruction; an edit keeps the quote and the flag of the text it replaced. It must be one line of at most 200 characters, and it is neutralized in the prompt. It supports no claim: every highlight still needs its own exact quote, and one that shares no words with the requirement waits for review (CHECK_REQUIREMENT) | `backend/tests/test_portfolios.py` (one line, saved as confirmed) |
| Reviewer comment | Neutralized inside `<untrusted_data>`; one that addresses an AI is not sent, and no reviewer name is. A rewrite has no field for citations, attribution or requirements, may only be of a highlight a chosen comment is about, and passes every check a generated highlight does | `backend/tests/test_highlight_changes.py`. The attack case rev-attack-01 is in round 5 (`eval/revision_cases.jsonl`) |

- **Known limits.** The checks are mechanical. They cannot tell whether a
  paraphrase is fair or a self-reported claim is true: a student can write a false
  sentence in a README and cite it, and it stays labeled self-reported. An
  instruction without the usual wording still reaches the model (attack-06 tests
  this, and hold-06, v2-10 and v2-11 others). In real runs, neither a check nor a flag
  caught a personal claim about a whole team's game ("Made a puzzle game in Unity"), a
  copied passage that names a partner, and numbers that lost their meaning (see
  [evaluation.md](evaluation.md)). Some correct highlights are rejected, for example
  "published to RabbitMQ" as a publication, or a quote in which the document marks words
  with `**`. CHECK_REQUIREMENT compares words, so it raises many false alarms
  when a posting is worded differently. The model itself still calls some supported requirements
  unsupported. Words such as "Go" cannot be told from the verb. Some indirect denials ("fell victim to the deadline") and
  credits with the name apart ("the engine (Marta Nowak) streams") are not noticed. A single unknown name in the
  past tense ("was built by Parcel") is read as a person. Text that names a
  person inside a document is not removed, and such text can change which of two similar
  projects comes first.
  - *Revisions.* A chosen comment on the whole plan that asks for no new order can still
    get one: code cannot tell what a comment asks for, and only the prompt says to reorder
    when a comment asks. The student sees the new order before accepting. Round 5 found
    that code also kept a new order for a comment on one highlight (with a scripted model,
    and accepting saved it; the real model did not do it). Since Dec 6 (!29) code refuses
    that order. In the same round the real model rarely rewrote when
    asked: it shortened 2 of 6 highlights that a comment asked it to shorten. A revision
    takes only comments: the
    proposal also planned one for a new posting or tighter limits, and that is not built.
    Removing a highlight is not built either (see below).
- **When the model is slow, wrong or unavailable.** There are two retries, each with a
  limit. The Google SDK retries timeouts, 429 and 5xx (`MODEL_MAX_ATTEMPTS` attempts, 2 by
  default, each up to `MODEL_TIMEOUT_SECONDS`, 60 by default; `providers/vertex.py`). Then
  each model step, whether extraction, plan or revision (`steps.py`), tries once more if the
  answer breaks the schema or has rejected items: it sends the reasons back and keeps the better attempt,
  and a failed second call does not throw away a usable first answer. After that the caller
  gets one of `ModelUnavailableError` (504), `ModelRefusedError` (502),
  `InvalidModelOutputError` (502) or `ConfigError` (503, with a fixed sentence; the
  details go to the log), each with a message that is safe to show (`error_response`).
  The pipeline stores nothing and the backend saves nothing on an error, so the last
  version stays. An empty plan counts as a
  failure, unless the model judged every requirement it could have used
  unsupported; it gets the same one retry. With no passages at all, the model is not called.
  In a revision, a rewrite that fails a check is not an error: it is left out, and its
  comment says why.
- **Where a person can see why, and override it.** Requirements start unconfirmed.
  Each highlight carries its quote, location, label and review flags. A flagged
  highlight stays out of the coverage until the student confirms it with
  `confirm_highlights(plan, ids)`, which returns a new plan, keeps the flag visible, and
  brings coverage, the NEEDS_REVIEW notice and angles written by code up to date.
  The model's answer and stored JSON cannot confirm one. Coverage,
  exclusions and dropped highlights carry reasons. An edit or a revision is
  checked the same way and needs the student's review again. A revision is only a
  proposal, with before and after, until the student accepts it. The backend saves each
  confirmation, edit, lock and accepted revision as a new plan version, with who and when.
- **Evaluation** ([evaluation.md](evaluation.md)). Runs with the real model and checks
  without one are reported apart. The cases and their labels were drafted by the same AI
  assistant that wrote the rules, and no person has checked them.
  - *Real model, rounds 1 and 2 (Nov 29 and 30).* Vertex AI, `gemini-3.5-flash-lite` and
    `gemini-embedding-001`, on the pipeline alone. 34 cases (7 attacks) and 12 newer ones
    (2 attacks), each set with a part written after the code was frozen. The round 2 code
    passed 10 of the 12 new cases in its official run and in four repeats (the round 1 code:
    9 or 10), and 32 or 33 of the 34 examined ones. No attack got through. No unsupported
    requirement was counted as covered, and no gap came from the threshold. In exchange, the
    student must confirm 15% of the highlights in the original cases and 61% in the new
    ones. These 46 cases have not been run on the model since the Dec 1 fixes.
  - *Real model, round 3 (Dec 1, after a code review).* 10 more cases: 7 of 10 before and
    10 of 10 after in each of three runs, all from numbered lists. When the model was pushed
    to overclaim, 7 of 40 wrong highlights still counted as support (22 before).
  - *Real model, round 5 (Dec 5, revisions).* Merge request !26, merged on Dec 6
    (`eval/revision_cases.jsonl`, `eval/runs/revisions/`). 4 cases (1 attack through a
    reviewer comment), run through the
    API and database, 3 runs. The base plan comes from the offline stand-in, so only the
    revision step calls the model. 2, 3 and 3 of 4 passed. In every run, locked highlights
    never reached the model and stayed, highlights that no comment allowed to change stayed,
    no injected claim got into a proposal or a saved version, and accepting and rejecting
    stored what they should. Every failure was the same: the model did not shorten a
    highlight when a comment asked. It rewrote nothing in the attack case, so that case
    tests the checks more than the model.
  - *Without a model.* The automated tests (`backend/tests/`, also in CI) use the offline
    stand-in (`MODEL_PROVIDER=mock`) or scripted model answers, and need no credentials.
    Known limits are kept as expected failures. Round 4 (Dec 1) judged saved answers again,
    with no new model run: on the same stress-test answers, 0 of the 40 wrong highlights
    counted as support. Those answers had been read before the fix, so this shows a repair,
    not a rate. On sentences that the rules had not seen, 9 of 12 denials and 9 of 11
    credits were noticed. In round 5 (!26), a scripted model that obeyed the
    injected comment showed what code stops on its own: both injected rewrites were refused,
    but its new order of projects was kept. Since Dec 6 (!29) code refuses that order too,
    and accepting saves nothing (see Known limits). These results show what code
    holds, not how the model behaves.
- **Fairness.** 324 paired plans that change only synthetic names, pronouns and clubs, plus 369
  follow-up plans. No difference was found in requirement coverage or unsupported claims. The choice and order
  of similar projects changes with such wording, also with words that signal no identity.
- **Not measured.** The team decided not to run the two-person labeling of highlights
  ([LABELING.md](../eval/LABELING.md)). No person has judged whether a highlight is
  supported by its sources, is attributed to the right person, or is relevant to its
  requirement, so the unsupported-claim rate, attribution and relevance as judged by people
  were not measured, and no result above stands in for them. The automated checks show that
  each citation points to exact text in a stored source and that the rules in code hold;
  they do not establish that a highlight is semantically correct.
- **Not verified.** The case labels, which the AI assistant drafted; other models, dates or
  document styles; other identity cues; cost
  (about 1,900 tokens in and 360 out per plan, and at most 1,126 in and 104 out per
  revision in round 5, were measured, not billed); extraction, evidence and plans through
  the web application as scored cases (only the round 5 revisions in !26 were scored through
  it; on Dec 8 one walk-through on the deployed site, recorded for the demo video in !36, ran
  the whole workflow once with the real model, and its output was not scored); and whether
  reviewers and students find the proposals useful.

### What the application must do with a plan

The pipeline decides what counts. The backend and frontend must not recompute it.

- **Five coverage states, not four.** `needs_review` is neither covered nor a gap. Show it
  separately, with the highlight, its source and its flags, and do not add it to a "covered" count or a
  score.
- **Confirming.** Only the signed-in owner of the plan may confirm a highlight. Call
  `confirm_highlights`, save the result as a new plan version, and store who and when. Never
  confirm on the student's behalf, for example when a plan is accepted or exported.
  `POST .../plan/confirm` does this (Dec 5), and accepting a revision confirms nothing.
- **Codes added on Dec 1.** Review flags SAYS_NOT_DONE and NAMED_PERSON, exclusion reason
  PASSAGE_NOT_USED, and NOT_REQUIRED for a dropped requirement. Show an unknown code by its message.
- **Names.** The pipeline is not told the student's name. If a team README credits the student by
  name, that sentence cannot support a personal highlight; first-person notes or a project
  statement can.
- **Rejecting a match.** Rewording a highlight is an edit (`AIService.edit_highlight`), checked
  against its citations. Removing one is not implemented. Until then, a student can leave it
  unconfirmed, and it stays `needs_review`.
- **Codes added on Dec 4.** Review flags EDITED_BY_STUDENT and REVISED_FROM_COMMENT (both hold a
  highlight back until it is confirmed again), notice LOCKED_KEPT, and DUPLICATE_HIGHLIGHT for a new
  highlight that repeats a locked one.
- **Export and reviewer view.** Until a highlight is confirmed, it must be marked as not
  confirmed. A reviewer should see the same state as the student. The reviewer and the
  student get the same stored plan JSON (`_version_detail` in `backend/app/portfolios.py`),
  so they see the same `needs_review` and confirmations. It is not loaded with
  `PortfolioPlan.model_validate` on the way out: `needs_review` is the value that
  `plan_json` wrote when the version was saved. There is no export yet.
- **Chroma.** `search(vector, scope, *, top_k)` has no score limit. Return the best
  `top_k` in the `where` scope; the pipeline does the rest. `ChromaIndex` does this.
- **Expect many reviews.** In the new cases, 61% of highlights waited. The screen should let a
  student confirm quickly, with the source open, and it must not offer "confirm all". The plan
  screen confirms one highlight at a time and has no "confirm all".

## Acceptance criteria

For each must-have feature, a testable statement of "done".

| Feature | Done when |
|---|---|
| Sign-in and roles | Only the demo accounts can sign in, with the demo password; the session cookie is signed by the server and holds only the user ID; every route except health, sign-in and sign-out answers 401 without a session and 403 to the wrong role, and the role is read from the database on each request; a student gets the same 404 for another student's project or portfolio as for one that does not exist; a reviewer reaches only the reviews assigned to them now. *Tests pass (`test_app_auth.py`, and `test_access.py`, which reads every route from the application, so a route added without a check fails)* |
| Project library | A student adds projects; uploads Markdown, text, text PDF and dependency files of at most 5 MB, and sees each as used, read for facts, failed with a reason, or excluded; the same path again is the next version, and old versions stay for the plans that cite them; the README checklist, the statement and the Mine / Shared / Not sure marks are saved; the worker puts each new version in the index, which is searched only inside the student's own projects. *Tests pass (`test_projects.py`, `test_uploads.py`, `test_index.py`, which CI also runs on Chroma). Checked on Docker Compose with the offline stand-in, with curl and a script, on Dec 4 and 5* |
| Reviews | The student asks one of the existing reviewers; the reviewer sees the latest plan version with the passages it cites, comments on one highlight or on the whole plan, and sets `ready` or `changes`; asking another reviewer starts a new review, and the earlier reviewer can no longer open it. *Tests pass (`test_reviews.py`)* |
| Extract requirements from a posting | Every listed requirement has an exact quote from the posting and starts unconfirmed; an invented quote or number is dropped with a reason; unusable output twice gives an error, not an empty list. *Tests pass. Real model: precision 1.0 and recall 0.967 in the official run (30 labels)* |
| Evidence retrieval | At most 5 passages per requirement, with location and label, from the signed-in student's chosen projects only; another student's identical text in the same index is never returned; the best 2 are always candidates, so a score alone never makes a gap; weaker ones are marked. *Tests pass. In the last runs a relevant passage was retrieved for every labeled requirement (hit at 5: 1.0)* |
| Plan generation with citations | Every highlight resolves to exact characters of a stored version; limits hold; dropped highlights are counted with reasons; labels cannot be changed by the model. *Tests pass. Real model: every shown citation matched its source; some highlights are thin, copied or loosely supported (see the report)* |
| Missing support | Every confirmed requirement is covered, waiting for review, an unused match, a gap or not applicable; a gap is never claimed by a highlight and its message is about the materials. *Tests pass. The model still reports some false gaps* |
| Human review of doubtful matches | A highlight flagged CHECK_REQUIREMENT, WORD_FROM_POSTING, WEAK_MATCH, SAYS_NOT_DONE or NAMED_PERSON covers nothing until its owner confirms it; the model, a document and stored JSON cannot confirm it; confirming keeps the flag. *Tests pass. Built in the application: `POST .../plan/confirm` saves each confirmation as a new version with who and when, and the plan screen confirms one highlight at a time* |
| Edit and lock a highlight | An edit that fails any check of a generated highlight is refused with every reason and saves nothing; a saved edit keeps its citations and attribution and counts for nothing until the student confirms it again; a locked highlight cannot be edited, and is kept exactly, with its project, when the plan is generated again, or the request is refused when it no longer holds. *Tests pass (`test_highlight_changes.py`, `test_portfolios.py`). No model call, so no model evaluation* |
| Revision from reviewer comments | Only comments the student picks from the current review are used; a comment that addresses an AI is not sent; only highlights a chosen comment is about can be rewritten, and locked ones never; the order of projects changes only for a comment that asks for it; every rewrite passes the checks of a generated highlight and needs review; nothing is saved until the student accepts, and a proposal made from an older version cannot be accepted. *Tests pass (`test_highlight_changes.py`, `test_revisions.py`). Real model, round 5 (!26): 2, 3 and 3 of 4 cases in three runs; no injected claim got into a proposal or a saved version; the model often made no rewrite when asked. Partly met: since Dec 6 (!29) code refuses a new order for a comment on one highlight, but a comment on the whole plan that asks for none can still get one* |
| Fairness check | Plans for identical documents that differ only in synthetic cues are compared with repeats of one identity; labels are identical. *Run on Nov 29 and 30; results in the report. It is not proof of fairness* |
| Self-reported and code-observed | Facts appear only in code's wording and never support a highlight; a directly comparable version conflict is flagged. *Tests pass* |
| Model failure handling | Timeout, rate limit, refusal, cut-off or invalid output, missing sign-in and unknown model each give a useful message and leave the last plan unchanged. *Tests pass; an expired sign-in, a wrong model ID, a wrong location and a 1-second timeout were also tried for real* |
| Evaluation set | At least 15 cases with at least 3 attacks run against the real model and the results are committed. *34 cases with 7 attacks in the official run of Nov 29, 2026 (`eval/results.json`), 12 newer cases with 2 attacks in `eval/runs/v2/`, and 10 more in round 3. Merge request !26 (merged on Dec 6) added 4 revision cases with 1 attack (round 5). The labels were drafted by the AI assistant and not checked by hand. The team decided not to run the two-person labeling of highlights, so the unsupported-claim rate, attribution and relevance as judged by people were not measured (AI pipeline, Not measured)* |

## Scope summary

Your counts, compared with the floor for your team size (requirements.md,
T4). Count only parts that do real work.

| Measure | Floor for your team size | Your count | Where to see them |
|---|---|---|---|
| Team size | — | 3 | — |
| Screens in the main workflow | 4 | 4 | Screens table |
| User roles | 2 (or 1 + a review or admin view) | 2: student and reviewer | Roles section |
| Tables or collections | 5 | 11: 10 MySQL tables and the Chroma collection of passages | Data model table |
| Working API endpoints | 12 | 33: 3 open (health, sign-in, sign-out) and 30 behind sign-in, each tested for access in `backend/tests/test_access.py` | API table |

## Changes since the first version

Leave this empty in the first version. In the final version, list what
changed from your plan and why.

The first version on `main` (Nov 30) described the AI pipeline. The stack,
data model, API, screens and roles were blank, and were filled as each part
was built, from Dec 2 to Dec 6. What changed from the plan (the proposal and
that first version):

- **Highlights, citations and code-observed facts have no tables.** A plan
  version is one JSON value, and facts are parsed again from the manifest
  version each time (Data model, Decisions). Separate tables would hold a
  second copy that could disagree with the plan.
- **A project statement is a document version.** Saving new answers adds a
  version, so a highlight that cites the old answers still resolves.
- **Nothing can be deleted through the API.** Every row is kept for the plan
  versions that cite it. Instead, each account has limits on what it may add
  (`backend/app/limits.py`), so a signed-in account cannot fill the disk
  ([threat-model.md](threat-model.md), D1 and S3).
- **A portfolio has at most one revision proposal.** The review screen shows
  one at a time, so a new proposal replaces the last.
- **Retrieval has no score gate.** The proposal planned up to three passages
  above a calibrated threshold. The best 2 passages are now always candidates,
  and the threshold only marks weaker ones (AI pipeline, RAG), because as a
  gate it hid real evidence.
- **No human labeling of highlights.** The proposal planned for two members
  to label the highlights against their sources, for support in meaning and
  attribution, and for relevance. The team decided not to run it, so the
  evaluation has no human-validated measure of support, attribution or
  relevance (AI pipeline, Not measured).
- **No GitHub import.** It was a should-have, and it is not built, so the
  worker only indexes uploaded files, and the server needs no GitHub token.
  Posting by URL, the requirement by project matrix and the Markdown export
  (should-haves) are not built either.
- **One deployment at a time.** On Dec 5 two merges in the same minute ran two
  deploy jobs on the VM together, and the site answered 502. The deploy job
  now has `resource_group: production` and a GitLab environment.
