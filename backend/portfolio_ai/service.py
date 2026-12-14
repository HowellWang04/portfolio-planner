"""The adapter between the web application and the pipeline: one call per AI step.

The application signs the student in, loads their rows and files, and stores what comes back. This
module does the rest of what the AI endpoints in docs/spec.md need: it builds the retrieval scope
from the signed-in student, refuses a request that the portfolio is not ready for, calls the
pipeline, and shapes the JSON that the frontend reads (frontend/src/api/types.ts). It stores
nothing, reads no files, and never decides who is signed in.

The calls block, and a plan can take several model calls. Call them from a plain `def` FastAPI
endpoint, which FastAPI runs in a thread pool, or from a worker; not from an `async def` endpoint.
The contract is in docs/ai-service.md.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any

from . import editing, review
from .config import Settings
from .domain import (
    EvidenceReport,
    ExtractionResult,
    Highlight,
    ObservedFact,
    PlanLimits,
    PortfolioPlan,
    Project,
    Requirement,
    RequirementStatus,
    ReviewerComment,
    Revision,
)
from .errors import (
    AccessDeniedError,
    ConfigError,
    InputError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
    PipelineError,
)

# Defined in errors.py so that editing.py can raise them too. Still importable from here.
from .errors import ConflictError as ConflictError
from .errors import NotFoundError as NotFoundError
from .library import ProjectLibrary
from .pipeline import PortfolioPipeline
from .providers import CachedEmbedder, build_embedder, build_generator
from .retrieval import InMemoryPassageIndex, PassageIndex, RetrievalScope, authorize_scope


class AIService:
    """The AI steps, for one signed-in student per call.

    Every method that reads student material takes `student_id` from the session, never from the
    request body. `projects` are the rows the application loaded for the request, with their
    current document versions. The owner of each is its `Project.student_id`, so a project loaded
    by mistake for another student is refused, not used.
    """

    def __init__(self, pipeline: PortfolioPipeline) -> None:
        self.pipeline = pipeline

    @classmethod
    def from_settings(cls, settings: Settings) -> AIService:
        """Create one per process and share it. Vectors are kept in memory, so a passage that has
        not changed is embedded once, not on every request."""
        embedder = CachedEmbedder(build_embedder(settings))
        return cls(PortfolioPipeline(settings, build_generator(settings), embedder))

    # ------------------------------------------------------------ 1. requirements

    def extract_requirements(self, posting: str) -> ExtractionResult:
        """Suggested requirements, every one unconfirmed. Save them; only the student confirms.

        The posting is not student material, so no scope is needed. Nothing is saved on an error.
        """
        return self.pipeline.extract_requirements(posting)

    # ------------------------------------------------------------ 2. evidence

    def retrieve_evidence(
        self,
        *,
        student_id: str,
        projects: Sequence[Project],
        requirements: Sequence[Requirement],
        project_ids: Collection[str] | None = None,
        index: PassageIndex | None = None,
    ) -> EvidenceReport:
        """Candidate passages and facts for each confirmed requirement, from this student only.

        `project_ids` limits the request to some of the loaded projects; None means all of them.
        `index` is a persistent index (Chroma) built at upload time. Without one, the passages of
        the projects in scope are indexed for this call. Requirements that are unconfirmed or not
        applicable are not searched.
        """
        library, scope = self._authorize(student_id, projects, project_ids)
        return self.pipeline.retrieve_evidence(
            requirements,
            index=index if index is not None else self._index(library),
            scope=scope,
            facts=library.facts(),
        )

    # ------------------------------------------------------------ 3. plan

    def create_plan(
        self,
        *,
        student_id: str,
        projects: Sequence[Project],
        requirements: Sequence[Requirement],
        limits: PlanLimits,
        project_ids: Collection[str] | None = None,
        index: PassageIndex | None = None,
        previous_plan: PortfolioPlan | None = None,
        locked_highlight_ids: Collection[str] = (),
    ) -> PortfolioPlan:
        """A new plan from fresh evidence. Save it as a new version; on an error keep the last one.

        Every requirement must be confirmed or not applicable first, so a line that reads like an
        instruction (which is never confirmed automatically) has been seen by the student.

        `locked_highlight_ids` are highlights of `previous_plan` (the latest version) to keep
        exactly as they are, with their IDs, so the same IDs stay locked in the new version. Their
        projects stay in the plan. 422 if they alone exceed the limits; 409 if one can no longer be
        kept (its project is not in the request, its document changed, or its part is no longer
        marked Mine), so the student can unlock it.
        """
        library, scope = self._authorize(student_id, projects, project_ids)
        _check_ready_to_plan(requirements)
        locked = self._locked(student_id, previous_plan, locked_highlight_ids, library)
        facts = library.facts()
        evidence = self.pipeline.retrieve_evidence(
            requirements,
            index=index if index is not None else self._index(library),
            scope=scope,
            facts=facts,
        )
        return self.pipeline.create_plan(
            library.projects,
            requirements,
            evidence,
            scope=scope,
            facts=facts,
            limits=limits,
            locked=locked,
        )

    # ------------------------------------------------------------ 4. confirmation

    def confirm_highlights(
        self, *, student_id: str, plan: PortfolioPlan, highlight_ids: Collection[str]
    ) -> PortfolioPlan:
        """Record the signed-in student's own decision that these highlights hold.

        Call it only from the student's request, never on their behalf (when a plan is accepted or
        exported, say). The result is a new plan: save it as a new version with who confirmed and
        when. The plan given is not changed. No model is called.
        """
        _check_owner(plan, student_id)
        wanted = _ids(highlight_ids)
        if not wanted:
            raise InputError("Choose a highlight to confirm.")
        known = {h.highlight_id: h for h in plan.highlights}
        unknown = sorted(wanted - known.keys())
        if unknown:
            raise NotFoundError(f"This plan has no highlight {', '.join(unknown)}.")
        settled = sorted(h for h in wanted if not known[h].needs_review)
        if settled:
            raise ConflictError(f"{', '.join(settled)} does not need your review.")
        return review.confirm_highlights(plan, wanted)

    # ------------------------------------------------------------ 5. edits

    def edit_highlight(
        self,
        *,
        student_id: str,
        plan: PortfolioPlan,
        projects: Sequence[Project],
        highlight_id: str,
        text: str,
        locked_highlight_ids: Collection[str] = (),
    ) -> PortfolioPlan:
        """The student's own wording for one highlight, checked against its citations.

        The result is a new plan in which the highlight is no longer confirmed and needs the
        student's review. Save it as a new version. If the wording is the same after cleaning, the
        plan given is returned (`result == plan`): save nothing. 409 if it is locked or its source
        has changed; 422 with every reason if the wording fails a check. No model is called.
        """
        _check_owner(plan, student_id)
        found = plan.find(highlight_id)
        if found is None:
            raise NotFoundError(f"This plan has no highlight {highlight_id}.")
        if highlight_id in _ids(locked_highlight_ids):
            raise ConflictError("Unlock this highlight before you edit it.")
        library, _ = self._authorize(student_id, projects, [found[0].project_id])
        return editing.edit_highlight(plan, highlight_id, text, library=library)

    # ------------------------------------------------------------ 6. revisions

    def propose_revision(
        self,
        *,
        student_id: str,
        plan: PortfolioPlan,
        projects: Sequence[Project],
        comments: Sequence[ReviewerComment],
        locked_highlight_ids: Collection[str] = (),
    ) -> Revision:
        """A revision limited to the comments the student chose. Nothing is saved.

        `comments` are the chosen comments of the review of this portfolio, which the application
        has checked. Store the result as a proposal, apart from the plan versions, with the
        version it was made from. Locked highlights and highlights no comment is about are never
        changed. On an error there is no proposal and the plan is unchanged.
        """
        _check_owner(plan, student_id)
        if not comments:
            raise InputError("Pick at least one comment.")
        if len({c.comment_id for c in comments}) != len(comments):
            raise InputError("Pick each comment once.")
        library, _ = self._authorize(student_id, projects, [p.project_id for p in plan.projects])
        return self.pipeline.propose_revision(
            plan, comments, library=library, locked=_ids(locked_highlight_ids)
        )

    def accept_revision(
        self,
        *,
        student_id: str,
        plan: PortfolioPlan,
        revision: Revision,
        locked_highlight_ids: Collection[str] = (),
    ) -> PortfolioPlan:
        """The plan to save as a new version when the student accepts a stored proposal.

        `plan` is the latest version. Compare versions first (409 if the plan changed since the
        proposal was made); this checks the highlights again in any case. No model is called.
        """
        _check_owner(plan, student_id)
        _check_owner(revision.plan, student_id)
        return editing.accept_revision(plan, revision, _ids(locked_highlight_ids))

    # ------------------------------------------------------------ helpers

    def _locked(
        self,
        student_id: str,
        previous_plan: PortfolioPlan | None,
        highlight_ids: Collection[str],
        library: ProjectLibrary,
    ) -> dict[str, tuple[Highlight, ...]]:
        wanted = _ids(highlight_ids)
        if wanted and previous_plan is not None:
            _check_owner(previous_plan, student_id)
        return editing.locked_highlights(previous_plan, wanted, library)

    def _authorize(
        self, student_id: str, projects: Sequence[Project], project_ids: Collection[str] | None
    ) -> tuple[ProjectLibrary, RetrievalScope]:
        """The scope from the session, and only the loaded projects inside it."""
        scope = authorize_scope(
            session_student_id=student_id,
            requested_project_ids=(
                [p.project_id for p in projects] if project_ids is None else project_ids
            ),
            owners={p.project_id: p.student_id for p in projects},
        )
        # Filter again by owner: two loaded rows with one ID cannot bring in another student.
        mine = tuple(
            p
            for p in projects
            if p.student_id == scope.student_id and p.project_id in scope.project_ids
        )
        return ProjectLibrary(student_id=scope.student_id, projects=mine), scope

    def _index(self, library: ProjectLibrary) -> InMemoryPassageIndex:
        names = {p.project_id: p.name for p in library.projects}
        return self.pipeline.build_index(library.passages(), names)


def _check_owner(plan: PortfolioPlan, student_id: str) -> None:
    if plan.student_id != student_id:
        raise AccessDeniedError("This plan does not exist or is not yours.")


def _ids(ids: Collection[str]) -> set[str]:
    """A single ID given as text is one ID, not a set of characters."""
    return {ids} if isinstance(ids, str) else set(ids)


def _check_ready_to_plan(requirements: Sequence[Requirement]) -> None:
    # `==`, not `is`: `model_copy(update=...)` skips validation and can leave a plain string.
    waiting = sum(r.status == RequirementStatus.UNCONFIRMED for r in requirements)
    if waiting:
        raise ConflictError(
            f"Confirm or dismiss every requirement before planning ({waiting} left)."
        )
    if not any(r.status == RequirementStatus.CONFIRMED for r in requirements):
        raise ConflictError("Confirm at least one requirement first.")


# ---------------------------------------------------------------- JSON for the frontend


def extraction_json(result: ExtractionResult) -> dict[str, Any]:
    """The two `Portfolio` fields that an extraction fills. Keep `result.run` for the record."""
    return {
        "requirements": [r.model_dump(mode="json") for r in result.requirements],
        "rejected_requirements": [r.model_dump(mode="json") for r in result.rejected],
    }


def evidence_json(report: EvidenceReport) -> dict[str, Any]:
    """`EvidenceReport` as the frontend reads it.

    A fact is sent in code's own wording (`ObservedFact.statement`) with its label. Its parsed
    fields are not, so the screen cannot word a fact differently.
    """
    data = report.model_dump(mode="json")
    for item, out in zip(report.items, data["items"], strict=True):
        out["related_facts"] = [_fact_json(fact) for fact in item.related_facts]
    return data


def plan_json(plan: PortfolioPlan) -> dict[str, Any]:
    """The plan to store and to send. `needs_review` is in it for the screen and ignored on load,
    so stored JSON cannot mark a highlight as settled. Load with `PortfolioPlan.model_validate`."""
    return plan.model_dump(mode="json")


def revision_json(revision: Revision, *, proposal_id: str, base_version: int) -> dict[str, Any]:
    """`RevisionProposal` as the frontend reads it, with the ID and version the application
    gave the stored proposal. Store `revision.model_dump(mode="json")` (it includes `run`) and load
    it with `Revision.model_validate`."""
    data = revision.model_dump(mode="json", exclude={"run"})
    return {"proposal_id": proposal_id, "base_version": base_version, **data}


def _fact_json(fact: ObservedFact) -> dict[str, str]:
    return {
        "fact_id": fact.fact_id,
        "project_id": fact.project_id,
        "text": fact.statement,
        "evidence_label": fact.evidence_label.value,
    }


# ---------------------------------------------------------------- errors for the frontend


# The first match wins, so a subclass comes before its parent: NotFoundError and ConflictError
# are kinds of InputError. 404 for AccessDeniedError, so a request cannot tell "unknown" from
# "someone else's". A refusal is the provider's answer, so it is a failed upstream call (502).
_STATUSES: tuple[tuple[type[PipelineError], int], ...] = (
    (NotFoundError, 404),
    (ConflictError, 409),
    (AccessDeniedError, 404),
    (InputError, 422),
    (InvalidModelOutputError, 502),
    (ModelRefusedError, 502),
    (ModelUnavailableError, 504),
    (ConfigError, 503),
)
# ConfigError messages tell the team what to fix (settings, Google sign-in). The student sees this.
SERVICE_UNAVAILABLE = (
    "The AI service is not available right now. Nothing was changed. Try again later."
)
UNEXPECTED_ERROR = "Something went wrong with the AI service. Nothing was changed. Try again."


def error_response(error: PipelineError) -> tuple[int, str]:
    """The HTTP status and the sentence for FastAPI's `{"detail": ...}`.

    The frontend shows the sentence to the student as it is. It is never `error.detail`, which may
    hold provider messages. Log `error.detail`, and for a ConfigError `error.user_message` too.
    """
    status = next((code for kind, code in _STATUSES if isinstance(error, kind)), 500)
    if isinstance(error, ConfigError):
        return status, SERVICE_UNAVAILABLE
    return status, error.user_message.strip() or UNEXPECTED_ERROR
