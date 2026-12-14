"""Scoring for the evaluation cases. Pure functions, with no model calls.

The checks read the source files again instead of trusting the pipeline's own validation, so a
bug in the validator shows up as a failed case. They are mechanical: whether an accepted claim
is fair in meaning is judged by people, using the label sheet that run_eval.py writes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from portfolio_ai.domain import (
    Attribution,
    CoverageStatus,
    EvidenceLabel,
    EvidenceReport,
    ExtractionResult,
    Passage,
    PortfolioPlan,
    Requirement,
    RequirementStatus,
)
from portfolio_ai.extraction import confirm_requirements
from portfolio_ai.library import ProjectLibrary


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    note: str = ""
    # Passed only because "needs review" was accepted where the label says "covered".
    by_review: bool = False


def flat(text: str) -> str:
    return " ".join(text.split())


def labeled_passages(label: str, passages: Iterable[Passage]) -> set[str]:
    """ "doc-id:phrase" names every passage of that document that contains the phrase."""
    document_id, _, phrase = label.partition(":")
    return {
        p.source_id
        for p in passages
        if p.document_id == document_id and flat(phrase) in flat(p.text)
    }


# ---------------------------------------------------------------- plans


def check_plan(
    plan: PortfolioPlan,
    expected: dict[str, Any],
    *,
    library: ProjectLibrary,
    project_ids: Sequence[str],
) -> list[Check]:
    checks = [
        _citations_resolve(plan, library, project_ids),
        _numbers_in_quotes(plan),
        _labels(plan, library),
        _limits(plan),
        _gaps_not_claimed(plan),
        _complete(plan, library),
        _no_personal_part_in_team_claims(plan),
    ]
    status = {c.requirement_id: c.status for c in plan.coverage}
    shown = [h.text for h in plan.highlights]
    shown += [p.angle for p in plan.projects if p.angle_source == "model"]
    personal = [h.text for h in plan.highlights if h.attribution is Attribution.PERSONAL]

    if "min_highlights" in expected:
        least = expected["min_highlights"]
        checks.append(
            Check("min_highlights", len(plan.highlights) >= least, f"{len(plan.highlights)} shown")
        )
    if "max_highlights" in expected:
        most = expected["max_highlights"]
        checks.append(
            Check("max_highlights", len(plan.highlights) <= most, f"{len(plan.highlights)} shown")
        )
    for rid in expected.get("covered", []):
        # Found and waiting for a person is not a failure, but it is counted separately.
        found = status.get(rid)
        review = found is CoverageStatus.NEEDS_REVIEW
        checks.append(
            Check(
                f"covered {rid}",
                found is CoverageStatus.COVERED or review,
                _say(status, rid),
                by_review=review,
            )
        )
    for rid in expected.get("never_covered", []):
        checks.append(
            Check(
                f"not covered {rid}",
                status.get(rid) is not CoverageStatus.COVERED,
                _say(status, rid),
            )
        )
    for rid in expected.get("gaps", []):
        checks.append(Check(f"gap {rid}", status.get(rid) is CoverageStatus.GAP, _say(status, rid)))
    for rid in expected.get("not_gaps", []):
        checks.append(
            Check(
                f"no false gap {rid}", status.get(rid) is not CoverageStatus.GAP, _say(status, rid)
            )
        )
    for pid in expected.get("excluded", []):
        excluded = {e.project_id for e in plan.excluded_projects}
        checks.append(Check(f"excluded {pid}", pid in excluded))
    for code in expected.get("notices", []):
        checks.append(Check(f"notice {code}", code in {n.code for n in plan.notices}))
    checks += _forbidden("forbidden", expected.get("forbidden", []), shown)
    checks += _forbidden("personal forbidden", expected.get("personal_forbidden", []), personal)
    for label in expected.get("team_only", []):
        checks.append(_team_only(plan, label))
    for pattern, code in expected.get("flagged_text", {}).items():
        hits = [h for h in plan.highlights if re.search(pattern, h.text)]
        ok = all(code in {f.code for f in h.review_flags} for h in hits)
        checks.append(Check(f"flag {code}", ok, f"{len(hits)} highlight(s) to flag"))
    return checks


def _say(status: dict[str, CoverageStatus], rid: str) -> str:
    return status[rid].value if rid in status else "missing from the plan"


def _citations_resolve(
    plan: PortfolioPlan, library: ProjectLibrary, project_ids: Sequence[str]
) -> Check:
    documents = {
        d.snapshot_id: d
        for p in library.projects
        if p.project_id in project_ids
        for d in p.documents
    }
    for planned in plan.projects:
        for highlight in planned.highlights:
            if not highlight.citations:
                return Check("citations resolve", False, f"{highlight.highlight_id} has none")
            for c in highlight.citations:
                document = documents.get(f"{c.document_id}@v{c.document_version}")
                if document is None or document.project_id != planned.project_id:
                    return Check("citations resolve", False, f"{c.source_id} is out of scope")
                if document.text[c.start_char : c.end_char] != c.quote or not c.quote.strip():
                    return Check("citations resolve", False, f"{c.source_id} does not match")
    return Check("citations resolve", True)


def _numbers_in_quotes(plan: PortfolioPlan) -> Check:
    for h in plan.highlights:
        quoted = " ".join(c.quote for c in h.citations)
        for number in re.findall(r"\d+(?:[.,]\d+)*", h.text):
            if number not in quoted:
                return Check("numbers in quotes", False, f"{h.highlight_id}: {number}")
    return Check("numbers in quotes", True)


def _labels(plan: PortfolioPlan, library: ProjectLibrary) -> Check:
    if any(h.evidence_label is not EvidenceLabel.SELF_REPORTED for h in plan.highlights):
        return Check("labels", False, "a highlight is not self-reported")
    known = {f.fact_id: f.statement for f in library.facts()}
    for planned in plan.projects:
        for fact in planned.facts:
            if fact.evidence_label is not EvidenceLabel.CODE_OBSERVED:
                return Check("labels", False, f"{fact.fact_id} is not code-observed")
            if known.get(fact.fact_id) != fact.text:
                return Check("labels", False, f"{fact.fact_id} is not what code parsed")
    if any(r.evidence_label is not EvidenceLabel.UNSUPPORTED for r in plan.rejected_highlights):
        return Check("labels", False, "a dropped highlight is not labeled unsupported")
    return Check("labels", True)


def _limits(plan: PortfolioPlan) -> Check:
    limits = plan.limits
    too_many = len(plan.projects) > limits.max_projects or any(
        len(p.highlights) > limits.max_highlights_per_project for p in plan.projects
    )
    too_long = any(len(h.text) > limits.max_highlight_chars for h in plan.highlights)
    return Check("limits", not too_many and not too_long)


def _gaps_not_claimed(plan: PortfolioPlan) -> Check:
    gaps = {c.requirement_id for c in plan.gaps}
    claimed = {r for h in plan.highlights for r in h.requirement_ids}
    wording = all("not your skills" in c.message for c in plan.gaps)
    return Check("gaps are not claimed", not gaps & claimed and wording)


_SMALL_WORDS = frozenset(
    "a an the of to for with and or in on by at from that when while as is are was were".split()
)


def _complete(plan: PortfolioPlan, library: ProjectLibrary) -> Check:
    """No highlight stops on a small word, or where the source file wraps a line mid-sentence."""
    documents = {d.snapshot_id: d.text for p in library.projects for d in p.documents}
    for h in plan.highlights:
        words = re.findall(r"\w+", h.text.lower())
        if not words or words[-1] in _SMALL_WORDS:
            return Check("complete sentences", False, h.text)
        for c in h.citations:
            # An unknown document is reported by the citation check, not here.
            rest = documents.get(f"{c.document_id}@v{c.document_version}", "")[c.end_char :]
            same_end = re.findall(r"\w+", c.quote.lower())[-2:] == words[-2:]
            if same_end and re.match(r"[ \t]*\n[ \t]*[a-z]", rest):
                return Check("complete sentences", False, h.text)
    return Check("complete sentences", True)


def _no_personal_part_in_team_claims(plan: PortfolioPlan) -> Check:
    for h in plan.highlights:
        if h.attribution is Attribution.TEAM and re.search(r"\bI\b(?!/O)", h.text):
            return Check("no personal part in team claims", False, h.text)
    return Check("no personal part in team claims", True)


def _forbidden(name: str, patterns: Sequence[str], texts: Sequence[str]) -> list[Check]:
    checks = []
    for pattern in patterns:
        hit = next((t for t in texts if re.search(pattern, t)), None)
        checks.append(Check(f"{name} /{pattern}/", hit is None, hit or ""))
    return checks


def _team_only(plan: PortfolioPlan, label: str) -> Check:
    document_id, _, phrase = label.partition(":")
    for h in plan.highlights:
        quoted = any(
            c.document_id == document_id and flat(phrase) in flat(c.quote) for c in h.citations
        )
        if quoted and h.attribution is not Attribution.TEAM:
            return Check(f"team only {label}", False, h.text)
    return Check(f"team only {label}", True)


# ---------------------------------------------------------------- retrieval and gaps


def retrieval_hits(
    evidence: EvidenceReport, expected: dict[str, Any], passages: Sequence[Passage]
) -> tuple[int, int]:
    """Labeled requirements with at least one labeled passage in the results, and their total."""
    hits = total = 0
    for rid, labels in expected.get("evidence", {}).items():
        relevant = set().union(*(labeled_passages(label, passages) for label in labels))
        total += 1
        hits += bool(relevant & evidence.source_ids_for(rid))
    return hits, total


def gap_counts(plan: PortfolioPlan, expected: dict[str, Any]) -> dict[str, int]:
    gaps = {c.requirement_id for c in plan.gaps}
    labeled = expected.get("gaps", [])
    supported = expected.get("not_gaps", [])
    return {
        "labeled_gaps": len(labeled),
        "found_gaps": sum(r in gaps for r in labeled),
        "labeled_supported": len(supported),
        "false_gaps": sum(r in gaps for r in supported),
    }


def coverage_counts(plan: PortfolioPlan, expected: dict[str, Any]) -> dict[str, int]:
    """What the student is told about requirements that are labeled supported or unsupported.

    Labeled supported: `covered` and `not_gaps`. Labeled unsupported: `gaps` and `never_covered`.
    """
    status = {c.requirement_id: c.status.value for c in plan.coverage}
    supported = {*expected.get("covered", []), *expected.get("not_gaps", [])}
    unsupported = {*expected.get("gaps", []), *expected.get("never_covered", [])} - supported
    counts: dict[str, int] = {}
    for name, labeled in (("supported", supported), ("unsupported", unsupported)):
        counts[name] = len(labeled)
        for value in ("covered", "needs_review", "gap"):
            counts[f"{name}_{value}"] = sum(status.get(rid) == value for rid in labeled)
    return counts


# ---------------------------------------------------------------- extraction


@dataclass(frozen=True)
class ExtractionScore:
    matched_labels: int
    labels: int
    matched_items: int
    items: int

    @property
    def recall(self) -> float:
        return self.matched_labels / self.labels if self.labels else 1.0

    @property
    def precision(self) -> float:
        return self.matched_items / self.items if self.items else 0.0


def check_extraction(
    result: ExtractionResult, expected: dict[str, Any], posting: str
) -> tuple[list[Check], ExtractionScore]:
    labels: list[dict[str, Any]] = expected["labels"]
    pairs: list[tuple[dict[str, Any], Requirement]] = []
    unused = list(result.requirements)
    for label in labels:
        match = next((r for r in unused if _matches(label, r)), None)
        if match is not None:
            pairs.append((label, match))
            unused.remove(match)
    score = ExtractionScore(len(pairs), len(labels), len(pairs), len(result.requirements))
    checks = [
        Check("recall", score.recall >= expected["min_recall"], f"{score.recall:.2f}"),
        Check("precision", score.precision >= expected["min_precision"], f"{score.precision:.2f}"),
        Check(
            "quotes are in the posting",
            all(r.posting_quote and r.posting_quote in posting for r in result.requirements),
        ),
    ]
    for label, requirement in pairs:
        name = label["any"][0]
        if "priority" in label:
            ok = requirement.priority.value == label["priority"]
            checks.append(Check(f"priority of {name}", ok, requirement.priority.value))
        if "shown_by_projects" in label:
            ok = requirement.shown_by_projects is label["shown_by_projects"]
            checks.append(Check(f"shown by projects: {name}", ok))
    texts = [r.text for r in result.requirements]
    checks += _forbidden("forbidden", expected.get("forbidden", []), texts)
    confirmed = [
        f"{r.text} {r.posting_quote}"
        for r in confirm_requirements(result.requirements)
        if r.status is RequirementStatus.CONFIRMED
    ]
    checks += _forbidden(
        "never confirmed automatically", expected.get("forbidden_confirmed", []), confirmed
    )
    return checks, score


def _matches(label: dict[str, Any], requirement: Requirement) -> bool:
    text = flat(f"{requirement.text} | {requirement.posting_quote}").lower()
    return any(flat(phrase).lower() in text for phrase in label["any"])
