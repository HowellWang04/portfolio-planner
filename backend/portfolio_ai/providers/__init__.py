"""Choose a provider from the settings. The SDK is imported only when Vertex AI is used."""

from __future__ import annotations

from ..config import Settings
from .base import CachedEmbedder, Embedder, GenerationRequest, GenerationResult, TextGenerator


def build_generator(settings: Settings) -> TextGenerator:
    if settings.provider == "mock":
        from .mock import MockGenerator

        return MockGenerator()
    from .vertex import VertexGenerator

    return VertexGenerator(settings)


def build_embedder(settings: Settings) -> Embedder:
    if settings.provider == "mock":
        from .mock import MockEmbedder

        return MockEmbedder()
    from .vertex import VertexEmbedder

    return VertexEmbedder(settings)


__all__ = [
    "CachedEmbedder",
    "Embedder",
    "GenerationRequest",
    "GenerationResult",
    "TextGenerator",
    "build_embedder",
    "build_generator",
]
