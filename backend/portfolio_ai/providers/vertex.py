"""Gemini and text embeddings on Vertex AI, through the google-genai SDK.

Sign-in uses Application Default Credentials: the developer's own login locally, the attached
service account on the VM. There is no API key, and nothing here runs in the browser.
Provider errors are turned into pipeline errors so that callers can show a useful message
and keep the last valid plan.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any

from google import genai
from google.auth import exceptions as auth_errors
from google.genai import errors, types
from pydantic import BaseModel

from ..config import Settings
from ..errors import (
    ConfigError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
    PipelineError,
)
from .base import GenerationRequest, GenerationResult

logger = logging.getLogger("portfolio_ai.vertex")

_LOGIN = "Run `gcloud auth application-default login` and try again."
_REFUSED = {
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
    types.FinishReason.MODEL_ARMOR,
}


def make_client(
    settings: Settings,
    location: str,
    *,
    http_client: Any = None,
    credentials: Any = None,
    retry_delay: float = 1.0,
) -> genai.Client:
    """The keyword arguments are for tests, which run the real SDK without a network."""
    settings.require_vertex()
    options = types.HttpOptions(
        timeout=int(settings.timeout_seconds * 1000),
        # The SDK does not retry unless asked. This covers timeouts, 429 and 5xx.
        retry_options=types.HttpRetryOptions(
            attempts=settings.max_attempts,
            initial_delay=retry_delay,
            max_delay=8.0,
            jitter=retry_delay,
        ),
        httpx_client=http_client,
    )
    with provider_errors(settings.generation_model, location):
        return genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=location,
            credentials=credentials,
            http_options=options,
        )


class VertexGenerator:
    real_model = True

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        self._settings = settings
        self._location = settings.google_cloud_location
        self._client = client or make_client(settings, self._location)

    @property
    def model_id(self) -> str:
        return self._settings.generation_model

    def generate(self, request: GenerationRequest) -> GenerationResult:
        contents = [_content("user", request.prompt)]
        if request.previous_answer is not None and request.feedback is not None:
            contents.append(_content("model", request.previous_answer))
            contents.append(_content("user", request.feedback))
        # No temperature, top-p or top-k: Gemini 3.5 ignores custom values.
        config = types.GenerateContentConfig(
            system_instruction=request.system,
            response_mime_type="application/json",
            response_schema=response_schema(request.response_model),
            max_output_tokens=self._settings.max_output_tokens,
        )
        if self._settings.thinking_level:
            config.thinking_config = types.ThinkingConfig(
                thinking_level=types.ThinkingLevel(self._settings.thinking_level.upper())
            )
        started = time.monotonic()
        with provider_errors(self.model_id, self._location):
            response = self._client.models.generate_content(
                model=self.model_id, contents=contents, config=config
            )
        result = _read_response(response, duration_ms=int((time.monotonic() - started) * 1000))
        # Sizes and timing only. Prompts and answers hold student material.
        logger.info(
            "task=%s model=%s in=%d out=%d ms=%d",
            request.task,
            self.model_id,
            result.input_tokens,
            result.output_tokens,
            result.duration_ms,
        )
        return result


class VertexEmbedder:
    real_model = True

    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        self._settings = settings
        self._location = settings.embedding_location
        self._client = client or make_client(settings, self._location)

    @property
    def model_id(self) -> str:
        return self._settings.embedding_model

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_QUERY")

    def _embed(self, texts: Sequence[str], task_type: str) -> list[list[float]]:
        size = self._settings.embedding_batch_size
        batches = [list(texts[i : i + size]) for i in range(0, len(texts), size)]
        if not batches:
            return []
        with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
            results = list(pool.map(lambda batch: self._embed_batch(batch, task_type), batches))
        return [vector for result in results for vector in result]

    def _embed_batch(self, batch: list[str], task_type: str) -> list[list[float]]:
        # One Content per text. Given plain strings, the SDK merges them into a single input
        # for gemini-embedding-2 and returns one vector for the whole list.
        contents: list[Any] = [_content("user", text) for text in batch]
        config = types.EmbedContentConfig(
            task_type=task_type, output_dimensionality=self._settings.embedding_dimensions
        )
        with provider_errors(self.model_id, self._location):
            response = self._client.models.embed_content(
                model=self.model_id, contents=contents, config=config
            )
        vectors = [list(e.values) for e in response.embeddings or [] if e.values]
        if len(vectors) != len(batch):
            raise InvalidModelOutputError(
                "The embedding model returned the wrong number of vectors.",
                detail=f"{self.model_id}: sent {len(batch)}, received {len(vectors)}",
            )
        return vectors


class _Ping(BaseModel):
    ok: bool


def check_models(settings: Settings) -> list[tuple[str, str, str]]:
    """Call each configured model once. Returns (what, model ID, result) rows."""
    rows: list[tuple[str, str, str]] = []
    try:
        answer = VertexGenerator(settings).generate(
            GenerationRequest(
                task="check_models",
                system="Return JSON that matches the schema.",
                prompt="Set ok to true.",
                response_model=_Ping,
            )
        )
        _Ping.model_validate_json(answer.text)
        rows.append(("generation", settings.generation_model, f"ok ({answer.duration_ms} ms)"))
    except PipelineError as error:
        rows.append(("generation", settings.generation_model, f"FAILED: {error.user_message}"))
    except ValueError:
        rows.append(
            ("generation", settings.generation_model, "FAILED: the answer was not valid JSON")
        )
    try:
        vectors = VertexEmbedder(settings).embed_documents(["A short test sentence."])
        rows.append(("embedding", settings.embedding_model, f"ok ({len(vectors[0])} dimensions)"))
    except PipelineError as error:
        rows.append(("embedding", settings.embedding_model, f"FAILED: {error.user_message}"))
    return rows


def response_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The smallest schema that says what we need, with the field order spelled out.

    Strictness (no extra fields) is enforced when the answer is parsed, not by the provider.
    """
    full = model.model_json_schema()
    return _minimal(full, full.get("$defs", {}))


