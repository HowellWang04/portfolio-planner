"""Changes to a plan after it was generated: a student's edit, a revision from reviewer comments,
and the highlights a student locked before generating again.

Changed wording passes the same checks as generated wording (`validation.check_highlight`),
against the highlight's own citations, resolved again in the documents loaded now. A changed
highlight loses its confirmation and gets a flag that asks for the student's review, so it counts
for nothing until the student has read it. A locked highlight is never changed.

Nothing here stores anything. An edit returns a new plan. A revision returns a proposal whose plan
is not a version until the student accepts it. Only a revision calls a model.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from . import review
from .domain import (
    Attribution,
    Citation,
    ContributionMark,
    CoverageStatus,
    Highlight,
    Issue,
    PlannedProject,
    PortfolioPlan,
    Project,
    ReorderChange,
    Requirement,
    RequirementStatus,
    ReviewerComment,
    Revision,
    RevisionChange,
    RewriteChange,
    RunInfo,
    UnchangedChange,
)
from .errors import (
    AccessDeniedError,
    ConflictError,
    InputError,
    InvalidModelOutputError,
    NotFoundError,
)
from .facts import find_version_conflicts
from .library import ProjectLibrary
from .prompts import (
    PROMPT_VERSION,
    RevisionInputs,
    RevisionTarget,
    revision_prompt,
    revision_system,
)
from .providers.base import GenerationRequest, TextGenerator
from .steps import StepReport, run_step
from .textchecks import addresses_ai, clean_claim, drop_leading_pronoun
from .validation import PlanContext, angle_is_supported, check_highlight
from .wire import CitationItem, HighlightItem, RevisionAnswer

EDITED = Issue(
    code="EDITED_BY_STUDENT",
    message="You edited this highlight. Check that its source still supports the new wording.",
)
REVISED = Issue(
    code="REVISED_FROM_COMMENT",
    message="Rewritten from a reviewer comment. Check that its source still supports the new "
    "wording.",
)
_CHANGE_FLAGS = frozenset({EDITED.code, REVISED.code})
# Depends only on which passages are cited, and code cannot work it out again without the
# evidence report. A change of wording keeps the citations, so it keeps this flag.
_CITATION_FLAGS = frozenset({"WEAK_MATCH"})
# A citation that no longer points at a document loaded now. Retrying cannot fix it.
_STALE = frozenset({"UNKNOWN_SOURCE", "SNAPSHOT_CHANGED", "SOURCE_OF_OTHER_PROJECT"})


# ---------------------------------------------------------------- the material to check against


@dataclass(frozen=True, slots=True)
class _Material:
    library: ProjectLibrary
    ctx: PlanContext
    requirements: Mapping[str, Requirement]


def _material(plan: PortfolioPlan, library: ProjectLibrary) -> _Material:
    """The plan's requirements and the student's current documents, as `check_highlight` reads.

    Requirements come from the plan's own coverage, so an edit is checked against the version it
    edits. A requirement counts as retrieved for a passage if the evidence found it, or if a
    highlight of this plan already cites that passage for it: a change of wording does not change
    what a highlight is evidence for.
    """
    requirements = {
        row.requirement_id: Requirement(
            requirement_id=row.requirement_id,
            text=row.text,
            priority=row.priority,
            status=RequirementStatus.CONFIRMED,
        )
        for row in plan.coverage
        if row.status != CoverageStatus.NOT_APPLICABLE
    }
    candidates: dict[str, list[str]] = {
        row.requirement_id: list(row.candidate_source_ids) for row in plan.coverage
    }
    for highlight in plan.highlights:
        for requirement_id in highlight.requirement_ids:
            candidates.setdefault(requirement_id, []).extend(
                c.source_id for c in highlight.citations
            )
    facts = library.facts()
    ctx = PlanContext(
        projects={p.project_id: p for p in library.projects},
        # As in planning: a passage that addresses an AI is never evidence.
        passages={p.source_id: p for p in library.passages() if not addresses_ai(p.text)},
        documents={d.snapshot_id: d for p in library.projects for d in p.documents},
        requirements=requirements,
        candidates=candidates,
        limits=plan.limits,
        fact_ids=frozenset(f.fact_id for f in facts),
        conflicts=tuple(c for p in library.projects for c in find_version_conflicts(p, facts)),
    )
    return _Material(library=library, ctx=ctx, requirements=requirements)


def _wording(highlight: Highlight, text: str) -> str:
    """The text as the checks will see it, so an unchanged edit is recognized as unchanged."""
    words = clean_claim(text)
    return drop_leading_pronoun(words) if highlight.attribution == Attribution.PERSONAL else words


def _recheck(
    highlight: Highlight, text: str, material: _Material, project: Project, change: Issue
) -> tuple[Highlight | None, list[Issue]]:
    """The highlight with new wording, checked like a generated one, or the issues it has."""
    item = HighlightItem(
        requirement_ids=list(highlight.requirement_ids),
        citations=[CitationItem(source_id=c.source_id, quote=c.quote) for c in highlight.citations],
        attribution=highlight.attribution.value,
        contribution_id=highlight.contribution_id,
        text=text,
    )
    checked, issues = check_highlight(item, project, material.ctx)
    if checked is None:
        return None, issues
    if not _same_snapshots(checked.citations, highlight.citations):
        return None, [Issue(code="SNAPSHOT_CHANGED", message="The source has changed since.")]
    flags = list(checked.review_flags)
    flags += [f for f in highlight.review_flags if f.code in _CITATION_FLAGS and f not in flags]
    flags.append(change)
    return (
        checked.model_copy(
            update={
                "highlight_id": highlight.highlight_id,
                "review_flags": tuple(flags),
                "confirmed_by_student": False,
            }
        ),
        [],
    )


def _same_snapshots(new: Sequence[Citation], old: Sequence[Citation]) -> bool:
    """Every citation still points at the very text it did. A version is never edited in place,
    so a different hash for the same version means that the stored plan and the files disagree."""
    before = {c.source_id: c.document_sha256 for c in old}
    return all(before.get(c.source_id) == c.document_sha256 for c in new)


def _stale_citation(highlight: Highlight, material: _Material) -> bool:
    for citation in highlight.citations:
        passage = material.ctx.passages.get(citation.source_id)
        document = material.ctx.documents.get(
            f"{citation.document_id}@v{citation.document_version}"
        )
        if passage is None or document is None or document.sha256 != citation.document_sha256:
            return True
        if document.text[citation.start_char : citation.end_char] != citation.quote:
            return True
    return False


def _stale_message(highlight_id: str) -> str:
    return (
        f"The source of {highlight_id} has changed since this plan was made. Generate the plan "
        "again to use your current documents."
    )


# ---------------------------------------------------------------- applying changes


def _apply(
    plan: PortfolioPlan,
    changed: Mapping[str, Highlight],
    material: _Material,
    order: Sequence[str] | None = None,
) -> PortfolioPlan:
    """The plan with these highlights replaced and the projects in this order, with coverage,
    the review notice and angles worked out again. The plan given is not changed."""
    projects: list[PlannedProject] = []
    for planned in plan.projects:
        highlights = tuple(changed.get(h.highlight_id, h) for h in planned.highlights)
        if highlights != planned.highlights:
            planned = planned.model_copy(
                update={"highlights": highlights, **_angle(planned, highlights, plan, material)}
            )
        projects.append(planned)
    if order is not None:
        by_id = {p.project_id: p for p in projects}
        projects = [
            by_id[pid].model_copy(update={"position": position})
            for position, pid in enumerate(order, start=1)
        ]
    return review.refresh(plan, projects)


def _angle(
    planned: PlannedProject,
    highlights: Sequence[Highlight],
    plan: PortfolioPlan,
    material: _Material,
) -> dict[str, str]:
    """A model's angle stays only while the highlights still establish it. Otherwise code writes
    one, as when the plan was made: a highlight that waits for review lends the angle no words."""
    project = material.library.project(planned.project_id)
    if (
        planned.angle_source == "model"
        and project is not None
        and angle_is_supported(
            planned.angle,
            highlights=highlights,
            requirements=material.requirements,
            project=project,
            limits=plan.limits,
        )
    ):
        return {}
    texts = {rid: r.text for rid, r in material.requirements.items()}
    return {"angle": review.default_angle(highlights, texts, plan.limits), "angle_source": "code"}


# ---------------------------------------------------------------- 1. a student's edit


def edit_highlight(
    plan: PortfolioPlan, highlight_id: str, text: str, *, library: ProjectLibrary
) -> PortfolioPlan:
    """The plan with one highlight reworded by the student, or an error that says why not.

    The new wording must pass every check against the highlight's citations. A passing edit is
    still not verified: it loses its confirmation and needs the student's review. If the wording
    is the same after cleaning, the plan given is returned: save nothing.
    """
    found = plan.find(highlight_id)
    if found is None:
        raise NotFoundError(f"This plan has no highlight {highlight_id}.")
    planned, highlight = found
    wording = _wording(highlight, text)
    if not wording:
        raise InputError("A highlight needs some text.")
    if wording == highlight.text:
        return plan
    project = library.project(planned.project_id)
    if project is None:
        raise AccessDeniedError("You do not have access to one of these projects.")
    material = _material(plan, library)
    changed, issues = _recheck(highlight, wording, material, project, EDITED)
    if changed is None:
        codes = ", ".join(dict.fromkeys(i.code for i in issues))
        if any(i.code in _STALE for i in issues):
            raise ConflictError(_stale_message(highlight_id), detail=codes)
        messages = " ".join(dict.fromkeys(i.message for i in issues))
        raise InputError(f"Not saved. {messages}", detail=codes)
    return _apply(plan, {highlight_id: changed}, material)


# ---------------------------------------------------------------- 2. locked highlights


def locked_highlights(
    plan: PortfolioPlan | None, highlight_ids: Collection[str], library: ProjectLibrary
) -> dict[str, tuple[Highlight, ...]]:
    """The locked highlights of the last plan, by project, checked against the request.

    They are kept exactly as they are, confirmation included. Each must still belong to a project
    in the request, still cite a document that is loaded now, and, if it is a personal claim in a
    team project, still name a part the student marks Mine. Otherwise the student is asked to
    unlock it, because keeping it would show something that is no longer so.
    """
    wanted = set(highlight_ids)
    if not wanted:
        return {}
    if plan is None:
        raise ConflictError("There is no plan to keep locked highlights from.")
    unknown = sorted(wanted - {h.highlight_id for h in plan.highlights})
    if unknown:
        raise NotFoundError(f"This plan has no highlight {', '.join(unknown)}.")
    material = _material(plan, library)
    kept: dict[str, tuple[Highlight, ...]] = {}
    for planned in plan.projects:
        mine = tuple(h for h in planned.highlights if h.highlight_id in wanted)
        if not mine:
            continue
        project = library.project(planned.project_id)
        if project is None:
            ids = ", ".join(h.highlight_id for h in mine)
            raise ConflictError(
                f"{ids} is locked in {planned.name}, which is not part of this request. Unlock "
                "it, or include the project."
            )
        for highlight in mine:
            if problem := _locked_problem(highlight, project, material):
                raise ConflictError(problem)
        kept[planned.project_id] = mine
    return kept


def _locked_problem(highlight: Highlight, project: Project, material: _Material) -> str | None:
    hid = highlight.highlight_id
    if _stale_citation(highlight, material):
        return (
            f"{hid} is locked, but the document it cites has changed since. Unlock {hid} to plan "
            "again from your current documents."
        )
    if project.is_team and highlight.attribution == Attribution.PERSONAL:
        part = project.contribution(highlight.contribution_id or "")
        if part is None or part.mark is not ContributionMark.MINE:
            return (
                f"{hid} is locked, but it is about a part you no longer mark as Mine. Unlock {hid},"
                " or mark that part as Mine again."
            )
    return None


# ---------------------------------------------------------------- 3. a revision from comments


@dataclass(slots=True)
class _Rewrite:
    comment_id: str
    before: Highlight
    after: Highlight


@dataclass(slots=True)
class RevisionOutcome:
    """What one model answer gives, after the checks. Read by `run_step`."""

    rewrites: dict[str, _Rewrite] = field(default_factory=dict)
    order: tuple[str, ...] | None = None
    order_comment: str = ""
    # Why a comment got no change, worded by code, by comment ID.
    reasons: dict[str, str] = field(default_factory=dict)
    proposed: int = 0
    problems: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> int:
        return len(self.rewrites) + (self.order is not None)

    @property
    def dropped(self) -> tuple[str, ...]:
        return tuple(self.rejected)


def propose_revision(
    plan: PortfolioPlan,
    comments: Sequence[ReviewerComment],
    *,
    library: ProjectLibrary,
    locked: Collection[str],
    generator: TextGenerator,
) -> Revision:
    """A revision limited to these comments. The plan given is not changed and nothing is saved.

    The model may reword highlights that a comment is about (any unlocked one, for a comment on
    the whole plan) and, for a comment on the whole plan, reorder projects. Every rewrite is checked
    like generated wording; one that fails is left out and its comment says why. A comment that
    addresses an AI is not sent.
    """
    material = _material(plan, library)
    reasons: dict[str, str] = {}
    sendable: list[ReviewerComment] = []
    for comment in comments:
        reason = _not_sendable(comment, plan, locked, material)
        if reason is None:
            sendable.append(comment)
        else:
            reasons[comment.comment_id] = reason
    targets = _targets(plan, sendable, locked, material)

    outcome = RevisionOutcome()
    report: StepReport[RevisionOutcome] = StepReport()
    if sendable:
        inputs = RevisionInputs(
            comments=sendable,
            targets=targets,
            projects=[(p.project_id, p.name) for p in plan.projects],
            limits=plan.limits,
        )
        report = run_step(
            generator,
            GenerationRequest(
                task="revise_plan",
                system=revision_system(plan.limits),
                prompt=revision_prompt(inputs),
                response_model=RevisionAnswer,
                stand_in=inputs,
            ),
            RevisionAnswer,
            lambda answer: _check_answer(answer, plan, inputs, material),
        )
        if report.best is None:
            raise InvalidModelOutputError(
                "The AI model did not produce a usable revision. Your plan is unchanged. Try "
                "again, or edit by hand.",
                problems=report.problems,
            )
        outcome = report.best
    # A comment that was not sent keeps the reason it was not sent.
    outcome.reasons = {**outcome.reasons, **reasons}

    revised = _apply(
        plan, {hid: r.after for hid, r in outcome.rewrites.items()}, material, outcome.order
    )
    return Revision(
        comment_ids=tuple(c.comment_id for c in comments),
        changes=tuple(_changes(comments, outcome, plan)),
        checks=tuple(_checks(outcome, locked, generator)),
        plan=revised,
        run=RunInfo(
            generation_model=generator.model_id,
            real_model=generator.real_model,
            prompt_version=PROMPT_VERSION,
            model_version=report.model_version,
            input_tokens=report.input_tokens,
            output_tokens=report.output_tokens,
            duration_ms=report.duration_ms,
            attempts=tuple(report.attempts),
        ),
    )


def _not_sendable(
    comment: ReviewerComment, plan: PortfolioPlan, locked: Collection[str], material: _Material
) -> str | None:
    """Why this comment is not sent to the model, or None if it is."""
    if addresses_ai(comment.text):
        return (
            "This comment contains text addressed to an AI, so it was not used. Ask the reviewer "
            "to reword it."
        )
    hid = comment.highlight_id
    if hid is None:
        return None
    found = plan.find(hid)
    if found is None:
        return f"{hid} is no longer in the plan."
    if hid in locked:
        return f"You locked {hid}, so it is not changed."
    if _stale_citation(found[1], material):
        return _stale_message(hid)
    return None


def _targets(
    plan: PortfolioPlan,
    comments: Sequence[ReviewerComment],
    locked: Collection[str],
    material: _Material,
) -> list[RevisionTarget]:
    """Each highlight that a comment may change, with the comments that may change it."""
    on_plan = [c.comment_id for c in comments if c.highlight_id is None]
    targets: list[RevisionTarget] = []
    for planned in plan.projects:
        for h in planned.highlights:
            if h.highlight_id in locked or _stale_citation(h, material):
                continue
            about = [c.comment_id for c in comments if c.highlight_id == h.highlight_id]
            if about or on_plan:
                targets.append(
                    RevisionTarget(
                        highlight_id=h.highlight_id,
                        project_id=planned.project_id,
                        attribution=h.attribution.value,
                        text=h.text,
                        quotes=tuple(c.quote for c in h.citations),
                        comment_ids=(*about, *on_plan),
                    )
                )
    return targets


def _check_answer(
    answer: RevisionAnswer, plan: PortfolioPlan, inputs: RevisionInputs, material: _Material
) -> RevisionOutcome:
    outcome = RevisionOutcome()
    allowed = {c.comment_id for c in inputs.comments}
    targets = {t.highlight_id: t for t in inputs.targets}
    for index, item in enumerate(answer.rewrites):
        outcome.proposed += 1
        where = f"rewrites.{index}"
        target = targets.get(item.highlight_id)
        if (
            item.comment_id not in allowed
            or target is None
            or (item.comment_id not in target.comment_ids)
        ):
            outcome.problems.append(
                f"{where}: NOT_ASKED: Comment {item.comment_id[:20]} does not list "
                f"{item.highlight_id[:20]}. Rewrite only the highlights listed for a comment."
            )
            outcome.rejected.append(f"{item.highlight_id[:20]} [NOT_ASKED]")
            continue
        earlier = outcome.rewrites.get(item.highlight_id)
        if earlier is not None:
            outcome.reasons.setdefault(
                item.comment_id,
                f"{item.highlight_id} is already rewritten for comment {earlier.comment_id}.",
            )
            outcome.rejected.append(f"{item.highlight_id} [DUPLICATE_REWRITE]")
            continue
        found = plan.find(item.highlight_id)
        project = material.library.project(target.project_id)
        if found is None or project is None:  # cannot happen: targets come from the plan
            continue
        highlight = found[1]
        wording = _wording(highlight, item.text)
        if wording == highlight.text:
            outcome.reasons.setdefault(
                item.comment_id, f"{highlight.highlight_id} already says this."
            )
            continue
        changed, issues = _recheck(highlight, wording, material, project, REVISED)
        if changed is None:
            messages = " ".join(dict.fromkeys(i.message for i in issues))
            outcome.reasons.setdefault(
                item.comment_id,
                f"The rewrite proposed for {highlight.highlight_id} failed a check, so it is not "
                f"offered. {messages}",
            )
            outcome.problems += [
                f"{where}: {i.code}: {i.message}" for i in issues if i.code not in _STALE
            ]
            outcome.rejected.append(
                f"{clean_claim(item.text)[:200]} [{', '.join(i.code for i in issues)}]"
            )
            continue
        outcome.rewrites[highlight.highlight_id] = _Rewrite(item.comment_id, highlight, changed)

    if answer.reorder is not None:
        outcome.proposed += 1
        current = [pid for pid, _ in inputs.projects]
        order = answer.reorder.project_ids
        # The order belongs to the whole plan, so only a chosen comment on the whole plan may change
        # it. A comment on one highlight may change only that highlight, as in `_targets`.
        on_plan = {c.comment_id for c in inputs.comments if c.highlight_id is None}
        if answer.reorder.comment_id not in on_plan:
            outcome.problems.append(
                "reorder: NOT_ASKED: Only a comment about the whole plan may change the order of "
                "projects. Give the comment_id of one that asks for a new order, or set reorder to "
                "null."
            )
        elif len(order) != len(current) or set(order) != set(current):
            outcome.problems.append(
                "reorder: BAD_ORDER: List every project_id of the plan exactly once."
            )
        elif order != current:
            outcome.order = tuple(order)
            outcome.order_comment = answer.reorder.comment_id
    return outcome


def _changes(
    comments: Sequence[ReviewerComment], outcome: RevisionOutcome, plan: PortfolioPlan
) -> list[RevisionChange]:
    """One entry or more per comment, in the order they were chosen. Every reason is code's."""
    names = {p.project_id: p.name for p in plan.projects}
    changes: list[RevisionChange] = []
    for comment in comments:
        cid = comment.comment_id
        mine: list[RevisionChange] = [
            RewriteChange(
                comment_id=cid,
                highlight_id=hid,
                before=r.before.text,
                after=r.after.text,
                citation="; ".join(_where(c) for c in r.after.citations),
            )
            for hid, r in outcome.rewrites.items()
            if r.comment_id == cid
        ]
        if outcome.order is not None and outcome.order_comment == cid:
            mine.append(
                ReorderChange(
                    comment_id=cid,
                    before=tuple(p.name for p in plan.projects),
                    after=tuple(names[pid] for pid in outcome.order),
                )
            )
        if not mine:
            reason = outcome.reasons.get(cid, "No change was proposed for this comment.")
            mine.append(UnchangedChange(comment_id=cid, reason=reason))
        changes += mine
    return changes


