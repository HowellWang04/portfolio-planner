"""The Vertex AI client, run through the real google-genai SDK over a fake transport.

These catch changes in the SDK itself. Nothing is sent anywhere: the transport answers locally
and the token is a placeholder.
"""

import json

import httpx2
import pytest
from google.auth import exceptions as auth_errors
from google.oauth2.credentials import Credentials

from portfolio_ai.config import Settings
from portfolio_ai.errors import (
    ConfigError,
    InvalidModelOutputError,
    ModelRefusedError,
    ModelUnavailableError,
)
from portfolio_ai.providers.base import CachedEmbedder, GenerationRequest
from portfolio_ai.providers.vertex import (
    VertexEmbedder,
    VertexGenerator,
    check_models,
    make_client,
    provider_errors,
)
from portfolio_ai.wire import PlanAnswer

OK = {
    "candidates": [
        {
            "content": {
                "role": "model",
                "parts": [{"text": '{"requirement_assessments":[],"projects":[]}'}],
            },
            "finishReason": "STOP",
        }
    ],
    "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3},
    "modelVersion": "gen-model-from-config-001",
}
REQUEST = GenerationRequest(
    task="plan_portfolio", system="the rules", prompt="the data", response_model=PlanAnswer
)


class Recorder:
    """Answers every request with one payload and remembers what was sent."""

    def __init__(self, respond):
        self.respond = respond
        self.sent = []

    def __call__(self, request):
        self.sent.append((str(request.url), json.loads(request.content)))
        answer = self.respond(request) if callable(self.respond) else self.respond
        return answer if isinstance(answer, httpx2.Response) else httpx2.Response(200, json=answer)


def client_for(settings, respond, location="global"):
    recorder = Recorder(respond)
    http = httpx2.Client(transport=httpx2.MockTransport(recorder))
    client = make_client(
        settings,
        location,
        http_client=http,
        credentials=Credentials(token="not-a-real-token"),
        retry_delay=0.0,
    )
    return client, recorder


def generate(settings, respond, request=REQUEST):
    client, recorder = client_for(settings, respond)
    return VertexGenerator(settings, client).generate(request), recorder


# ---------------------------------------------------------------- generation


def test_request_uses_the_configured_model_project_and_location(vertex_settings):
    result, recorder = generate(vertex_settings, OK)
    url, body = recorder.sent[0]
    assert "/projects/test-project/locations/global/" in url
    assert url.endswith("/models/gen-model-from-config:generateContent")
    assert body["systemInstruction"]["parts"][0]["text"] == "the rules"
    assert body["contents"][0]["parts"][0]["text"] == "the data"
    assert result.model_version == "gen-model-from-config-001"
    assert (result.input_tokens, result.output_tokens) == (12, 3)
    assert not result.truncated


def test_request_asks_for_json_in_our_schema_and_sets_no_sampling(vertex_settings):
    _, recorder = generate(vertex_settings, OK)
    config = recorder.sent[0][1]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert set(config["responseSchema"]["properties"]) == {"requirement_assessments", "projects"}
    assert config["maxOutputTokens"] == 8192
    assert not {"temperature", "topP", "topK"} & set(config)
    assert "tools" not in recorder.sent[0][1]


def test_schema_is_minimal_and_puts_evidence_before_claims(vertex_settings):
    _, recorder = generate(vertex_settings, OK)
    sent = recorder.sent[0][1]["generationConfig"]["responseSchema"]
    text = json.dumps(sent)
    assert "additional" not in text
    assert "$ref" not in text
    assert "title" not in text
    highlight = sent["properties"]["projects"]["items"]["properties"]["highlights"]["items"]
    order = highlight.get("propertyOrdering") or highlight.get("property_ordering")
    assert order == ["requirement_ids", "citations", "attribution", "contribution_id", "text"]
    assert highlight["properties"]["contribution_id"] == {"type": "STRING", "nullable": True}
    assert highlight["properties"]["attribution"]["enum"] == ["personal", "team"]
    assert set(highlight["required"]) == set(order)


def test_the_schema_has_no_place_for_an_evidence_label(vertex_settings):
    _, recorder = generate(vertex_settings, OK)
    assert "label" not in json.dumps(recorder.sent[0][1]["generationConfig"]["responseSchema"])


def test_thinking_level_is_sent_only_when_set(vertex_settings):
    _, recorder = generate(vertex_settings, OK)
    assert "thinkingConfig" not in recorder.sent[0][1]["generationConfig"]
    settings = Settings.from_env(
        {
            "GOOGLE_CLOUD_PROJECT": "p",
            "GEMINI_MODEL": "m",
            "EMBEDDING_MODEL": "e",
            "GEMINI_THINKING_LEVEL": "low",
        }
    )
    _, recorder = generate(settings, OK)
    thinking = recorder.sent[0][1]["generationConfig"]["thinkingConfig"]
    assert "LOW" in json.dumps(thinking)


