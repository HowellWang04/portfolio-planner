"""Shared test doubles. No test needs credentials or a network."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from portfolio_ai.config import Settings
from portfolio_ai.domain import PlanLimits, Project, Requirement, RequirementStatus, SourceDocument
from portfolio_ai.errors import PipelineError
from portfolio_ai.library import ProjectLibrary, load_library
from portfolio_ai.providers.base import GenerationRequest, GenerationResult

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "eval" / "fixtures"


SETTING_NAMES = [
    line.split("=", 1)[0]
    for line in (REPO / "backend" / ".env.template").read_text(encoding="utf-8").splitlines()
    if "=" in line and not line.startswith("#")
]


@pytest.fixture(autouse=True)
def _no_developer_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """No test can use a developer's sign-in, environment or .env file."""
    empty = tmp_path_factory.mktemp("empty")
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(empty / "no-such-file.json"))
    monkeypatch.chdir(empty)  # the CLI reads .env from the current folder


class ScriptedGenerator:
    """Answers with prepared text, in order. An exception in the list is raised instead."""

    model_id = "scripted-model"
    real_model = True

    def __init__(self, *answers: str | dict[str, Any] | PipelineError, truncated: bool = False):
        self._answers = list(answers)
        self._truncated = truncated
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.requests.append(request)
        answer = self._answers.pop(0)
        if isinstance(answer, PipelineError):
            raise answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return GenerationResult(
            text=text, truncated=self._truncated, input_tokens=10, output_tokens=5, duration_ms=1
        )


class ScriptedEmbedder:
    """Looks vectors up by a word in the text, so a test controls every score."""

    model_id = "scripted-embedder"
    real_model = True

    def __init__(self, rules: Sequence[tuple[str, list[float]]], default: list[float]):
        self._rules = rules
        self._default = default

    def _vector(self, text: str) -> list[float]:
        return next((v for word, v in self._rules if word in text), self._default)

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


def make_document(text: str, **changes: Any) -> SourceDocument:
    values = {
        "document_id": "doc",
        "student_id": "alex",
        "project_id": "proj",
        "kind": "readme",
        "path": "README.md",
        "text": text,
    }
    return SourceDocument(**{**values, **changes})


def make_project(*documents: SourceDocument, **changes: Any) -> Project:
    values = {
        "project_id": "proj",
        "student_id": "alex",
        "name": "Sample Project",
        "is_team": False,
        "documents": documents,
    }
    return Project(**{**values, **changes})


def make_requirement(requirement_id: str, text: str, **changes: Any) -> Requirement:
    values = {
        "requirement_id": requirement_id,
        "text": text,
        "status": RequirementStatus.CONFIRMED,
    }
    return Requirement(**{**values, **changes})


@pytest.fixture
def riley() -> ProjectLibrary:
    return load_library(FIXTURES / "libraries" / "riley")


@pytest.fixture
def jordan() -> ProjectLibrary:
    return load_library(FIXTURES / "libraries" / "jordan")


@pytest.fixture
def limits() -> PlanLimits:
    return PlanLimits(max_projects=3, max_highlights_per_project=3)


@pytest.fixture
def vertex_settings() -> Settings:
    return Settings.from_env(
        {
            "MODEL_PROVIDER": "vertex",
            "GOOGLE_CLOUD_PROJECT": "test-project",
            "GEMINI_MODEL": "gen-model-from-config",
            "EMBEDDING_MODEL": "gemini-embedding-001",
            "EMBEDDING_DIMENSIONS": "3",
            "MODEL_MAX_ATTEMPTS": "1",
        }
    )


@pytest.fixture
def mock_settings() -> Settings:
    return Settings.from_env({"MODEL_PROVIDER": "mock"})


@pytest.fixture
def run_cli(capsys: pytest.CaptureFixture[str]) -> Callable[..., tuple[int, str, str]]:
    from portfolio_ai.cli import main

    def run(*args: str) -> tuple[int, str, str]:
        code = main(list(args))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run
