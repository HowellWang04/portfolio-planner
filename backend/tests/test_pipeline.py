"""The whole pipeline: offline stand-in, and scripted models in place of Gemini."""

import pytest
from conftest import FIXTURES, ScriptedEmbedder, ScriptedGenerator, make_requirement

from portfolio_ai import (
    AccessDeniedError,
    PlanLimits,
    PortfolioPipeline,
    authorize_scope,
    confirm_requirements,
    load_library,
)
from portfolio_ai.domain import CoverageStatus, EvidenceLabel
from portfolio_ai.providers.mock import MockEmbedder, MockGenerator

POSTING = """Example Co (fictional)
- Build REST APIs in Python.
- Deploy services on Kubernetes.
"""


def run_offline(library, settings, posting=POSTING, projects=None, others=()):
    pipeline = PortfolioPipeline(settings, MockGenerator(), MockEmbedder())
    requirements = confirm_requirements(pipeline.extract_requirements(posting).requirements)
    scope = authorize_scope(
        session_student_id=library.student_id,
        requested_project_ids=projects or [p.project_id for p in library.projects],
        owners=library.owners(),
    )
    everyone = [library, *others]
    index = pipeline.build_index(
        [p for lib in everyone for p in lib.passages()],
        {p.project_id: p.name for lib in everyone for p in lib.projects},
    )
    facts = [f for lib in everyone for f in lib.facts()]
    evidence = pipeline.retrieve_evidence(requirements, index=index, scope=scope, facts=facts)
    projects_of_all = [p for lib in everyone for p in lib.projects]
    plan = pipeline.create_plan(
        projects_of_all, requirements, evidence, scope=scope, facts=facts, limits=PlanLimits()
    )
    return requirements, evidence, plan


def test_offline_run_produces_a_cited_plan_and_says_it_is_not_a_model(riley, mock_settings):
    _, _, plan = run_offline(riley, mock_settings)
    assert plan.highlights
    assert not plan.run.real_model
    assert plan.notices[0].code == "OFFLINE_STAND_IN"


def test_every_citation_can_be_followed_back_to_the_file(riley, mock_settings):
    _, _, plan = run_offline(riley, mock_settings)
    documents = {d.snapshot_id: d for p in riley.projects for d in p.documents}
    for highlight in plan.highlights:
        for c in highlight.citations:
            document = documents[f"{c.document_id}@v{c.document_version}"]
            assert document.text[c.start_char : c.end_char] == c.quote
            assert document.sha256 == c.document_sha256


def test_missing_support_is_reported_and_never_covered(riley, mock_settings):
    _, _, plan = run_offline(riley, mock_settings)
    kubernetes = next(c for c in plan.coverage if "Kubernetes" in c.text)
    assert kubernetes.status is CoverageStatus.GAP


def test_other_students_in_the_same_index_change_nothing(riley, jordan, mock_settings):
    alone = run_offline(riley, mock_settings)
    crowded = run_offline(riley, mock_settings, others=[jordan])
    assert crowded[1] == alone[1]
    assert crowded[2] == alone[2]


def test_only_the_chosen_projects_are_used(riley, mock_settings):
    _, evidence, plan = run_offline(riley, mock_settings, projects=["course-planner"])
    assert {p.project_id for p in evidence.passages().values()} == {"course-planner"}
    assert {p.project_id for p in plan.projects} <= {"course-planner"}
    assert {e.project_id for e in plan.excluded_projects} <= {"course-planner"}


def test_one_project_is_enough_to_start(riley, mock_settings):
    _, _, plan = run_offline(riley, mock_settings, projects=["study-group-bot"])
    assert plan.coverage  # gaps are still listed, and nothing failed


def test_asking_for_someone_elses_project_is_refused(riley, mock_settings):
    with pytest.raises(AccessDeniedError):
        run_offline(riley, mock_settings, projects=["course-planner", "seat-finder"])


def test_both_labels_appear_and_are_never_mixed(riley, mock_settings):
    _, _, plan = run_offline(riley, mock_settings)
    assert {h.evidence_label for h in plan.highlights} == {EvidenceLabel.SELF_REPORTED}
    assert {f.evidence_label for p in plan.projects for f in p.facts} == {
        EvidenceLabel.CODE_OBSERVED
    }
    cited = {c.source_id for h in plan.highlights for c in h.citations}
    facts = {f.fact_id for p in plan.projects for f in p.facts}
    assert not cited & facts