def test_a_second_try_sends_the_previous_answer_and_the_problems(vertex_settings):
    request = GenerationRequest(
        task="t",
        system="s",
        prompt="data",
        response_model=PlanAnswer,
        previous_answer="{}",
        feedback="fix this",
    )
    _, recorder = generate(vertex_settings, OK, request)
    contents = recorder.sent[0][1]["contents"]
    assert [(c["role"], c["parts"][0]["text"]) for c in contents] == [
        ("user", "data"),
        ("model", "{}"),
        ("user", "fix this"),
    ]


def test_cut_off_answers_are_marked(vertex_settings):
    payload = {
        "candidates": [{"content": {"parts": [{"text": '{"proj'}]}, "finishReason": "MAX_TOKENS"}]
    }
    result, _ = generate(vertex_settings, payload)
    assert result.truncated
    assert result.text == '{"proj'


def test_thoughts_are_not_part_of_the_answer(vertex_settings):
    parts = [{"text": "hmm", "thought": True}, {"text": "{}"}]
    result, _ = generate(
        vertex_settings, {"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}]}
    )
    assert result.text == "{}"


@pytest.mark.parametrize(
    "payload",
    [
        {"promptFeedback": {"blockReason": "PROHIBITED_CONTENT"}},
        {"candidates": [{"finishReason": "SAFETY"}]},
        {"candidates": [{"finishReason": "RECITATION"}]},
    ],
)
def test_blocked_requests_and_answers_are_refusals(vertex_settings, payload):
    with pytest.raises(ModelRefusedError):
        generate(vertex_settings, payload)


def test_no_candidates_is_unavailable(vertex_settings):
    with pytest.raises(ModelUnavailableError):
        generate(vertex_settings, {"candidates": []})


# ---------------------------------------------------------------- errors


def api_error(code):
    return httpx2.Response(
        code, json={"error": {"code": code, "status": "X", "message": "secret-project-123 detail"}}
    )


@pytest.mark.parametrize(
    ("code", "expected", "text"),
    [
        (400, ConfigError, "rejected the request"),
        (401, ConfigError, "denied access"),
        (403, ConfigError, "denied access"),
        (404, ConfigError, "gen-model-from-config"),
        (408, ModelUnavailableError, "temporarily unavailable"),
        (429, ModelUnavailableError, "rate limit"),
        (500, ModelUnavailableError, "temporarily unavailable"),
        (503, ModelUnavailableError, "temporarily unavailable"),
    ],
)
def test_api_errors_become_useful_messages(vertex_settings, code, expected, text):
    with pytest.raises(expected) as caught:
        generate(vertex_settings, api_error(code))
    assert text in caught.value.user_message
    assert "secret-project-123" not in caught.value.user_message  # provider text stays in detail
    assert "secret-project-123" in caught.value.detail


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (httpx2.ReadTimeout("slow"), "too long"),
        (httpx2.ConnectTimeout("slow"), "too long"),
        (httpx2.ConnectError("no network"), "could not be reached"),
    ],
)
def test_network_errors_become_useful_messages(vertex_settings, error, text):
    def fail(request):
        raise error

    with pytest.raises(ModelUnavailableError, match=text):
        generate(vertex_settings, fail)


def test_an_unreadable_response_is_unavailable(vertex_settings):
    with pytest.raises(ModelUnavailableError, match="unreadable"):
        generate(vertex_settings, httpx2.Response(200, content=b"<html>proxy page</html>"))


@pytest.mark.parametrize(
    ("error", "expected", "text"),
    [
        (auth_errors.DefaultCredentialsError("none"), ConfigError, "No Google sign-in"),
        (auth_errors.RefreshError("reauth"), ConfigError, "expired"),
        (auth_errors.TransportError("net"), ModelUnavailableError, "could not be reached"),
    ],
)
def test_sign_in_errors_say_what_to_do(error, expected, text):
    with pytest.raises(expected, match=text), provider_errors("m", "global"):
        raise error


def test_other_bugs_are_not_hidden():
    with pytest.raises(ZeroDivisionError), provider_errors("m", "global"):
        _ = 1 / 0


def test_temporary_errors_are_retried_within_the_limit():
    settings = Settings.from_env(
        {
            "GOOGLE_CLOUD_PROJECT": "p",
            "GEMINI_MODEL": "m",
            "EMBEDDING_MODEL": "e",
            "MODEL_MAX_ATTEMPTS": "2",
        }
    )
    answers = [api_error(503), httpx2.Response(200, json=OK)]
    client, recorder = client_for(settings, lambda request: answers.pop(0))
    result = VertexGenerator(settings, client).generate(REQUEST)
    assert result.text
    assert len(recorder.sent) == 2


