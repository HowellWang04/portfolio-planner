"""Settings, read from environment variables.

Model IDs have no default here on purpose: Google retires models, and a default would keep
working until the day it silently did not. `.env.template` holds the suggested values.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .errors import ConfigError

Provider = Literal["vertex", "mock"]

DEFAULT_LOCATION = "global"
THINKING_LEVELS = ("minimal", "low", "medium", "high")

# Match thresholds depend on the embedding model and on the vector size, so each entry applies to
# exactly what was measured. Add one only from a real `python eval/run_eval.py --calibrate` run,
# recorded in eval/calibration_results.json. Anything else uses the placeholder below, and every
# report says that it is not calibrated.
#
# A threshold only separates strong matches from weak ones. It never hides the best passages of a
# requirement (DEFAULT_ALWAYS_KEEP): used as a gate, it turned real evidence into false gaps.
CALIBRATED_MIN_SCORES: Mapping[tuple[str, int | None], float] = {
    # Nov 29, 2026, us-central1: 10 of 10 supported kept, 8 of 8 unrelated queries rejected.
    # Near misses (Docker for Kubernetes) score above it; other checks handle those.
    # Too neat to be a gate: two supported requirements of the first holdout scored 0.591 and
    # 0.599, and an unrelated one 0.590. See docs/evaluation.md.
    ("gemini-embedding-001", 768): 0.603,
}
UNCALIBRATED_MIN_SCORE = 0.55
MOCK_MIN_SCORE = 0.12
DEFAULT_TOP_K = 5
# Measured with 1, 2 and 3 on the examined cases (eval/runs/v2-dev): with 3, the model called more
# supported requirements unsupported, so more passages are not better.
DEFAULT_ALWAYS_KEEP = 2


@dataclass(frozen=True, slots=True)
class Settings:
    provider: Provider
    google_cloud_project: str
    google_cloud_location: str
    embedding_location: str
    generation_model: str
    embedding_model: str
    embedding_dimensions: int | None
    embedding_batch_size: int
    thinking_level: str | None
    timeout_seconds: float
    max_attempts: int
    max_output_tokens: int
    retrieval_top_k: int
    retrieval_always_keep: int
    retrieval_min_score: float
    retrieval_min_score_source: str

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        provider: str | None = None,
        generation_model: str | None = None,
        embedding_model: str | None = None,
    ) -> Settings:
        """Read settings. Keyword arguments (from the command line) win over the environment."""
        values = os.environ if env is None else env
        chosen = (provider or values.get("MODEL_PROVIDER") or "vertex").strip().lower()
        if chosen not in ("vertex", "mock"):
            raise ConfigError(f"MODEL_PROVIDER must be 'vertex' or 'mock', not '{chosen}'.")
        is_mock = chosen == "mock"

        location = _text(values, "GOOGLE_CLOUD_LOCATION") or DEFAULT_LOCATION
        gen_model = generation_model or _text(values, "GEMINI_MODEL")
        emb_model = embedding_model or _text(values, "EMBEDDING_MODEL")
        thinking = _text(values, "GEMINI_THINKING_LEVEL").lower() or None
        if thinking is not None and thinking not in THINKING_LEVELS:
            raise ConfigError(f"GEMINI_THINKING_LEVEL must be one of {', '.join(THINKING_LEVELS)}.")

        dimensions = _optional_int(values, "EMBEDDING_DIMENSIONS", 1, 4096)
        min_score, source = _min_score(values, emb_model, dimensions, is_mock=is_mock)
        return cls(
            provider="mock" if is_mock else "vertex",
            google_cloud_project=_text(values, "GOOGLE_CLOUD_PROJECT"),
            google_cloud_location=location,
            embedding_location=_text(values, "EMBEDDING_LOCATION") or location,
            generation_model=gen_model,
            embedding_model=emb_model,
            embedding_dimensions=dimensions,
            embedding_batch_size=_int(values, "EMBEDDING_BATCH_SIZE", 1, 1, 250),
            thinking_level=thinking,
            timeout_seconds=_float(values, "MODEL_TIMEOUT_SECONDS", 60.0, 1.0, 600.0),
            max_attempts=_int(values, "MODEL_MAX_ATTEMPTS", 2, 1, 5),
            max_output_tokens=_int(values, "MODEL_MAX_OUTPUT_TOKENS", 8192, 256, 65536),
            retrieval_top_k=_int(values, "RETRIEVAL_TOP_K", DEFAULT_TOP_K, 1, 10),
            retrieval_always_keep=_int(values, "RETRIEVAL_ALWAYS_KEEP", DEFAULT_ALWAYS_KEEP, 1, 10),
            retrieval_min_score=min_score,
            retrieval_min_score_source=source,
        )

    def require_vertex(self) -> None:
        """Fail early, with every missing setting named, before any model call."""
        needed = {
            "GOOGLE_CLOUD_PROJECT": self.google_cloud_project,
            "GEMINI_MODEL": self.generation_model,
            "EMBEDDING_MODEL": self.embedding_model,
        }
        missing = [name for name, value in needed.items() if not value]
        if missing:
            raise ConfigError(
                f"Set {', '.join(missing)} before calling Vertex AI (see backend/.env.template). "
                "To try the pipeline without a model, use --provider mock."
            )


def load_env_file(path: Path) -> list[str]:
    """Load KEY=VALUE lines into the environment without overriding what is already set."""
    loaded: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip().strip("\"'")
        if name and value and name not in os.environ:
            os.environ[name] = value
            loaded.append(name)
    return loaded


def _min_score(
    values: Mapping[str, str], embedding_model: str, dimensions: int | None, *, is_mock: bool
) -> tuple[float, str]:
    if _text(values, "RETRIEVAL_MIN_SCORE"):
        return _float(values, "RETRIEVAL_MIN_SCORE", 0.0, -1.0, 1.0), "set in RETRIEVAL_MIN_SCORE"
    if is_mock:
        return MOCK_MIN_SCORE, "fixed for the offline stand-in"
    calibrated = CALIBRATED_MIN_SCORES.get((embedding_model, dimensions))
    if calibrated is not None:
        return calibrated, f"calibrated for {embedding_model} at {dimensions or 'full'} dimensions"
    return UNCALIBRATED_MIN_SCORE, "default, not calibrated for this embedding model and size"


def _text(values: Mapping[str, str], name: str) -> str:
    return (values.get(name) or "").strip()


def _optional_int(values: Mapping[str, str], name: str, low: int, high: int) -> int | None:
    return _int(values, name, low, low, high) if _text(values, name) else None


def _int(values: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = _text(values, name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, not '{raw}'.") from None
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}.")
    return value


def _float(values: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    raw = _text(values, name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, not '{raw}'.") from None
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}.")
    return value
