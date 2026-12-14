# Guanhao Wang (gwang284)

I own the backend, the database, access control, the passage index and the deployment. The AI
pipeline (`backend/portfolio_ai/`) and the evaluation are Kelly's, the React frontend and
`backend/app/reviews.py` are Penghui's.

## What I built

| Merge request | What it added |
|---|---|
| !8 | The FastAPI application, sign-in with the demo accounts, the signed session cookie, and the student and reviewer roles |
| !10 | Docker Compose for the application: the backend, and nginx with the built frontend. MySQL joined it in !13, and Chroma and the worker in !16 |
| !11 | The CI jobs that build the images and deploy `main` to the Compute Engine VM, with Workload Identity Federation instead of a stored key |
| !13 | The MySQL tables (`backend/app/models.py`), with the demo accounts moved into them |
| !14, !15 | The project library: projects, team parts and their marks, the statement, file uploads (Markdown, text, text PDF, dependency files) with versions, and the README checklist |
| !16 | The Chroma index and the worker that splits and embeds each upload, with its jobs kept in MySQL |
| !17 | The portfolio, requirement, evidence and plan endpoints, which call Kelly's pipeline through `AIService` |
| !21 | One deployment at a time, after two deploy jobs ran together and the site answered 502 |
| !22 | Editing and locking a highlight, and revisions from reviewer comments (propose, accept, reject) |
| !25 | Limits on what one account may add, access tests over every route, and the threat model's sections on data flow, trust boundaries and threats |
| !28 | A fix to Kelly's revision evaluation script, whose tests failed on Windows because it removed a folder while the database file in it was still open |

I also reviewed and approved Kelly's and Penghui's merge requests !1, !5, !6, !7, !24, !26 and
!29, and reviewed !27. For the spec I wrote the database and hosting rows and the FastAPI part
of the backend row, the data model, most of the API rows, the roles and access control section,
the acceptance rows for sign-in, the project library and reviews, and the scope summary.

## AI sessions

All my work was done with Claude Code. The logs are in `ai_log/`, named by date and session.

- **Session `26ae50a6` (Dec 4 to Dec 6)** is the main one. Every merge request above was planned,
  written, tested and opened in it. It ran on Claude Fable 5.2, and on Claude Opus 5.5 for the
  last change (!28); each commit names the model. Inside it, a subagent read GitLab's
  documentation on deployment safety before !21, and another checked the current Chroma
  version before !16.
- **Session `af8e2849` (Nov 23 and Nov 30)**: reading the proposal to lay out how retrieval
  (RAG) should work, and finding where the feedback on our proposal was.
- **Side sessions** forked from the main one, so that a question would not interrupt the work:
  `985cb3cf` (what the feature freeze means for us), `a5738707` (how a student marks the parts of
  a team project and where the parts come from), `98a6345c` (an example of a requirement whose
  passages pass the score but which the model still calls unsupported), and `d0779429` (moving
  indexing out of the upload request).

The AI proposed most design choices, and I asked about them before accepting, in the session
or a side session: for example one shared demo password instead of accounts with their own
passwords, and what moving indexing into a worker would cost. I chose to build the endpoints to
the draft API in the spec, which the frontend mock already answered, so that Penghui's screens
would work against the backend.

## How I checked the AI's work

- **Checks on every change.** `ruff check`, `mypy` in strict mode and `pytest` before each commit,
  and again in CI. The test suite grew from 1427 tests at !22 to 1526 at !25 and 1558 after !29.
  Tests use the offline stand-in or scripted model answers, so they need no credentials.
- **Access tests that cannot miss a route.** `backend/tests/test_access.py` reads the list of
  routes from the application itself and asks each one with no session, with a cookie the
  server did not sign, and as the wrong role. A route added later without a check fails it.
- **The whole stack, not only the tests.** For !15 to !17 and !22 I ran the stack in Docker
  Compose with the offline model, and went through each new part with curl or a script: uploads
  and their versions, indexing by the worker, extraction, evidence, a plan, edits, locks, comments
  and a revision. For !17 and !22 I also used the screens in the browser, with the frontend built
  in http mode.
- **The deployed site.** After deploys I checked that `/api/health` answers 200 and that a
  protected route answers 401 without a session. On Dec 5 I also read the VM's settings and its
  container logs.
- **Documents against code.** Each statement in the threat model was read against the file it
  names. A teammate reviewed every merge request. A review of !25 found two statements that the
  AI had written without checking them against the code (what is checked for a requirement the
  student writes, and which IDs a request may carry). Both were corrected before the merge.
- **Mistakes I caught.** The AI told me more than once that the VM had no Vertex AI settings.
  When I let it read the VM's settings, they were complete: it had assumed instead of checking.
  In !26 the new tests passed in CI but failed on my Windows machine, which led to !28; I had the
  fix tested on both Windows and Linux.

## Not verified

- No real model call has been made through the deployed backend yet. Every check of the
  backend used the offline stand-in, and the deployed frontend is still built with demo data.
