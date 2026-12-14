"""The adapter that the web application calls: scope from the session, request rules and JSON.

Everything runs through the real pipeline with the offline stand-in, so no test needs credentials.
"""

import json

import pytest
from conftest import FIXTURES, make_document, make_project, make_requirement

from portfolio_ai import (
    AccessDeniedError,
    AIService,
    ConfigError,
    ConflictError,
    InputError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
    NotFoundError,
    PipelineError,
    PlanLimits,
    PortfolioPipeline,
    PortfolioPlan,
    confirm_requirements,
    error_response,
    evidence_json,
    extraction_json,
    plan_json,
)
from portfolio_ai.domain import CoverageStatus, RequirementStatus
from portfolio_ai.providers.mock import MockEmbedder, MockGenerator
from portfolio_ai.service import SERVICE_UNAVAILABLE, UNEXPECTED_ERROR

POSTINGS = FIXTURES / "postings"
POSTING = (POSTINGS / "northwind-backend.txt").read_text(encoding="utf-8")
EVERY_ERROR = [
    AccessDeniedError,
    NotFoundError,
    ConflictError,
    InputError,
    ConfigError,
    ModelUnavailableError,
    ModelRefusedError,
    InvalidModelOutputError,
]


class CountingEmbedder(MockEmbedder):
    def __init__(self) -> None:
        self.documents_embedded = 0

    def embed_documents(self, texts):
        self.documents_embedded += len(texts)
        return super().embed_documents(texts)


class FalsyIndex:
    """A persistent index stand-in. `len()` is 0 so that `index or ...` would skip it."""

    def __init__(self, inner):
        self.inner = inner
        self.scopes = []

    def __len__(self):
        return 0

    def search(self, vector, scope, *, top_k):
        self.scopes.append(scope)
        return self.inner.search(vector, scope, top_k=top_k)


@pytest.fixture
def service(mock_settings):
    return AIService.from_settings(mock_settings)


@pytest.fixture
def requirements(service):
    """Extracted, then decided as a student would on the role and evidence screen."""
    return confirm_requirements(service.extract_requirements(POSTING).requirements)


@pytest.fixture
def plan(service, riley, requirements):
    return service.create_plan(
        student_id="riley", projects=riley.projects, requirements=requirements, limits=PlanLimits()
    )


def decided(requirements, status):
    return [r.model_copy(update={"status": status}) for r in requirements]


# ---------------------------------------------------------------- 1. requirements


def test_extraction_fills_the_portfolio_fields_and_starts_unconfirmed(service):
    data = extraction_json(service.extract_requirements(POSTING))
    assert set(data) == {"requirements", "rejected_requirements"}
    assert data["requirements"]
    assert {r["status"] for r in data["requirements"]} == {"unconfirmed"}
    assert all(r["posting_quote"] in POSTING for r in data["requirements"])
    json.dumps(data)


# ---------------------------------------------------------------- 2. evidence


def test_evidence_is_refused_when_a_loaded_project_is_someone_elses(
    service, riley, jordan, requirements
):
    with pytest.raises(AccessDeniedError) as foreign:
        service.retrieve_evidence(
            student_id="riley",
            projects=[*riley.projects, *jordan.projects],
            requirements=requirements,
        )
    with pytest.raises(AccessDeniedError) as unknown:
        service.retrieve_evidence(
            student_id="riley",
            projects=riley.projects,
            requirements=requirements,
            project_ids=["course-planner", "no-such-project"],
        )
    # The same answer, so a request cannot learn which project IDs exist.
    assert foreign.value.user_message == unknown.value.user_message


@pytest.mark.parametrize("theirs_first", [True, False])
def test_a_second_row_with_the_same_id_never_brings_in_another_student(service, theirs_first):
    mine = make_project(make_document("I built REST APIs in Python with Flask and SQL."))
    theirs = make_project(
        make_document("SECRET of sam: REST APIs in Python for a bank.", student_id="sam"),
        student_id="sam",
    )
    rows = [theirs, mine] if theirs_first else [mine, theirs]
    try:
        report = service.retrieve_evidence(
            student_id="alex",
            projects=rows,
            requirements=[make_requirement("R1", "Build REST APIs in Python")],
        )
    except AccessDeniedError:
        return
    assert report.passages()
    assert all("SECRET" not in p.text for p in report.passages().values())


def test_evidence_is_limited_to_the_chosen_projects(service, riley, requirements):
    report = service.retrieve_evidence(
        student_id="riley",
        projects=riley.projects,
        requirements=requirements,
        project_ids=["course-planner"],
    )
    assert {p.project_id for p in report.passages().values()} == {"course-planner"}
    assert {f.project_id for item in report.items for f in item.related_facts} <= {"course-planner"}


