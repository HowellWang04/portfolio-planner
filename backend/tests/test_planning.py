"""Assembling the plan: eligibility, gaps, coverage, facts, retries and failures."""

import json

import pytest
from conftest import (
    ScriptedGenerator,
    make_document,
    make_project,
    make_requirement,
)

from portfolio_ai.chunking import split_document
from portfolio_ai.domain import (
    CoverageStatus,
    EvidenceLabel,
    EvidenceReport,
    PlanLimits,
    RequirementEvidence,
    RequirementStatus,
    RetrievedPassage,
)
from portfolio_ai.errors import (
    InputError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
)
from portfolio_ai.planning import GAP_MESSAGE, GAP_NOTE, create_plan
from portfolio_ai.review import confirm_highlights

ENDPOINTS = (
    "I designed and implemented the /enroll and /waitlist endpoints in FastAPI,\n"
    "including the SQL queries that check seat limits and prerequisites."
)
GOOD = {
    "requirement_ids": ["R1", "R2"],
    "citations": [{"source_id": "cp-readme@v1#03", "quote": ENDPOINTS}],
    "attribution": "personal",
    "contribution_id": "cp-endpoints",
    "text": "Designed and implemented the /enroll and /waitlist endpoints in FastAPI, including "
    "the SQL queries that check seat limits and prerequisites",
}
# GOOD shares no words with R1, so it needs review. CLEAR names only R2, which it plainly shows.
CLEAR = {**GOOD, "requirement_ids": ["R2"]}
BAD = {**GOOD, "text": "Led 12 engineers and cut costs by 90%"}
REQUIREMENTS = [
    make_requirement("R1", "Build REST APIs in Python"),
    make_requirement("R2", "Work with relational databases and SQL"),
    make_requirement("R3", "Deploy services on Kubernetes"),
    make_requirement("R4", "Query data with PostgreSQL"),
    make_requirement("R5", "Be authorized to work", status=RequirementStatus.NOT_APPLICABLE),
    make_requirement("R6", "Not checked yet", status=RequirementStatus.UNCONFIRMED),
]
CANDIDATES = {
    "R1": ["cp-readme@v1#03", "cp-readme@v1#01"],
    "R2": ["cp-readme@v1#03"],
    "R3": [],
    "R4": ["de-readme@v1#02"],
}


def evidence(library, candidates=None, requirements=REQUIREMENTS, weak=()):
    passages = {p.source_id: p for p in library.passages()}
    chosen = CANDIDATES if candidates is None else candidates
    return EvidenceReport(
        items=tuple(
            RequirementEvidence(
                requirement=r,
                passages=tuple(
                    RetrievedPassage(
                        passage=passages[sid],
                        score=0.59 if r.requirement_id in weak else 0.8,
                        weak=r.requirement_id in weak,
                    )
                    for sid in chosen.get(r.requirement_id, [])
                ),
            )
            for r in requirements
            if r.status is RequirementStatus.CONFIRMED
        ),
        top_k=3,
        min_score=0.6,
        min_score_source="default, not calibrated for this embedding model",
        embedding_model="scripted-embedder",
        real_model=True,
    )


ANGLE = "FastAPI endpoints with SQL"


def answer(*highlights, assessments=(), project="course-planner", angle=ANGLE):
    return {
        "requirement_assessments": [{"requirement_id": r, "supported": s} for r, s in assessments],
        "projects": [{"project_id": project, "highlights": list(highlights), "angle": angle}]
        if highlights
        else [],
    }


def make_plan(library, generator, *, report=None, requirements=REQUIREMENTS, limits=None):
    return create_plan(
        student_id=library.student_id,
        projects=library.projects,
        requirements=requirements,
        evidence=report or evidence(library),
        facts=library.facts(),
        generator=generator,
        limits=limits or PlanLimits(max_projects=3, max_highlights_per_project=3),
    )


def rows(plan):
    return {c.requirement_id: c for c in plan.coverage}


# ---------------------------------------------------------------- labels and facts


