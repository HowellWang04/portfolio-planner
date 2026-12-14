"""What the pipeline needs from a model provider. Vertex AI and the offline stand-in both fit."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel


@dataclass(frozen=True, slots=True)
class GenerationRequest:
    task: str
    system: str
    prompt: str
    response_model: type[BaseModel]
    # A second try: what the model answered before, and what was wrong with it.
    previous_answer: str | None = None
    feedback: str | None = None
    # The structured inputs behind the prompt. Only the offline stand-in reads them.
    stand_in: Any = None


@dataclass(frozen=True, slots=True)
class GenerationResult:
    text: str
    model_version: str = ""
    truncated: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0


class TextGenerator(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def real_model(self) -> bool: ...

    def generate(self, request: GenerationRequest) -> GenerationResult: ...


class Embedder(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def real_model(self) -> bool: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]: ...


class CachedEmbedder:
    """Remembers vectors in memory so repeated runs do not pay for the same text twice."""

    def __init__(self, inner: Embedder) -> None:
        self._inner = inner
        self._cache: dict[tuple[str, str], list[float]] = {}

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    @property
    def real_model(self) -> bool:
        return self._inner.real_model

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._lookup("document", texts)

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return self._lookup("query", texts)

    def _lookup(self, kind: str, texts: Sequence[str]) -> list[list[float]]:
        missing = list(dict.fromkeys(t for t in texts if (kind, t) not in self._cache))
        if missing:
            embed = self._inner.embed_documents if kind == "document" else self._inner.embed_queries
            for text, vector in zip(missing, embed(missing), strict=True):
                self._cache[(kind, text)] = vector
        return [self._cache[(kind, t)] for t in texts]