def _minimal(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    if "$ref" in schema:
        return _minimal(defs[schema["$ref"].rsplit("/", 1)[-1]], defs)
    if "anyOf" in schema:  # only used for "text or null"
        options = [s for s in schema["anyOf"] if s.get("type") != "null"]
        return {**_minimal(options[0], defs), "nullable": True}
    result: dict[str, Any] = {"type": schema["type"].upper()}
    if "enum" in schema:
        result["enum"] = schema["enum"]
    if "items" in schema:
        result["items"] = _minimal(schema["items"], defs)
    if "properties" in schema:
        result["properties"] = {k: _minimal(v, defs) for k, v in schema["properties"].items()}
        result["required"] = schema.get("required", [])
        result["propertyOrdering"] = list(schema["properties"])
    return result


def _content(role: str, text: str) -> types.Content:
    return types.Content(role=role, parts=[types.Part(text=text)])


def _read_response(
    response: types.GenerateContentResponse, *, duration_ms: int
) -> GenerationResult:
    feedback = response.prompt_feedback
    if feedback is not None and feedback.block_reason:
        raise ModelRefusedError(
            "The AI provider blocked this request. Check the posting and documents for "
            "unexpected content, then try again.",
            detail=f"prompt blocked: {feedback.block_reason}",
        )
    if not response.candidates:
        raise ModelUnavailableError("The AI model returned no answer. Try again.")
    reason = response.candidates[0].finish_reason
    if reason in _REFUSED:
        raise ModelRefusedError(
            "The AI provider blocked the answer. Try again, or edit the plan by hand.",
            detail=f"answer blocked: {reason}",
        )
    usage = response.usage_metadata
    return GenerationResult(
        text=response.text or "",
        model_version=response.model_version or "",
        truncated=reason is types.FinishReason.MAX_TOKENS,
        input_tokens=(usage.prompt_token_count or 0) if usage else 0,
        output_tokens=(usage.candidates_token_count or 0) if usage else 0,
        duration_ms=duration_ms,
    )


@contextmanager
def provider_errors(model_id: str, location: str) -> Iterator[None]:
    """Translate SDK, sign-in and network errors. Provider text goes to `detail` only."""
    try:
        yield
    except errors.APIError as error:
        raise _from_api_error(error, model_id, location) from error
    except auth_errors.DefaultCredentialsError as error:
        raise ConfigError(f"No Google sign-in was found. {_LOGIN}", detail=str(error)) from error
    except auth_errors.RefreshError as error:
        raise ConfigError(f"The Google sign-in has expired. {_LOGIN}", detail=str(error)) from error
    except auth_errors.TransportError as error:
        raise ModelUnavailableError(
            "Google sign-in could not be reached. Try again.", detail=str(error)
        ) from error
    except auth_errors.GoogleAuthError as error:
        raise ConfigError(f"Google sign-in failed. {_LOGIN}", detail=str(error)) from error
    except (json.JSONDecodeError, errors.UnknownApiResponseError) as error:
        raise ModelUnavailableError(
            "The AI service sent an unreadable response. Try again.", detail=str(error)
        ) from error
    except Exception as error:
        kind = _transport_kind(error)
        if kind == "timeout":
            raise ModelUnavailableError(
                "The AI model took too long to answer. Try again.", detail=str(error)
            ) from error
        if kind == "network":
            raise ModelUnavailableError(
                "The AI service could not be reached. Try again.", detail=str(error)
            ) from error
        raise


def _from_api_error(error: errors.APIError, model_id: str, location: str) -> PipelineError:
    code = error.code or 0
    detail = f"{code} {error.status}: {error.message}"
    if code == 404:
        return ConfigError(
            f"Model '{model_id}' is not available at '{location}'. "
            "Check the model ID and location.",
            detail=detail,
        )
    if code in (401, 403):
        return ConfigError(
            "Google Cloud denied access. Check the project ID, that the Vertex AI API is enabled, "
            "and that this account has the Vertex AI User role.",
            detail=detail,
        )
    if code == 429:
        return ModelUnavailableError(
            "The AI service is busy (rate limit). Wait a moment and try again.", detail=detail
        )
    if code == 408 or code >= 500:
        return ModelUnavailableError(
            "The AI service is temporarily unavailable. Try again.", detail=detail
        )
    return ConfigError(
        f"The AI service rejected the request ({code}). This needs a fix in the application.",
        detail=detail,
    )


def _transport_kind(error: BaseException) -> str:
    """The SDK may use httpx or httpx2, whose classes share names but not a base class."""
    names = {
        cls.__name__
        for cls in type(error).__mro__
        if cls.__module__.split(".")[0] in ("httpx", "httpx2", "httpcore", "httpcore2")
    }
    if "TimeoutException" in names:
        return "timeout"
    return "network" if names & {"TransportError", "HTTPError", "RequestError"} else ""
