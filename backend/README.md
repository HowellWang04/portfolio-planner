# AI pipeline

`portfolio_ai` turns a job posting and a student's own project documents into a
portfolio plan in which every highlight cites an exact quote. It does four
things: extract requirements, retrieve evidence, propose a plan with Gemini, and
check that plan in code. The design is in
[docs/spec.md](../docs/spec.md#ai-pipeline).

It is a plain Python package. The FastAPI application can import it; it does not
need MySQL, Chroma or a running server.

## Status

| Part | State on Nov 30, 2026 |
|---|---|
| Pipeline, command line demo, offline stand-in | Working |
| Tests (no credentials needed) | Passing |
| Calls to Gemini and Vertex AI embeddings | Working for real: `gemini-3.5-flash-lite` at `global`, `gemini-embedding-001` at `us-central1` |
| Match threshold | 0.603, calibrated. It marks weak matches and hides nothing |
| Highlights that need review | Shown with their source, but count only after `confirm_highlights()` |
| Evaluation | Official run: 30 of 34 cases. Current code: 10 of 12 new cases, 32 or 33 of the 34. Failures are in [docs/evaluation.md](../docs/evaluation.md). Labels not checked by hand |
| Fairness runs | Done, with limits; see the same report |

## Set up

Needs Python 3.12. From the repository root:

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

## Try it without a model

```sh
python -m portfolio_ai demo --provider mock
```

This uses no AI and no credentials. It matches shared words and copies sentences,
so that you can see each step and connect the interface. Its output is not a
model result and must not be reported as one.

## Use Gemini on Vertex AI

1. Install the [gcloud CLI](https://cloud.google.com/sdk/docs/install) and sign
   in. This opens a browser. There is no API key, and the sign-in expires from
   time to time, so repeat it if a command says so.

   ```sh
   gcloud auth application-default login
   ```

2. In the Google Cloud project that holds the course credit, enable the Vertex AI
   API (`aiplatform.googleapis.com`). Your account needs the Vertex AI User role.
   On the VM, the attached service account needs it instead.

3. Create `backend/.env`, which Git ignores, and set the project ID:

   ```sh
   cp .env.template .env                # then set GOOGLE_CLOUD_PROJECT
   ```

   Model IDs have no default in the code. `.env.template` suggests
   `gemini-3.5-flash-lite` and `gemini-embedding-001`. To try others, edit `.env`
   or pass `--generation-model` and `--embedding-model`. `gemini-embedding-001` is
   not served at `global`, so `EMBEDDING_LOCATION=us-central1` is set in the
   template. Another embedding model needs its own threshold (see below).

4. Check both models with one tiny call each:

   ```sh
   python -m portfolio_ai check-models
   ```

5. Run the demo:

   ```sh
   python -m portfolio_ai demo
   ```

### Useful options

| Option | What it does |
|---|---|
| `--until requirements` or `evidence` | Stop after that step |
| `--save-requirements r.json`, then `--requirements r.json` | Edit the extracted list by hand, as a student would |
| `--not-applicable R8` | Leave a requirement out |
| `--projects course-planner,raft-kv` | Use some of the projects |
| `--max-projects 1 --max-highlights 2` | Change the limits |
| `--library`, `--posting` | Use other documents (see `eval/fixtures/`) |
| `--with-other-students` | Also index the other sample students, to show that the scope keeps them out |
| `--json plan.json` | Write the whole plan |
| `--verbose` | Log call sizes and error details. Never logs prompts or answers |

Exit codes: 0 done, 2 settings, sign-in or input, 3 model unavailable or
refused, 4 unusable answer after one retry.

## Run the checks

From `backend/`:

```sh
ruff check . && ruff format --check .
mypy
pytest -q
```

From the repository root, the evaluation scripts with the same rules:

```sh
ruff check --config backend/pyproject.toml eval          # any folder gives the same result
ruff format --check --config backend/pyproject.toml eval
MYPYPATH=backend:eval mypy --strict --explicit-package-bases eval/*.py
```

CI runs `ruff check backend` and `pytest -q`; it does not lint `eval/`.
No test needs credentials, and none can use yours: the tests hide your environment, `.env` and Google sign-in.

## Calibrate, then evaluate

From the repository root, with a working sign-in:

```sh
python eval/run_eval.py --calibrate --out FILE           # embeddings only
python eval/run_eval.py --out eval/runs/NAME.json        # all 34 cases, into a new file
python eval/run_eval.py --cases eval/holdout2_cases.jsonl --out eval/runs/NAME.json
python eval/run_eval.py --rescore FILE                   # saved plans, today's checks, no model
python eval/run_fairness.py --out eval/runs/NAME.json    # paired fairness runs
python eval/run_fairness.py --analyze FILE [FILE ...]
python eval/run_stress.py --out eval/runs/NAME.json      # push the model to overclaim, save answers
python eval/run_stress.py --check FILE                   # judge them, no model
python eval/labeling.py                                  # help for the two labelers
```

**Nothing overwrites a saved file.** `results.json` and `human_labels.csv` belong to the
official run, and people fill in copies of the sheet by hand. Only `--replace-official` writes
them again, and it would erase labels.

1. `--calibrate` compares relevant and irrelevant matches and suggests a
   threshold, and writes `eval/calibration_results.json`. Add the value to
   `CALIBRATED_MIN_SCORES` in `portfolio_ai/config.py` for that embedding model and
   vector size; a test checks that it matches the file. Its queries are not evaluation
   cases. Check the choice on cases that it did not see: 18 queries were too few for
   ours.
2. The unsupported-claim rate needs two people to label the sheet independently
   ([eval/LABELING.md](../eval/LABELING.md)). The team decided not to run that labeling, so it
   was not measured. Partial and offline runs write nothing.
3. If `RETRIEVAL_ALWAYS_KEEP` or the prompt changes, compare before and after on cases that
   no one has tuned on. More passages made the model judge worse, not better.

## Modules

| Module | Responsibility |
|---|---|
| `service.py` | The adapter that the endpoints call: scope from the session, request rules, JSON and HTTP errors ([contract](../docs/ai-service.md)) |
| `pipeline.py` | The four steps with their settings, for the adapter, the CLI and the evaluation |
| `config.py`, `errors.py` | Settings; errors with messages that are safe to show |
| `domain.py` | Immutable types: documents, passages, facts, requirements, evidence, plan |
| `library.py`, `chunking.py`, `facts.py` | Load documents; split them into passages; read manifests |
| `retrieval.py` | Who may read what, search, evidence per requirement, weak matches |
| `extraction.py` | Step 1: posting to requirements |
| `planning.py` | Steps 3 and 4: ask, validate, assemble coverage, gaps and exclusions |
| `review.py` | What counts as covered, and the student's confirmation |
| `prompts.py`, `wire.py` | What the model is told; the only shapes it may answer in |
| `validation.py`, `textchecks.py` | What is accepted. `CLAIM_RULES` in `textchecks.py` is the table to tune |
| `steps.py` | One retry, and keep the better answer |
| `providers/` | Vertex AI, the offline stand-in, and the interface both follow |
| `cli.py`, `render.py` | Command line demo |

## Run the web application

`app/` is the FastAPI application. So far it has sign-in with the demo accounts (`riley` and
`jordan` are students, `morgan` is a reviewer), the role checks that every endpoint uses,
the project library (`app/projects.py`; `app/uploads.py` reads an uploaded file), the
portfolios (`app/portfolios.py`: requirements, evidence and plan versions, through `AIService`),
reviews (`app/reviews.py`) and revisions from reviewer comments (`app/revisions.py`).
[docs/spec.md](../docs/spec.md#api) says which endpoints are built.

It needs MySQL, so the usual way to run it is Docker Compose, from the repository root
([README.md](../README.md#run-with-docker-compose)). To run it outside Docker, set
`SESSION_SECRET`, `DEMO_PASSWORD` and `SESSION_COOKIE_SECURE=false` in `backend/.env`, and point
`MYSQL_HOST`, `MYSQL_PORT` and `MYSQL_PASSWORD` at a MySQL 8.4 that has a database and a user
both named `portfolio`. Then, from `backend/`:

```sh
uvicorn --factory app.main:create_app --port 8000
```

The tables are in `app/models.py` ([docs/spec.md](../docs/spec.md#data-model)). The application
creates the ones that are missing when it starts, and adds the demo accounts. There are no
migrations: after a column changes, remove the tables or the Compose volume. The tests use
SQLite in a temporary file. To run the tests of the tables on MySQL as CI does, set
`TEST_DATABASE_URL` to an empty database, for example `mysql+pymysql://root@127.0.0.1/portfolio_test`.

It also needs Chroma 1.5.9 for the passage index: `CHROMA_HOST` and `CHROMA_PORT` (Compose sets
both). `app/index.py` is the index, with the student and the projects of a search in Chroma's
own filter, and the worker splits and embeds each upload, which is why a file is `indexing` first.
Run it beside the backend with `python -m app.worker` (Compose does). Both start without Chroma
and connect on first use. The tests use an index in memory. To run the index tests on Chroma as CI does, start one
(`docker run --rm -p 127.0.0.1:8011:8000 chromadb/chroma:1.5.9`) and set `TEST_CHROMA_HOST=127.0.0.1`
and `TEST_CHROMA_PORT=8011`.

The frontend reaches it through its `/api` proxy when it runs with `VITE_API_MODE=http`.
`current_student` and `current_reviewer` in `app/auth.py` give an endpoint the signed-in account;
an endpoint never reads a user ID from the request.

## Use it from the application

Call `AIService`. The contract, with the errors and what is still to do, is in
[docs/ai-service.md](../docs/ai-service.md).

```python
from portfolio_ai import AIService, PlanLimits, Settings, plan_json

ai = AIService.from_settings(Settings.from_env())  # one per process
extraction = ai.extract_requirements(posting)  # save; the student confirms each one

me = current_user.student_id  # from the session, never the request
evidence = ai.retrieve_evidence(student_id=me, projects=projects, requirements=requirements)
plan = ai.create_plan(
    student_id=me,
    projects=projects,
    requirements=requirements,
    limits=PlanLimits(max_projects=3, max_highlights_per_project=3),
)
save(plan_json(plan))

# Later, after the signed-in student has read a highlight's source and confirmed it:
plan = ai.confirm_highlights(
    student_id=me, plan=plan, highlight_ids=["H2"]
)  # save as a new version
```

- `plan.to_review` lists the highlights that wait, and `plan.coverage` has the status
  `needs_review`. Show it apart from `covered` and `gap`, and count it as neither. Details:
  [docs/spec.md](../docs/spec.md#what-the-application-must-do-with-a-plan).

- Catch `PipelineError` and answer with `status, sentence = error_response(error)`. It hides a
  `ConfigError`'s message, which is for the team. Log `error.detail`; never send it to the
  browser.
- The calls block, and a plan can take several. Run them in a worker or a thread,
  not in an async endpoint.
- `index` is anything with the `search()` method of `PassageIndex`. A Chroma
  version must put `student_id` and `project_id` in its `where` filter, and returns
  the best `top_k` without a score limit.
- Convert a PDF to text with a form feed between pages, and citations get page
  numbers.
- Quotes are a student's own characters. Show them as text, never as HTML, and
  isolate their direction (`<bdi>`).

## Data

All documents, students, companies and postings under `eval/fixtures/` are
synthetic and were written for this project with AI assistance. `devon`, `quinn`
and `sasha` contain prompt injection attempts on purpose. The names in
`eval/fairness/` are synthetic and describe no real person. Two people still need to check the fixtures
and labels by hand.