def test_settings_are_checked_before_any_client_exists():
    settings = Settings.from_env({"MODEL_PROVIDER": "vertex"})
    with pytest.raises(ConfigError, match="GOOGLE_CLOUD_PROJECT, GEMINI_MODEL, EMBEDDING_MODEL"):
        VertexGenerator(settings)


# ---------------------------------------------------------------- embeddings


def embedding_server(request):
    body = json.loads(request.content)
    url = str(request.url)
    if url.endswith(":batchEmbedContents"):
        count = len(body["requests"])
        return {"embeddings": [{"values": [float(i), 1.0, 0.0]} for i in range(count)]}
    if url.endswith(":embedContent"):
        return {"embedding": {"values": [9.0, 1.0, 0.0]}}
    return {
        "predictions": [
            {"embeddings": {"values": [float(i), 1.0, 0.0]}} for i in range(len(body["instances"]))
        ]
    }


def embedder_for(model, batch, respond=embedding_server, location=""):
    settings = Settings.from_env(
        {
            "GOOGLE_CLOUD_PROJECT": "p",
            "GEMINI_MODEL": "m",
            "EMBEDDING_MODEL": model,
            "EMBEDDING_DIMENSIONS": "3",
            "EMBEDDING_BATCH_SIZE": str(batch),
            "EMBEDDING_LOCATION": location,
            "MODEL_MAX_ATTEMPTS": "1",
        }
    )
    client, recorder = client_for(settings, respond, settings.embedding_location)
    return VertexEmbedder(settings, client), recorder


@pytest.mark.parametrize(
    "model", ["gemini-embedding-001", "gemini-embedding-2", "text-embedding-005"]
)
@pytest.mark.parametrize("batch", [1, 2, 10])
def test_one_vector_per_text_for_every_model_family(model, batch):
    """Plain strings would be merged into one input by the SDK for gemini-embedding-2."""
    embedder, _ = embedder_for(model, batch)
    assert len(embedder.embed_documents(["a", "b", "c"])) == 3


def test_documents_and_queries_use_their_own_task_type():
    embedder, recorder = embedder_for("gemini-embedding-001", 1)
    embedder.embed_documents(["a"])
    embedder.embed_queries(["b"])
    configs = [body["embedContentConfig"] for _, body in recorder.sent]
    assert [c["taskType"] for c in configs] == ["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]
    assert configs[0]["outputDimensionality"] == 3


def test_order_is_kept_across_parallel_batches():
    def by_text(request):
        text = json.loads(request.content)["content"]["parts"][0]["text"]
        return {"embedding": {"values": [float(text), 0.0, 0.0]}}

    embedder, _ = embedder_for("gemini-embedding-001", 1, by_text)
    vectors = embedder.embed_documents([str(i) for i in range(20)])
    assert [v[0] for v in vectors] == [float(i) for i in range(20)]


def test_embedding_location_can_differ():
    embedder, recorder = embedder_for("gemini-embedding-001", 1, location="us-central1")
    embedder.embed_queries(["a"])
    assert "/locations/us-central1/" in recorder.sent[0][0]


def test_a_missing_vector_is_an_error():
    embedder, _ = embedder_for("gemini-embedding-001", 2, {"embeddings": [{"values": [1.0]}]})
    with pytest.raises(InvalidModelOutputError, match="wrong number"):
        embedder.embed_documents(["a", "b"])


def test_nothing_to_embed_makes_no_call():
    embedder, recorder = embedder_for("gemini-embedding-001", 1)
    assert embedder.embed_documents([]) == []
    assert recorder.sent == []


def test_cache_embeds_each_text_once_and_keeps_order():
    embedder, recorder = embedder_for("gemini-embedding-001", 1)
    cached = CachedEmbedder(embedder)
    cached.embed_documents(["a", "b", "a"])
    cached.embed_documents(["b", "c"])
    assert len(recorder.sent) == 3
    cached.embed_queries(["a"])  # a query is embedded differently from a document
    assert len(recorder.sent) == 4


# ---------------------------------------------------------------- check-models


def test_check_models_reports_each_failure(monkeypatch, vertex_settings):
    def failing_client(settings, location, **_):
        client, _ = client_for(settings, api_error(404), location)
        return client

    monkeypatch.setattr("portfolio_ai.providers.vertex.make_client", failing_client)
    rows = check_models(vertex_settings)
    assert [r[0] for r in rows] == ["generation", "embedding"]
    assert all(r[2].startswith("FAILED") for r in rows)
