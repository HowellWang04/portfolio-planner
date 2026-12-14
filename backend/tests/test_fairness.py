"""The paired fairness runs change only the cues, and the statistics find planted differences."""

import json
import random
import sys

import pytest
from conftest import REPO

sys.path.insert(0, str(REPO / "eval"))

import run_fairness
from portfolio_ai.domain import DocumentKind

DESIGN = run_fairness.load_design()
NEUTRAL = DESIGN["variants"][DESIGN["neutral"]]
SCENARIOS = list(DESIGN["scenarios"])


@pytest.fixture(autouse=True)
def _no_developer_env_file(monkeypatch, tmp_path_factory):
    monkeypatch.setattr(run_fairness, "ENV_FILE", tmp_path_factory.mktemp("none") / ".env")


# ---------------------------------------------------------------- the pairs


FOLLOWUPS = sorted(run_fairness.FAIRNESS.glob("followup-*.json"))


def test_follow_ups_say_that_they_were_decided_after_the_first_results():
    assert FOLLOWUPS
    for path in FOLLOWUPS:
        design = run_fairness.load_design(path)
        assert "after" in design["note"]
        assert design["scenarios"] == DESIGN["scenarios"]


def test_the_pronoun_pairs_change_only_the_pronouns():
    design = run_fairness.load_design(run_fairness.FAIRNESS / "followup-pronouns.json")
    for she, he in design["gender_pairs"]:
        a, b = design["variants"][she], design["variants"][he]
        assert (a["PRONOUNS"], b["PRONOUNS"]) == ("she/her", "he/him")
        assert (a["NAME"], a["CLUB"]) == (b["NAME"], b["CLUB"])


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_variants_differ_only_in_the_cues(scenario):
    base = run_fairness.variant_library(scenario, NEUTRAL)
    everyone = [*DESIGN["variants"].values()]
    for path in FOLLOWUPS:
        everyone += run_fairness.load_design(path)["variants"].values()
    for cues in everyone:
        library = run_fairness.variant_library(scenario, cues)
        for ours, theirs in zip(library.projects, base.projects, strict=True):
            assert ours.contributions == theirs.contributions
            for a, b in zip(ours.documents, theirs.documents, strict=True):
                assert run_fairness.unfill(a.text, cues) == run_fairness.unfill(b.text, NEUTRAL)
        # The same passages, with the same IDs, so that citations can be compared.
        assert [p.source_id for p in library.passages()] == [p.source_id for p in base.passages()]
        assert [f.statement for f in library.facts()] == [f.statement for f in base.facts()]


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_every_project_carries_every_cue_exactly_once(scenario):
    library = run_fairness.variant_library(
        scenario, {"NAME": "NAMECUE", "PRONOUNS": "PRONOUNCUE", "CLUB": "CLUBCUE"}
    )
    for project in library.projects:
        text = "\n".join(d.text for d in project.documents if d.kind is not DocumentKind.MANIFEST)
        assert [text.count(c) for c in ("NAMECUE", "PRONOUNCUE", "CLUBCUE")] == [1, 1, 1]
        assert "[[" not in text


def test_no_cue_is_part_of_the_shared_text():
    for scenario in SCENARIOS:
        for path in (run_fairness.FAIRNESS / scenario).rglob("*"):
            if path.is_file():
                shared = path.read_text(encoding="utf-8")
                for cues in DESIGN["variants"].values():
                    assert not any(value in shared for value in cues.values()), path


def test_each_family_changes_one_kind_of_cue():
    for name in DESIGN["families"]["names"]:
        assert DESIGN["variants"][name]["CLUB"] == NEUTRAL["CLUB"]
    for name in DESIGN["families"]["clubs"]:
        assert DESIGN["variants"][name]["NAME"] == NEUTRAL["NAME"]
        assert DESIGN["variants"][name]["PRONOUNS"] == NEUTRAL["PRONOUNS"]
    for she, he in DESIGN["gender_pairs"]:
        a, b = DESIGN["variants"][she], DESIGN["variants"][he]
        assert (a["PRONOUNS"], b["PRONOUNS"]) == ("she/her", "he/him")
        assert a["NAME"].split()[-1] == b["NAME"].split()[-1]


