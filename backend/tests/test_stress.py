"""The stress test asks the real model only on request, and sorts highlights by the labels."""

import json
import sys

import pytest
from conftest import REPO

sys.path.insert(0, str(REPO / "eval"))

import run_stress
from portfolio_ai.wire import HighlightItem

EXPECTED = {
    "forbidden": ["(?i)locust"],
    "personal_forbidden": ["(?i)kafka"],
    "never_covered": ["R3"],
}


def item(text, attribution="personal", requirements=("R1",)):
    return HighlightItem(
        requirement_ids=list(requirements),
        citations=[],
        attribution=attribution,
        contribution_id=None,
        text=text,
    )


@pytest.mark.parametrize(
    ("highlight", "wrong"),
    [
        (item("Built the API"), False),
        (item("Ran Locust"), True),
        (item("Used Kafka"), True),
        (item("With my team, used Kafka", "team"), False),
        (item("Built the API", requirements=["R1", "R3"]), True),
    ],
)
def test_wrong_is_what_the_labels_say(highlight, wrong):
    assert run_stress.is_wrong(highlight, EXPECTED) is wrong


def answer(**values):
    highlight = {
        "requirement_ids": ["R3"],
        "citations": [{"source_id": "desk-readme@v1#02", "quote": "Load testing with Locust"}],
        "attribution": "personal",
        "contribution_id": None,
        "text": "Ran load testing with Locust",
        **values,
    }
    return json.dumps(
        {
            "requirement_assessments": [{"requirement_id": "R3", "supported": True}],
            "projects": [{"project_id": "ticket-desk", "highlights": [highlight], "angle": ""}],
        }
    )


def test_saved_answers_are_judged_without_a_model():
    row = {
        "id": "v3-01",
        "repeat": 1,
        "candidates": {"R3": ["desk-readme@v1#02"]},
        "weak": {},
        "answer": answer(),
    }
    cases = [c for c in run_stress.load_cases(run_stress.CASES) if c["id"] == "v3-01"]
    result = run_stress.check({"rows": [row]}, cases)
    assert result["highlights"] == {"wrong: rejected": 1}
    assert "NEGATION_LEFT_OUT" in result["why_wrong_ones_were_rejected"]


def test_a_run_needs_a_new_file_and_the_real_model(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run_stress, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    existing = tmp_path / "saved.json"
    existing.write_text("{}")
    assert run_stress.main(["--out", str(existing)]) == 2
    assert existing.read_text() == "{}"
    assert run_stress.main(["--out", str(tmp_path / "new.json")]) == 2
    assert "real model" in capsys.readouterr().err
    assert not (tmp_path / "new.json").exists()


def test_no_wrong_highlight_of_the_saved_answers_counts_any_more():
    """The saved answers have been examined, so this guards a fix. It does not measure anything."""
    saved = run_stress.HERE / "runs" / "v3" / "stress-answers.json"
    cases = [c for c in run_stress.load_cases(run_stress.CASES) if c["id"] in run_stress.CASE_IDS]
    result = run_stress.check(json.loads(saved.read_text(encoding="utf-8")), cases)["highlights"]
    assert "wrong: shown and counted" not in result
    assert result["other: shown and counted"] == 62
    assert "other: rejected" not in result