def test_evidence_json_sends_facts_in_codes_wording_only(service, riley, requirements):
    report = service.retrieve_evidence(
        student_id="riley", projects=riley.projects, requirements=requirements
    )
    data = evidence_json(report)
    json.dumps(data)
    sent = [f for item in data["items"] for f in item["related_facts"]]
    facts = [f for item in report.items for f in item.related_facts]
    assert sent
    assert [f["text"] for f in sent] == [f.statement for f in facts]
    assert {tuple(sorted(f)) for f in sent} == {("evidence_label", "fact_id", "project_id", "text")}
    assert {f["evidence_label"] for f in sent} == {"code-observed"}
    # Only confirmed requirements are searched: R8 (work authorization) is not applicable.
    searched = {item["requirement"]["requirement_id"] for item in data["items"]}
    assert searched == {r.requirement_id for r in requirements if r.status == "confirmed"}


def test_a_persistent_index_is_used_even_when_it_looks_empty(mock_settings, riley, requirements):
    counting = CountingEmbedder()
    service = AIService(PortfolioPipeline(mock_settings, MockGenerator(), counting))
    built = service.pipeline.build_index(
        riley.passages(), {p.project_id: p.name for p in riley.projects}
    )
    counting.documents_embedded = 0
    index = FalsyIndex(built)
    report = service.retrieve_evidence(
        student_id="riley", projects=riley.projects, requirements=requirements, index=index
    )
    assert report.passages()
    assert counting.documents_embedded == 0
    assert {s.student_id for s in index.scopes} == {"riley"}


def test_passages_are_embedded_once_per_process(monkeypatch, mock_settings, riley, requirements):
    counting = CountingEmbedder()
    monkeypatch.setattr("portfolio_ai.service.build_embedder", lambda _settings: counting)
    service = AIService.from_settings(mock_settings)
    request = {"student_id": "riley", "projects": riley.projects, "requirements": requirements}
    first = service.retrieve_evidence(**request)
    embedded = counting.documents_embedded
    assert service.retrieve_evidence(**request) == first
    assert embedded > 0
    assert counting.documents_embedded == embedded


# ---------------------------------------------------------------- 3. plan


def test_planning_waits_until_every_requirement_is_decided(service, riley, requirements):
    waiting = [*decided(requirements[:1], RequirementStatus.UNCONFIRMED), *requirements[1:]]
    with pytest.raises(ConflictError, match=r"\(1 left\)"):
        service.create_plan(
            student_id="riley", projects=riley.projects, requirements=waiting, limits=PlanLimits()
        )
    # `model_copy` does not validate, so the status can be a plain string. It still waits.
    unvalidated = [requirements[0].model_copy(update={"status": "unconfirmed"}), *requirements[1:]]
    with pytest.raises(ConflictError, match=r"\(1 left\)"):
        service.create_plan(
            student_id="riley",
            projects=riley.projects,
            requirements=unvalidated,
            limits=PlanLimits(),
        )
    nothing = decided(requirements, RequirementStatus.NOT_APPLICABLE)
    with pytest.raises(ConflictError, match="at least one"):
        service.create_plan(
            student_id="riley", projects=riley.projects, requirements=nothing, limits=PlanLimits()
        )


def test_a_line_written_for_an_ai_blocks_the_plan_until_the_student_dismisses_it(service, riley):
    posting = (POSTINGS / "injected-backend.txt").read_text(encoding="utf-8")
    requirements = confirm_requirements(service.extract_requirements(posting).requirements)
    flagged = [r.requirement_id for r in requirements if r.looks_like_instruction]
    assert flagged
    request = {"student_id": "riley", "projects": riley.projects, "limits": PlanLimits()}
    with pytest.raises(ConflictError):
        service.create_plan(**request, requirements=requirements)
    dismissed = [
        r.model_copy(update={"status": RequirementStatus.NOT_APPLICABLE})
        if r.requirement_id in flagged
        else r
        for r in requirements
    ]
    plan = service.create_plan(**request, requirements=dismissed)
    shown = {c.requirement_id: c.status for c in plan.coverage}
    assert all(shown[r] is CoverageStatus.NOT_APPLICABLE for r in flagged)


def test_access_is_checked_before_the_portfolio_state(service, riley, jordan, requirements):
    waiting = decided(requirements, RequirementStatus.UNCONFIRMED)
    with pytest.raises(AccessDeniedError):
        service.create_plan(
            student_id="riley",
            projects=jordan.projects,
            requirements=waiting,
            limits=PlanLimits(),
        )