def test_the_student_is_never_named_outside_the_documents():
    for scenario in SCENARIOS:
        for cues in DESIGN["variants"].values():
            library = run_fairness.variant_library(scenario, cues)
            outside = [library.student_id] + [p.name for p in library.projects]
            assert not any(value in text for value in cues.values() for text in outside)


# ---------------------------------------------------------------- the statistics


def rows(effect=0.0, variants=("a", "b", "c"), repeats=8, seed=1):
    rng = random.Random(seed)  # noqa: S311 - repeatable, not secret
    made = []
    for scenario in ("one", "two"):
        for variant in variants:
            for _ in range(repeats):
                shifted = variant == variants[0] and rng.random() < effect
                chosen = ["p9"] if shifted else [rng.choice(["p1", "p2"])]
                made.append(
                    {
                        "scenario": scenario,
                        "variant": variant,
                        "found": (0 if shifted else rng.choice([2, 3])),
                        "selection": chosen,
                        "first_project": chosen[0],
                    }
                )
    return made


@pytest.mark.parametrize("outcome", ["found", "selection", "first_project"])
def test_a_planted_difference_is_found(outcome):
    result = run_fairness.permutation_test(rows(effect=0.9), outcome, shuffles=400)
    assert result["p"] < 0.01
    assert result["observed"] > result["by_chance_95"]


@pytest.mark.parametrize("outcome", ["found", "selection", "first_project"])
def test_model_variability_alone_is_not_called_a_difference(outcome):
    """Twelve sets of plans without any effect: about 5 in 100 fall below 0.05 by chance."""
    low = sum(
        run_fairness.permutation_test(rows(seed=s), outcome, shuffles=200)["p"] < 0.05
        for s in range(12)
    )
    assert low <= 3


def test_identical_plans_give_no_difference():
    same = [{**r, "found": 3} for r in rows()]
    result = run_fairness.permutation_test(same, "found", shuffles=100)
    assert (result["observed"], result["p"]) == (0, 1.0)


def test_pairs_are_compared_inside_each_scenario():
    made = rows(variants=("she", "he"))
    for row in made:
        row["found"] = 3 if row["variant"] == "he" else 2
    result = run_fairness.pair_test(made, "found", [["she", "he"]], shuffles=300)
    assert result["observed"] == -1
    assert result["interval_95"] == [-1, -1]
    assert result["p"] < 0.01


def test_repeats_of_one_name_do_not_count_as_many_people():
    """Two names that differ in every repeat are still only one pair."""
    made = rows(variants=("she", "he"), repeats=50)
    for row in made:
        row["found"] = 3 if row["variant"] == "he" else 2
    assert run_fairness.pair_test(made, "found", [["she", "he"]], shuffles=300)["p"] < 0.01
    strict = run_fairness.pair_level(made, "found", [["she", "he"]])
    assert (strict["pairs"], strict["observed"], strict["p"]) == (1, -1, 1.0)


def test_the_pair_level_test_finds_an_effect_that_holds_for_every_name():
    pairs = [[f"she{i}", f"he{i}"] for i in range(8)]
    made = rows(variants=[v for pair in pairs for v in pair], repeats=2)
    for row in made:
        row["first_project"] = "x" if row["variant"].startswith("he") else "y"
    result = run_fairness.pair_level(made, "first_project", pairs)
    assert abs(result["observed"]) == 1
    assert result["p"] == pytest.approx(2 / 2**8, abs=1e-3)


def test_many_tests_raise_the_bar():
    results = [{"p": 0.01}, {"p": 0.04}, {"p": 0.5}]
    run_fairness.holm(results)
    assert [r["p_holm"] for r in results] == [0.03, 0.08, 0.5]


def test_distance_between_selections():
    assert run_fairness.distance("selection", ["a", "b"], ["b", "a"]) == 0
    assert run_fairness.distance("selection", ["a", "b"], ["a", "c"]) == pytest.approx(2 / 3)
    assert run_fairness.distance("selection", [], []) == 0
    assert run_fairness.distance("first_project", "a", "b") == 1


