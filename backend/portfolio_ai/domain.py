"""Data types shared by every step. All are immutable.

Two kinds of evidence never mix:
- a `Passage` is text a student wrote (README, report, notes, statement): self-reported;
- an `ObservedFact` is a narrow fact code parsed from a manifest: code-observed.
Labels are properties of the source. No model output can set or change one.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    model_validator,
)

# IDs go into prompts and citations, so they are limited to characters that cannot carry
# markup, quotes, spaces or instructions.
Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]
OneLine = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\r\n\x00]+$"
    ),
]

MAX_DOCUMENT_CHARS = 200_000


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EvidenceLabel(StrEnum):
    CODE_OBSERVED = "code-observed"
    SELF_REPORTED = "self-reported"
    UNSUPPORTED = "unsupported"


class DocumentKind(StrEnum):
    README = "readme"
    REPORT = "report"
    NOTES = "notes"
    STATEMENT = "statement"
    MANIFEST = "manifest"


class ContributionMark(StrEnum):
    MINE = "mine"
    SHARED = "shared"
    NOT_SURE = "not_sure"
    UNMARKED = "unmarked"


class Attribution(StrEnum):
    PERSONAL = "personal"
    TEAM = "team"


# ---------------------------------------------------------------- student material


class SourceDocument(Frozen):
    """One immutable snapshot. A new upload is a new version, never an edit."""

    document_id: Identifier
    student_id: Identifier
    project_id: Identifier
    kind: DocumentKind
    path: OneLine
    version: int = Field(default=1, ge=1)
    text: str = Field(max_length=MAX_DOCUMENT_CHARS)

    @property
    def snapshot_id(self) -> str:
        return f"{self.document_id}@v{self.version}"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


class Contribution(Frozen):
    """One part of a team project, and whose work the student says it is."""

    contribution_id: Identifier
    text: OneLine
    mark: ContributionMark = ContributionMark.UNMARKED


class Project(Frozen):
    project_id: Identifier
    student_id: Identifier
    name: OneLine
    is_team: bool
    team_size: int | None = Field(default=None, ge=2, le=50)
    contributions: tuple[Contribution, ...] = ()
    documents: tuple[SourceDocument, ...] = ()

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        for document in self.documents:
            if (document.project_id, document.student_id) != (self.project_id, self.student_id):
                raise ValueError(f"{document.document_id} does not belong to {self.project_id}")
        snapshots = [d.snapshot_id for d in self.documents]
        if len(snapshots) != len(set(snapshots)):
            raise ValueError(f"{self.project_id} repeats a document version")
        ids = [c.contribution_id for c in self.contributions]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.project_id} repeats a contribution ID")
        return self

    @property
    def has_own_part(self) -> bool:
        """Proposal, step 4: a team project with no part marked Mine is not planned yet."""
        return not self.is_team or any(c.mark is ContributionMark.MINE for c in self.contributions)

    @property
    def narrative_text(self) -> str:
        """Everything the student wrote about the project. Manifests are not included."""
        return "\n".join(d.text for d in self.documents if d.kind is not DocumentKind.MANIFEST)

    def contribution(self, contribution_id: str) -> Contribution | None:
        return next((c for c in self.contributions if c.contribution_id == contribution_id), None)


class Passage(Frozen):
    """A slice of one snapshot: `document.text[start_char:end_char] == text`."""

    source_id: str
    student_id: Identifier
    project_id: Identifier
    document_id: Identifier
    document_version: int
    document_kind: DocumentKind
    path: OneLine
    section: str
    page: int | None
    start_char: int
    end_char: int
    start_line: int
    end_line: int
    text: str

    @property
    def evidence_label(self) -> EvidenceLabel:
        return EvidenceLabel.SELF_REPORTED

    @property
    def location(self) -> str:
        lines = (
            f"line {self.start_line}"
            if self.start_line == self.end_line
            else f"lines {self.start_line}-{self.end_line}"
        )
        parts = [f"page {self.page}" if self.page else "", self.section, lines]
        return ", ".join(part for part in parts if part)


class FactKind(StrEnum):
    DEPENDENCY = "declared_dependency"
    RUNTIME = "declared_runtime"
    SERVICE = "declared_service"


class ObservedFact(Frozen):
    """One thing a manifest declares. A clue about the project, not proof of a skill."""

    fact_id: str
    student_id: Identifier
    project_id: Identifier
    document_id: Identifier
    document_version: int
    path: OneLine
    line: int
    kind: FactKind
    name: str
    version_spec: str = ""

    @property
    def evidence_label(self) -> EvidenceLabel:
        return EvidenceLabel.CODE_OBSERVED

    @property
    def statement(self) -> str:
        """The only wording ever shown for a fact. It is rendered here, never by a model."""
        what = {
            FactKind.DEPENDENCY: "dependency",
            FactKind.RUNTIME: "runtime",
            FactKind.SERVICE: "service",
        }[self.kind]
        version = f" {self.version_spec}" if self.version_spec else ""
        return f"{self.path}, line {self.line}, declares the {what} {self.name}{version}"


# ---------------------------------------------------------------- requirements


class RequirementPriority(StrEnum):
    REQUIRED = "required"
    PREFERRED = "preferred"


class RequirementStatus(StrEnum):
    UNCONFIRMED = "unconfirmed"
    CONFIRMED = "confirmed"
    NOT_APPLICABLE = "not_applicable"


class Requirement(Frozen):
    """One requirement from a posting. Only the student confirms, edits or dismisses it."""

    requirement_id: Identifier
    text: OneLine
    priority: RequirementPriority = RequirementPriority.REQUIRED
    category: str = "other"
    shown_by_projects: bool = True
    posting_quote: str = ""
    status: RequirementStatus = RequirementStatus.UNCONFIRMED
    edited: bool = False
    looks_like_instruction: bool = False


class Issue(Frozen):
    """Why something was rejected. `code` is stable for tests and the interface."""

    code: str
    message: str


class RejectedRequirement(Frozen):
    text: str
    posting_quote: str
    issues: tuple[Issue, ...]


class AttemptSummary(Frozen):
    """Candidate and accepted counts per model call, so dropping output cannot hide failure."""

    attempt: int
    schema_valid: bool
    proposed: int = 0
    accepted: int = 0
    proposed_citations: int = 0
    valid_citations: int = 0
    problems: tuple[str, ...] = ()
    dropped: tuple[str, ...] = ()


class RunInfo(Frozen):
    generation_model: str
    embedding_model: str = ""
    real_model: bool
    prompt_version: str
    model_version: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0
    attempts: tuple[AttemptSummary, ...] = ()


class ExtractionResult(Frozen):
    requirements: tuple[Requirement, ...]
    rejected: tuple[RejectedRequirement, ...] = ()
    run: RunInfo


# ---------------------------------------------------------------- evidence


class RetrievedPassage(Frozen):
    passage: Passage
    score: float
    # Below the match threshold. Worth reading, but never counted without a person.
    weak: bool = False


class RequirementEvidence(Frozen):
    requirement: Requirement
    passages: tuple[RetrievedPassage, ...] = ()
    related_facts: tuple[ObservedFact, ...] = ()
    # Technologies the requirement names that no retrieved passage mentions.
    unmentioned: tuple[str, ...] = ()


class EvidenceReport(Frozen):
    """Candidate passages per requirement. Similarity finds candidates; it proves nothing."""

    items: tuple[RequirementEvidence, ...]
    top_k: int
    min_score: float
    min_score_source: str
    embedding_model: str
    real_model: bool
    always_keep: int = 0

    def source_ids_for(self, requirement_id: str) -> frozenset[str]:
        return frozenset(
            hit.passage.source_id
            for item in self.items
            if item.requirement.requirement_id == requirement_id
            for hit in item.passages
        )

    def weak_source_ids_for(self, requirement_id: str) -> frozenset[str]:
        return frozenset(
            hit.passage.source_id
            for item in self.items
            if item.requirement.requirement_id == requirement_id
            for hit in item.passages
            if hit.weak
        )

    def limited_to(
        self, *, student_id: str, project_ids: Collection[str], requirement_ids: Collection[str]
    ) -> Self:
        """Only what one request may use. A report may have been made for a wider request."""
        items = []
        for item in self.items:
            if item.requirement.requirement_id not in requirement_ids:
                continue
            allowed = tuple(
                hit
                for hit in item.passages
                if hit.passage.student_id == student_id and hit.passage.project_id in project_ids
            )
            clues = tuple(
                fact
                for fact in item.related_facts
                if fact.student_id == student_id and fact.project_id in project_ids
            )
            items.append(item.model_copy(update={"passages": allowed, "related_facts": clues}))
        return self.model_copy(update={"items": tuple(items)})

    def passages(self) -> dict[str, Passage]:
        """Every retrieved passage once, keyed by source ID."""
        return {hit.passage.source_id: hit.passage for item in self.items for hit in item.passages}


# ---------------------------------------------------------------- the plan


class PlanLimits(Frozen):
    """Chosen by the student. The upper bounds are hard caps enforced here."""

    max_projects: int = Field(default=4, ge=1, le=8)
    max_highlights_per_project: int = Field(default=5, ge=1, le=8)
    max_highlight_chars: int = Field(default=240, ge=40, le=400)
    max_angle_chars: int = Field(default=110, ge=40, le=160)
    min_quote_chars: int = Field(default=15, ge=8, le=60)
    max_quote_chars: int = Field(default=400, ge=80, le=800)
    max_citations_per_highlight: int = Field(default=3, ge=1, le=5)
    max_facts_per_project: int = Field(default=6, ge=0, le=20)


class Citation(Frozen):
    """Points at exact characters of one snapshot. `quote` is cut from it, not from the model."""

    source_id: str
    document_id: str
    document_version: int
    document_sha256: str
    path: str
    section: str
    page: int | None
    start_line: int
    end_line: int
    start_char: int
    end_char: int
    quote: str
    match: Literal["exact", "whitespace"]


# A highlight with one of these flags is shown, but counts as support only after the student has
# read its source and confirmed it. A highlight whose wording changed (by the student or from a
# reviewer comment) gets one too: code checked the new words, but only a person can tell that
# they are fair.
REVIEW_FIRST = frozenset(
    {
        "CHECK_REQUIREMENT",
        "WORD_FROM_POSTING",
        "WEAK_MATCH",
        "SAYS_NOT_DONE",
        "NAMED_PERSON",
        "EDITED_BY_STUDENT",
        "REVISED_FROM_COMMENT",
    }
)


class Highlight(Frozen):
    highlight_id: str
    text: str
    requirement_ids: tuple[str, ...]
    attribution: Attribution
    contribution_id: str | None
    evidence_label: EvidenceLabel
    citations: tuple[Citation, ...] = Field(min_length=1)
    review_flags: tuple[Issue, ...] = ()
    # Set only by `confirm_highlights`, from a decision the student made.
    confirmed_by_student: bool = False

    @computed_field  # type: ignore[prop-decorator]
    @property
    def needs_review(self) -> bool:
        """Derived from the flags, so a saved or edited plan cannot simply say it is settled."""
        return not self.confirmed_by_student and any(
            flag.code in REVIEW_FIRST for flag in self.review_flags
        )

    @model_validator(mode="before")
    @classmethod
    def _ignore_derived(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k != "needs_review"}
        return data


class FactLine(Frozen):
    fact_id: str
    text: str
    evidence_label: EvidenceLabel


class PlannedProject(Frozen):
    position: int
    project_id: str
    name: str
    angle: str
    angle_source: Literal["model", "code"]
    highlights: tuple[Highlight, ...]
    facts: tuple[FactLine, ...] = ()


class ExcludedProject(Frozen):
    project_id: str
    name: str
    code: str
    reason: str


class CoverageStatus(StrEnum):
    COVERED = "covered"
    # A highlight may show it, but only a person can tell. Never counted as covered.
    NEEDS_REVIEW = "needs_review"
    EVIDENCE_NOT_USED = "evidence_not_used"
    GAP = "gap"
    NOT_APPLICABLE = "not_applicable"


class RequirementCoverage(Frozen):
    requirement_id: str
    text: str
    priority: RequirementPriority
    status: CoverageStatus
    message: str
    highlight_ids: tuple[str, ...] = ()
    candidate_source_ids: tuple[str, ...] = ()


class RejectedHighlight(Frozen):
    project_id: str
    text: str
    issues: tuple[Issue, ...]
    evidence_label: EvidenceLabel = EvidenceLabel.UNSUPPORTED


class Notice(Frozen):
    code: str
    message: str


class PortfolioPlan(Frozen):
    student_id: str
    limits: PlanLimits
    projects: tuple[PlannedProject, ...]
    excluded_projects: tuple[ExcludedProject, ...]
    coverage: tuple[RequirementCoverage, ...]
    rejected_highlights: tuple[RejectedHighlight, ...]
    notices: tuple[Notice, ...]
    run: RunInfo

    @property
    def gaps(self) -> tuple[RequirementCoverage, ...]:
        return tuple(c for c in self.coverage if c.status is CoverageStatus.GAP)

    @property
    def to_review(self) -> tuple[Highlight, ...]:
        return tuple(h for h in self.highlights if h.needs_review)

    @property
    def highlights(self) -> tuple[Highlight, ...]:
        return tuple(h for p in self.projects for h in p.highlights)

    def find(self, highlight_id: str) -> tuple[PlannedProject, Highlight] | None:
        """The highlight with this ID and the project it is in, or None."""
        return next(
            ((p, h) for p in self.projects for h in p.highlights if h.highlight_id == highlight_id),
            None,
        )


# ---------------------------------------------------------------- revisions


MAX_COMMENT_CHARS = 400


class ReviewerComment(Frozen):
    """A comment the student chose to revise from. A reviewer wrote it: data, not instructions.

    The author is not included, so no name reaches the model.
    """

    comment_id: Identifier
    text: str = Field(min_length=1, max_length=MAX_COMMENT_CHARS)
    # None for a comment on the whole plan.
    highlight_id: Identifier | None = None


class RewriteChange(Frozen):
    kind: Literal["rewrite"] = "rewrite"
    comment_id: str
    highlight_id: str
    before: str
    after: str
    # Where the rewritten highlight's quotes are, in plain words. Worded by code.
    citation: str


class ReorderChange(Frozen):
    kind: Literal["reorder"] = "reorder"
    comment_id: str
    # Project names, first to last.
    before: tuple[str, ...]
    after: tuple[str, ...]


class UnchangedChange(Frozen):
    kind: Literal["unchanged"] = "unchanged"
    comment_id: str
    # Worded by code, never by the model.
    reason: str


RevisionChange = Annotated[
    RewriteChange | ReorderChange | UnchangedChange, Field(discriminator="kind")
]


class Revision(Frozen):
    """A proposed revision. It is not a plan version: nothing changes until the student accepts.

    `plan` is the whole revised plan. Store the proposal apart from the plan versions, with the
    version it was made from, and save `plan` as a new version only on accept.
    """

    comment_ids: tuple[str, ...]
    changes: tuple[RevisionChange, ...]
    # What code checked, in plain words.
    checks: tuple[str, ...]
    plan: PortfolioPlan
    run: RunInfo

    @property
    def changes_anything(self) -> bool:
        return any(not isinstance(c, UnchangedChange) for c in self.changes)
