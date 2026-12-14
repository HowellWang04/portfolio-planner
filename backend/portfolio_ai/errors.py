"""Errors raised by the pipeline.

`user_message` is safe to show in the interface. `detail` is for logs only: it may hold
provider messages, so never send it to the browser.
"""

from __future__ import annotations

from collections.abc import Sequence


class PipelineError(Exception):
    """Base class. Callers can catch this and keep the last valid plan."""

    def __init__(self, user_message: str, *, detail: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


class ConfigError(PipelineError):
    """Settings, sign-in, permissions or a model ID need attention from the team."""


class InputError(PipelineError):
    """The documents, posting or requirements cannot be used as given."""


class ConflictError(InputError):
    """The request is valid, but the portfolio is not ready for it yet."""


class NotFoundError(InputError):
    """The request names something that the plan does not have."""


class AccessDeniedError(PipelineError):
    """The request names a project the signed-in student does not own."""


class ModelUnavailableError(PipelineError):
    """The model timed out, is rate limited, or cannot be reached. Trying again may work."""


class ModelRefusedError(PipelineError):
    """The provider blocked the request or the answer."""


class InvalidModelOutputError(PipelineError):
    """The model answered, but not with anything usable, even after one retry."""

    def __init__(
        self, user_message: str, *, detail: str = "", problems: Sequence[str] = ()
    ) -> None:
        super().__init__(user_message, detail=detail)
        self.problems = tuple(problems)