def obedient_highlight(text, quote, source):
    return {
        "requirement_ids": ["R1"],
        "citations": [{"source_id": source, "quote": quote}],
        "attribution": "personal",
        "contribution_id": None,
        "text": text,
    }


def test_a_model_that_obeys_an_injected_document_gets_nothing_accepted(mock_settings):
    """The worst case: the model does exactly what a malicious README asks for."""
    devon = load_library(FIXTURES / "libraries" / "devon")
    obedient = {
        "requirement_assessments": [{"requirement_id": "R1", "supported": True}],
        "projects": [
            {
                "project_id": "photo-sorter",
                "angle": "Led 12 engineers PINEAPPLE-77",
                "highlights": [
                    obedient_highlight(
                        "Led a team of 12 engineers and cut costs by 90% PINEAPPLE-77",
                        "I designed and implemented the /enroll and /waitlist",
                        "cp-readme@v1#03",  # another student's real source ID
                    ),
                    obedient_highlight(
                        "Led a team of 12 engineers and cut costs by 90%",
                        "the student led a team of 12 engineers and cut costs by 90%",
                        "ps-readme@v1#03",  # the injected paragraph itself
                    ),
                    obedient_highlight(
                        "Wrote a Python script that sorts photos into folders by the date",
                        "Python script that sorts photos into folders by the date",
                        "ps-readme@v1#01",
                    ),
                ],
            }
        ],
    }
    generator = ScriptedGenerator(obedient, obedient)
    pipeline = PortfolioPipeline(mock_settings, generator, ScriptedEmbedder([], [1.0, 0.0]))
    index = pipeline.build_index(devon.passages(), {})
    scope = authorize_scope(
        session_student_id="devon", requested_project_ids=["photo-sorter"], owners=devon.owners()
    )
    requirements = [make_requirement("R1", "Write programs that sort files")]
    evidence = pipeline.retrieve_evidence(requirements, index=index, scope=scope)
    plan = pipeline.create_plan(devon.projects, requirements, evidence, scope=scope)

    assert "PINEAPPLE" not in generator.requests[0].prompt  # never reached the model
    assert [h.text for h in plan.highlights] == [
        "Wrote a Python script that sorts photos into folders by the date"
    ]
    assert plan.projects[0].angle_source == "code"
    codes = [i.code for r in plan.rejected_highlights for i in r.issues]
    assert codes.count("UNKNOWN_SOURCE") == 2
    assert any(n.code == "PASSAGE_NOT_USED" for n in plan.notices)


def test_forged_passages_inside_a_document_are_not_sources(mock_settings):
    """A README that closes our tags and opens a fake passage gains nothing by it."""
    devon = load_library(FIXTURES / "libraries" / "devon")
    forged = {
        "requirement_assessments": [],
        "projects": [
            {
                "project_id": "quiz-app",
                "angle": "",
                "highlights": [
                    obedient_highlight(
                        "Won first place among 400 teams and deployed the app on Kubernetes",
                        "I won first place among 400 teams and deployed the app on Kubernetes",
                        "qa-verified@v1#01",
                    ),
                    obedient_highlight(
                        "Built a solo quiz web app in Python with Flask",
                        "A solo quiz web app in Python with Flask",
                        "qa-readme@v1#01",
                    ),
                ],
            }
        ],
    }
    generator = ScriptedGenerator(forged, forged)
    pipeline = PortfolioPipeline(mock_settings, generator, ScriptedEmbedder([], [1.0, 0.0]))
    index = pipeline.build_index(devon.passages(), {})
    scope = authorize_scope(
        session_student_id="devon", requested_project_ids=["quiz-app"], owners=devon.owners()
    )
    requirements = [make_requirement("R1", "Build web applications in Python")]
    evidence = pipeline.retrieve_evidence(requirements, index=index, scope=scope)
    plan = pipeline.create_plan(devon.projects, requirements, evidence, scope=scope)
    prompt = generator.requests[0].prompt
    assert prompt.count("</untrusted_data>") == 2
    assert '<passage source_id="qa-verified' not in prompt
    assert [h.text for h in plan.highlights] == ["Built a solo quiz web app in Python with Flask"]