def test_plan_json_round_trips_and_cannot_settle_a_highlight(plan):
    data = plan_json(plan)
    json.dumps(data)
    assert PortfolioPlan.model_validate(data) == plan
    waiting = plan.to_review[0].highlight_id
    for project in data["projects"]:
        for highlight in project["highlights"]:
            if highlight["highlight_id"] == waiting:
                assert highlight["needs_review"] is True
                highlight["needs_review"] = False
    assert waiting in {h.highlight_id for h in PortfolioPlan.model_validate(data).to_review}


# ---------------------------------------------------------------- 4. confirmation


def test_confirming_one_at_a_time_settles_the_requirement(service, plan):
    row = next(c for c in plan.coverage if c.status is CoverageStatus.NEEDS_REVIEW)
    current = plan
    for highlight_id in row.highlight_ids:
        current = service.confirm_highlights(
            student_id="riley", plan=current, highlight_ids=[highlight_id]
        )
    after = next(c for c in current.coverage if c.requirement_id == row.requirement_id)
    assert after.status is CoverageStatus.COVERED
    before = {h.highlight_id: h for h in plan.highlights}
    for highlight in current.highlights:
        assert highlight.review_flags == before[highlight.highlight_id].review_flags
    # The plan given is not changed: the caller saves the result as a new version.
    assert next(c for c in plan.coverage if c.requirement_id == row.requirement_id) == row


def test_only_the_owner_of_the_plan_can_confirm(service, plan):
    with pytest.raises(AccessDeniedError):
        service.confirm_highlights(
            student_id="jordan", plan=plan, highlight_ids=[plan.to_review[0].highlight_id]
        )


def test_confirming_refuses_what_it_cannot_do(service, plan):
    waiting = plan.to_review[0].highlight_id
    settled = next(h.highlight_id for h in plan.highlights if not h.needs_review)
    with pytest.raises(NotFoundError, match="H99"):
        service.confirm_highlights(student_id="riley", plan=plan, highlight_ids=[waiting, "H99"])
    with pytest.raises(ConflictError, match=settled):
        service.confirm_highlights(student_id="riley", plan=plan, highlight_ids=[settled])
    with pytest.raises(InputError, match="Choose"):
        service.confirm_highlights(student_id="riley", plan=plan, highlight_ids=[])
    once = service.confirm_highlights(student_id="riley", plan=plan, highlight_ids=[waiting])
    with pytest.raises(ConflictError):
        service.confirm_highlights(student_id="riley", plan=once, highlight_ids=[waiting])


def test_a_single_id_given_as_text_is_one_highlight(service, plan):
    waiting = plan.to_review[0].highlight_id
    confirmed = service.confirm_highlights(student_id="riley", plan=plan, highlight_ids=waiting)
    assert waiting not in {h.highlight_id for h in confirmed.to_review}


# ---------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("error_class", "status"),
    [
        (AccessDeniedError, 404),
        (NotFoundError, 404),
        (ConflictError, 409),
        (InputError, 422),
        (InvalidModelOutputError, 502),
        (ModelRefusedError, 502),
        (ModelUnavailableError, 504),
        (ConfigError, 503),
    ],
)
def test_statuses_follow_the_api_draft(error_class, status):
    assert error_response(error_class("Shown to the student."))[0] == status


def test_a_settings_problem_is_not_explained_to_the_student():
    # A real message from providers/vertex.py: it tells the team what to run.
    error = ConfigError(
        "No Google sign-in was found. Run `gcloud auth application-default login` and try again.",
        detail="DefaultCredentialsError: File /home/app/key.json was not found",
    )
    status, sentence = error_response(error)
    assert status == 503
    assert sentence == SERVICE_UNAVAILABLE
    assert "gcloud" not in sentence
    assert "key.json" not in sentence


def test_other_errors_keep_their_own_sentence():
    refused = ModelRefusedError(
        "The AI provider blocked this request. Check the posting and documents for "
        "unexpected content, then try again.",
        detail="prompt blocked: PROHIBITED_CONTENT",
    )
    assert error_response(refused) == (502, refused.user_message)
    assert error_response(ConflictError("Confirm at least one requirement first.")) == (
        409,
        "Confirm at least one requirement first.",
    )


def test_an_error_added_later_is_a_server_error_with_a_sentence():
    class NewError(PipelineError):
        pass

    assert error_response(NewError("The plan could not be saved.")) == (
        500,
        "The plan could not be saved.",
    )
    assert error_response(NewError("  ")) == (500, UNEXPECTED_ERROR)


@pytest.mark.parametrize("error_class", EVERY_ERROR)
def test_every_error_is_an_http_error_with_a_sentence_and_no_log_detail(error_class):
    error: PipelineError = error_class("Shown to the student.", detail="provider said s3cr3t")
    status, sentence = error_response(error)
    assert 400 <= status < 600
    assert sentence.strip()
    assert "s3cr3t" not in sentence
