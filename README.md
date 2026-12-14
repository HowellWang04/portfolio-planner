# Portfolio Planner

Portfolio Planner helps a computing student decide which of their projects to show for one job
posting, and what to say about each. The student uploads the documents of their projects and
pastes a posting. The application turns the posting into a list of requirements, finds the
passages in the student's own documents that support each one, and plans which projects and
highlights to show. Every highlight cites the exact words it rests on. Where the documents show
nothing for a requirement, the plan says so instead of inventing an achievement. A reviewer, such
as a TA, comments on the plan, and the student can turn the comments they choose into a revision.

**Who it is for.** Undergraduate and master's students in computing who apply for internships or
first jobs with four to eight course or personal projects, and the people who review their
portfolios. It plans a portfolio and drafts its highlights; it does not build a portfolio website.

## Deployed application

The course deployment ran on a Google Compute Engine VM over plain http. Its address is not
listed in this public copy.

The site opens on a sign-in page, and every screen uses the backend, which calls Gemini on
Vertex AI (`MODEL_PROVIDER=vertex`).

The demo accounts are `riley` and `jordan` (students) and `morgan` (a reviewer). They share one
password, which is not in the repository; ask the team for it. All their data is made up.

## What a student does

1. **Project library.** Add projects and upload their READMEs, reports, notes and dependency
   files (Markdown, text, PDF with text). See which files are used and the README checklist. For
   a team project, mark each part Mine, Shared or Not sure.
2. **Role and evidence.** Paste a posting and set limits. Confirm, edit or add the extracted
   requirements, and read the passages found for each one, and the gaps.
3. **Portfolio plan.** Generate a plan: ranked projects, each highlight beside its source
   passage, and the highlights that were dropped and why. Confirm the flagged ones, edit and lock
   highlights, generate again, and assign a reviewer.
4. **Review and revisions.** The reviewer comments on highlights and on the whole plan and sets a
   status. The student picks comments, gets a proposed revision, compares it with the plan, and
   accepts or rejects it. An accepted revision, like every confirmation, edit and lock, is saved
   as a new version of the plan.

The details are in [docs/spec.md](docs/spec.md): screens, API, data model, roles and the AI
pipeline.

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|http, port 80| W[web: nginx and the built React app]
    W -->|/api| B[backend: FastAPI]
    B -->|accounts, projects, versions, plans, reviews, jobs| D[(MySQL 8.4)]
    B -->|search passages of the student's chosen projects| C[(Chroma 1.5.9)]
    K[worker] -->|indexing jobs| D
    K -->|split, embed and store passages| C
    B -->|extract requirements, plan, revise; embed requirements| V[Vertex AI: Gemini and embeddings]
    K -->|embed passages| V
```

- **web** serves the React frontend and passes `/api` on to the backend. It is the only service
  with a published port.
- **backend** is the FastAPI application in `backend/app/`. It signs users in, checks every
  request against the signed-in account and its role, and calls the AI pipeline in
  `backend/portfolio_ai/`. The pipeline checks every answer of the model in code before anything
  is shown or saved: quotes must be exact, numbers and names must come from the quotes, and a
  personal claim in a team project must rest on a part the student marked Mine.
- **worker** is the backend's image with another command (`python -m app.worker`). It splits
  and embeds each upload outside the upload request.
- **MySQL** holds the application's data. **Chroma** holds the passages and their vectors, and is
  searched only inside the signed-in student's own projects.
- Only the backend and the worker call Vertex AI, with the credentials of the machine they run
  on. The browser never holds model credentials.

**Deployment.** One Google Compute Engine VM (`e2-medium`, Ubuntu 24.04) runs
[docker-compose.prod.yml](docker-compose.prod.yml). On every merge to `main`, GitLab CI lints and
tests the code, builds the backend and web images into the project's container registry, and
deploys them to the VM over IAP SSH. CI signs in to Google Cloud with Workload Identity
Federation, so no key is stored, and the deployment ends by checking `/api/health`. The secrets
are only in `/srv/app/.env` on the VM.

## Run with Docker Compose

Needs Docker with Compose. From the repository root:

```sh
cp backend/.env.template .env
```

In `.env`, which Git ignores, set `SESSION_SECRET` and `MYSQL_PASSWORD` (the file says how to
make them) and `DEMO_PASSWORD`, and set `SESSION_COOKIE_SECURE=false`, because this runs over
plain http. Docker Compose does not pass Google Cloud credentials into the containers, so also
set `MODEL_PROVIDER=mock`: an offline stand-in then answers instead of the model. Then:

```sh
docker compose up
```

Compose reads `.env` in the repository root itself: it gives MySQL its password, and the backend
and the worker their settings, as `/srv/app/.env` does on the VM. After a change to the code, use
`docker compose up --build`. The database and the passage index (Chroma) are kept in Docker
volumes; `docker compose down -v` removes both, which is also what a changed table or a changed
`MYSQL_PASSWORD` needs.

Open <http://localhost:8080>. `WEB_PORT=9000` in front of the command uses another port.
`curl http://localhost:8080/api/health` answers `{"status":"ok"}` from the backend.

