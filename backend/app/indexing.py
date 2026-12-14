"""Preparing a stored document for search: split it, embed the passages, put them in the index.

An uploaded file is prepared by the worker (worker.py), not by the request that stored it,
because a long report is up to 200 passages and Vertex AI embeds one text per request. Its
status says how far it is: `indexing`, then `used`, or `failed` with a sentence for the
student. A statement is short, so the backend prepares it before its request is answered and
it never waits.

The passages of a document are in the index only while its newest version is `used`.
"""

from __future__ import annotations

import logging
import threading

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from portfolio_ai.chunking import split_document
from portfolio_ai.config import Settings
from portfolio_ai.domain import DocumentKind, SourceDocument
from portfolio_ai.providers import Embedder, build_embedder
from portfolio_ai.retrieval import embedding_text

from .index import PassageStore
from .models import DocumentVersion, Project

logger = logging.getLogger(__name__)

FAILED = "This file was saved, but it could not be prepared for search. Upload it again to retry."


def source_document(row: DocumentVersion, student_id: str) -> SourceDocument:
    """A stored version as the pipeline's type."""
    if row.kind is None:
        raise ValueError(f"{row.path} was left out, so it has no text to use")
    return SourceDocument(
        document_id=row.document_id,
        student_id=student_id,
        project_id=row.project_id,
        kind=DocumentKind(row.kind),
        path=row.path,
        version=row.version,
        text=row.text,
    )


def _is_newest(db: Session, row: DocumentVersion) -> bool:
    newest = db.scalar(
        select(func.max(DocumentVersion.version)).where(
            DocumentVersion.document_id == row.document_id
        )
    )
    return row.version == newest


class Indexer:
    def __init__(self, sessions: sessionmaker[Session], index: PassageStore, ai: Settings) -> None:
        self._sessions = sessions
        self._index = index
        self._ai = ai
        self._embedder: Embedder | None = None
        # One change to the index at a time, so that two versions of a document cannot mix.
        self._lock = threading.Lock()

    def replace(self, document: SourceDocument, project_name: str) -> None:
        """Put this version's passages in place of those of every version of the document.

        Raises a `PipelineError` when the embedding model or Chroma cannot be used.
        """
        vectors = self._vectors(document, project_name)
        with self._lock:
            self._index.remove(document.document_id)
            self._index.put(split_document(document), vectors)

    def remove(self, document_id: str) -> None:
        """Take a document out of the index. Raises a `PipelineError` when Chroma cannot be used."""
        with self._lock:
            self._index.remove(document_id)

    def run(self, row_id: int) -> None:
        """Prepare an uploaded version: the worker's job. The outcome is the row's status."""
        try:
            with self._lock, self._sessions() as db:
                row = db.get(DocumentVersion, row_id)
                if row is None or row.status != "indexing":
                    return
                if not _is_newest(db, row):  # a newer upload has taken its place
                    row.status = "used"
                    db.commit()
                    return
                project = db.get_one(Project, row.project_id)
                document, project_name = source_document(row, project.student_id), project.name
                # The version before this one is no longer evidence, whatever happens next.
                self._index.remove(document.document_id)
            vectors = self._vectors(document, project_name)
            with self._lock, self._sessions() as db:
                row = db.get_one(DocumentVersion, row_id)
                if _is_newest(db, row):
                    self._index.put(split_document(document), vectors)
                row.status = "used"
                db.commit()
        except Exception:  # whatever went wrong, the file must not stay "indexing"
            logger.exception("Document version %s could not be prepared for search", row_id)
            with self._sessions() as db:
                row = db.get(DocumentVersion, row_id)
                if row is not None and row.status == "indexing":
                    row.status, row.note = "failed", FAILED
                    db.commit()

    def _vectors(self, document: SourceDocument, project_name: str) -> list[list[float]]:
        passages = split_document(document)
        if not passages:
            return []
        if self._embedder is None:  # on first use, so the application starts without the model
            self._embedder = build_embedder(self._ai)
        return self._embedder.embed_documents(
            [embedding_text(passage, project_name) for passage in passages]
        )


def get_indexer(request: Request) -> Indexer:
    indexer: Indexer = request.app.state.indexer
    return indexer
