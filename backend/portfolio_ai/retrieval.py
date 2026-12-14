"""Find candidate passages for each confirmed requirement, inside one student's own projects.

Access is decided before ranking: passages outside the scope are never compared, so their
content cannot affect what is returned. A score only makes a passage a candidate, and a low score
never hides the best passages: it marks them as weak matches.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from .domain import (
    EvidenceReport,
    ObservedFact,
    Passage,
    Requirement,
    RequirementEvidence,
    RequirementStatus,
    RetrievedPassage,
)
from .errors import AccessDeniedError, InputError
from .facts import related_facts
from .providers.base import Embedder
from .textchecks import unmentioned_names


@dataclass(frozen=True, slots=True)
class RetrievalScope:
    """The student and projects one request may read. There is no scope for "everything"."""

    student_id: str
    project_ids: frozenset[str]

    def __post_init__(self) -> None:
        if not self.student_id or not self.project_ids:
            raise InputError("Choose at least one project.")

    def allows(self, passage: Passage) -> bool:
        return passage.student_id == self.student_id and passage.project_id in self.project_ids


def authorize_scope(
    *, session_student_id: str, requested_project_ids: Iterable[str], owners: Mapping[str, str]
) -> RetrievalScope:
    """Build a scope from the signed-in student, never from a student ID in the request.

    A project that is unknown and one that belongs to someone else give the same message, so
    the answer does not reveal which project IDs exist.
    """
    requested = frozenset(requested_project_ids)
    if any(owners.get(project_id) != session_student_id for project_id in requested):
        raise AccessDeniedError("You do not have access to one of these projects.")
    return RetrievalScope(session_student_id, requested)


class PassageIndex(Protocol):
    """Implemented in memory here. A Chroma version must apply the scope in its `where` filter.

    An index returns the best matches in the scope. It does not apply a threshold.
    """

    def search(
        self, vector: Sequence[float], scope: RetrievalScope, *, top_k: int
    ) -> list[RetrievedPassage]: ...


class InMemoryPassageIndex:
    """Exact cosine search. Small, deterministic, and enough for a demo-sized library."""

    def __init__(self) -> None:
        self._entries: list[tuple[Passage, list[float]]] = []
        self._dimensions: int | None = None

    def add(self, passages: Sequence[Passage], vectors: Sequence[Sequence[float]]) -> None:
        for passage, vector in zip(passages, vectors, strict=True):
            self._entries.append((passage, self._unit(vector)))

    def search(
        self, vector: Sequence[float], scope: RetrievalScope, *, top_k: int
    ) -> list[RetrievedPassage]:
        allowed = [(p, v) for p, v in self._entries if scope.allows(p)]
        if not allowed:
            return []
        query = self._unit(vector)
        scored = [
            RetrievedPassage(
                passage=p, score=round(sum(a * b for a, b in zip(query, v, strict=True)), 4)
            )
            for p, v in allowed
        ]
        scored.sort(key=lambda hit: (-hit.score, hit.passage.source_id))
        return scored[:top_k]

    def _unit(self, vector: Sequence[float]) -> list[float]:
        # Shortened Gemini embeddings are not normalized, so always normalize here.
        if self._dimensions is None:
            self._dimensions = len(vector)
        if len(vector) != self._dimensions:
            raise InputError(
                "Passages and requirements were embedded with different models. Index again.",
                detail=f"expected {self._dimensions} dimensions, got {len(vector)}",
            )
        length = math.sqrt(sum(x * x for x in vector))
        return [x / length for x in vector] if length else list(vector)


def embedding_text(passage: Passage, project_name: str) -> str:
    """Add the heading for context. Only `passage.text` is ever shown or quoted."""
    return f"{project_name}: {passage.section or passage.path}\n\n{passage.text}"


def build_index(
    passages: Sequence[Passage], project_names: Mapping[str, str], embedder: Embedder
) -> InMemoryPassageIndex:
    index = InMemoryPassageIndex()
    texts = [embedding_text(p, project_names.get(p.project_id, "")) for p in passages]
    if texts:
        index.add(passages, embedder.embed_documents(texts))
    return index


def retrieve_evidence(
    requirements: Sequence[Requirement],
    *,
    index: PassageIndex,
    scope: RetrievalScope,
    embedder: Embedder,
    facts: Iterable[ObservedFact] = (),
    top_k: int,
    always_keep: int,
    min_score: float,
    min_score_source: str,
) -> EvidenceReport:
    """Candidates for every confirmed requirement.

    The best `always_keep` passages are candidates whatever their score, so that a threshold alone
    cannot turn a requirement into a gap. More are added only from `min_score` upwards.
    """
    confirmed = [r for r in requirements if r.status is RequirementStatus.CONFIRMED]
    visible_facts = [
        f for f in facts if f.student_id == scope.student_id and f.project_id in scope.project_ids
    ]
    vectors = embedder.embed_queries([r.text for r in confirmed]) if confirmed else []
    items: list[RequirementEvidence] = []
    for requirement, vector in zip(confirmed, vectors, strict=True):
        hits = index.search(vector, scope, top_k=top_k)
        if not all(scope.allows(hit.passage) for hit in hits):
            # A second check, in case an index implementation filters incorrectly.
            raise AccessDeniedError(
                "Search returned material outside this request, so it was stopped.",
                detail="index returned a passage outside the scope",
            )
        hits = _candidates(hits, always_keep=min(always_keep, top_k), min_score=min_score)
        found = "\n".join(hit.passage.text for hit in hits)
        items.append(
            RequirementEvidence(
                requirement=requirement,
                passages=tuple(hits),
                related_facts=tuple(related_facts(requirement, visible_facts)),
                unmentioned=tuple(unmentioned_names(requirement.text, found)) if hits else (),
            )
        )
    return EvidenceReport(
        items=tuple(items),
        top_k=top_k,
        always_keep=min(always_keep, top_k),
        min_score=min_score,
        min_score_source=min_score_source,
        embedding_model=embedder.model_id,
        real_model=embedder.real_model,
    )


def _candidates(
    hits: Sequence[RetrievedPassage], *, always_keep: int, min_score: float
) -> list[RetrievedPassage]:
    ranked = sorted(hits, key=lambda hit: (-hit.score, hit.passage.source_id))
    return [
        hit.model_copy(update={"weak": hit.score < min_score})
        for position, hit in enumerate(ranked)
        # Zero means nothing in common at all, such as no shared word offline.
        if hit.score > 0 and (position < always_keep or hit.score >= min_score)
    ]
