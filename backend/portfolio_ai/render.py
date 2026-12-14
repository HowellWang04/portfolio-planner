"""Plain-text reports for the command line. The frontend uses the JSON form instead."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from textwrap import fill

from .domain import (
    Attribution,
    CoverageStatus,
    EvidenceReport,
    ExtractionResult,
    Highlight,
    PortfolioPlan,
    Project,
    Requirement,
    RunInfo,
)

OFFLINE_BANNER = (
    "OFFLINE STAND-IN: no AI model was called. Requirements are copied lines and highlights are "
    "copied sentences.\nThis shows that the steps connect. It is not a model result."
)
_WIDTH = 96


def render_requirements(requirements: Iterable[Requirement]) -> str:
    lines = ["REQUIREMENTS"]
    for r in requirements:
        lines.append(f"  {r.requirement_id:4} {r.priority.value:9} {r.status.value:14} {r.text}")
        if r.looks_like_instruction:
            lines.append(
                "       ! reads like an instruction, so it was not confirmed automatically"
            )
    return "\n".join(lines)


def render_extraction(result: ExtractionResult) -> str:
    lines = []
    if result.rejected:
        lines.append("\nDROPPED WHILE READING THE POSTING")
        for item in result.rejected:
            codes = ", ".join(i.code for i in item.issues)
            lines.append(f"  - {item.text[:80]} ({codes})")
    lines.append(f"\n{_run_line(result.run)}")
    return "\n".join(lines)


def render_evidence(evidence: EvidenceReport, project_names: Mapping[str, str]) -> str:
    lines = [
        "EVIDENCE",
        f"  The best {evidence.always_keep} passages per requirement, and up to {evidence.top_k} "
        f"with a match of at least {evidence.min_score}",
        f"  ({evidence.min_score_source}). Below that, a passage is marked weak.",
        "  A match only finds candidates. Read the passage to judge whether it supports the "
        "requirement.",
    ]
    for item in evidence.items:
        r = item.requirement
        lines.append(f"\n  {r.requirement_id} {r.text}")
        if not item.passages:
            lines.append("     No supporting evidence retrieved in the current materials.")
        for hit in item.passages:
            p = hit.passage
            name = project_names.get(p.project_id, p.project_id)
            lines.append(
                f"     {hit.score:.2f} {'weak' if hit.weak else '    '} {p.source_id:20} "
                f"[{p.evidence_label.value}] "
                f"{name}, {p.path}, {p.location}"
            )
        if item.unmentioned:
            lines.append(
                f"     note  none of these passages mentions {', '.join(item.unmentioned)}"
            )
        for fact in item.related_facts:
            lines.append(f"     clue  [{fact.evidence_label.value}] {fact.statement}")
    return "\n".join(lines)


def render_plan(plan: PortfolioPlan, projects: Iterable[Project]) -> str:
    contributions = {
        (p.project_id, c.contribution_id): c.text for p in projects for c in p.contributions
    }
    lines = [
        "PORTFOLIO PLAN",
        f"  {_run_line(plan.run)}",
        "  Citations, numbers, names and wording were checked by code. The checks cannot prove",
        "  that a claim is true, so read each source.",
    ]
    for project in plan.projects:
        lines.append(f"\n{project.position}. {project.name}")
        lines.append(f"   Angle ({project.angle_source}): {project.angle}")
        for highlight in project.highlights:
            lines += _highlight_lines(highlight, contributions, project.project_id)
        if project.facts:
            lines.append("\n   Facts read from manifests. Clues only, not proof of a skill.")
            lines += [f"     [{f.evidence_label.value}] {f.text}" for f in project.facts]
    if not plan.projects:
        lines.append("\n  No project is shown.")

    lines.append("\nREQUIREMENT COVERAGE")
    for row in plan.coverage:
        lines.append(f"  {row.requirement_id:4} {row.status.value:18} {row.text}")

    unsure = [c for c in plan.coverage if c.status is CoverageStatus.NEEDS_REVIEW]
    if unsure:
        lines.append("\nNEEDS YOUR REVIEW (not counted as covered)")
        lines += [_wrap(f"{c.requirement_id}: {c.message}", "  ") for c in unsure]
    missing = [c for c in plan.coverage if c.status is CoverageStatus.GAP]
    if missing:
        lines.append("\nMISSING SUPPORT")
        lines += [_wrap(f"{c.requirement_id}: {c.message}", "  ") for c in missing]
    if plan.excluded_projects:
        lines.append("\nNOT INCLUDED")
        lines += [_wrap(f"{e.name}: {e.reason}", "  ") for e in plan.excluded_projects]
    if plan.rejected_highlights:
        lines.append("\nDROPPED BY THE CHECKS [unsupported]")
        for rejected in plan.rejected_highlights:
            lines.append(_wrap(f"- {rejected.text}", "  "))
            lines += [f"      {i.code}: {i.message}" for i in rejected.issues]
    if plan.notices:
        lines.append("\nNOTICES")
        lines += [_wrap(f"- {n.message}", "  ") for n in plan.notices]
    return "\n".join(lines)


def _highlight_lines(
    highlight: Highlight, contributions: Mapping[tuple[str, str], str], project_id: str
) -> list[str]:
    who = "team work" if highlight.attribution is Attribution.TEAM else "own work"
    part = contributions.get((project_id, highlight.contribution_id or ""))
    label = f"{highlight.evidence_label.value}; {who}" + (f": {part}" if part else "")
    lines = [
        f"\n   {highlight.highlight_id} [{label}] for {', '.join(highlight.requirement_ids)}",
        _wrap(highlight.text, "      "),
    ]
    for citation in highlight.citations:
        where = ", ".join(
            part
            for part in (
                citation.path,
                f"page {citation.page}" if citation.page else "",
                citation.section,
                _lines(citation.start_line, citation.end_line),
            )
            if part
        )
        lines.append(f"      source {citation.source_id}: {where} ({citation.match})")
        lines.append(_wrap(f'"{" ".join(citation.quote.split())}"', "        "))
    if highlight.needs_review:
        lines.append("      NEEDS YOUR REVIEW before it counts as support")
    lines += [f"      ! {flag.code}: {flag.message}" for flag in highlight.review_flags]
    return lines


def _lines(start: int, end: int) -> str:
    return f"line {start}" if start == end else f"lines {start}-{end}"


def _run_line(run: RunInfo) -> str:
    model = run.generation_model
    if run.model_version not in ("", run.generation_model):
        model += f" (served {run.model_version})"
    calls = len(run.attempts)
    return (
        f"model {model}, prompt {run.prompt_version}, {calls} call(s), "
        f"{run.input_tokens} in / {run.output_tokens} out tokens, {run.duration_ms} ms"
    )


def _wrap(text: str, indent: str) -> str:
    return fill(text, width=_WIDTH, initial_indent=indent, subsequent_indent=indent + "  ")
