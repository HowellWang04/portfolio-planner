"""One model step: ask, validate, retry once with the problems, keep the best valid answer.

Schema failures and rejected items both trigger the single retry. The better attempt wins, so
a worse second answer cannot lose a good first one. Every attempt is recorded.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Protocol

from pydantic import BaseModel, ValidationError

from .domain import AttemptSummary
from .errors import ModelRefusedError, ModelUnavailableError
from .prompts import retry_feedback
from .providers.base import GenerationRequest, TextGenerator

MAX_ATTEMPTS = 2
_MAX_HISTORY_CHARS = 40_000


class Outcome(Protocol):
    @property
    def proposed(self) -> int: ...

    @property
    def accepted(self) -> int: ...

    @property
    def problems(self) -> Sequence[str]: ...


@dataclass(slots=True)
class StepReport[T]:
    best: T | None = None
    attempts: list[AttemptSummary] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    model_version: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    duration_ms: int = 0


def run_step[A: BaseModel, T: Outcome](
    generator: TextGenerator,
    request: GenerationRequest,
    answer_type: type[A],
    evaluate: Callable[[A], T],
) -> StepReport[T]:
    report: StepReport[T] = StepReport()
    for number in range(1, MAX_ATTEMPTS + 1):
        try:
            result = generator.generate(request)
        except (ModelUnavailableError, ModelRefusedError) as error:
            # A failed retry must not throw away a usable first answer.
            if report.best is None or report.best.accepted == 0:
                raise
            report.attempts.append(
                AttemptSummary(attempt=number, schema_valid=False, problems=(error.user_message,))
            )
            break
        report.model_version = result.model_version or report.model_version
        report.input_tokens += result.input_tokens
        report.output_tokens += result.output_tokens
        report.duration_ms += result.duration_ms

        try:
            answer = answer_type.model_validate_json(result.text)
        except ValidationError as error:
            problems = _schema_problems(error, truncated=result.truncated)
            report.attempts.append(
                AttemptSummary(attempt=number, schema_valid=False, problems=tuple(problems))
            )
        else:
            outcome = evaluate(answer)
            problems = list(outcome.problems)
            report.attempts.append(
                AttemptSummary(
                    attempt=number,
                    schema_valid=True,
                    proposed=outcome.proposed,
                    accepted=outcome.accepted,
                    proposed_citations=getattr(outcome, "proposed_citations", 0),
                    valid_citations=getattr(outcome, "valid_citations", 0),
                    problems=tuple(problems),
                    dropped=getattr(outcome, "dropped", ()),
                )
            )
            if report.best is None or _rank(outcome) >= _rank(report.best):
                report.best = outcome
                report.problems = problems
        if not problems:
            break
        if report.best is None:
            report.problems = problems
        request = replace(
            request,
            previous_answer=result.text[:_MAX_HISTORY_CHARS] or "(empty answer)",
            feedback=retry_feedback(problems),
        )
    return report


def _rank(outcome: Outcome) -> tuple[int, int]:
    return outcome.accepted, -len(outcome.problems)


def _schema_problems(error: ValidationError, *, truncated: bool) -> list[str]:
    if truncated:
        return ["The answer was cut off before the JSON ended. Return fewer, shorter items."]
    problems = []
    for item in error.errors(include_input=False, include_url=False)[:10]:
        where = ".".join(str(part) for part in item["loc"]) or "answer"
        problems.append(f"{where}: {item['msg']}")
    return problems
