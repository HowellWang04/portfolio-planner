# AI service adapter: integration contract

`AIService` in [backend/portfolio_ai/service.py](../backend/portfolio_ai/service.py) is what the
FastAPI endpoints call for the AI steps: extract requirements, retrieve evidence, generate a plan
(keeping locked highlights), confirm highlights, edit a highlight, and propose and accept a revision
from reviewer comments. It wraps `PortfolioPipeline` and adds the request rules of the draft API
([spec.md](spec.md#api) and the frontend's `src/api/types.ts`). Edits, locks and revisions are in
[backend/portfolio_ai/editing.py](../backend/portfolio_ai/editing.py).

## What it does and what it leaves to the application

| The adapter does | The application does |
|---|---|
| Builds the retrieval scope from the student ID it is given and the owners of the loaded projects | Signs the student in, checks the role, and passes the session's student ID |
| Refuses a plan while a requirement is unconfirmed, and refuses to confirm a highlight that is unknown or already settled | Loads portfolios, requirements, projects, documents and plans, and checks that the portfolio is the student's |
| Checks an edited or revised highlight against its citations, and takes back its confirmation | Stores the locked highlight IDs of each plan version, and passes them in |
| Keeps locked highlights as they are when it generates again, and refuses a lock that no longer holds | Loads the comments the student chose, and checks that they belong to the review of this portfolio |
| Returns a revision as a proposal, and checks on accept that the plan has not changed since | Stores proposals apart from plan versions, and compares versions on accept |
| Calls the pipeline and returns its types | Stores every result: requirements, run information, plan versions, who confirmed or edited and when |
| Shapes the JSON the frontend reads | Reads uploaded files and turns them into `SourceDocument` versions |
| Maps pipeline errors to an HTTP status and a sentence | Logs `error.detail`, and runs the calls off the event loop |

It keeps no state about students, writes nothing, reads no files, and never takes a student ID from
a request body.

## Set up once per process

```python
from portfolio_ai import AIService, Settings

ai = AIService.from_settings(Settings.from_env())   # MODEL_PROVIDER=mock for tests and CI
```

Share the one instance. It caches embeddings in memory, so a passage that has not changed is
embedded once per process. The calls block, and a plan makes several model calls: write the
endpoints as plain `def` (FastAPI runs them in a thread pool) or use a worker. Never `async def`.

## What the application passes in

| Argument | Where it comes from |
|---|---|
| `student_id` | The session. Never the request body or the URL |
| `projects` | The student's `Project` rows with their current `SourceDocument` versions. The owner is `Project.student_id`, from the database. A project with no README gets its statement through `statement_document()`. A PDF becomes text with a form feed between pages, so that citations get page numbers |
| `project_ids` | Optional. The projects chosen for this portfolio. `None` means every loaded project |
| `requirements` | The portfolio's stored `Requirement` rows, loaded with `Requirement.model_validate` |
| `limits` | `PlanLimits(max_projects=..., max_highlights_per_project=...)` from the portfolio. The other limits keep their defaults |
| `plan` | The latest stored plan, loaded with `PortfolioPlan.model_validate(stored_json)` |
| `index` | Optional. A persistent index (Chroma) that implements `PassageIndex.search`. Without it, the passages in scope are indexed for the call |
| `previous_plan`, `locked_highlight_ids` | For a new plan: the latest version and its stored locked IDs. Leave both out for the first plan |
| `locked_highlight_ids` | For an edit, a revision or an accept: the locked IDs stored with the latest version |
| `comments` | The comments the student chose, as `ReviewerComment(comment_id=, text=, highlight_id=)`. `highlight_id` is `None` for a comment on the whole plan. Load only comments of the review of this portfolio. Leave out the author: no name goes to the model |
| `revision` | A stored proposal, loaded with `Revision.model_validate(stored_json)` |

## Endpoints

| Endpoint (draft) | Call | Returns | JSON to send |
|---|---|---|---|
| `POST /api/portfolios/{id}/requirements/extract` | `ai.extract_requirements(posting)` | `ExtractionResult`. Every requirement is `unconfirmed` | `extraction_json(result)` gives `requirements` and `rejected_requirements`. Store `result.run` too |
| `GET /api/portfolios/{id}/evidence` | `ai.retrieve_evidence(student_id=, projects=, requirements=)` | `EvidenceReport` for the **confirmed** requirements | `evidence_json(report)` |
| `POST /api/portfolios/{id}/plan` | `ai.create_plan(student_id=, projects=, requirements=, limits=, previous_plan=, locked_highlight_ids=)` | A new `PortfolioPlan` from fresh evidence. Locked highlights are in it unchanged, with their IDs | `plan_json(plan)`. Store it as a new version, with the same locked IDs |
| `POST /api/portfolios/{id}/plan/confirm` | `ai.confirm_highlights(student_id=, plan=, highlight_ids=)` | A new `PortfolioPlan`. The plan given is unchanged | `plan_json(plan)`. Store it as a new version, with who confirmed and when |
| `PATCH /api/portfolios/{id}/plan/highlights/{hid}` | `ai.edit_highlight(student_id=, plan=, projects=, highlight_id=, text=, locked_highlight_ids=)` | A new `PortfolioPlan` in which the highlight needs review again. If `result == plan`, the wording did not change: save nothing | `plan_json(plan)`. Store it as a new version, with who edited and when |
| `PUT /api/portfolios/{id}/plan/highlights/{hid}/lock` | None. Check that the highlight is in the latest plan | The application stores the locked IDs with a new version | The version |
| `POST /api/portfolios/{id}/revisions` | `ai.propose_revision(student_id=, plan=, projects=, comments=, locked_highlight_ids=)` | A `Revision`. Nothing is saved as a version | Store `revision.model_dump(mode="json")` as a proposal with an ID and the version it was made from. Send `revision_json(revision, proposal_id=, base_version=)` |
| `POST /api/portfolios/{id}/revisions/{pid}/accept` | `ai.accept_revision(student_id=, plan=, revision=, locked_highlight_ids=)` after the version check | The revised `PortfolioPlan` | `plan_json(plan)`. Store it as a new version and delete the proposal |
| `DELETE /api/portfolios/{id}/revisions/{pid}` | None | | Delete the proposal. The plan is unchanged |

A sketch of one endpoint, with the sign-in dependency of `backend/app/auth.py`. The endpoints
that are built are in `backend/app/portfolios.py`:

```python
@router.post("/portfolios/{portfolio_id}/plan/confirm")
def confirm(
    portfolio_id: str, body: ConfirmBody, user: Annotated[Account, Depends(current_student)]
):
    portfolio = portfolios.get_owned(portfolio_id, user.user_id)          # 404 if not theirs
    plan = PortfolioPlan.model_validate(plan_versions.latest(portfolio).plan)
    try:
        new_plan = ai.confirm_highlights(
            student_id=user.user_id, plan=plan, highlight_ids=body.highlight_ids
        )
    except PipelineError as error:
        log.warning("confirm failed: %s", error.detail)
        status, sentence = error_response(error)
        raise HTTPException(status, sentence) from None
    return plan_versions.save(portfolio, plan_json(new_plan), confirmed_by=user, label=...)
```

A revision is a proposal until it is accepted. Another sketch, with the same error handling:

```python
@router.post("/portfolios/{portfolio_id}/revisions")
def propose(
    portfolio_id: str, body: ProposeBody, user: Annotated[Account, Depends(current_student)]
):
    portfolio = portfolios.get_owned(portfolio_id, user.user_id)
    latest = plan_versions.latest(portfolio)
    comments = reviews.comments_of(portfolio, body.comment_ids)            # 404 if one is not
    revision = ai.propose_revision(
        student_id=user.user_id,
        plan=PortfolioPlan.model_validate(latest.plan),
        projects=projects.load_all(user.user_id),
        comments=[ReviewerComment(comment_id=c.id, text=c.text, highlight_id=c.highlight_id)
                  for c in comments],
        locked_highlight_ids=latest.locked_highlight_ids,
    )
    saved = proposals.save(portfolio, revision.model_dump(mode="json"), base_version=latest.version)
    return revision_json(revision, proposal_id=saved.id, base_version=latest.version)

@router.post("/portfolios/{portfolio_id}/revisions/{proposal_id}/accept")
def accept(
    portfolio_id: str, proposal_id: str, user: Annotated[Account, Depends(current_student)]
):
    portfolio = portfolios.get_owned(portfolio_id, user.user_id)
    proposal = proposals.get(portfolio, proposal_id)                     # 404 if gone
    latest = plan_versions.latest(portfolio)
    if proposal.base_version != latest.version:
        raise HTTPException(409, "The plan changed since this proposal was made. ...")
    plan = ai.accept_revision(
        student_id=user.user_id,
        plan=PortfolioPlan.model_validate(latest.plan),
        revision=Revision.model_validate(proposal.revision),
        locked_highlight_ids=latest.locked_highlight_ids,
    )
    proposals.delete(proposal)
    return plan_versions.save(portfolio, plan_json(plan), locked=latest.locked_highlight_ids,
                              label="Revision from reviewer comments")
```

## Errors

Catch `PipelineError` and answer with `error_response(error)`, which gives the status and the
sentence for `{"detail": ...}`. Do not build the answer from `error.user_message` yourself: for a
`ConfigError` that text is meant for the team. The sentence is always safe to show, and it never
contains `error.detail`. Log `error.detail`, and for a `ConfigError` also `error.user_message`. On
any error, save nothing: the last plan stays the student's plan.

| Error | Status | Sentence shown | When |
|---|---|---|---|
| `AccessDeniedError` | 404 | Its own | A project or plan that is unknown or someone else's. The same sentence for both |
| `NotFoundError` | 404 | Its own | A highlight ID that the plan does not have, to confirm, edit or lock |
| `ConflictError` | 409 | Its own | A requirement is still unconfirmed, none is confirmed, or the highlight does not need review. An edit of a locked highlight, or of one whose cited document has a newer version. A locked highlight that can no longer be kept (its project is not in the request, its document changed, its part is no longer marked Mine). A proposal that changes nothing, or that no longer fits the plan |
| `InputError` | 422 | Its own | An empty or overlong posting, no projects, or nothing to confirm. An edit that fails a check: the sentence starts "Not saved." and gives every reason. Locked highlights that alone exceed the limits. No comment chosen, or one chosen twice |
| `InvalidModelOutputError` | 502 | Its own | The model's answer was unusable twice. For a revision, a rewrite that fails a check is not an error: its comment says why it was left out |
| `ModelRefusedError` | 502 | Its own, which asks the student to check the posting and documents | The provider blocked the request or the answer. It is the provider's answer, not a bad request, so it is not a 422 |
| `ModelUnavailableError` | 504 | Its own | Timeout, rate limit or outage. Trying again may work |
| `ConfigError` | 503 | Always `SERVICE_UNAVAILABLE`: "The AI service is not available right now. Nothing was changed. Try again later." | Settings, a model ID, permissions or the Google sign-in need the team. Its own message says what to run or set, so it goes to the logs only |
| Any other `PipelineError` | 500 | Its own, or `UNEXPECTED_ERROR` if it is blank | A kind of error added later and not yet in the table |

`ConflictError` and `NotFoundError` are kinds of `InputError`, so code that catches `InputError`
still catches them. For the same reason `error_response` checks them before `InputError`.

## Rules the frontend can rely on

- Every extracted requirement starts `unconfirmed`. A line that reads like an instruction to an AI
  (`looks_like_instruction`) is never confirmed automatically, and a plan is refused (409) until the
  student confirms or dismisses it.
- Evidence and plans use only the signed-in student's projects. A project loaded for the wrong
  student is refused, never searched.
- Facts are sent in code's own words: `{fact_id, project_id, text, evidence_label}`, where `text` is
  `ObservedFact.statement` and the label is `code-observed`.
- `needs_review` is in the plan JSON for the screen. It is worked out again when a plan is loaded,
  so stored or edited JSON cannot mark a highlight as settled.
- Confirming is all or nothing. A highlight that is already settled gives 409, so confirming twice
  does not make a second version.
- An edited or revised highlight passes every check a generated one does (`check_highlight`),
  against its own citations resolved again in the documents loaded now. It keeps its citations,
  requirements and attribution. It is no longer confirmed, and gets the flag `EDITED_BY_STUDENT` or
  `REVISED_FROM_COMMENT`, which are in `REVIEW_FIRST`: it counts for nothing until the student
  confirms it again. `WEAK_MATCH` stays, because it depends on the source, not the wording.
- Coverage, the review notice and angles follow a change. A model's angle that the highlights no
  longer establish is replaced by one that code writes.
- A locked highlight is kept exactly, with its ID and confirmation, and so is its project. New
  highlights are numbered around the locked IDs. A new one that says the same thing, or that cites
  only text a locked one cites, is dropped as `DUPLICATE_HIGHLIGHT`. The plan has a `LOCKED_KEPT`
  notice.
- A revision only rewords highlights or reorders projects. It never offers a locked highlight to the
  model, and a comment on one highlight may change only that one. Only a chosen comment on the whole
  plan may reorder projects; code refuses any other order. Comments are data inside
  `<untrusted_data>`; one that addresses an AI is not sent. Every reason a comment got no change is
  worded by code.

## Differences from the frontend draft, to agree

1. **Evidence for unconfirmed requirements.** The pipeline searches only confirmed requirements. The
   frontend mock shows evidence for every requirement that is not "not applicable". The adapter
   follows the pipeline; the screen should say "confirm to search" for the others.
2. **Extra fields.** Evidence JSON also has `always_keep`, and each passage has `student_id`,
   `start_char` and `end_char`. The frontend types do not list them, and they do no harm.
3. **Several IDs to confirm.** The frontend sends one at a time on purpose, and there is no
   "confirm all" in the interface. The adapter also accepts several, which is useful for tests and
   scripts.
4. **Edits are flagged, not only checked.** The frontend mock already flags an edit
   `EDITED_BY_STUDENT`. A revision now does the same with `REVISED_FROM_COMMENT`, and the mock
   follows. The backend runs every check, not only the mock's number and team-wording checks.
5. **Revision checks and rewrites.** `checks` lists what code verified for this proposal. A
   rewrite's `citation` names the passages it still cites, as "README.md, My role, lines 15-16".

## Still to do, outside this change

| Dependency | Why it matters for the AI steps |
|---|---|
| AI endpoints in the FastAPI application | Sign-in and roles are in `backend/app/`: `current_student` gives the account whose `user_id` is the `student_id` to pass. A reviewer is refused (403) on the student endpoints before the adapter is called. **Built Dec 5** (`backend/app/portfolios.py`): extraction, evidence, a new plan, confirming, editing and locking; `backend/app/revisions.py`: proposing, accepting and rejecting a revision |
| Database tables ([spec.md](spec.md#what-the-ai-pipeline-needs-stored)) | Portfolios, requirements, run information, plan versions, and who confirmed which highlight and when |
| File storage and document versions | Uploads become `SourceDocument` versions. A new upload is a new version, never an edit |
| Persistent index (Chroma) | **Built Dec 5** (`backend/app/index.py`): pass `request.app.state.index` as `index`. Its `where` filter holds `student_id` and `project_id`, and it applies no score threshold. It holds the passages of the newest version of a document whose status is `used`, so load exactly those versions (and `manifest` ones) as `projects` |
| Locked highlight IDs | Stored per plan version (`PlanVersion.locked_highlight_ids`) and carried into every new version: confirm, edit, regenerate and accept. Lock and unlock make a new version without an AI call. The adapter never stores them |
| Proposals | A table apart from plan versions: ID, portfolio, `base_version`, the stored `Revision` (with `run`), and the chosen comment IDs. Accept compares `base_version` with the latest version first (409), then calls `accept_revision`. Reject and a new plan version leave old proposals unusable, and a new proposal deletes the one before, so a portfolio has at most one |
| Reviewer comments | Only the assigned reviewer adds them; only the student proposes from them. Load the chosen IDs from the review of this portfolio, so a request cannot bring in another review's comments |
| Who changed what | Store who edited, confirmed or accepted, and when, with each version. The adapter only returns plans |
| Deployment | Vertex AI sign-in on the VM (a service account with the Vertex AI User role), the settings in `backend/.env.template`, and a proxy timeout long enough for a plan or a revision (several calls, each up to `MODEL_TIMEOUT_SECONDS` times `MODEL_MAX_ATTEMPTS`). Edits, locks and accepts call no model |
| Memory | The embedding cache has no limit. That is fine for a class demo; the persistent index replaces it |

Tests: [backend/tests/test_service.py](../backend/tests/test_service.py) and
[backend/tests/test_highlight_changes.py](../backend/tests/test_highlight_changes.py). They use the
offline stand-in or scripted model answers, and need no credentials.
