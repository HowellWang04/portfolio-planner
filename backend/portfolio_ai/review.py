"""Which highlights support a requirement, and which still need a person.

Code cannot tell whether a loosely matched highlight really shows a requirement. Such a highlight
is shown with its source, but the requirement is marked "needs review" until the student confirms
it. Nothing here calls a model.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from .domain import (
    CoverageStatus,
    Highlight,
    Notice,
    PlanLimits,
    PlannedProject,
    PortfolioPlan,
    RequirementCoverage,
)
from .errors import InputError


def support(
    requirement_id: str, highlights: Sequence[Highlight]
) -> tuple[CoverageStatus, str, tuple[str, ...]] | None:
    """The status, message and highlights of a requirement, or None if no highlight names it."""
    linked = [h for h in highlights if requirement_id in h.requirement_ids]
    if not linked:
        return None
    ids = tuple(h.highlight_id for h in linked)
    settled = [h.highlight_id for h in linked if not h.needs_review]
    open_ids = [h.highlight_id for h in linked if h.needs_review]
    if not settled:
        return (
            CoverageStatus.NEEDS_REVIEW,
            f"{', '.join(open_ids)} may show this. Read the source and confirm it before it "
            "counts.",
            ids,
        )
    message = f"Supported by {', '.join(settled)}."
    if open_ids:
        message += f" Not counted until you confirm: {', '.join(open_ids)}."
    return CoverageStatus.COVERED, message, ids


def review_notice(highlights: Sequence[Highlight]) -> Notice | None:
    """What is still waiting for the student, or None if nothing is."""
    waiting = sum(h.needs_review for h in highlights)
    if not waiting:
        return None
    return Notice(
        code="NEEDS_REVIEW",
        message=f"{waiting} highlight(s) do not count as support until you have "
        "read the source and confirmed them.",
    )


def default_angle(
    highlights: Sequence[Highlight], requirements: Mapping[str, str], limits: PlanLimits
) -> str:
    """The angle that code writes, from the requirements that the highlights settle."""
    covered = list(
        dict.fromkeys(r for h in highlights if not h.needs_review for r in h.requirement_ids)
    )
    if not covered:
        return "Needs your review before it counts for a requirement"
    text = "Relevant to: " + "; ".join(requirements[r] for r in covered if r in requirements)
    if len(text) > limits.max_angle_chars:
        text = f"Relevant to {', '.join(covered)}"
    return text[: limits.max_angle_chars]


def confirm_highlights(plan: PortfolioPlan, highlight_ids: Collection[str]) -> PortfolioPlan:
    """Record that the student read these highlights and stands by them.

    The caller makes sure that the decision is the student's own. Flags stay visible. Everything
    that follows from the decision is worked out again: coverage, the notice that asks for a
    review, and angles written by code. Removing or rewording a highlight is an edit, not a
    confirmation.
    """
    unknown = set(highlight_ids) - {h.highlight_id for h in plan.highlights}
    if unknown:
        raise InputError(f"This plan has no highlight {', '.join(sorted(unknown))}.")
    requirements = {row.requirement_id: row.text for row in plan.coverage}
    projects = tuple(
        _confirm(project, highlight_ids, requirements, plan.limits) for project in plan.projects
    )
    return refresh(plan, projects)


def refresh(plan: PortfolioPlan, projects: Sequence[PlannedProject]) -> PortfolioPlan:
    """The plan with these projects, and its coverage and review notice worked out again.

    Use it after any change to highlights that keeps their requirements: a confirmation, an edit
    or a revision. Rows that are gaps, unused evidence or not applicable stay as they are.
    """
    highlights = [h for project in projects for h in project.highlights]
    return plan.model_copy(
        update={
            "projects": tuple(projects),
            "coverage": tuple(_row(row, highlights) for row in plan.coverage),
            "notices": _notices(plan.notices, highlights),
        }
    )


def _confirm(
    project: PlannedProject,
    highlight_ids: Collection[str],
    requirements: Mapping[str, str],
    limits: PlanLimits,
) -> PlannedProject:
    highlights = tuple(
        h.model_copy(update={"confirmed_by_student": True})
        if h.highlight_id in highlight_ids and h.needs_review
        else h
        for h in project.highlights
    )
    if highlights == project.highlights:
        return project
    angle = project.angle
    if project.angle_source == "code":
        angle = default_angle(highlights, requirements, limits)
    return project.model_copy(update={"highlights": highlights, "angle": angle})


def _notices(notices: Sequence[Notice], highlights: Sequence[Highlight]) -> tuple[Notice, ...]:
    """The same notices in the same order, with the review notice up to date or gone."""
    current = review_notice(highlights)
    updated = (current if n.code == "NEEDS_REVIEW" else n for n in notices)
    return tuple(n for n in updated if n is not None)


def _row(row: RequirementCoverage, highlights: Sequence[Highlight]) -> RequirementCoverage:
    if row.status not in (CoverageStatus.COVERED, CoverageStatus.NEEDS_REVIEW):
        return row
    found = support(row.requirement_id, highlights)
    if found is None:
        return row
    status, message, ids = found
    return row.model_copy(update={"status": status, "message": message, "highlight_ids": ids})
