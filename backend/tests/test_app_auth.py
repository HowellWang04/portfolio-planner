"""Sign-in, the session cookie and the role checks of the FastAPI application."""

from __future__ import annotations

from dataclasses import replace
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.accounts import Account
from app.auth import current_reviewer, current_student
from app.main import create_app
from app.settings import AppSettings
from portfolio_ai.config import Settings

PASSWORD = "open-sesame"
# conftest starts every test in its own empty folder, so each test gets its own database file.
DATABASE = "sqlite:///app.db"
# No model and no Chroma: the offline stand-in embeds, and nothing here reaches the index.
# A test that does passes its own index to create_app.
AI = Settings.from_env({"MODEL_PROVIDER": "mock"})
SETTINGS = AppSettings(
    session_secret="s" * 32,
    demo_password=PASSWORD,
    database_url=DATABASE,
    ai=AI,
    chroma_host="chroma.invalid",
    cookie_secure=False,
)


def make_app(settings: AppSettings = SETTINGS) -> FastAPI:
    """The application plus one route per role: it has no route of its own for one role yet."""
    app = create_app(settings)

    @app.get("/api/probe/student")
    def student_only(user: Annotated[Account, Depends(current_student)]) -> dict[str, str]:
        return {"student_id": user.user_id}

    @app.get("/api/probe/reviewer")
    def reviewer_only(user: Annotated[Account, Depends(current_reviewer)]) -> dict[str, str]:
        return {"reviewer_id": user.user_id}

    return app


@pytest.fixture
def client() -> TestClient:
    return TestClient(make_app())


def sign_in(client: TestClient, user_id: str, password: str = PASSWORD, **extra: str):
    return client.post("/api/login", json={"user_id": user_id, "password": password, **extra})


def test_health_needs_no_sign_in(client: TestClient):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_nothing_else_answers_before_sign_in(client: TestClient):
    for path in ("/api/me", "/api/probe/student", "/api/probe/reviewer"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json() == {"detail": "Sign in to continue."}


def test_sign_in_returns_the_account_and_starts_a_session(client: TestClient):
    response = sign_in(client, "riley")
    assert response.status_code == 200
    riley = {
        "user_id": "riley",
        "display_name": "Riley",
        "role": "student",
        "title": "demo student",
    }
    assert response.json() == riley
    assert client.get("/api/me").json() == riley


def test_the_cookie_is_hidden_from_scripts_and_not_sent_from_other_sites(client: TestClient):
    cookie = sign_in(client, "riley").headers["set-cookie"].lower()
    assert cookie.startswith("session=")
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie  # these settings are the ones for plain http


def test_the_cookie_is_https_only_unless_settings_say_otherwise():
    settings = AppSettings(
        session_secret="s" * 32,
        demo_password=PASSWORD,
        database_url=DATABASE,
        ai=AI,
        chroma_host="chroma.invalid",
    )
    cookie = sign_in(TestClient(make_app(settings)), "riley").headers["set-cookie"].lower()
    assert "secure" in cookie


@pytest.mark.parametrize(
    ("user_id", "password"),
    [("riley", "wrong"), ("riley", ""), ("nobody", PASSWORD), ("", PASSWORD)],
)
def test_a_wrong_password_and_an_unknown_account_get_the_same_refusal(
    client: TestClient, user_id: str, password: str
):
    response = sign_in(client, user_id, password)
    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong account or password."}
    assert "set-cookie" not in response.headers
    assert client.get("/api/me").status_code == 401


def test_the_role_comes_from_the_account_never_from_the_request(client: TestClient):
    assert sign_in(client, "riley", role="reviewer").json()["role"] == "student"
    assert client.get("/api/probe/reviewer").status_code == 403


def test_a_student_route_gets_the_student_id_of_the_session(client: TestClient):
    sign_in(client, "riley")
    assert client.get("/api/probe/student").json() == {"student_id": "riley"}
    assert client.get("/api/probe/student?student_id=jordan").json() == {"student_id": "riley"}

    other = TestClient(make_app())
    sign_in(other, "jordan")
    assert other.get("/api/probe/student").json() == {"student_id": "jordan"}


def test_a_reviewer_is_refused_on_a_student_route(client: TestClient):
    sign_in(client, "morgan")
    response = client.get("/api/probe/student")
    assert response.status_code == 403
    assert response.json() == {"detail": "Only the student can open this."}
    assert client.get("/api/probe/reviewer").json() == {"reviewer_id": "morgan"}


def test_a_student_is_refused_on_a_reviewer_route(client: TestClient):
    sign_in(client, "riley")
    response = client.get("/api/probe/reviewer")
    assert response.status_code == 403
    assert response.json() == {"detail": "Only a reviewer can open this."}


def test_signing_in_again_replaces_the_account(client: TestClient):
    sign_in(client, "riley")
    sign_in(client, "morgan")
    assert client.get("/api/me").json()["user_id"] == "morgan"
    assert client.get("/api/probe/student").status_code == 403


def test_sign_out_ends_the_session(client: TestClient):
    sign_in(client, "riley")
    assert client.post("/api/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_a_cookie_that_was_changed_or_signed_with_another_key_is_refused(client: TestClient):
    sign_in(client, "riley")
    good = client.cookies["session"]

    changed = TestClient(make_app())
    changed.cookies.set("session", "x" + good)
    assert changed.get("/api/me").status_code == 401

    other_key = replace(SETTINGS, session_secret="t" * 32)
    elsewhere = TestClient(make_app(other_key))
    elsewhere.cookies.set("session", good)
    assert elsewhere.get("/api/me").status_code == 401


def test_settings_come_from_the_environment_and_have_no_defaults_for_secrets():
    env = {
        "SESSION_SECRET": "k" * 32,
        "DEMO_PASSWORD": "pw",
        "MYSQL_HOST": "db.example",
        "MYSQL_PASSWORD": "p@ss/word",
        "CHROMA_HOST": "chroma.example",
    }
    settings = AppSettings.from_env(env)
    assert (settings.session_secret, settings.demo_password) == ("k" * 32, "pw")
    assert settings.cookie_secure is True
    assert AppSettings.from_env({**env, "SESSION_COOKIE_SECURE": "false"}).cookie_secure is False

    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        AppSettings.from_env({**env, "SESSION_SECRET": ""})
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        AppSettings.from_env({**env, "SESSION_SECRET": "short"})
    with pytest.raises(RuntimeError, match="DEMO_PASSWORD"):
        AppSettings.from_env({**env, "DEMO_PASSWORD": ""})
    with pytest.raises(RuntimeError, match="SESSION_COOKIE_SECURE"):
        AppSettings.from_env({**env, "SESSION_COOKIE_SECURE": "no"})


def test_the_application_does_not_start_without_its_secrets():
    # conftest removes every name of .env.template from the environment.
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        create_app()
