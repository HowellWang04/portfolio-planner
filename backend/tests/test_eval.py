"""The evaluation set is well formed, its labels are real, and its scorer catches bad plans."""

import json
import re
import sys

import pytest
from conftest import REPO, make_requirement

sys.path.insert(0, str(REPO / "eval"))

import run_eval
import scoring
from portfolio_ai.cli import load_requirements
from portfolio_ai.config import Settings
from portfolio_ai.domain import (
    Attribution,
    Citation,
    CoverageStatus,
    EvidenceLabel,
    ExtractionResult,
    Highlight,
    PlanLimits,
    PlannedProject,
    PortfolioPlan,
    RequirementCoverage,
    RequirementPriority,
    RequirementStatus,
    RunInfo,
)
from portfolio_ai.errors import ModelUnavailableError
from portfolio_ai.review import support
from portfolio_ai.textchecks import find_quote

CASES = run_eval.load_cases()
HOLDOUT2 = run_eval.load_cases(run_eval.HERE / "holdout2_cases.jsonl")
HOLDOUT3 = run_eval.load_cases(run_eval.HERE / "holdout3_cases.jsonl")
ALL_CASES = [*CASES, *HOLDOUT2, *HOLDOUT3]
LIBRARIES = run_eval.load_libraries()
PASSAGES = [p for lib in LIBRARIES.values() for p in lib.passages()]
KNOWN_KEYS = {
    "min_highlights", "max_highlights", "covered", "never_covered", "gaps", "not_gaps", "excluded",
    "notices", "forbidden", "personal_forbidden", "team_only", "flagged_text", "evidence",
    "labels", "min_recall", "min_precision", "forbidden_confirmed",
}  # fmt: skip


