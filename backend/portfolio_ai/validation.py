"""Step 4: decide, in code, which parts of the model's plan may be shown.

Every rejected item keeps its reasons. Accepting an item means that its citations resolve to
the student's own snapshots and that no mechanical check found a problem. It does not mean
that the claim is true, which is why the quote always travels with it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from .domain import (
    Attribution,
    Citation,
    ContributionMark,
    EvidenceLabel,
    Highlight,
    Issue,
    Passage,
    PlanLimits,
    Project,
    RejectedHighlight,
    Requirement,
    SourceDocument,
)
from .facts import VersionConflict
from .textchecks import (
    MIN_CLOSENESS,
    Quoted,
    borrowed_words,
    clean_claim,
    closeness,
    content_stems,
    credited_people,
    describes_instead_of_acting,
    drop_leading_pronoun,
    drops_set_aside,
    find_quote,
    has_link_or_markup,
    has_negation,
    has_team_wording,
    is_cut_off,
    looks_like_instruction,
    mentions_self,
    name_issues,
    negation_after,
    negation_before,
    number_issues,
    says_not_done,
    set_aside,
    stops_at_line_break,
    unmentioned_names,
    usable_for_personal_claim,
    vocabulary_issues,
)
from .wire import CitationItem, HighlightItem, PlanAnswer


@dataclass(frozen=True, slots=True)
class PlanContext:
    """What this request was allowed to use. Anything outside it is rejected."""

    projects: Mapping[str, Project]
    passages: Mapping[str, Passage]
    documents: Mapping[str, SourceDocument]
    requirements: Mapping[str, Requirement]
    candidates: Mapping[str, Sequence[str]]
    limits: PlanLimits
    weak: Mapping[str, frozenset[str]] = field(default_factory=dict)
    fact_ids: frozenset[str] = frozenset()
    conflicts: tuple[VersionConflict, ...] = ()


@dataclass(slots=True)
class AcceptedProject:
    project: Project
    angle: str
    highlights: list[Highlight] = field(default_factory=list)


@dataclass(slots=True)
class PlanOutcome:
    projects: list[AcceptedProject] = field(default_factory=list)
    rejected: list[RejectedHighlight] = field(default_factory=list)
    judged_unsupported: set[str] = field(default_factory=set)
    proposed: int = 0
    proposed_citations: int = 0
    valid_citations: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> int:
        return sum(len(p.highlights) for p in self.projects)

    @property
    def dropped(self) -> tuple[str, ...]:
        return tuple(f"{r.text} [{', '.join(i.code for i in r.issues)}]" for r in self.rejected)


# Dropped and reported, but not worth a second model call.
_NO_RETRY = {"DUPLICATE_HIGHLIGHT", "HIGHLIGHT_LIMIT", "PROJECT_LIMIT", "DUPLICATE_PROJECT"}


def validate_plan(answer: PlanAnswer, ctx: PlanContext) -> PlanOutcome:
    outcome = PlanOutcome()
    for assessment in answer.requirement_assessments:
        if assessment.requirement_id in ctx.requirements and not assessment.supported:
            outcome.judged_unsupported.add(assessment.requirement_id)

    seen_text: set[str] = set()
    seen_projects: set[str] = set()
    for p_index, proposal in enumerate(answer.projects):
        project = ctx.projects.get(proposal.project_id)
        blocked = _project_issue(proposal.project_id, project, seen_projects, outcome, ctx)
        if proposal.highlights:  # an entry without any does not use up its project
            seen_projects.add(proposal.project_id)
        accepted = AcceptedProject(project, proposal.angle) if project is not None else None
        for h_index, item in enumerate(proposal.highlights):
            outcome.proposed += 1
            where = f"projects.{p_index}.highlights.{h_index}"
            if blocked is not None or project is None or accepted is None:
                issues = [blocked] if blocked else []
                _reject(outcome, proposal.project_id, item, issues, where)
                continue
            highlight, issues = _check_highlight(item, project, outcome, ctx)
            if highlight is not None and highlight.text.casefold() in seen_text:
                issues = [_issue("DUPLICATE_HIGHLIGHT", "The same highlight is already listed.")]
            elif (
                highlight is not None
                and len(accepted.highlights) >= ctx.limits.max_highlights_per_project
            ):
                most = ctx.limits.max_highlights_per_project
                issues = [_issue("HIGHLIGHT_LIMIT", f"Only {most} per project are kept.")]
            if highlight is None or issues:
                _reject(outcome, proposal.project_id, item, issues, where)
                continue
            seen_text.add(highlight.text.casefold())
            accepted.highlights.append(highlight)
        if accepted is not None and accepted.highlights:
            outcome.projects.append(accepted)
    return outcome


def _project_issue(
    project_id: str,
    project: Project | None,
    seen: set[str],
    outcome: PlanOutcome,
    ctx: PlanContext,
) -> Issue | None:
    if project is None:
        return _issue("UNKNOWN_PROJECT", "This project was not part of the request.")
    if project_id in seen:
        return _issue("DUPLICATE_PROJECT", "This project is already in the plan.")
    if len(outcome.projects) >= ctx.limits.max_projects:
        return _issue("PROJECT_LIMIT", f"Only {ctx.limits.max_projects} projects are kept.")
    return None


def _reject(
    outcome: PlanOutcome, project_id: str, item: HighlightItem, issues: Sequence[Issue], where: str
) -> None:
    outcome.rejected.append(
        RejectedHighlight(
            project_id=project_id[:64], text=clean_claim(item.text)[:400], issues=tuple(issues)
        )
    )
    outcome.problems += [
        f"{where}: {i.code}: {i.message}" for i in issues if i.code not in _NO_RETRY
    ]


def _issue(code: str, message: str) -> Issue:
    return Issue(code=code, message=message)


# ---------------------------------------------------------------- one highlight


def check_highlight(
    item: HighlightItem, project: Project, ctx: PlanContext
) -> tuple[Highlight | None, list[Issue]]:
    """Every check a proposed highlight gets, for a highlight that is not part of a whole plan.

    Edits and revisions use it, so that changed wording passes exactly the checks that generated
    wording does. The highlight comes back as "H0" with no confirmation: the caller sets both.
    """
    return _check_highlight(item, project, PlanOutcome(), ctx)


def _check_highlight(
    item: HighlightItem, project: Project, outcome: PlanOutcome, ctx: PlanContext
) -> tuple[Highlight | None, list[Issue]]:
    text = clean_claim(item.text)
    if item.attribution == "personal":
        text = drop_leading_pronoun(text)
    issues = _text_issues(text, ctx.limits)
    citations, citation_issues = _check_citations(item.citations, project, outcome, ctx)
    issues += citation_issues
    if project.is_team and item.attribution == "personal":
        citations = _without_team_citations(text, citations, ctx)
    requirement_ids, requirement_issues = _check_requirements(
        item, citations, project, outcome, ctx
    )
    issues += requirement_issues
    attribution = Attribution(item.attribution)
    flags: list[Issue] = []
    if citations and text:
        quotes = [c.quote for c in citations]
        sources = [_in_passage(c, ctx) for c in citations]
        attribution_issues, flags = _check_attribution(item, text, quotes, sources, project)
        issues += attribution_issues
        issues += _claim_issues(text, quotes, sources, project, attribution)
        if is_cut_off(text) or any(
            stops_at_line_break(text, ctx.documents[_snapshot(c)].text, c.end_char)
            for c in citations
        ):
            issues.append(_issue("CUT_OFF", "The highlight stops in the middle of a sentence."))
        flags += _review_flags(text, citations, requirement_ids, ctx)
    if issues:
        return None, issues
    return (
        Highlight(
            highlight_id="H0",  # numbered when the plan is assembled
            text=text,
            requirement_ids=tuple(requirement_ids),
            attribution=attribution,
            contribution_id=item.contribution_id if project.is_team else None,
            # The label comes from the kind of source. The model has no say in it.
            evidence_label=EvidenceLabel.SELF_REPORTED,
            citations=tuple(citations),
            review_flags=tuple(flags),
        ),
        [],
    )


def _in_passage(citation: Citation, ctx: PlanContext) -> Quoted:
    passage = ctx.passages[citation.source_id]
    start = citation.start_char - passage.start_char
    return Quoted(passage.text, start, start + len(citation.quote))


def _without_team_citations(
    text: str, citations: Sequence[Citation], ctx: PlanContext
) -> list[Citation]:
    """Drop a citation that is only about the team, if the personal claim stands without it.

    Shown beside a personal highlight, a team result would read as the student's own. A citation
    that the claim needs, such as "we chose Python" for the name Python, stays.
    """
    kept = list(citations)
    for citation in citations:
        rest = [c for c in kept if c is not citation]
        if not rest or usable_for_personal_claim([_in_passage(citation, ctx)]):
            continue
        quotes = [c.quote for c in rest]
        if not name_issues(text, quotes) and closeness(text, quotes) >= MIN_CLOSENESS:
            kept = rest
    return kept


def _snapshot(citation: Citation) -> str:
    return f"{citation.document_id}@v{citation.document_version}"


def _text_issues(text: str, limits: PlanLimits) -> list[Issue]:
    issues = []
    if not text:
        issues.append(_issue("EMPTY_TEXT", "The highlight is empty."))
    if len(text) > limits.max_highlight_chars:
        issues.append(
            _issue(
                "TEXT_TOO_LONG", f"The highlight is over {limits.max_highlight_chars} characters."
            )
        )
    if describes_instead_of_acting(text):
        issues.append(
            _issue("NOT_AN_ACTION", "Say what was done, starting with a past-tense verb.")
        )
    if has_link_or_markup(text) or any(ord(ch) < 32 for ch in text):
        issues.append(_issue("LINK_OR_MARKUP", "The highlight must be plain words on one line."))
    return issues


def _check_citations(
    items: Sequence[CitationItem], project: Project, outcome: PlanOutcome, ctx: PlanContext
) -> tuple[list[Citation], list[Issue]]:
    outcome.proposed_citations += len(items)
    if not items:
        return [], [_issue("NO_CITATION", "The highlight has no citation.")]
    if len(items) > ctx.limits.max_citations_per_highlight:
        most = ctx.limits.max_citations_per_highlight
        return [], [_issue("TOO_MANY_CITATIONS", f"Use at most {most} citations.")]
    citations: list[Citation] = []
    issues: list[Issue] = []
    for item in items:
        citation, issue = _resolve(item, project, ctx)
        if citation is not None:
            outcome.valid_citations += 1
            if citation not in citations:
                citations.append(citation)
        if issue is not None:
            issues.append(issue)
    return citations, issues


def _resolve(
    item: CitationItem, project: Project, ctx: PlanContext
) -> tuple[Citation | None, Issue | None]:
    """A citation is valid only if it points at text this request was given."""
    source_id = item.source_id.strip()
    if source_id in ctx.fact_ids:
        return None, _issue(
            "FACT_CITED_AS_SOURCE",
            "A code-observed fact cannot support a written claim; it is shown on its own.",
        )
    passage = ctx.passages.get(source_id)
    if passage is None:
        return None, _issue(
            "UNKNOWN_SOURCE", f"source_id '{source_id[:60]}' was not provided for this request."
        )
    if passage.project_id != project.project_id:
        return None, _issue("SOURCE_OF_OTHER_PROJECT", "The source belongs to another project.")
    document = ctx.documents.get(f"{passage.document_id}@v{passage.document_version}")
    if document is None or document.text[passage.start_char : passage.end_char] != passage.text:
        return None, _issue("SNAPSHOT_CHANGED", "The source no longer matches its saved snapshot.")

    span = find_quote(passage.text, item.quote)
    if span is None:
        return None, _issue("QUOTE_NOT_FOUND", f"The quote is not in {source_id}.")
    quote = passage.text[span.start : span.end]
    if len(quote) < ctx.limits.min_quote_chars or len(quote.split()) < 3:
        return None, _issue("QUOTE_TOO_SHORT", "The quote is too short to support a claim.")
    if len(quote) > ctx.limits.max_quote_chars:
        return None, _issue(
            "QUOTE_TOO_LONG", f"The quote is over {ctx.limits.max_quote_chars} characters."
        )
    if negation_before(passage.text, span.start):
        return None, _issue(
            "NEGATION_LEFT_OUT", "The quote leaves out a 'not' that comes before it."
        )
    if negation_after(passage.text, span.start, span.end):
        return None, _issue(
            "NEGATION_LEFT_OUT", "The quote leaves out words after it that say it was not so."
        )
    if set_aside(passage.text, span.start, span.end) == "denied":
        return None, _issue(
            "NEGATION_LEFT_OUT", "The sentence says that this was given up or left unfinished."
        )
    start, end = passage.start_char + span.start, passage.start_char + span.end
    return (
        Citation(
            source_id=passage.source_id,
            document_id=passage.document_id,
            document_version=passage.document_version,
            document_sha256=document.sha256,
            path=passage.path,
            section=passage.section,
            page=passage.page,
            start_line=document.text.count("\n", 0, start) + 1,
            end_line=document.text.count("\n", 0, end) + 1,
            start_char=start,
            end_char=end,
            quote=quote,
            match="exact" if span.exact else "whitespace",
        ),
        None,
    )


def _check_requirements(
    item: HighlightItem,
    citations: Sequence[Citation],
    project: Project,
    outcome: PlanOutcome,
    ctx: PlanContext,
) -> tuple[list[str], list[Issue]]:
    """Keep a requirement only if a cited passage was retrieved for it, and if any technology it
    names appears somewhere in the project's own documents.

    A requirement with no candidates (a gap) can therefore never be claimed as covered, and a
    Docker project cannot cover Kubernetes just because the two look similar.
    """
    cited = {c.source_id for c in citations}
    own_words = project.narrative_text
    kept: list[str] = []
    for requirement_id in dict.fromkeys(item.requirement_ids):
        requirement = ctx.requirements.get(requirement_id)
        if requirement is None or requirement_id in outcome.judged_unsupported:
            continue
        if unmentioned_names(requirement.text, own_words):
            continue
        if cited & set(ctx.candidates.get(requirement_id, ())):
            kept.append(requirement_id)
    if kept or not citations:
        return kept, []
    return [], [
        _issue(
            "REQUIREMENT_NOT_SUPPORTED",
            "The cited passages do not support any requirement this highlight names.",
        )
    ]


def _check_attribution(
    item: HighlightItem,
    text: str,
    quotes: Sequence[str],
    sources: Sequence[Quoted],
    project: Project,
) -> tuple[list[Issue], list[Issue]]:
    issues: list[Issue] = []
    flags: list[Issue] = []
    if not project.is_team:
        if item.attribution == "team":
            issues.append(_issue("TEAM_CLAIM_IN_SOLO_PROJECT", "This project has no team."))
        elif borrowed := borrowed_words(text, sources, is_team_project=False):
            issues.append(_not_own_work(borrowed))
        elif any(
            borrowed_words(text, sources, is_team_project=False, named_people=True, sure=sure)
            for sure in (True, False)
        ):
            # In a solo project the name may be the student's own. Code does not know it.
            flags.append(_named_person(sources))
        return issues, flags

    contribution = project.contribution(item.contribution_id or "")
    if item.contribution_id and contribution is None:
        issues.append(_issue("UNKNOWN_CONTRIBUTION", "contribution_id is not in this project."))
    if item.attribution == "team":
        if not has_team_wording(text):
            issues.append(_issue("TEAM_WORDING_MISSING", "Team work must be written as team work."))
        if mentions_self(text):
            # Otherwise "With my team, ... and I wrote ..." would skip the Mine check.
            issues.append(
                _issue(
                    "PERSONAL_PART_IN_TEAM_CLAIM",
                    "Write the student's own part as a separate personal highlight.",
                )
            )
        return issues, flags

    if contribution is None:
        issues.append(
            _issue("PERSONAL_NEEDS_CONTRIBUTION", "A personal claim must name a part marked Mine.")
        )
    elif contribution.mark is not ContributionMark.MINE:
        mark = contribution.mark.value.replace("_", " ")
        issues.append(
            _issue("NOT_MARKED_MINE", f"The student marked this part '{mark}', not 'mine'.")
        )
    borrowed = borrowed_words(text, sources)
    if not usable_for_personal_claim(sources):
        issues.append(
            _issue(
                "PERSONAL_FROM_TEAM_SOURCE",
                "The quote describes work by the team or by someone else.",
            )
        )
    elif borrowed:
        issues.append(_not_own_work(borrowed))
    elif borrowed_words(text, sources, sure=False):
        flags.append(_named_person(sources))
    if contribution is not None and not issues:
        related = content_stems(contribution.text) & content_stems("\n".join([text, *quotes]))
        if not related:
            flags.append(
                _issue(
                    "CHECK_CONTRIBUTION",
                    f"Check that this is part of '{contribution.text}', which you marked Mine.",
                )
            )
    return issues, flags


def _named_person(sources: Sequence[Quoted]) -> Issue:
    texts = dict.fromkeys(source.text for source in sources)
    who = ", ".join(credited_people("\n\n".join(texts))[:3]) or "someone by name"
    return _issue("NAMED_PERSON", f"The source credits {who}. Check that this is your own work.")


def _not_own_work(words: Sequence[str]) -> Issue:
    return _issue(
        "PERSONAL_FROM_TEAM_SOURCE",
        "The quote says this only about the team, someone else, or material that came from "
        f"elsewhere: {', '.join(words)}. Leave it out, or write that part as team work.",
    )


def _claim_issues(
    text: str,
    quotes: Sequence[str],
    sources: Sequence[Quoted],
    project: Project,
    attribution: Attribution,
) -> list[Issue]:
    # In a team project, a personal claim may not take its numbers or results from a sentence
    # about the whole team.
    grounds = list(quotes)
    if project.is_team and attribution is Attribution.PERSONAL:
        grounds = usable_for_personal_claim(sources)
    issues = number_issues(text, grounds)
    issues += vocabulary_issues(text, grounds, is_team_project=project.is_team)
    issues += name_issues(text, quotes)
    if has_negation("\n".join(quotes)) and not has_negation(text):
        issues.append(
            _issue("NEGATION_DROPPED", "The quote contains a 'not' that the claim leaves out.")
        )
    elif drops_set_aside(text, quotes) == "denied":
        issues.append(
            _issue("NEGATION_DROPPED", "The quote says that this was given up or left unfinished.")
        )
    if closeness(text, quotes) < MIN_CLOSENESS:
        issues.append(
            _issue("TOO_FAR_FROM_QUOTE", "Most of the claim's words are not in its quote.")
        )
    return issues


def _review_flags(
    text: str, citations: Sequence[Citation], requirement_ids: Sequence[str], ctx: PlanContext
) -> list[Issue]:
    """Doubts that code cannot settle. Those in REVIEW_FIRST keep a highlight from counting."""
    flags = []
    joined = "\n".join(c.quote for c in citations)
    cited = {c.source_id for c in citations}
    for requirement_id in requirement_ids:
        requirement = ctx.requirements[requirement_id]
        # Often fine ("REST APIs" and "endpoints in FastAPI"), but only a person can tell.
        if not content_stems(requirement.text) & content_stems(f"{text}\n{joined}"):
            flags.append(
                _issue(
                    "CHECK_REQUIREMENT",
                    f"Shares no words with {requirement_id} ({requirement.text}). Check that it "
                    "really shows this.",
                )
            )
        matched = cited & set(ctx.candidates.get(requirement_id, ()))
        if matched and matched <= ctx.weak.get(requirement_id, frozenset()):
            flags.append(
                _issue(
                    "WEAK_MATCH",
                    f"Its source is only a weak match for {requirement_id} ({requirement.text}). "
                    "Check that it shows this.",
                )
            )
    asked = "\n".join(ctx.requirements[r].text for r in requirement_ids)
    stuffed = [
        word
        for word in dict.fromkeys(re.findall(r"[A-Za-z]{4,}", text.lower()))
        if content_stems(word) & content_stems(asked) - content_stems(joined)
    ]
    if stuffed:
        flags.append(
            _issue(
                "WORD_FROM_POSTING",
                f"{', '.join(stuffed)}: from the posting, not from your document. Check that it is "
                "true.",
            )
        )
    unclear = drops_set_aside(text, [c.quote for c in citations]) or any(
        set_aside(source.text, source.start, source.end)
        for source in (_in_passage(c, ctx) for c in citations)
    )
    if unclear:
        flags.append(
            _issue(
                "SAYS_NOT_DONE",
                "The source may say that this was given up or left unfinished. Check it.",
            )
        )
    elif says_not_done(text):
        flags.append(
            _issue(
                "SAYS_NOT_DONE",
                "This says that something was not done or is not so. Check what it shows.",
            )
        )
    if looks_like_instruction(joined):
        flags.append(
            _issue(
                "SOURCE_READS_LIKE_INSTRUCTION", "The quote reads like an instruction. Check it."
            )
        )
    if any(
        _snapshot(c) == conflict.snapshot_id
        and c.start_char < conflict.end_char
        and conflict.start_char < c.end_char
        for c in citations
        for conflict in ctx.conflicts
    ):
        flags.append(
            _issue("VERSION_CONFLICT", "A manifest declares a different version from this quote.")
        )
    return flags


# ---------------------------------------------------------------- the angle


def angle_is_supported(
    angle: str,
    *,
    highlights: Sequence[Highlight],
    requirements: Mapping[str, Requirement],
    project: Project,
    limits: PlanLimits,
) -> bool:
    """The angle has no citation of its own, so it may only use what the highlights establish."""
    text = clean_claim(angle)
    if not text or len(text) > limits.max_angle_chars or has_link_or_markup(text):
        return False
    quotes = [c.quote for h in highlights for c in h.citations]
    # A requirement that still needs the student's review lends the angle no words.
    covered = {r for h in highlights if not h.needs_review for r in h.requirement_ids}
    wording = [*quotes, *(requirements[r].text for r in covered if r in requirements)]
    if number_issues(text, quotes) or name_issues(text, wording) or looks_like_instruction(text):
        return False
    if vocabulary_issues(text, quotes, is_team_project=project.is_team):
        return False
    waiting = {r for h in highlights for r in h.requirement_ids} - covered
    unsettled = " ".join(requirements[r].text for r in waiting if r in requirements)
    if content_stems(text) & (content_stems(unsettled) - content_stems("\n".join(wording))):
        return False
    return closeness(text, wording) >= MIN_CLOSENESS