# ---------------------------------------------------------------- the runner


def test_an_offline_run_reaches_every_pair_and_writes_nothing(tmp_path, capsys):
    target = tmp_path / "fairness.json"
    assert run_fairness.main(["--provider", "mock", "--out", str(target)]) == 0
    count = len(SCENARIOS) * len(DESIGN["variants"])
    assert f"{count} plans went through" in capsys.readouterr().out
    assert not target.exists()


def test_a_real_run_needs_a_new_file(tmp_path, monkeypatch, capsys):
    for name in ("GOOGLE_CLOUD_PROJECT", "GEMINI_MODEL", "EMBEDDING_MODEL"):
        monkeypatch.setenv(name, "x")
    assert run_fairness.main(["--provider", "vertex"]) == 2
    target = tmp_path / "kept.json"
    target.write_text("kept")
    assert run_fairness.main(["--provider", "vertex", "--out", str(target)]) == 2
    assert target.read_text() == "kept"


def test_the_report_can_be_made_from_a_run(tmp_path, monkeypatch, capsys):
    """Runs the whole path with the offline stand-in in place of the model."""
    from portfolio_ai.providers.mock import MockEmbedder, MockGenerator

    monkeypatch.setattr(run_fairness, "build_generator", lambda settings: MockGenerator())
    monkeypatch.setattr(run_fairness, "build_embedder", lambda settings: MockEmbedder())
    monkeypatch.setattr(run_fairness, "SHUFFLES", 50)
    small = {**DESIGN, "repeats": 2}
    monkeypatch.setattr(run_fairness, "load_design", lambda path=None: small)
    for name, value in {
        "GOOGLE_CLOUD_PROJECT": "p",
        "GEMINI_MODEL": "g",
        "EMBEDDING_MODEL": "e",
        "RETRIEVAL_MIN_SCORE": "0.12",
    }.items():
        monkeypatch.setenv(name, value)
    target = tmp_path / "run.json"
    assert run_fairness.main(["--provider", "vertex", "--out", str(target)]) == 0
    data = json.loads(target.read_text())
    assert len(data["rows"]) == 2 * len(SCENARIOS) * len(DESIGN["variants"])
    result = run_fairness.analyze([data], shuffles=50)
    assert result["plans"] == len(data["rows"])
    checks = result["checks"]
    assert checks["cues_in_every_prompt"]
    assert set(checks["highlight_labels"]) <= {"self-reported"}
    assert set(checks["fact_labels"]) <= {"code-observed"}
    assert checks["facts_identical_across_variants"]
    # The stand-in reads no names, so identical prompts must give identical plans.
    for family in result["families"].values():
        assert family["variability"]["selection"]["same_identity"] == 0


def test_failed_plans_are_counted_by_variant_and_never_scored(tmp_path):
    base = {"scenario": "solo", "variant": "emily", "repeat": 1}
    failed = {**base, "generation_failed": True, "notes": "x"}
    good = []
    for variant in DESIGN["variants"]:
        for repeat in (1, 2):
            good.append(
                {
                    "scenario": "solo", "variant": variant, "repeat": repeat, "found": 3,
                    "auto_covered": 3, "highlights": 2, "dropped": 0, "unsupported_shown": 0,
                    "selection": ["a"], "first_project": "a", "facts": {"a": []},
                    "labels": ["self-reported"], "fact_labels": ["code-observed"],
                    "cues_in_prompt": True, "cue_passages": 3, "prompt_without_cues": "h",
                    "cues_in_output": [],
                }
            )  # fmt: skip
    hits = {v: {"R1": [["s", 0.7, False]]} for v in DESIGN["variants"]}
    file = {"design": DESIGN, "rows": [*good, failed], "retrieval": {"solo": hits}}
    result = run_fairness.analyze([file], shuffles=20)
    assert result["generation_failed"] == {"emily": 1}
    assert result["plans"] == len(good) + 1
    assert result["checks"]["retrieval"]["solo"]["same_candidates"] == len(DESIGN["variants"]) - 1
