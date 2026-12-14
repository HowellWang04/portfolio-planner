"""Step 1: turn a job posting into separate requirements, each quoted from the posting.

The result is a suggestion. Every requirement starts unconfirmed, and only the student
confirms, edits or dismisses it before anything else happens.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from .domain import (
    ExtractionResult,
    Issue,
    RejectedRequirement,
    Requirement,
    RequirementPriority,
    RequirementStatus,
    RunInfo,
)
from .errors import InputError, InvalidModelOutputError
from .prompts import (
    EXTRACTION_SYSTEM,
    MAX_POSTING_QUOTE_CHARS,
    MAX_REQUIREMENT_CHARS,
    MAX_REQUIREMENTS,
    PROMPT_VERSION,
    extraction_prompt,
)
from .providers.base import GenerationRequest, TextGenerator
from .steps import run_step
from .textchecks import (
    clean_claim,
    content_stems,
    find_quote,
    has_link_or_markup,
    looks_like_instruction,
    negation_after,
    negation_before,
    number_issues,
)
from .wire import RequirementItem, RequirementList

MAX_POSTING_CHARS = 20_000
# Only these can be beyond what projects show. The model sometimes says so of a practice such as
# code review, which would dismiss a requirement that a project may support.
_CONDITIONS = {"education", "eligibility", "other"}
# "Kubernetes experience is not required." "Must not require sponsorship" is a condition instead.
_NOT_ASKED = re.compile(
    r"(?:\bnot|n['\u2019]t|\bnever|\bno\s+longer)\s+(?:(?!only\b|just\b|merely\b)\w+\s+){0,2}?"
    r"(?:required|requirement|needed|necessary|expected|mandatory|essential|prerequisite|a\s+must)\b"
    r"|\b(?:we|you|role|position|job|it|this|team)\s+(?:do(?:es)?\s+not|do(?:es)?n['\u2019]t)\s+"
    r"(?:need|require|expect|ask\s+for|look\s+for)\b(?![^.;\n]{0,30}\b(?:sponsorship|visa)\b)"
    r"|\bno\s+(?:[\w+#./-]+\s+){0,6}?(?:is\s+|are\s+)?(?:required|needed|necessary|expected)\b"
    r"|\b(?:is|are)\s+no\s+(?:requirement|prerequisite|must)\b"
    r"|\bno\s+(?:need|requirement)\b",
    re.I,
)
# "Not required but a plus" is still worth listing, as preferred.
_STILL_WELCOME = re.compile(
    r"\b(?:a\s+(?:\w+\s+)?plus|preferred|bonus|nice\s+to\s+have|helpful|desirable|desired|welcome"
    r"|an?\s+advantage|beneficial|appreciated)\b",
    re.I,
)
_SENTENCE_END = re.compile(r"[.!?;](?=\s|$)|\n\s*\n|\n\s*(?:[-*•]|\d+[.)])\s+")
# Dropped and reported, but not worth a second model call.
_NO_RETRY = {"DUPLICATE", "OVER_LIMIT"}


@dataclass(slots=True)
class _Outcome:
    requirements: list[Requirement] = field(default_factory=list)
    rejected: list[RejectedRequirement] = field(default_factory=list)
    proposed: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> int:
        return len(self.requirements)


def extract_requirements(posting: str, generator: TextGenerator) -> ExtractionResult:
    text = posting.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()
    if not text:
        raise InputError("Paste a job posting first.")
    if len(text) > MAX_POSTING_CHARS:
        raise InputError(f"The posting is longer than {MAX_POSTING_CHARS:,} characters.")

    report = run_step(
        generator,
        GenerationRequest(
            task="extract_requirements",
            system=EXTRACTION_SYSTEM,
            prompt=extraction_prompt(text),
            response_model=RequirementList,
            stand_in=text,
        ),
        RequirementList,
        lambda answer: _evaluate(answer, text),
    )
    if report.best is None or report.best.accepted == 0:
        raise InvalidModelOutputError(
            "The AI model could not list requirements from this posting. "
            "Try again, or add them by hand.",
            problems=report.problems,
        )
    return ExtractionResult(
        requirements=tuple(report.best.requirements),
        rejected=tuple(report.best.rejected),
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


def confirm_requirements(
    requirements: Iterable[Requirement],
    *,
    not_applicable: Iterable[str] = (),
) -> list[Requirement]:
    """Stand in for the student's check in the CLI, evaluation and tests.

    Conditions that projects cannot show become not applicable. Text that reads like an
    instruction stays unconfirmed, so it goes no further without a person.
    """
    skip = set(not_applicable)
    checked = []
    for requirement in requirements:
        status = RequirementStatus.CONFIRMED
        if requirement.requirement_id in skip or not requirement.shown_by_projects:
            status = RequirementStatus.NOT_APPLICABLE
        elif requirement.looks_like_instruction:
            status = RequirementStatus.UNCONFIRMED
        checked.append(requirement.model_copy(update={"status": status}))
    return checked


def _evaluate(answer: RequirementList, posting: str) -> _Outcome:
    outcome = _judge(answer, posting)
    if not outcome.accepted and not outcome.problems:
        outcome.problems.append(
            "requirements: EMPTY_LIST: No requirement was listed. List what the posting asks for."
        )
    return outcome


def _judge(answer: RequirementList, posting: str) -> _Outcome:
    outcome = _Outcome(proposed=len(answer.requirements))
    seen: set[str] = set()
    for position, item in enumerate(answer.requirements):
        quote, issues = _check(item, posting)
        text = clean_claim(item.text)
        if not issues and text.casefold() in seen:
            issues = [Issue(code="DUPLICATE", message="The same requirement is already listed.")]
        if not issues and len(outcome.requirements) >= MAX_REQUIREMENTS:
            issues = [Issue(code="OVER_LIMIT", message=f"Only {MAX_REQUIREMENTS} are kept.")]
        if issues:
            outcome.rejected.append(
                RejectedRequirement(
                    text=text[:400], posting_quote=item.posting_quote[:400], issues=tuple(issues)
                )
            )
            outcome.problems += [
                f"requirements.{position}: {i.code}: {i.message}"
                for i in issues
                if i.code not in _NO_RETRY
            ]
            continue
        seen.add(text.casefold())
        outcome.requirements.append(
            Requirement(
                requirement_id=f"R{len(outcome.requirements) + 1}",
                text=text,
                priority=RequirementPriority(item.priority),
                category=item.category,
                shown_by_projects=item.shown_by_projects or item.category not in _CONDITIONS,
                posting_quote=quote,
                looks_like_instruction=looks_like_instruction(f"{text}\n{quote}"),
            )
        )
    return outcome


def _sentence(text: str, start: int, end: int) -> tuple[str, int]:
    """The sentence, or list item, around a quote, and where it starts."""
    begin = 0
    for match in _SENTENCE_END.finditer(text, 0, start):
        begin = match.end()
    stop = _SENTENCE_END.search(text, max(end - 1, start))
    return text[begin : stop.start() if stop else len(text)], begin


def _check(item: RequirementItem, posting: str) -> tuple[str, list[Issue]]:
    text = clean_claim(item.text)
    issues: list[Issue] = []
    if not text:
        issues.append(Issue(code="EMPTY_TEXT", message="text is empty."))
    if len(text) > MAX_REQUIREMENT_CHARS:
        issues.append(
            Issue(code="TEXT_TOO_LONG", message=f"text is over {MAX_REQUIREMENT_CHARS} characters.")
        )
    if has_link_or_markup(text):
        issues.append(Issue(code="LINK_OR_MARKUP", message="text must be plain words."))
    span = find_quote(posting, item.posting_quote)
    if span is None:
        issues.append(
            Issue(code="QUOTE_NOT_IN_POSTING", message="posting_quote is not in the posting.")
        )
        return "", issues
    quote = posting[span.start : span.end]
    if len(quote) > MAX_POSTING_QUOTE_CHARS:
        issues.append(
            Issue(
                code="QUOTE_TOO_LONG",
                message=f"posting_quote is over {MAX_POSTING_QUOTE_CHARS} characters.",
            )
        )
    sentence, at = _sentence(posting, span.start, span.end)
    welcome = item.priority == "preferred" and _STILL_WELCOME.search(sentence) is not None
    if negation_before(posting, span.start) or (
        not welcome and negation_after(posting, span.start, span.end)
    ):
        issues.append(
            Issue(code="NEGATION_LEFT_OUT", message="The posting says this is not required.")
        )
    elif not welcome and any(
        at + m.start() < span.end and span.start < at + m.end()
        for m in _NOT_ASKED.finditer(sentence)
    ):
        issues.append(
            Issue(code="NOT_REQUIRED", message="The quote says that this is not required.")
        )
    text_stems, quote_stems = content_stems(text), content_stems(quote)
    if text_stems and quote_stems and not text_stems & quote_stems:
        issues.append(
            Issue(code="TEXT_NOT_FROM_QUOTE", message="text does not restate its posting_quote.")
        )
    issues += [i for i in number_issues(text, [quote]) if i.code == "NUMBER_NOT_IN_QUOTE"]
    return quote, issues