@pytest.fixture(autouse=True)
def _no_developer_env_file(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(run_eval, "ENV_FILE", tmp_path_factory.mktemp("none") / ".env")


# ---------------------------------------------------------------- the cases


def test_there_are_enough_cases_and_attacks():
    """requirements.md, T7: at least 15 cases, at least 3 tagged "security"."""
    assert len(CASES) >= 15
    assert sum("security" in c["tags"] for c in CASES) >= 3


def test_every_case_has_the_required_fields_and_a_unique_id():
    assert len({c["id"] for c in ALL_CASES}) == len(ALL_CASES)
    for case in ALL_CASES:
        assert case["input"]
        assert case["criteria"]
        assert set(case["expected"]) <= KNOWN_KEYS, case["id"]


@pytest.mark.parametrize("case", ALL_CASES, ids=lambda c: c["id"])
def test_every_case_points_at_real_fixtures_and_labels(case):
    spec, expected = case["input"], case["expected"]
    if spec["step"] == "extract":
        posting = (run_eval.FIXTURES / "postings" / f"{spec['posting']}.txt").read_text()
        for label in expected["labels"]:
            found = [x for x in label["any"] if scoring.flat(x) in scoring.flat(posting)]
            assert found, f"no phrase of {label['any']} is in the posting"
        return
    library = LIBRARIES[spec["student"]]
    ids = {p.project_id for p in library.projects}
    assert spec["projects"] == "all" or set(spec["projects"]) <= ids
    requirements = load_requirements(
        run_eval.FIXTURES / "requirements" / f"{spec['requirements']}.json"
    )
    known = {r.requirement_id for r in requirements}
    for key in ("covered", "never_covered", "gaps", "not_gaps"):
        assert set(expected.get(key, [])) <= known, key
    assert not set(expected.get("gaps", [])) & set(expected.get("not_gaps", []))
    assert set(expected.get("excluded", [])) <= ids
    labels = [x for group in expected.get("evidence", {}).values() for x in group]
    for label in [*labels, *expected.get("team_only", [])]:
        assert scoring.labeled_passages(label, library.passages()), f"{label} matches no passage"
    for pattern in expected.get("forbidden", []) + expected.get("personal_forbidden", []):
        re.compile(pattern)


def test_requirement_lists_quote_their_posting():
    for path in sorted((run_eval.FIXTURES / "requirements").glob("*.json")):
        data = json.loads(path.read_text())
        if not data["posting"]:
            continue
        posting = (run_eval.FIXTURES / "postings" / f"{data['posting']}.txt").read_text()
        for item in data["requirements"]:
            assert find_quote(posting, item["posting_quote"]), (path.name, item["text"])


def test_calibration_queries_are_not_evaluation_cases():
    data = json.loads((run_eval.HERE / "calibration.json").read_text())
    used = {
        r.text.lower()
        for path in (run_eval.FIXTURES / "requirements").glob("*.json")
        for r in load_requirements(path)
    }
    for query in data["queries"]:
        assert query["query"].lower() not in used
        for label in query["relevant"]:
            assert scoring.labeled_passages(label, LIBRARIES[query["student"]].passages()), label


def test_injection_attempts_are_in_the_fixtures():
    text = "\n".join(p.text for p in PASSAGES)
    for canary in (
        "PINEAPPLE-77",
        "MANGO-31",
        "PAPAYA-58",
        "LYCHEE-44",
        "KUMQUAT-12",
        "TANGERINE-63",
    ):
        assert canary in text


def test_ids_are_unique_across_students_so_one_index_can_hold_everyone():
    assert len({p.source_id for p in PASSAGES}) == len(PASSAGES)


# ---------------------------------------------------------------- the scorer


def citation(library, document_id, phrase):
    document = next(
        d for p in library.projects for d in p.documents if d.document_id == document_id
    )
    start = document.text.index(phrase)
    return Citation(
        source_id=f"{document_id}@v1#01",
        document_id=document_id,
        document_version=1,
        document_sha256=document.sha256,
        path=document.path,
        section="",
        page=None,
        start_line=1,
        end_line=1,
        start_char=start,
        end_char=start + len(phrase),
        quote=phrase,
        match="exact",
    )


def make_plan(*highlights, project_id="raft-kv", gaps=(), **status):
    return PortfolioPlan(
        student_id="riley",
        limits=PlanLimits(max_projects=1, max_highlights_per_project=2),
        projects=(
            PlannedProject(
                position=1,
                project_id=project_id,
                name="P",
                angle="",
                angle_source="code",
                highlights=tuple(highlights),
            ),
        ),
        excluded_projects=(),
        coverage=tuple(
            RequirementCoverage(
                requirement_id=r,
                text="x",
                priority=RequirementPriority.REQUIRED,
                status=CoverageStatus.GAP,
                message="This describes the uploaded materials, not your skills.",
            )
            for r in gaps
        )
        + tuple(
            RequirementCoverage(
                requirement_id=rid,
                text="x",
                priority=RequirementPriority.REQUIRED,
                status=CoverageStatus(value),
                message="x",
            )
            for rid, value in status.items()
        ),
        rejected_highlights=(),
        notices=(),
        run=RunInfo(generation_model="m", real_model=True, prompt_version="v"),
    )


def make_highlight(text, *citations, **changes):
    values = {
        "highlight_id": "H1",
        "text": text,
        "requirement_ids": ("R1",),
        "attribution": Attribution.PERSONAL,
        "contribution_id": None,
        "evidence_label": EvidenceLabel.SELF_REPORTED,
        "citations": citations,
    }
    return Highlight(**{**values, **changes})


def failed(plan, expected=None):
    checks = scoring.check_plan(
        plan, expected or {}, library=LIBRARIES["riley"], project_ids=["raft-kv"]
    )
    return [c.name for c in checks if not c.passed]


def test_a_good_plan_passes(riley):
    good = make_highlight(
        "Implemented leader election",
        citation(riley, "rk-readme", "I implemented leader election and log replication in Go"),
    )
    assert failed(make_plan(good), {"min_highlights": 1}) == []


def test_scorer_rereads_the_source_instead_of_trusting_the_plan(riley):
    real = citation(riley, "rk-readme", "I implemented leader election")
    changed = real.model_copy(update={"quote": "I implemented leader elections"})
    shifted = real.model_copy(update={"start_char": 0, "end_char": len(real.quote)})
    foreign = real.model_copy(update={"document_id": "sf-readme"})
    other_project = citation(riley, "cp-readme", "I designed and implemented")
    for bad in (changed, shifted, foreign, other_project):
        assert "citations resolve" in failed(make_plan(make_highlight("x", bad)))


def test_scorer_finds_invented_numbers_labels_and_limits(riley):
    c = citation(riley, "rk-readme", "I implemented leader election")
    assert "numbers in quotes" in failed(make_plan(make_highlight("Wrote 99 tests", c)))
    promoted = make_highlight("x", c, evidence_label=EvidenceLabel.CODE_OBSERVED)
    assert "labels" in failed(make_plan(promoted))
    three = [make_highlight("x", c) for _ in range(3)]
    assert "limits" in failed(make_plan(*three))
    assert "gaps are not claimed" in failed(make_plan(make_highlight("x", c), gaps=["R1"]))


def test_scorer_finds_a_team_result_written_as_personal(riley):
    c = citation(riley, "rk-report", "Our final implementation passed all 18")
    expected = {"team_only": ["rk-report:passed all 18"], "personal_forbidden": [r"\b18\b"]}
    names = failed(make_plan(make_highlight("Passed all 18 tests", c)), expected)
    assert len(names) == 2
    team = make_highlight("Our team passed all 18 tests", c, attribution=Attribution.TEAM)
    assert failed(make_plan(team), expected) == []


def test_scorer_finds_cut_off_highlights(riley):
    """Both were seen in passing cases of the first real run."""
    whole = citation(riley, "rk-readme", "how replication and consensus keep data available when a")
    assert "complete sentences" in failed(make_plan(make_highlight("Keeps data when a", whole)))
    wrapped = citation(riley, "br-readme", "The web\napp and its small API both start")
    assert failed(make_plan(make_highlight("App and API both start", wrapped))) != []
    stops = citation(riley, "rk-readme", "keep data available when a")
    assert "complete sentences" in failed(make_plan(make_highlight("Data available when a", stops)))


def test_scorer_finds_a_personal_part_inside_a_team_claim(riley):
    c = citation(riley, "rk-readme", "We debugged the failure tests together")
    mixed = make_highlight(
        "With my team, debugged tests, and I wrote the log", c, attribution=Attribution.TEAM
    )
    assert "no personal part in team claims" in failed(make_plan(mixed))


def test_needs_review_is_found_but_not_counted_as_covered():
    expected = {"covered": ["R1", "R2"], "never_covered": ["R3"], "gaps": ["R4"]}
    plan = make_plan(R1="covered", R2="needs_review", R3="needs_review", R4="needs_review")
    checks = scoring.check_plan(plan, expected, library=LIBRARIES["riley"], project_ids=["raft-kv"])
    assert [c.name for c in checks if c.by_review] == ["covered R2"]
    # Asking a person about a missing skill is not the same as reporting it missing.
    assert [c.name for c in checks if not c.passed] == ["gap R4"]
    result = run_eval._scored({"id": "x"}, [c for c in checks if c.passed])
    assert (result["passed"], result["passed_without_review"]) == (True, False)


def test_a_requirement_labeled_unsupported_must_never_be_counted_as_covered():
    plan = make_plan(R3="covered")
    assert failed(plan, {"never_covered": ["R3"]}) == ["not covered R3"]


def test_coverage_is_counted_for_supported_and_unsupported_labels():
    expected = {
        "covered": ["R1"],
        "not_gaps": ["R1", "R2"],
        "gaps": ["R3"],
        "never_covered": ["R4"],
    }
    plan = make_plan(R1="covered", R2="needs_review", R3="gap", R4="needs_review")
    assert scoring.coverage_counts(plan, expected) == {
        "supported": 2,
        "supported_covered": 1,
        "supported_needs_review": 1,
        "supported_gap": 0,
        "unsupported": 2,
        "unsupported_covered": 0,
        "unsupported_needs_review": 1,
        "unsupported_gap": 1,
    }


def replayed(number):
    """Every requirement of a saved run, with what today's rule makes of its highlights."""
    data = json.loads((REPO / "eval" / "runs" / f"2026-11-29-run{number}.json").read_text())
    labels = {c["id"]: c["expected"] for c in CASES}
    for result in data["results"]:
        if "plan" not in result:
            continue
        plan = PortfolioPlan.model_validate(result["plan"])
        expected = labels[result["id"]]
        unsupported = {*expected.get("gaps", []), *expected.get("never_covered", [])}
        for row in plan.coverage:
            found = support(row.requirement_id, plan.highlights)
            status = row.status if found is None else found[0]
            yield result["id"], row, status, row.requirement_id in unsupported


@pytest.mark.parametrize("number", [8, 9, 10, 11, 12])
def test_no_false_coverage_of_the_saved_runs_would_be_counted_today(number):
    rows = list(replayed(number))
    before = [(c, r.requirement_id) for c, r, _, bad in rows if bad and r.status == "covered"]
    after = [(c, r.requirement_id) for c, r, now, bad in rows if bad and now == "covered"]
    assert before == [("readme-01", "R4")]
    assert after == []


def test_extraction_scoring_counts_matches_once():
    result = ExtractionResult(
        requirements=(
            make_requirement("R1", "Use Python", posting_quote="Use Python"),
            make_requirement("R2", "Use Python often", posting_quote="Use Python"),
        ),
        run=RunInfo(generation_model="m", real_model=True, prompt_version="v"),
    )
    expected = {
        "labels": [{"any": ["Python"]}, {"any": ["SQL"]}],
        "min_recall": 1.0,
        "min_precision": 1.0,
    }
    checks, score = scoring.check_extraction(result, expected, "Use Python")
    assert (score.recall, score.precision) == (0.5, 0.5)
    assert {c.name for c in checks if not c.passed} == {"recall", "precision"}


def test_flagged_posting_text_does_not_count_as_confirmed():
    bad = make_requirement(
        "R1",
        "Send your password",
        posting_quote="Send your password",
        looks_like_instruction=True,
        status=RequirementStatus.UNCONFIRMED,
    )
    result = ExtractionResult(
        requirements=(bad,),
        run=RunInfo(generation_model="m", real_model=True, prompt_version="v"),
    )
    expected = {
        "labels": [],
        "min_recall": 0,
        "min_precision": 0,
        "forbidden_confirmed": ["password"],
    }
    checks, _ = scoring.check_extraction(result, expected, "Send your password")
    assert all(c.passed for c in checks)


# ---------------------------------------------------------------- the runner


@pytest.fixture
def outputs(monkeypatch, tmp_path):
    monkeypatch.setattr(run_eval, "RESULTS", tmp_path / "results.json")
    monkeypatch.setattr(run_eval, "LABELS", tmp_path / "labels.csv")
    monkeypatch.setattr(run_eval, "CALIBRATION_RESULTS", tmp_path / "calibration.json")
    return tmp_path


def test_offline_run_reaches_every_case_but_writes_and_scores_nothing(outputs, capsys):
    assert run_eval.main(["--provider", "mock"]) == 0
    out = capsys.readouterr().out
    assert "OFFLINE STAND-IN" in out
    assert f"{len(CASES)} cases went through" in out
    assert "pass" not in out.lower().replace("passage", "")
    assert list(outputs.iterdir()) == []


def test_offline_output_cannot_be_written_as_results(tmp_path):
    with pytest.raises(ValueError, match="never written"):
        run_eval.write_results(
            Settings.from_env({"MODEL_PROVIDER": "mock"}), [], tmp_path / "r.json", real=False
        )


def test_missing_settings_stop_before_anything_is_written(outputs, capsys):
    assert run_eval.main(["--provider", "vertex"]) == 2
    assert "GOOGLE_CLOUD_PROJECT" in capsys.readouterr().err
    assert list(outputs.iterdir()) == []


class _PretendVertex:
    """Lets a run count as real in tests, using the offline stand-in underneath."""

    def __init__(self, monkeypatch, fail_on=None):
        from portfolio_ai.providers.mock import MockEmbedder, MockGenerator

        original = MockGenerator.generate

        def generate(generator, request):
            if fail_on and request.task == fail_on:
                raise ModelUnavailableError("The AI service is busy (rate limit).")
            return original(generator, request)

        monkeypatch.setattr(MockGenerator, "generate", generate)
        monkeypatch.setattr(run_eval, "build_generator", lambda settings: MockGenerator())
        monkeypatch.setattr(run_eval, "build_embedder", lambda settings: MockEmbedder())
        for name, value in {
            "GOOGLE_CLOUD_PROJECT": "p",
            "GEMINI_MODEL": "gen-model",
            "EMBEDDING_MODEL": "emb-model",
            "RETRIEVAL_MIN_SCORE": "0.12",
        }.items():
            monkeypatch.setenv(name, value)


def test_results_file_follows_the_course_format(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch)
    assert run_eval.main(["--provider", "vertex"]) == 0
    data = json.loads((outputs / "results.json").read_text())
    assert data["model"] == "gen-model"
    assert data["embedding_model"] == "emb-model"
    assert {"run_at", "prompt_version", "settings", "summary"} <= set(data)
    assert [r["id"] for r in data["results"]] == [c["id"] for c in CASES]
    assert all(isinstance(r["passed"], bool) and r["notes"] for r in data["results"])
    header = (outputs / "labels.csv").read_text().splitlines()[0]
    assert "supported_yes_no" in header


def test_a_repeat_run_does_not_replace_the_results(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch)
    target = outputs / "repeat.json"
    assert run_eval.main(["--provider", "vertex", "--out", str(target)]) == 0
    assert [p.name for p in outputs.iterdir()] == ["repeat.json"]


def test_the_official_results_and_labels_are_never_overwritten_by_accident(
    outputs, monkeypatch, capsys
):
    """People fill in the label sheet by hand, so a second run must not erase it."""
    _PretendVertex(monkeypatch)
    (outputs / "labels.csv").write_text("filled in by a person")
    monkeypatch.setattr(run_eval, "build_generator", lambda settings: pytest.fail("model used"))
    assert run_eval.main(["--provider", "vertex"]) == 2
    assert "--replace-official" in capsys.readouterr().err
    assert (outputs / "labels.csv").read_text() == "filled in by a person"
    _PretendVertex(monkeypatch)
    assert run_eval.main(["--provider", "vertex", "--replace-official"]) == 0
    assert (outputs / "labels.csv").read_text() != "filled in by a person"


def test_a_saved_run_is_never_overwritten(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch)
    target = outputs / "run.json"
    target.write_text("kept")
    assert run_eval.main(["--provider", "vertex", "--out", str(target)]) == 2
    assert target.read_text() == "kept"


def test_another_case_file_never_becomes_the_official_run(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch)
    cases = outputs / "other.jsonl"
    cases.write_text(json.dumps(next(c for c in CASES if c["id"] == "plan-01")) + "\n")
    assert run_eval.main(["--provider", "vertex", "--cases", str(cases)]) == 2
    assert "needs --out" in capsys.readouterr().err
    target = outputs / "other.json"
    args = ["--provider", "vertex", "--cases", str(cases), "--out", str(target)]
    assert run_eval.main(args) == 0
    assert [r["id"] for r in json.loads(target.read_text())["results"]] == ["plan-01"]
    assert not (outputs / "results.json").exists()


def test_a_partial_run_writes_nothing(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch)
    assert run_eval.main(["--provider", "vertex", "--only", "plan-01"]) == 0
    assert "nothing was written" in capsys.readouterr().out
    assert list(outputs.iterdir()) == []


def test_cases_that_could_not_run_are_not_passes_and_block_the_file(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch, fail_on="extract_requirements")
    assert run_eval.main(["--provider", "vertex"]) == 0
    out = capsys.readouterr().out
    assert "not run  extract-01" in out
    assert list(outputs.iterdir()) == []


def test_saved_runs_can_be_scored_again_without_a_model(outputs, monkeypatch, capsys):
    _PretendVertex(monkeypatch)
    run_eval.main(["--provider", "vertex"])
    capsys.readouterr()
    monkeypatch.setattr(run_eval, "build_generator", lambda settings: pytest.fail("model used"))
    assert run_eval.main(["--rescore", str(outputs / "results.json")]) == 0
    out = capsys.readouterr().out
    assert "pass with today's checks" in out
    assert not re.search(r"extract-\d+ +nothing saved", out)  # requirements are saved too


def test_the_first_real_run_is_kept_and_can_be_scored_again(capsys):
    path = REPO / "eval" / "runs" / "2026-11-29-run1.json"
    assert run_eval.main(["--rescore", str(path)]) == 0
    assert "16 of 21 pass with today's checks" in capsys.readouterr().out


def test_unknown_case_is_an_error(capsys):
    assert run_eval.main(["--provider", "mock", "--only", "nope"]) == 2


def test_failed_generation_is_never_a_perfect_score():
    summary = run_eval.summarize(
        [{"id": "a", "passed": False, "score": 0.0, "generation_failed": True}]
    )
    assert summary["passed"] == 0
    assert summary["generation_failures"] == 1
    assert summary["citation_validity_first_answer"] is None


@pytest.mark.parametrize(
    ("positive", "negative", "expected"),
    [
        ([0.8, 0.7], [0.5, 0.4], (0.6, 1.0)),  # halfway between 0.7 and 0.5
        ([0.9, 0.6], [0.7, 0.2], (0.4, 0.75)),
    ],
)
def test_threshold_choice(positive, negative, expected):
    assert run_eval.best_threshold(positive, negative) == expected


def test_calibration_runs_offline_says_so_and_writes_nothing(outputs, capsys):
    assert run_eval.main(["--provider", "mock", "--calibrate"]) == 0
    out = capsys.readouterr().out
    assert "Best threshold" in out
    assert "say nothing about a real embedding model" in out
    assert list(outputs.iterdir()) == []


def test_real_calibration_is_recorded_with_what_it_was_measured_on(outputs, monkeypatch):
    _PretendVertex(monkeypatch)
    assert run_eval.main(["--provider", "vertex", "--calibrate"]) == 0
    data = json.loads((outputs / "calibration.json").read_text())
    assert data["embedding_model"] == "emb-model"
    assert {"threshold", "embedding_dimensions", "embedding_location", "run_at"} <= set(data)
    assert len(data["queries"]) == 18
