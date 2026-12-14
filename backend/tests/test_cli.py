import json

import pytest
from conftest import FIXTURES


def test_offline_demo_runs_and_is_labeled(run_cli):
    code, out, err = run_cli("demo", "--provider", "mock")
    assert code == 0, err
    assert out.startswith("OFFLINE STAND-IN: no AI model was called.")
    for heading in ("REQUIREMENTS", "EVIDENCE", "PORTFOLIO PLAN", "MISSING SUPPORT", "NOTICES"):
        assert heading in out
    assert "[self-reported" in out
    assert "[code-observed]" in out
    assert "No supporting evidence retrieved" in out or "none of those projects mentions" in out


def test_demo_can_stop_early(run_cli):
    _, out, _ = run_cli("demo", "--provider", "mock", "--until", "requirements")
    assert "EVIDENCE" not in out
    _, out, _ = run_cli("demo", "--provider", "mock", "--until", "evidence")
    assert "EVIDENCE" in out
    assert "PORTFOLIO PLAN" not in out


def test_plan_can_be_written_as_json(run_cli, tmp_path):
    target = tmp_path / "plan.json"
    code, _, _ = run_cli("demo", "--provider", "mock", "--json", str(target))
    assert code == 0
    plan = json.loads(target.read_text())
    assert plan["student_id"] == "riley"
    assert plan["run"]["real_model"] is False
    first = plan["projects"][0]["highlights"][0]
    assert {"text", "citations", "evidence_label"} <= set(first)
    assert {"source_id", "quote"} <= set(first["citations"][0])


def test_student_edits_between_the_steps(run_cli, tmp_path):
    """Extract, edit the list by hand, and plan from the edited list."""
    path = tmp_path / "requirements.json"
    run_cli(
        "demo", "--provider", "mock", "--until", "requirements", "--save-requirements", str(path)
    )
    data = json.loads(path.read_text())
    data["requirements"] = data["requirements"][:1]
    data["requirements"][0]["text"] = "Build REST APIs with FastAPI"
    path.write_text(json.dumps(data))
    code, out, _ = run_cli("demo", "--provider", "mock", "--requirements", str(path))
    assert code == 0
    assert "Build REST APIs with FastAPI" in out
    assert "Kubernetes" not in out


def test_requirement_can_be_left_out(run_cli):
    _, out, _ = run_cli("demo", "--provider", "mock", "--not-applicable", "R7")
    assert "R7   not_applicable" in out


def test_other_students_are_indexed_but_never_searched(run_cli):
    _, alone, _ = run_cli("demo", "--provider", "mock")
    _, crowded, _ = run_cli("demo", "--provider", "mock", "--with-other-students")
    students = [p for p in (FIXTURES / "libraries").iterdir() if p.is_dir()]
    assert f"from {len(students)} student(s)" in crowded
    assert alone[alone.index("EVIDENCE") :] == crowded[crowded.index("EVIDENCE") :]


def test_missing_settings_explain_what_to_do(run_cli):
    code, out, err = run_cli("demo", "--provider", "vertex")
    assert code == 2
    assert "Set GOOGLE_CLOUD_PROJECT, GEMINI_MODEL, EMBEDDING_MODEL" in err
    assert "--provider mock" in err
    assert "Traceback" not in out + err


def test_missing_sign_in_explains_what_to_do(run_cli, monkeypatch):
    """Reaches the real SDK, which looks for a sign-in and finds none."""
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "not-a-real-project")
    code, out, err = run_cli(
        "demo", "--provider", "vertex", "--generation-model", "m", "--embedding-model", "e"
    )
    assert code == 2
    assert "gcloud auth application-default login" in err
    assert "Traceback" not in out + err


def test_check_models_without_a_model(run_cli):
    code, out, _ = run_cli("check-models", "--provider", "mock")
    assert code == 0
    assert "no model to check" in out


@pytest.mark.parametrize(
    "args",
    [
        ["--library", "/no/such/folder"],
        ["--posting", "/no/such/file"],
        ["--requirements", "/no/such/file"],
        ["--requirements", str(FIXTURES / "libraries" / "riley" / "library.json")],
        ["--projects", "seat-finder"],  # another student's project
        ["--max-projects", "0"],
        ["--max-highlights", "99"],
        ["--env-file", "/no/such/.env"],
    ],
)
def test_bad_arguments_are_explained(run_cli, args):
    code, out, err = run_cli("demo", "--provider", "mock", *args)
    assert code == 2
    assert err.startswith("error: ")
    assert "Traceback" not in out + err


@pytest.mark.parametrize(
    ("error", "expected"), [("ModelUnavailableError", 3), ("ModelRefusedError", 3)]
)
def test_model_failures_have_their_own_exit_code(run_cli, monkeypatch, error, expected):
    from portfolio_ai import errors
    from portfolio_ai.providers.mock import MockGenerator

    def fail(self, request):
        raise getattr(errors, error)("The AI model took too long to answer. Try again.")

    monkeypatch.setattr(MockGenerator, "generate", fail)
    code, _, err = run_cli("demo", "--provider", "mock")
    assert code == expected
    assert "took too long" in err


def test_unusable_answers_have_their_own_exit_code(run_cli, monkeypatch):
    from portfolio_ai.providers.base import GenerationResult
    from portfolio_ai.providers.mock import MockGenerator

    monkeypatch.setattr(MockGenerator, "generate", lambda self, request: GenerationResult("{}"))
    code, _, err = run_cli("demo", "--provider", "mock")
    assert code == 4
    assert "Field required" in err