Locally the frontend is built with its demo data by default (mock mode): there is no sign-in,
and "Preview as" switches between the student and the reviewer. `VITE_API_MODE=http` in front
of the command, or in `.env`, builds it against the backend, as on the deployed site: it then
opens on a sign-in page (accounts `riley`, `jordan` and `morgan`, password `DEMO_PASSWORD`), and
after a change of mode it needs `docker compose up --build`. Every screen then uses the backend
([docs/spec.md](docs/spec.md#api)): the project library, the role and evidence screen, the
plan (generate, confirm, edit, lock) and the review screen (comments, revisions).

### Tests

The tests need no model and no credentials; they use the offline stand-in or scripted model
answers. From the repository root:

```sh
(cd backend && pip install -r requirements.txt pytest && pytest -q)
(cd frontend && npm ci && npm test)
```

Without MySQL and Chroma servers, the 17 backend tests that need them are skipped; CI runs them
with both.

## Repository

| Path | What it holds |
|---|---|
| `backend/app/` | The FastAPI application, its tables and the worker |
| `backend/portfolio_ai/` | The AI pipeline: prompts, retrieval, and the checks on every model answer |
| `backend/tests/` | Backend and pipeline tests, including access tests over every route |
| `frontend/` | The React and TypeScript frontend |
| `eval/` | Evaluation cases, scripts and committed results |
| `docs/` | [Proposal](docs/proposal.md), [specification](docs/spec.md), [evaluation](docs/evaluation.md), [threat model](docs/threat-model.md), [AI service](docs/ai-service.md), [user research](docs/user-research.md) and one document per member |

## Data sources

- **No real student data.** The demo accounts and their projects are synthetic. Nothing is
  imported from GitHub or any other service.
- **Evaluation and demo documents** are in [eval/fixtures/](eval/fixtures/): synthetic project
  libraries (READMEs, reports, notes, statements and dependency files of 11 students with 46
  projects) and job postings for fictional companies. They were drafted with AI assistance and
  have not been checked by hand ([eval/README.md](eval/README.md)). The fairness set in
  [eval/fairness/](eval/fairness/) is synthetic too. The demo data in the frontend comes from the
  pipeline's output for the `riley` fixtures.
- **User research.** One interview with a student applying for software engineering
  internships, recorded by role only ([docs/user-research.md](docs/user-research.md)).
- **Models.** Google Vertex AI: `gemini-3.5-flash-lite` for extraction, planning and revisions,
  and `gemini-embedding-001` (768 dimensions) for retrieval.

## Credits

- The course staff of CS 639 (Fall 2026): the project template, the requirements and
  rubric, and the CI template with SAST and secret detection. Their documents are not included in
  this public copy.
- Backend: FastAPI, Uvicorn, Pydantic, SQLAlchemy, PyMySQL, pypdf, python-multipart, itsdangerous,
  the Google Gen AI SDK (`google-genai`) and the Chroma client. Frontend: React, React Router,
  Vite, TypeScript, Vitest, Testing Library and oxlint. Services: MySQL, Chroma, nginx, Google
  Vertex AI, Google Compute Engine and GitLab CI.
- AI assistance: every member used Claude Code. The session logs are not included in this
  public copy; each member's document says what they used it for.
- The student who gave us an interview.

## Team

| Member | NetID | Owns |
|---|---|---|
| Guanhao Wang | gwang284 | Backend, database, access control, retrieval and deployment |
| Kelly Sui | sui23 | AI pipeline, evaluation and user research |
| Penghui Chen | pchen425 | React frontend, and the review endpoints (`backend/app/reviews.py`) |
