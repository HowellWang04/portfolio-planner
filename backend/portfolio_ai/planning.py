"""Step 3 and 4 together: ask for a plan, validate it, and assemble what the student sees.

Code, not the model, decides which projects are eligible, what counts as a gap, why a project
was left out, which facts are shown, and every evidence label.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from .domain import (
    Attribution,
    CoverageStatus,
    EvidenceReport,
    ExcludedProject,
    FactLine,
    Highlight,
    Issue,
    Notice,
    ObservedFact,
    PlanLimits,
    PlannedProject,
    PortfolioPlan,
    Project,
    RejectedHighlight,
    Requirement,
    RequirementCoverage,
    RequirementStatus,
    RunInfo,
)
from .errors import InputError, InvalidModelOutputError
from .facts import VersionConflict, find_version_conflicts
from .prompts import PROMPT_VERSION, PlanInputs, plan_prompt, plan_system
from .providers.base import GenerationRequest, TextGenerator
from .review import default_angle, review_notice, support
from .steps import StepReport, run_step
from .textchecks import addresses_ai, clean_claim, looks_like_instruction, unmentioned_names
from .validation import AcceptedProject, PlanContext, PlanOutcome, angle_is_supported, validate_plan
from .wire import PlanAnswer

GAP_MESSAGE = "No supporting evidence retrieved in the current materials."
GAP_NOTE = (
    "This describes the uploaded materials, not your skills. If you have done this, add a document "
    "that describes it, or mark the requirement as not applicable."
)
WEAK_ONLY_MESSAGE = (
    "Only weakly related passages were found, and none of them was judged to show this. "
    "This describes the uploaded materials, not your skills. If you have done this, add a document "
    "that describes it, or mark the requirement as not applicable."
)
NOT_SUPPORTING_MESSAGE = (
    "Passages were retrieved, but none of them was judged to show this. "
    "Read them to check. This describes the uploaded materials, not your skills."
)


def create_plan(
    *,
    student_id: str,
    projects: Sequence[Project],
    requirements: Sequence[Requirement],
    evidence: EvidenceReport,
    facts: Sequence[ObservedFact],
    generator: TextGenerator,
    limits: PlanLimits,
    locked: Mapping[str, Sequence[Highlight]] | None = None,
) -> PortfolioPlan:
    """A new plan. `locked` holds highlights of the last plan, by project ID, to keep exactly as
    they are, with their IDs: their projects are always in the plan, and the model's highlights
    fill the places that are left. `editing.locked_highlights` checks them first."""
    confirmed = [r for r in requirements if r.status is RequirementStatus.CONFIRMED]
    if not confirmed:
        raise InputError("Confirm at least one requirement first.")
    if any(p.student_id != student_id for p in projects):
        raise InputError("A project in this request belongs to another student.")
    held = {pid: tuple(hs) for pid, hs in (locked or {}).items() if hs}
    _check_locked(held, projects, limits)

    in_request = {p.project_id for p in projects}
    evidence = evidence.limited_to(
        student_id=student_id,
        project_ids=in_request,
        requirement_ids={r.requirement_id for r in confirmed},
    )
    facts = [f for f in facts if f.student_id == student_id and f.project_id in in_request]
    inputs = plan_inputs(projects, confirmed, evidence, limits)
    conflicts = [c for p in projects for c in find_version_conflicts(p, facts)]
    report: StepReport[PlanOutcome] = StepReport()
    outcome = PlanOutcome()
    if inputs.passages:
        ctx = plan_context(inputs, facts, conflicts)
        report = run_step(
            generator,
            GenerationRequest(
                task="plan_portfolio",
                system=plan_system(limits),
                prompt=plan_prompt(inputs),
                response_model=PlanAnswer,
                stand_in=inputs,
            ),
            PlanAnswer,
            lambda answer: _checked(answer, ctx, inputs),
        )
        if report.best is None or not (
            report.best.accepted or _nothing_to_show(report.best, inputs)
        ):
            # Empty output is a failure, not a valid plan. The caller keeps its last version.
            raise InvalidModelOutputError(
                "The AI model did not produce a usable plan. Your last plan is unchanged. "
                "Try again, or edit by hand.",
                problems=report.problems,
            )
        outcome = report.best
    # With no passages at all there is nothing to ask the model, so it is not called.

    _make_room(outcome, held, {p.project_id: p for p in projects}, limits)
    planned = _planned_projects(outcome.projects, confirmed, facts, limits, held)
    shown = [h for p in planned for h in p.highlights]
    return PortfolioPlan(
        student_id=student_id,
        limits=limits,
        projects=tuple(planned),
        excluded_projects=tuple(_excluded(projects, planned, outcome, evidence, inputs)),
        coverage=tuple(_coverage(requirements, planned, outcome, evidence, inputs, projects)),
        rejected_highlights=tuple(outcome.rejected),
        notices=tuple(
            _notices(
                conflicts,
                evidence,
                inputs,
                outcome,
                generator,
                shown,
                locked=sum(len(hs) for hs in held.values()),
            )
        ),
        run=RunInfo(
            generation_model=generator.model_id,
            embedding_model=evidence.embedding_model,
            real_model=generator.real_model and evidence.real_model,
            prompt_version=PROMPT_VERSION,
            model_version=report.model_version,
            input_tokens=report.input_tokens,
            output_tokens=report.output_tokens,
            duration_ms=report.duration_ms,
            attempts=tuple(report.attempts),
        ),
    )


def _checked(answer: PlanAnswer, ctx: PlanContext, inputs: PlanInputs) -> PlanOutcome:
    """An answer with nothing to show gets the one retry too, unless that is the right answer."""
    outcome = validate_plan(answer, ctx)
    if not outcome.accepted and not outcome.problems and not _nothing_to_show(outcome, inputs):
        outcome.problems.append(
            "projects: EMPTY_PLAN: There is no highlight to show. Propose highlights from the "
            "passages, or, if no passage shows any requirement, mark every requirement as not "
            "supported."
        )
    return outcome


def _nothing_to_show(outcome: PlanOutcome, inputs: PlanInputs) -> bool:
    """An empty plan is valid only if the model judged every requirement with a strong match.

    Weak matches alone may all be wrong, and turning them down is then the right answer.
    """
    open_requirements = {
        r for r, sources in inputs.candidates.items() if set(sources) - inputs.weak.get(r, set())
    }
    if not open_requirements:
        return True
    return outcome.proposed == 0 and open_requirements <= outcome.judged_unsupported


def plan_inputs(
    projects: Sequence[Project],
    confirmed: Sequence[Requirement],
    evidence: EvidenceReport,
    limits: PlanLimits,
) -> PlanInputs:
    """Only eligible projects and only their retrieved passages reach the prompt.

    A passage that addresses an AI is left out, and can then not be cited either.
    """
    eligible = {p.project_id for p in projects if p.has_own_part}
    passages = {
        sid: p
        for sid, p in evidence.passages().items()
        if p.project_id in eligible and not addresses_ai(p.text)
    }
    with_evidence = {p.project_id for p in passages.values()}
    candidates = {
        r.requirement_id: [
            hit.passage.source_id
            for item in evidence.items
            if item.requirement.requirement_id == r.requirement_id
            for hit in item.passages
            if hit.passage.source_id in passages
        ]
        for r in confirmed
    }
    return PlanInputs(
        requirements=confirmed,
        projects=[p for p in projects if p.project_id in with_evidence],
        passages=passages,
        candidates=candidates,
        limits=limits,
        weak={r.requirement_id: evidence.weak_source_ids_for(r.requirement_id) for r in confirmed},
    )


def plan_context(
    inputs: PlanInputs, facts: Sequence[ObservedFact], conflicts: Sequence[VersionConflict] = ()
) -> PlanContext:
    return PlanContext(
        projects={p.project_id: p for p in inputs.projects},
        passages=inputs.passages,
        documents={d.snapshot_id: d for p in inputs.projects for d in p.documents},
        requirements={r.requirement_id: r for r in inputs.requirements},
        candidates=inputs.candidates,
        limits=inputs.limits,
        weak=inputs.weak,
        fact_ids=frozenset(f.fact_id for f in facts),
        conflicts=tuple(conflicts),
    )


# ---------------------------------------------------------------- locked highlights


def _check_locked(
    locked: Mapping[str, Sequence[Highlight]], projects: Sequence[Project], limits: PlanLimits
) -> None:
    """Locked highlights are never dropped to fit the limits: the student is asked instead."""
    names = {p.project_id: p.name for p in projects}
    if set(locked) - names.keys():
        raise InputError("A locked highlight belongs to a project that is not in this request.")
    if len(locked) > limits.max_projects:
        raise InputError(
            f"You locked highlights in {len(locked)} projects, but the limit is "
            f"{limits.max_projects}. Unlock highlights in the projects you want to leave out, "
            "or raise the limit."
        )
    most = limits.max_highlights_per_project
    for project_id, highlights in locked.items():
        if len(highlights) > most:
            raise InputError(
                f"You locked {len(highlights)} highlights in {names[project_id]}, but the limit "
                f"is {most} per project. Unlock some of them, or raise the limit."
            )


def _make_room(
    outcome: PlanOutcome,
    locked: Mapping[str, Sequence[Highlight]],
    projects: Mapping[str, Project],
    limits: PlanLimits,
) -> None:
    """Fit the model's highlights around the locked ones, best first, within the limits.

    A project with a locked highlight is always in the plan. A new highlight that says what a
    locked one says, or that only cites text a locked one cites, is the same claim reworded and is
    dropped. What no longer fits is reported as dropped, with the limit as the reason.
    """
    if not locked:
        return
    held = [h for highlights in locked.values() for h in highlights]
    locked_text = {h.text.casefold() for h in held}
    locked_spans = {(c.source_id, c.start_char, c.end_char) for h in held for c in h.citations}
    fitting: list[AcceptedProject] = []
    for item in outcome.projects:
        project_id = item.project.project_id
        room = limits.max_highlights_per_project - len(locked.get(project_id, ()))
        kept: list[Highlight] = []
        for highlight in item.highlights:
            spans = {(c.source_id, c.start_char, c.end_char) for c in highlight.citations}
            if highlight.text.casefold() in locked_text or spans <= locked_spans:
                _drop(
                    outcome,
                    project_id,
                    highlight,
                    "DUPLICATE_HIGHLIGHT",
                    "A locked highlight already says this from the same source.",
                )
            elif len(kept) >= room:
                _drop(
                    outcome,
                    project_id,
                    highlight,
                    "HIGHLIGHT_LIMIT",
                    f"Only {limits.max_highlights_per_project} per project are kept.",
                )
            else:
                kept.append(highlight)
        item.highlights = kept
        if kept or project_id in locked:
            fitting.append(item)
    proposed = {item.project.project_id for item in fitting}
    # A locked project that the model left out keeps its place at the end. Its angle is code's.
    fitting += [AcceptedProject(projects[pid], "") for pid in locked if pid not in proposed]

    others = [item for item in fitting if item.project.project_id not in locked]
    room = limits.max_projects - len(locked)
    for item in others[room:]:
        for highlight in item.highlights:
            _drop(
                outcome,
                item.project.project_id,
                highlight,
                "PROJECT_LIMIT",
                f"Only {limits.max_projects} projects are kept.",
            )
    allowed = set(locked) | {item.project.project_id for item in others[:room]}
    outcome.projects = [item for item in fitting if item.project.project_id in allowed]


def _drop(outcome: PlanOutcome, project_id: str, highlight: Highlight, code: str, why: str) -> None:
    outcome.rejected.append(
        RejectedHighlight(
            project_id=project_id, text=highlight.text, issues=(Issue(code=code, message=why),)
        )
    )


# ---------------------------------------------------------------- assembly


def _planned_projects(
    accepted: Sequence[AcceptedProject],
    confirmed: Sequence[Requirement],
    facts: Sequence[ObservedFact],
    limits: PlanLimits,
    locked: Mapping[str, Sequence[Highlight]] | None = None,
) -> list[PlannedProject]:
    """Number the new highlights H1, H2, ... around the IDs that locked highlights keep. Locked
    highlights come first in their project, as they were."""
    locked = locked or {}
    taken = {h.highlight_id for highlights in locked.values() for h in highlights}
    requirements = {r.requirement_id: r for r in confirmed}
    texts = {r.requirement_id: r.text for r in confirmed}
    planned: list[PlannedProject] = []
    number = 0
    for position, item in enumerate(accepted, start=1):
        highlights: list[Highlight] = list(locked.get(item.project.project_id, ()))
        for highlight in item.highlights:
            number += 1
            while f"H{number}" in taken:
                number += 1
            highlights.append(highlight.model_copy(update={"highlight_id": f"H{number}"}))
        supported = angle_is_supported(
            item.angle,
            highlights=highlights,
            requirements=requirements,
            project=item.project,
            limits=limits,
        )
        planned.append(
            PlannedProject(
                position=position,
                project_id=item.project.project_id,
                name=item.project.name,
                angle=(
                    clean_claim(item.angle)
                    if supported
                    else default_angle(highlights, texts, limits)
                ),
                angle_source="model" if supported else "code",
                highlights=tuple(highlights),
                facts=tuple(_fact_lines(item.project, facts, limits)),
            )
        )
    return planned


def _fact_lines(
    project: Project, facts: Sequence[ObservedFact], limits: PlanLimits
) -> list[FactLine]:
    own = [f for f in facts if f.project_id == project.project_id]
    return [
        FactLine(fact_id=f.fact_id, text=f.statement, evidence_label=f.evidence_label)
        for f in own[: limits.max_facts_per_project]
    ]


def _excluded(
    projects: Sequence[Project],
    planned: Sequence[PlannedProject],
    outcome: PlanOutcome,
    evidence: EvidenceReport,
    inputs: PlanInputs,
) -> list[ExcludedProject]:
    shown = {p.project_id for p in planned}
    tried = {r.project_id for r in outcome.rejected}
    over_limit = {
        r.project_id for r in outcome.rejected if any(i.code == "PROJECT_LIMIT" for i in r.issues)
    }
    matched: dict[str, list[str]] = {p.project_id: [] for p in projects}
    for item in evidence.items:
        for pid in {
            hit.passage.project_id
            for hit in item.passages
            if not hit.weak and hit.passage.source_id in inputs.passages
        }:
            matched[pid].append(item.requirement.requirement_id)
    retrieved = {p.project_id for p in evidence.passages().values()}
    usable = {p.project_id for p in inputs.passages.values()}
    most = inputs.limits.max_projects
    excluded: list[ExcludedProject] = []
    for project in projects:
        pid = project.project_id
        if pid in shown:
            continue
        related = ", ".join(matched[pid]) or "the requirements only weakly"
        if not project.has_own_part:
            code, reason = (
                "NO_OWN_PART_MARKED",
                "Team project with no part marked Mine. Mark your part to make it eligible.",
            )
        elif not project.narrative_text.strip():
            code, reason = (
                "NO_EVIDENCE",
                "It has no README, report, notes or statement to take evidence from.",
            )
        elif pid not in retrieved:
            code, reason = (
                "NO_EVIDENCE",
                "No passage from this project was retrieved for the confirmed requirements.",
            )
        elif pid not in usable:
            code, reason = (
                "PASSAGE_NOT_USED",
                "Its retrieved passages contain text addressed to an AI, so they were not used.",
            )
        elif pid in over_limit:
            code, reason = (
                "PROJECT_LIMIT",
                f"Its passages relate to {related}, but the plan already has your limit of "
                f"{most} project{'s' if most > 1 else ''}.",
            )
        elif pid in tried:
            code, reason = (
                "ALL_HIGHLIGHTS_REJECTED",
                f"Its passages relate to {related}, but every proposed highlight failed a check.",
            )
        elif not matched[pid]:
            code, reason = (
                "WEAK_EVIDENCE_ONLY",
                "Its passages are only weak matches for the confirmed requirements.",
            )
        elif set(matched[pid]) <= outcome.judged_unsupported:
            code, reason = (
                "NOT_SELECTED",
                f"Passages were retrieved for {related}, but they were judged not to show this.",
            )
        elif len(planned) >= most:
            code, reason = (
                "PROJECT_LIMIT",
                f"Its passages relate to {related}, but the plan already has your limit of "
                f"{most} project{'s' if most > 1 else ''}.",
            )
        else:
            code, reason = (
                "NOT_SELECTED",
                f"Its passages relate to {related}, but no highlight was proposed from them.",
            )
        excluded.append(
            ExcludedProject(project_id=pid, name=project.name, code=code, reason=reason)
        )
    return excluded


def _coverage(
    requirements: Sequence[Requirement],
    planned: Sequence[PlannedProject],
    outcome: PlanOutcome,
    evidence: EvidenceReport,
    inputs: PlanInputs,
    projects: Sequence[Project],
) -> list[RequirementCoverage]:
    rows: list[RequirementCoverage] = []
    for requirement in requirements:
        rid = requirement.requirement_id
        if requirement.status is RequirementStatus.UNCONFIRMED:
            continue
        found = support(rid, [h for p in planned for h in p.highlights])
        highlight_ids: tuple[str, ...] = ()
        retrieved = sorted(evidence.source_ids_for(rid))
        usable = inputs.candidates.get(rid, ())
        if requirement.status is RequirementStatus.NOT_APPLICABLE:
            status, message = CoverageStatus.NOT_APPLICABLE, "Not applicable to this portfolio."
        elif found is not None:
            status, message, highlight_ids = found
        elif not retrieved:
            status, message = CoverageStatus.GAP, f"{GAP_MESSAGE} {GAP_NOTE}"
        elif not usable:
            status = CoverageStatus.EVIDENCE_NOT_USED
            message = _not_usable_message(rid, evidence, projects)
        elif absent := _never_mentioned(requirement, usable, inputs):
            status = CoverageStatus.GAP
            message = (
                f"Passages were retrieved, but none of those projects mentions "
                f"{', '.join(absent)}. {GAP_NOTE}"
            )
        elif rid in outcome.judged_unsupported:
            weak_only = set(retrieved) <= evidence.weak_source_ids_for(rid)
            status = CoverageStatus.GAP
            message = WEAK_ONLY_MESSAGE if weak_only else NOT_SUPPORTING_MESSAGE
        else:
            status = CoverageStatus.EVIDENCE_NOT_USED
            message = "Passages were retrieved, but no accepted highlight uses them."
        rows.append(
            RequirementCoverage(
                requirement_id=rid,
                text=requirement.text,
                priority=requirement.priority,
                status=status,
                message=message,
                highlight_ids=highlight_ids,
                candidate_source_ids=tuple(retrieved),
            )
        )
    return rows


def _not_usable_message(
    requirement_id: str, evidence: EvidenceReport, projects: Sequence[Project]
) -> str:
    by_id = {p.project_id: p for p in projects}
    sources = evidence.source_ids_for(requirement_id)
    unmarked = set()
    for source_id, passage in evidence.passages().items():
        project = by_id.get(passage.project_id)
        if source_id in sources and project is not None and not project.has_own_part:
            unmarked.add(project.name)
    if unmarked:
        return (
            f"Passages were retrieved from {', '.join(sorted(unmarked))}, but you have not marked "
            "your part in that team project."
        )
    return "Passages were retrieved, but they contain text addressed to an AI and were not used."


def _never_mentioned(
    requirement: Requirement, usable: Sequence[str], inputs: PlanInputs
) -> list[str]:
    """Technologies the requirement names that no project with a usable passage ever mentions."""
    found = {inputs.passages[sid].project_id for sid in usable}
    text = "\n".join(p.narrative_text for p in inputs.projects if p.project_id in found)
    return unmentioned_names(requirement.text, text)


def _notices(
    conflicts: Sequence[VersionConflict],
    evidence: EvidenceReport,
    inputs: PlanInputs,
    outcome: PlanOutcome,
    generator: TextGenerator,
    shown: Sequence[Highlight],
    *,
    locked: int = 0,
) -> list[Notice]:
    """`shown` is every highlight in the plan, locked ones included. The counts of what the model
    proposed and what was dropped are the model's alone."""
    notices: list[Notice] = []
    if not (generator.real_model and evidence.real_model):
        notices.append(
            Notice(
                code="OFFLINE_STAND_IN",
                message="No AI model was used. This output only shows that the steps connect.",
            )
        )
    elif evidence.min_score_source.startswith("default"):
        notices.append(
            Notice(
                code="THRESHOLD_NOT_CALIBRATED",
                message=f"The match threshold ({evidence.min_score}) is not calibrated for "
                f"{evidence.embedding_model}.",
            )
        )
    notices += [Notice(code="VERSION_CONFLICT", message=c.message) for c in conflicts]
    for passage in evidence.passages().values():
        where = f"{passage.path} ({passage.location})"
        if addresses_ai(passage.text):
            notices.append(
                Notice(
                    code="PASSAGE_NOT_USED",
                    message=f"{where} contains text addressed to an AI, so it was not used as "
                    "evidence. If that is a mistake, remove or reword that text.",
                )
            )
        elif passage.source_id in inputs.passages and looks_like_instruction(passage.text):
            notices.append(
                Notice(
                    code="INSTRUCTION_LIKE_TEXT",
                    message=f"{where} contains text that reads like an instruction. It was treated "
                    "as data.",
                )
            )
    if outcome.rejected:
        total, kept = outcome.proposed, outcome.accepted
        notices.append(
            Notice(
                code="HIGHLIGHTS_DROPPED",
                message=f"The model proposed {total} highlights. {kept} passed the checks and "
                f"{total - kept} were dropped.",
            )
        )
    if locked:
        notices.append(
            Notice(
                code="LOCKED_KEPT",
                message=f"{locked} locked highlight(s) were kept as they are.",
            )
        )
    if waiting := review_notice(shown):
        notices.append(waiting)
    team = sum(h.attribution == Attribution.TEAM for h in shown)
    if team:
        notices.append(
            Notice(
                code="TEAM_HIGHLIGHTS", message=f"{team} highlight(s) describe shared team work."
            )
        )
    return notices
