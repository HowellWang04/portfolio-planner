"""The passages of the students' documents, kept in Chroma for search.

Chroma runs beside the application (docker-compose.yml). A passage is stored with its vector
and with the student and the project it belongs to. A search names one student and some of
that student's projects, and Chroma compares only the passages that match both: a passage of
another student is never ranked, so it cannot come back. `retrieve_evidence()` checks the
answer again.

The index applies no score threshold. It returns the best matches inside the scope, and the
pipeline decides what they are worth (portfolio_ai/retrieval.py).
"""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Protocol

import chromadb
import httpx
from chromadb.errors import ChromaError

from portfolio_ai.config import Settings
from portfolio_ai.domain import Passage, RetrievedPassage
from portfolio_ai.errors import ModelUnavailableError
from portfolio_ai.retrieval import RetrievalScope

logger = logging.getLogger(__name__)

BATCH = 100  # passages per request. A document has at most 200.


class IndexUnavailableError(ModelUnavailableError):
    """Chroma cannot be reached or refused the request. Trying again may work."""


class PassageStore(Protocol):
    """A `PassageIndex` of the pipeline that the application can also write to."""

    def search(
        self, vector: Sequence[float], scope: RetrievalScope, *, top_k: int
    ) -> list[RetrievedPassage]: ...

    def put(self, passages: Sequence[Passage], vectors: Sequence[Sequence[float]]) -> None: ...

    def remove(self, document_id: str) -> None: ...


def collection_name(ai: Settings) -> str:
    """One collection per embedding model and vector size: other vectors cannot be compared."""
    if ai.provider == "mock":  # the offline stand-in has one size, whatever the settings say
        return "passages-offline"
    name = f"passages-{ai.embedding_model}-{ai.embedding_dimensions or 'full'}"
    return re.sub(r"[^A-Za-z0-9._-]", "-", name)


class ChromaIndex:
    def __init__(self, host: str, port: int, name: str) -> None:
        self._host = host
        self._port = port
        self._name = name
        self._collection: Any = None
        self._lock = threading.Lock()

    def search(
        self, vector: Sequence[float], scope: RetrievalScope, *, top_k: int
    ) -> list[RetrievedPassage]:
        # A scope always names a student and at least one project (RetrievalScope).
        where = {
            "$and": [
                {"student_id": {"$eq": scope.student_id}},
                {"project_id": {"$in": sorted(scope.project_ids)}},
            ]
        }
        with self._chroma() as collection:
            found = collection.query(
                query_embeddings=[list(vector)],
                n_results=top_k,
                where=where,
                include=["documents", "distances"],
            )
        hits = [
            # Chroma gives the cosine distance. The pipeline's thresholds are similarities.
            RetrievedPassage(
                passage=Passage.model_validate_json(document), score=round(1.0 - distance, 4)
            )
            for document, distance in zip(found["documents"][0], found["distances"][0], strict=True)
        ]
        hits.sort(key=lambda hit: (-hit.score, hit.passage.source_id))
        return hits

    def put(self, passages: Sequence[Passage], vectors: Sequence[Sequence[float]]) -> None:
        """Add passages, or replace the ones with the same source IDs."""
        pairs = list(zip(passages, vectors, strict=True))
        with self._chroma() as collection:
            for start in range(0, len(pairs), BATCH):
                batch = pairs[start : start + BATCH]
                collection.upsert(
                    ids=[passage.source_id for passage, _ in batch],
                    embeddings=[list(vector) for _, vector in batch],
                    # The whole passage, so that a search gives back exactly what was stored.
                    documents=[passage.model_dump_json() for passage, _ in batch],
                    metadatas=[
                        {
                            "student_id": passage.student_id,
                            "project_id": passage.project_id,
                            "document_id": passage.document_id,
                        }
                        for passage, _ in batch
                    ],
                )

    def remove(self, document_id: str) -> None:
        """Remove the passages of every version of a document."""
        with self._chroma() as collection:
            collection.delete(where={"document_id": {"$eq": document_id}})

    @contextmanager
    def _chroma(self) -> Iterator[Any]:
        """The collection. It connects on first use, so the application starts without Chroma."""
        try:
            with self._lock:
                if self._collection is None:
                    client = chromadb.HttpClient(host=self._host, port=self._port)
                    self._collection = client.get_or_create_collection(
                        self._name,
                        # The default is the squared L2 distance, which is not a similarity.
                        configuration={"hnsw": {"space": "cosine"}},
                        # Vectors always come from the pipeline's embedder, never from Chroma.
                        embedding_function=None,
                    )
                collection = self._collection
            yield collection
        except (ChromaError, httpx.HTTPError, OSError, ValueError) as error:
            self._collection = None  # connect again on the next call
            logger.warning("Chroma at %s:%s failed: %s", self._host, self._port, error)
            raise IndexUnavailableError(
                "Search is not available right now. Nothing was changed. Try again later.",
                detail=f"Chroma at {self._host}:{self._port}: {error}",
            ) from error