def _where(citation: Citation) -> str:
    lines = (
        f"line {citation.start_line}"
        if citation.start_line == citation.end_line
        else f"lines {citation.start_line}-{citation.end_line}"
    )
    page = f"page {citation.page}" if citation.page else ""
    return ", ".join(part for part in (citation.path, page, citation.section, lines) if part)


def _checks(
    outcome: RevisionOutcome, locked: Collection[str], generator: TextGenerator
) -> list[str]:
    """What code checked, in plain words. Each line is true of this proposal."""
    checks: list[str] = []
    if not generator.real_model:
        checks.append("No AI model was used. This output only shows that the steps connect.")
    if outcome.rewrites:
        checks += [
            "Each rewritten highlight passed the same checks as a generated one, against its "
            "own citations in your current documents: the quote, every number and name, words "
            'such as "not", and whose work it describes.',
            "Rewritten highlights keep their attribution and cite only what they cited before. "
            "They need your review again before they count.",
        ]
    held = ", ".join(sorted(locked)) or "none locked"
    checks += [
        f"Locked highlights are unchanged ({held}).",
        "Highlights the comments do not mention are unchanged.",
        "Nothing is saved until you accept.",
    ]
    return checks


# ---------------------------------------------------------------- 4. accepting a revision


def accept_revision(
    plan: PortfolioPlan, revision: Revision, locked: Collection[str]
) -> PortfolioPlan:
    """The revised plan to save as a new version, if it still fits the plan it was made from.

    The application compares versions too. This also holds if it did not: every highlight the
    revision does not rewrite must be the same as now, a rewritten one must still read as it did
    when the revision was made, and none of them may be locked now.
    """
    if not revision.changes_anything:
        raise ConflictError("This proposal changes nothing.")
    stale = ConflictError(
        "The plan changed since this proposal was made. Propose the revision again."
    )
    rewritten = {c.highlight_id: c for c in revision.changes if isinstance(c, RewriteChange)}
    now = {h.highlight_id: h for h in plan.highlights}
    proposed = {h.highlight_id: h for h in revision.plan.highlights}
    if now.keys() != proposed.keys() or {p.project_id for p in plan.projects} != {
        p.project_id for p in revision.plan.projects
    }:
        raise stale
    for hid, highlight in now.items():
        change = rewritten.get(hid)
        if change is None:
            if proposed[hid] != highlight:
                raise stale
            continue
        after = proposed[hid]
        if (
            hid in locked
            or highlight.text != change.before
            or after.text != change.after
            or after.confirmed_by_student
            or not any(f.code in _CHANGE_FLAGS for f in after.review_flags)
        ):
            raise stale
    return revision.plan
