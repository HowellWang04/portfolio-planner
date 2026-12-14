"""The pipeline the application calls. It keeps no state and stores nothing.

Typical use from a FastAPI endpoint, with the student taken from the session:

    pipeline = PortfolioPipeline.from_settings(Settings.from_env())
    extraction = pipeline.extract_requirements(posting)            # student then confirms
    index = pipeline.build_index(library.passages(), names)        # at upload time
    scope = authorize_scope(session_student_id=..., requested_project_ids=..., owners=...)
    evidence = pipeline.retrieve_evidence(confirmed, index=index, scope=scope, facts=facts)
    plan = pipeline.create_plan(projects, confirmed, evidence, facts, limits)
    revision = pipeline.propose_revision(plan, comments, library=library, locked=locked_ids)
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence

from . import editing
from .config import Settings
from .domain import (
    EvidenceReport,
    ExtractionResult,
    Highlight,
    ObservedFact,
    Passage,
    PlanLimits,
    PortfolioPlan,
    Project,
    Requirement,
    ReviewerComment,
    Revision,
)
from .extraction import extract_requirements
from .library import ProjectLibrary
from .planning import create_plan
from .providers import Embedder, TextGenerator, build_embedder, build_generator
from .retrieval import (
    InMemoryPassageIndex,
    PassageIndex,
    RetrievalScope,
    build_index,
    retrieve_evidence,
)


class PortfolioPipeline:
    def __init__(self, settings: Settings, generator: TextGenerator, embedder: Embedder) -> None:
        self.settings = settings
        self.generator = generator
        self.embedder = embedder

    @classmethod
    def from_settings(cls, settings: Settings) -> PortfolioPipeline:
        return cls(settings, build_generator(settings), build_embedder(settings))

    def extract_requirements(self, posting: str) -> ExtractionResult:
        return extract_requirements(posting, self.generator)

    def build_index(
        self, passages: Sequence[Passage], project_names: Mapping[str, str]
    ) -> InMemoryPassageIndex:
        return build_index(passages, project_names, self.embedder)

    def retrieve_evidence(
        self,
        requirements: Sequence[Requirement],
        *,
        index: PassageIndex,
        scope: RetrievalScope,
        facts: Iterable[ObservedFact] = (),
    ) -> EvidenceReport:
        return retrieve_evidence(
            requirements,
            index=index,
            scope=scope,
            embedder=self.embedder,
            facts=facts,
            top_k=self.settings.retrieval_top_k,
            always_keep=self.settings.retrieval_always_keep,
            min_score=self.settings.retrieval_min_score,
            min_score_source=self.settings.retrieval_min_score_source,
        )

    def create_plan(
        self,
        projects: Sequence[Project],
        requirements: Sequence[Requirement],
        evidence: EvidenceReport,
        *,
        scope: RetrievalScope,
        facts: Sequence[ObservedFact] = (),
        limits: PlanLimits | None = None,
        locked: Mapping[str, Sequence[Highlight]] | None = None,
    ) -> PortfolioPlan:
        in_scope = [
            p
            for p in projects
            if p.student_id == scope.student_id and p.project_id in scope.project_ids
        ]
        return create_plan(
            student_id=scope.student_id,
            projects=in_scope,
            requirements=requirements,
            evidence=evidence,
            facts=[
                f
                for f in facts
                if f.student_id == scope.student_id and f.project_id in scope.project_ids
            ],
            generator=self.generator,
            limits=limits or PlanLimits(),
            locked=locked,
        )

    def propose_revision(
        self,
        plan: PortfolioPlan,
        comments: Sequence[ReviewerComment],
        *,
        library: ProjectLibrary,
        locked: Collection[str] = (),
    ) -> Revision:
        return editing.propose_revision(
            plan, comments, library=library, locked=locked, generator=self.generator
        )