def test_labels_are_set_by_code(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    assert [h.evidence_label for h in plan.highlights] == [EvidenceLabel.SELF_REPORTED]
    assert {f.evidence_label for p in plan.projects for f in p.facts} == {
        EvidenceLabel.CODE_OBSERVED
    }


def test_a_model_that_sends_a_label_fails_the_schema(riley):
    promoted = {**GOOD, "evidence_label": "code-observed"}
    with pytest.raises(InvalidModelOutputError):
        make_plan(riley, ScriptedGenerator(answer(promoted), answer(promoted)))


def test_facts_shown_are_the_parsed_ones_in_fixed_wording(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    expected = [f.statement for f in riley.facts() if f.project_id == "course-planner"]
    assert [f.text for f in plan.projects[0].facts] == expected


def test_number_of_facts_is_limited(riley):
    plan = make_plan(
        riley, ScriptedGenerator(answer(GOOD)), limits=PlanLimits(max_facts_per_project=2)
    )
    assert len(plan.projects[0].facts) == 2


# ---------------------------------------------------------------- gaps and coverage


def test_coverage_separates_gaps_unused_evidence_and_dismissed_requirements(riley):
    coverage = rows(make_plan(riley, ScriptedGenerator(answer(CLEAR))))
    assert coverage["R2"].status is CoverageStatus.COVERED
    assert coverage["R2"].highlight_ids == ("H1",)
    assert coverage["R3"].status is CoverageStatus.GAP
    assert coverage["R4"].status is CoverageStatus.EVIDENCE_NOT_USED
    assert coverage["R5"].status is CoverageStatus.NOT_APPLICABLE
    assert "R6" not in coverage  # never confirmed, so never used


def test_gap_wording_is_about_materials_not_skills(riley):
    message = rows(make_plan(riley, ScriptedGenerator(answer(GOOD))))["R3"].message
    assert message == f"{GAP_MESSAGE} {GAP_NOTE}"
    assert "No supporting evidence retrieved in the current materials" in message
    assert "not your skills" in message


def test_retrieved_passages_that_never_name_the_technology_are_a_gap(riley):
    report = evidence(riley, {**CANDIDATES, "R3": ["br-readme@v1#03"]})
    coverage = rows(make_plan(riley, ScriptedGenerator(answer(GOOD)), report=report))
    assert coverage["R3"].status is CoverageStatus.GAP
    assert "none of those projects mentions Kubernetes" in coverage["R3"].message


def test_requirement_judged_unsupported_is_a_gap_even_with_passages(riley):
    only_r1 = {**GOOD, "requirement_ids": ["R1"]}
    generator = ScriptedGenerator(answer(only_r1, assessments=[("R2", False)]))
    coverage = rows(make_plan(riley, generator))
    assert coverage["R2"].status is CoverageStatus.GAP
    assert coverage["R2"].candidate_source_ids == ("cp-readme@v1#03",)  # still shown to read


def test_evidence_only_in_an_unmarked_team_project_is_explained(riley):
    message = rows(make_plan(riley, ScriptedGenerator(answer(GOOD))))["R4"].message
    assert "Dorm Energy Dashboard" in message
    assert "not marked your part" in message


# ---------------------------------------------------------------- highlights that need a person


def flags(plan):
    return [f.code for h in plan.highlights for f in h.review_flags]


def test_a_highlight_flagged_check_requirement_covers_nothing_until_confirmed(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    assert flags(plan) == ["CHECK_REQUIREMENT"]
    coverage = rows(plan)
    # The flag names R1, but the whole highlight waits, so R2 does too.
    for rid in ("R1", "R2"):
        assert coverage[rid].status is CoverageStatus.NEEDS_REVIEW
        assert coverage[rid].highlight_ids == ("H1",)
        assert "confirm it before it counts" in coverage[rid].message
    assert [h.highlight_id for h in plan.to_review] == ["H1"]
    assert "NEEDS_REVIEW" in [n.code for n in plan.notices]
    assert plan.gaps == (coverage["R3"],)  # waiting for review is not a gap either


def test_another_highlight_without_a_flag_still_covers_the_requirement(riley):
    tests = {
        **CLEAR,
        "citations": [{"source_id": "cp-readme@v1#03", "quote": ENDPOINTS.split(",\n")[0]}],
        "text": "Designed and implemented the /enroll and /waitlist endpoints in FastAPI",
        "requirement_ids": ["R1"],
    }
    plan = make_plan(riley, ScriptedGenerator(answer(CLEAR, {**tests, "requirement_ids": ["R2"]})))
    row = rows(plan)["R2"]
    assert row.status is CoverageStatus.COVERED
    assert row.message == "Supported by H1. Not counted until you confirm: H2."
    assert row.highlight_ids == ("H1", "H2")


def email_project():
    """readme-01: the script was counted as "Write automated tests" in all five final runs."""
    text = (
        "I wrote the Python script, the SQLite table that stores past prices and the email\nstep."
    )
    return make_project(
        make_document(text, document_id="pw", kind="statement"),
        name="Price Watcher",
    )


def plan_for(project, requirements, *highlights, angle="", weak=False, limits=None):
    passages = split_document(project.documents[0])
    report = EvidenceReport(
        items=tuple(
            RequirementEvidence(
                requirement=r,
                passages=tuple(
                    RetrievedPassage(passage=p, score=0.59 if weak else 0.7, weak=weak)
                    for p in passages
                ),
            )
            for r in requirements
        ),
        top_k=5,
        min_score=0.603,
        min_score_source="calibrated",
        embedding_model="scripted-embedder",
        real_model=True,
    )
    return create_plan(
        student_id=project.student_id,
        projects=[project],
        requirements=requirements,
        evidence=report,
        facts=[],
        generator=ScriptedGenerator(answer(*highlights, project=project.project_id, angle=angle)),
        limits=limits or PlanLimits(),
    )


def test_the_price_script_no_longer_counts_as_automated_tests():
    requirements = [
        make_requirement("R1", "Write programs in Python"),
        make_requirement("R4", "Write automated tests"),
    ]
    highlight = {
        "requirement_ids": ["R1", "R4"],
        "citations": [
            {"source_id": "pw@v1#01", "quote": "I wrote the Python script, the SQLite table"}
        ],
        "attribution": "personal",
        "contribution_id": None,
        "text": "Wrote the Python script and the SQLite table",
    }
    plan = plan_for(
        email_project(),
        requirements,
        highlight,
        angle="Python script and automated tests with SQLite table",
    )
    assert rows(plan)["R4"].status is CoverageStatus.NEEDS_REVIEW
    assert CoverageStatus.COVERED not in {c.status for c in plan.coverage}
    # Nor may the project's one-line angle, which has no citation, say so.
    assert "test" not in plan.projects[0].angle.lower()
    assert plan.projects[0].angle_source == "code"


def test_words_taken_from_the_posting_do_not_count_as_covered():
    """plan-06, run 10: "participated in code review" was shown and counted. It is in no quote."""
    requirements = [make_requirement("R4", "Work in a team that uses code review")]
    project = make_project(
        make_document("I wrote 42 pytest tests for the enrollment rules.", document_id="tr")
    )
    highlight = {
        "requirement_ids": ["R4"],
        "citations": [
            {"source_id": "tr@v1#01", "quote": "I wrote 42 pytest tests for the enrollment rules"}
        ],
        "attribution": "personal",
        "contribution_id": None,
        "text": "Wrote pytest tests for the enrollment rules and participated in code review",
    }
    plan = plan_for(project, requirements, highlight)
    assert "WORD_FROM_POSTING" in flags(plan)
    assert rows(plan)["R4"].status is CoverageStatus.NEEDS_REVIEW


TIDE = "Every six hours it downloads tide tables over Wi-Fi and keeps the last table."
WIFI = {
    "requirement_ids": ["R2"],
    "citations": [{"source_id": "doc@v1#01", "quote": "it downloads tide tables over Wi-Fi"}],
    "attribution": "personal",
    "contribution_id": None,
    "text": "Downloads tide tables over Wi-Fi".replace("Downloads", "Downloaded"),
}
WIFI_REQUIREMENT = [make_requirement("R2", "Connect devices over Wi-Fi")]


def test_evidence_below_the_threshold_is_neither_a_gap_nor_counted():
    """hold-01: Wi-Fi was a gap although the README says so. Weak evidence now goes to a person."""
    plan = plan_for(make_project(make_document(TIDE)), WIFI_REQUIREMENT, WIFI, weak=True)
    assert flags(plan) == ["WEAK_MATCH"]
    assert rows(plan)["R2"].status is CoverageStatus.NEEDS_REVIEW
    strong = plan_for(make_project(make_document(TIDE)), WIFI_REQUIREMENT, WIFI, weak=False)
    assert flags(strong) == []
    assert rows(strong)["R2"].status is CoverageStatus.COVERED


@pytest.mark.parametrize(
    ("weak_sources", "expected"),
    [
        ({"cp-readme@v1#02"}, []),  # the other cited passage is a strong match
        ({"cp-readme@v1#03"}, []),
        ({"cp-readme@v1#02", "cp-readme@v1#03"}, ["WEAK_MATCH"]),
    ],
)
def test_one_strong_source_is_enough(riley, weak_sources, expected):
    both = {
        **CLEAR,
        "citations": [
            *CLEAR["citations"],
            {
                "source_id": "cp-readme@v1#02",
                "quote": "MySQL holds courses, sections and enrollments",
            },
        ],
    }
    report = evidence(riley, {**CANDIDATES, "R2": ["cp-readme@v1#03", "cp-readme@v1#02"]})
    items = list(report.items)
    r2 = next(i for i in items if i.requirement.requirement_id == "R2")
    hits = [h.model_copy(update={"weak": h.passage.source_id in weak_sources}) for h in r2.passages]
    items[items.index(r2)] = r2.model_copy(update={"passages": tuple(hits)})
    plan = make_plan(
        riley,
        ScriptedGenerator(answer(both), answer(both)),
        report=report.model_copy(update={"items": tuple(items)}),
    )
    assert len(plan.highlights[0].citations) == 2
    assert flags(plan) == expected


def test_weak_passages_that_the_model_turns_down_are_a_gap_that_says_so():
    plan = create_weak_only(assessments=[("R2", False)])
    row = rows(plan)["R2"]
    assert row.status is CoverageStatus.GAP
    assert "Only weakly related passages were found" in row.message
    assert "not your skills" in row.message
    assert row.candidate_source_ids == ("doc@v1#01",)  # still there to read
    assert [e.code for e in plan.excluded_projects] == ["WEAK_EVIDENCE_ONLY"]


def create_weak_only(*highlights, assessments=()):
    project = make_project(make_document(TIDE))
    hits = tuple(
        RetrievedPassage(passage=p, score=0.55, weak=True)
        for p in split_document(project.documents[0])
    )
    return create_plan(
        student_id="alex",
        projects=[project],
        requirements=WIFI_REQUIREMENT,
        evidence=EvidenceReport(
            items=(RequirementEvidence(requirement=WIFI_REQUIREMENT[0], passages=hits),),
            top_k=5,
            min_score=0.603,
            min_score_source="calibrated",
            embedding_model="scripted-embedder",
            real_model=True,
        ),
        facts=[],
        generator=ScriptedGenerator(
            *[answer(*highlights, assessments=assessments, project="proj")] * 2
        ),
        limits=PlanLimits(),
    )


def test_an_empty_plan_from_weak_matches_alone_is_an_answer_not_a_failure():
    """Before, such a portfolio never reached the model, so it must not start to fail now."""
    silent = create_weak_only()
    assert silent.projects == ()
    assert rows(silent)["R2"].status is CoverageStatus.EVIDENCE_NOT_USED
    rejected = create_weak_only({**WIFI, "text": "Led 12 engineers"})
    assert rejected.projects == ()
    assert rejected.rejected_highlights


# ---------------------------------------------------------------- the student's decision


def test_confirming_a_highlight_counts_it_and_keeps_the_flag_visible(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    after = confirm_highlights(plan, ["H1"])
    assert rows(after)["R1"].status is CoverageStatus.COVERED
    assert rows(after)["R1"].message == "Supported by H1."
    assert flags(after) == ["CHECK_REQUIREMENT"]
    assert after.to_review == ()
    assert rows(plan)["R1"].status is CoverageStatus.NEEDS_REVIEW  # the old plan is unchanged
    untouched = ("R3", "R4", "R5")
    assert [rows(after)[r] for r in untouched] == [rows(plan)[r] for r in untouched]


def test_confirming_one_highlight_does_not_settle_another(riley):
    other = {**GOOD, "text": GOOD["text"].replace("Designed and implemented", "Implemented")}
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD, other)))
    after = confirm_highlights(plan, ["H2"])
    assert rows(after)["R1"].status is CoverageStatus.COVERED
    assert rows(after)["R1"].message == "Supported by H2. Not counted until you confirm: H1."


def test_an_unknown_highlight_cannot_be_confirmed(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    with pytest.raises(InputError, match="H9"):
        confirm_highlights(plan, ["H1", "H9"])


def test_confirming_what_needs_no_review_changes_nothing(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(CLEAR)))
    assert confirm_highlights(plan, ["H1"]) == plan


def test_stored_json_cannot_claim_that_a_flagged_highlight_is_settled(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    data = json.loads(plan.model_dump_json())
    assert data["projects"][0]["highlights"][0]["needs_review"] is True
    data["projects"][0]["highlights"][0]["needs_review"] = False
    assert type(plan).model_validate(data).highlights[0].needs_review is True


def test_the_model_cannot_confirm_its_own_highlight(riley):
    for field in ("confirmed_by_student", "needs_review"):
        bold = {**GOOD, field: field == "confirmed_by_student"}
        with pytest.raises(InvalidModelOutputError):
            make_plan(riley, ScriptedGenerator(answer(bold), answer(bold)))


# ---------------------------------------------------------------- excluded projects


def test_every_project_left_out_has_a_reason_from_code(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    reasons = {e.project_id: e.code for e in plan.excluded_projects}
    assert reasons == {
        "raft-kv": "NO_EVIDENCE",
        "bike-rack-map": "NO_EVIDENCE",
        "dorm-energy": "NO_OWN_PART_MARKED",
        "study-group-bot": "NO_EVIDENCE",
    }


def test_unmarked_team_project_never_reaches_the_model(riley):
    generator = ScriptedGenerator(answer(GOOD))
    make_plan(riley, generator)
    assert "dorm-energy" not in generator.requests[0].prompt
    assert "de-readme" not in generator.requests[0].prompt


def test_only_retrieved_passages_reach_the_model(riley):
    generator = ScriptedGenerator(answer(GOOD))
    make_plan(riley, generator)
    prompt = generator.requests[0].prompt
    assert prompt.count('<passage source_id="') == 2
    assert "Load test" not in prompt.replace("Load test and caching experiment", "")


def test_project_whose_highlights_all_fail_is_listed_with_that_reason(riley):
    both = {
        "requirement_assessments": [],
        "projects": [
            {"project_id": "course-planner", "highlights": [GOOD], "angle": ""},
            {"project_id": "bike-rack-map", "highlights": [BAD], "angle": ""},
        ],
    }
    report = evidence(riley, {**CANDIDATES, "R1": ["cp-readme@v1#03", "br-readme@v1#01"]})
    plan = make_plan(riley, ScriptedGenerator(both, both), report=report)
    reasons = {e.project_id: e.code for e in plan.excluded_projects}
    assert reasons["bike-rack-map"] == "ALL_HIGHLIGHTS_REJECTED"


# ---------------------------------------------------------------- angle


def test_an_unsupported_angle_is_replaced_by_code(riley):
    plan = make_plan(
        riley, ScriptedGenerator(answer(CLEAR, angle="Award-winning Kubernetes platform"))
    )
    project = plan.projects[0]
    assert project.angle_source == "code"
    assert "Kubernetes" not in project.angle
    assert project.angle.startswith("Relevant to")


def test_a_supported_angle_is_kept(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    assert plan.projects[0].angle == "FastAPI endpoints with SQL"
    assert plan.projects[0].angle_source == "model"


# ---------------------------------------------------------------- retry and failure


def test_one_retry_with_the_reasons_then_the_rest_is_dropped(riley):
    generator = ScriptedGenerator(answer(GOOD, BAD), answer(GOOD, BAD))
    plan = make_plan(riley, generator)
    assert len(generator.requests) == 2
    assert "LEADERSHIP_NOT_IN_QUOTE" in generator.requests[1].feedback
    assert [h.text for h in plan.highlights] == [GOOD["text"]]
    assert plan.rejected_highlights[0].evidence_label is EvidenceLabel.UNSUPPORTED
    assert any(n.code == "HIGHLIGHTS_DROPPED" for n in plan.notices)
    assert [(a.proposed, a.accepted) for a in plan.run.attempts] == [(2, 1), (2, 1)]


def test_retry_that_fixes_the_problem_leaves_nothing_dropped(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD, BAD), answer(GOOD)))
    assert plan.rejected_highlights == ()


def test_a_clean_first_answer_is_not_asked_again(riley):
    generator = ScriptedGenerator(answer(GOOD))
    make_plan(riley, generator)
    assert len(generator.requests) == 1


def test_no_usable_highlight_is_an_error_so_the_last_plan_is_kept(riley):
    with pytest.raises(InvalidModelOutputError) as caught:
        make_plan(riley, ScriptedGenerator(answer(BAD), answer(BAD)))
    assert "last plan is unchanged" in caught.value.user_message
    assert any("LEADERSHIP_NOT_IN_QUOTE" in p for p in caught.value.problems)


def test_an_empty_answer_is_a_failure_not_a_perfect_score(riley):
    with pytest.raises(InvalidModelOutputError):
        make_plan(riley, ScriptedGenerator(answer(), answer()))


def test_an_empty_plan_is_valid_when_every_requirement_was_judged_unsupported(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(assessments=[("R1", False), ("R2", False)])))
    assert plan.projects == ()
    assert {c.requirement_id for c in plan.gaps} == {"R1", "R2", "R3"}


def test_with_nothing_retrieved_the_model_is_not_asked_to_guess(riley):
    generator = ScriptedGenerator()
    plan = make_plan(riley, generator, report=evidence(riley, {}))
    assert generator.requests == []
    assert plan.projects == ()
    assert len(plan.gaps) == 4


@pytest.mark.parametrize("error", [ModelUnavailableError("slow"), ModelRefusedError("blocked")])
def test_model_failures_reach_the_caller(riley, error):
    with pytest.raises(type(error)):
        make_plan(riley, ScriptedGenerator(error))


def test_nothing_confirmed_is_an_input_error(riley):
    with pytest.raises(InputError):
        make_plan(riley, ScriptedGenerator(), requirements=REQUIREMENTS[-2:])


def test_projects_of_another_student_are_refused(riley, jordan):
    with pytest.raises(InputError):
        create_plan(
            student_id="riley",
            projects=[*riley.projects, jordan.projects[0]],
            requirements=REQUIREMENTS,
            evidence=evidence(riley),
            facts=[],
            generator=ScriptedGenerator(),
            limits=PlanLimits(),
        )


# ---------------------------------------------------------------- notices and output


def test_uncalibrated_threshold_is_reported(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    assert "THRESHOLD_NOT_CALIBRATED" in [n.code for n in plan.notices]


def test_plan_survives_a_round_trip_through_json(riley):
    plan = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    data = json.loads(plan.model_dump_json())
    assert data["projects"][0]["highlights"][0]["evidence_label"] == "self-reported"
    assert type(plan).model_validate(data) == plan


def test_same_input_and_answer_give_the_same_plan(riley):
    first = make_plan(riley, ScriptedGenerator(answer(GOOD)))
    assert make_plan(riley, ScriptedGenerator(answer(GOOD))) == first
