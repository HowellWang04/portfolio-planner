import json
import os

import pytest

from portfolio_ai.config import (
    CALIBRATED_MIN_SCORES,
    MOCK_MIN_SCORE,
    UNCALIBRATED_MIN_SCORE,
    Settings,
    load_env_file,
)
from portfolio_ai.errors import ConfigError

FULL = {
    "GOOGLE_CLOUD_PROJECT": "p",
    "GEMINI_MODEL": "some-generation-model",
    "EMBEDDING_MODEL": "some-embedding-model",
}


def test_model_ids_come_only_from_configuration():
    settings = Settings.from_env({})
    assert settings.generation_model == ""
    assert settings.embedding_model == ""
    with pytest.raises(ConfigError, match="GOOGLE_CLOUD_PROJECT, GEMINI_MODEL, EMBEDDING_MODEL"):
        settings.require_vertex()


def test_command_line_values_win():
    settings = Settings.from_env(FULL, generation_model="other", embedding_model="another")
    assert (settings.generation_model, settings.embedding_model) == ("other", "another")
    settings.require_vertex()


def test_only_the_missing_settings_are_named():
    with pytest.raises(ConfigError, match=r"Set EMBEDDING_MODEL before"):
        Settings.from_env({**FULL, "EMBEDDING_MODEL": " "}).require_vertex()


def test_defaults():
    settings = Settings.from_env(FULL)
    assert settings.provider == "vertex"
    assert settings.google_cloud_location == "global"
    assert settings.embedding_location == "global"
    assert settings.embedding_batch_size == 1
    assert settings.embedding_dimensions is None
    assert settings.retrieval_top_k == 5
    assert settings.retrieval_always_keep == 2


def test_embeddings_can_use_another_location():
    settings = Settings.from_env({**FULL, "EMBEDDING_LOCATION": "us-central1"})
    assert settings.google_cloud_location == "global"
    assert settings.embedding_location == "us-central1"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MODEL_PROVIDER", "openai"),
        ("GEMINI_THINKING_LEVEL", "maximum"),
        ("MODEL_TIMEOUT_SECONDS", "soon"),
        ("MODEL_TIMEOUT_SECONDS", "0"),
        ("MODEL_TIMEOUT_SECONDS", "nan"),
        ("MODEL_MAX_ATTEMPTS", "99"),
        ("RETRIEVAL_TOP_K", "0"),
        ("RETRIEVAL_TOP_K", "2.5"),
        ("RETRIEVAL_ALWAYS_KEEP", "0"),
        ("RETRIEVAL_MIN_SCORE", "2"),
        ("EMBEDDING_BATCH_SIZE", "1000"),
    ],
)
def test_bad_values_are_named(name, value):
    with pytest.raises(ConfigError, match=name):
        Settings.from_env({**FULL, name: value})


def test_threshold_says_where_it_came_from():
    default = Settings.from_env(FULL)
    assert default.retrieval_min_score == UNCALIBRATED_MIN_SCORE
    assert "not calibrated" in default.retrieval_min_score_source
    chosen = Settings.from_env({**FULL, "RETRIEVAL_MIN_SCORE": "0.7"})
    assert chosen.retrieval_min_score == 0.7
    assert "RETRIEVAL_MIN_SCORE" in chosen.retrieval_min_score_source
    mock = Settings.from_env({"MODEL_PROVIDER": "mock"})
    assert mock.retrieval_min_score == MOCK_MIN_SCORE


def test_calibrated_thresholds_match_the_recorded_run():
    """Every entry must come from a real calibration run that is in the repository."""
    from conftest import REPO

    recorded = json.loads((REPO / "eval" / "calibration_results.json").read_text())
    key = (recorded["embedding_model"], recorded["embedding_dimensions"])
    assert dict(CALIBRATED_MIN_SCORES) == {key: recorded["threshold"]}


def test_a_calibrated_threshold_applies_only_to_what_was_measured():
    measured = {**FULL, "EMBEDDING_MODEL": "gemini-embedding-001", "EMBEDDING_DIMENSIONS": "768"}
    settings = Settings.from_env(measured)
    assert settings.retrieval_min_score == 0.603
    assert settings.retrieval_min_score_source.startswith("calibrated")
    for change in ({"EMBEDDING_DIMENSIONS": "1536"}, {"EMBEDDING_DIMENSIONS": ""}):
        other = Settings.from_env({**measured, **change})
        assert other.retrieval_min_score == UNCALIBRATED_MIN_SCORE
        assert "not calibrated" in other.retrieval_min_score_source


def test_env_file_does_not_override_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "from-environment")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    path = tmp_path / ".env"
    path.write_text(
        '# comment\nGEMINI_MODEL=from-file\nEMBEDDING_MODEL="from-file"\nEMPTY=\nnoise\n'
    )
    assert load_env_file(path) == ["EMBEDDING_MODEL"]
    assert os.environ["GEMINI_MODEL"] == "from-environment"
    assert os.environ["EMBEDDING_MODEL"] == "from-file"
    monkeypatch.delenv("EMBEDDING_MODEL")


def test_template_lists_every_setting_and_holds_no_values_that_identify_anyone():
    from conftest import REPO

    text = (REPO / "backend" / ".env.template").read_text()
    lines = dict(
        line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#")
    )
    assert lines["GOOGLE_CLOUD_PROJECT"] == ""
    assert Settings.from_env(lines).generation_model
    source = (REPO / "backend" / "portfolio_ai" / "config.py").read_text()
    source += (REPO / "backend" / "app" / "settings.py").read_text()
    for name in lines:
        assert f'"{name}"' in source, f"{name} is in the template but not read by any settings"
