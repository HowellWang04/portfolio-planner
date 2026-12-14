"""Access control over every route at once, and the limits on what one account may add.

Each module's own tests check its routes with real data (another student's project, a review
assigned to someone else). The tests here read the list of routes from the application, so a
route that is added later without a sign-in or role check fails them.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from test_app_auth import SETTINGS
from test_index import MemoryIndex
from test_portfolios import (
    DRAFT,
    NOTE,
    edit,
    generate,
    lock,
    named,
    new_portfolio,
    ready,
    versions,
)
from test_projects import SOLO, TEAM, add_part, client_for, create, upload
from test_reviews import SAM, WHOLE_PLAN, ask, comment, planned
from test_revisions import propose, said

from app import limits
from app.main import create_app
from app.models import User

# No account is needed for these three. Every other route needs one.
OPEN = {("GET", "/api/health"), ("POST", "/api/login"), ("POST", "/api/logout")}
ANY_ROLE = {("GET", "/api/me")}
REVIEWER = {
    ("GET", "/api/reviews"),
    ("POST", "/api/reviews/{review_id}/comments"),
    ("PUT", "/api/reviews/{review_id}/status"),
}


def routes() -> list[tuple[str, str]]:
    """Every method and path the application serves, read from the application itself."""
    paths = create_app(SETTINGS, index=MemoryIndex()).openapi()["paths"]
    return sorted((method.upper(), path) for path, methods in paths.items() for method in methods)


def url(path: str) -> str:
    """The path with an ID that no row has in place of each parameter."""
    return re.sub(r"\{\w+\}", "x-000000000000", path)


PROTECTED = [route for route in routes() if route not in OPEN]
BY_ROLE = [route for route in PROTECTED if route not in ANY_ROLE]


@pytest.fixture
def app():
    app = create_app(SETTINGS, index=MemoryIndex())
    with app.state.sessions.begin() as db:
        db.add(User(**SAM, role="reviewer"))
    return app


@pytest.fixture
def riley(app) -> TestClient:
    return client_for(app, "riley")


@pytest.fixture
def morgan(app) -> TestClient:
    return client_for(app, "morgan")


# ---------------------------------------------------------------- every route


def test_the_routes_without_an_account_are_the_three_that_need_none():
    assert set(routes()) >= OPEN | ANY_ROLE | REVIEWER
    assert len(PROTECTED) == len(routes()) - 3


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_every_other_route_needs_a_session(app, method: str, path: str):
    response = client_for(app, None).request(method, url(path))
    assert (response.status_code, response.json()["detail"]) == (401, "Sign in to continue.")


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_a_cookie_that_the_server_did_not_sign_is_no_session(app, method: str, path: str):
    client = client_for(app, None)
    client.cookies.set("session", "eyJ1c2VyX2lkIjogInJpbGV5In0=.forged.signature")
    assert client.request(method, url(path)).status_code == 401


@pytest.mark.parametrize(("method", "path"), BY_ROLE)
def test_every_route_is_for_one_role(app, method: str, path: str):
    """The role is checked before the request is read, so no body is needed to be refused."""
    wrong, sentence = (
        ("riley", "Only a reviewer can open this.")
        if (method, path) in REVIEWER
        else ("morgan", "Only the student can open this.")
    )
    response = client_for(app, wrong).request(method, url(path))
    assert (response.status_code, response.json()["detail"]) == (403, sentence)


def test_the_role_is_read_from_the_database_on_every_request(app, riley: TestClient):
    """The cookie holds only the user ID, so a changed or removed account takes effect at once."""
    assert riley.get("/api/projects").status_code == 200
    with app.state.sessions.begin() as db:
        db.get_one(User, "riley").role = "reviewer"
    assert riley.get("/api/projects").status_code == 403
    assert riley.get("/api/reviews").status_code == 200
    with app.state.sessions.begin() as db:
        db.delete(db.get_one(User, "riley"))
    assert riley.get("/api/me").status_code == 401


def test_a_request_cannot_name_the_account_it_acts_for(app, riley: TestClient):
    """The owner is the session's account. A `student_id` in the request is not read."""
    created = riley.post("/api/projects?student_id=jordan", json={**SOLO, "student_id": "jordan"})
    assert created.status_code == 201
    made = riley.post("/api/portfolios?student_id=jordan", json={**DRAFT, "student_id": "jordan"})
    assert made.status_code == 201

    jordan = client_for(app, "jordan")
    assert jordan.get("/api/projects").json() == []
    assert jordan.get("/api/portfolios").json() == []
    assert len(riley.get("/api/projects").json()) == 1
    assert len(riley.get("/api/portfolios").json()) == 1


def test_lists_hold_only_the_accounts_own_rows(app, riley: TestClient, morgan: TestClient):
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    said(morgan, review_id, WHOLE_PLAN, "Reads well.")

    jordan = client_for(app, "jordan")
    assert jordan.get("/api/projects").json() == []
    assert jordan.get("/api/portfolios").json() == []
    assert client_for(app, "sam").get("/api/reviews").json() == []
    assert [r["review_id"] for r in morgan.get("/api/reviews").json()] == [review_id]


# ---------------------------------------------------------------- limits


def refused(response, sentence: str) -> None:
    assert (response.status_code, response.json()["detail"]) == (409, sentence)


def test_a_library_has_a_limit_for_each_student(app, riley, monkeypatch):
    monkeypatch.setattr(limits, "MAX_PROJECTS", 2)
    create(riley, SOLO)
    create(riley, TEAM)
    refused(riley.post("/api/projects", json=SOLO), "A library holds up to 2 projects.")
    assert len(riley.get("/api/projects").json()) == 2
    create(client_for(app, "jordan"), SOLO)  # the limit is each student's own


def test_a_project_has_a_limit_on_file_versions(riley, monkeypatch):
    monkeypatch.setattr(limits, "MAX_DOCUMENT_VERSIONS", 2)
    project_id = create(riley, SOLO)
    assert upload(riley, project_id, "notes.md", NOTE).status_code == 201
    assert upload(riley, project_id, "notes.md", NOTE + b"More.\n").status_code == 201
    sentence = (
        "A project holds up to 2 versions of its files and statement. "
        "Start a new project to add more."
    )
    refused(upload(riley, project_id, "other.md", NOTE), sentence)
    statement = {"purpose": "A map of bike racks.", "did": "", "tech": "", "results": ""}
    refused(riley.put(f"/api/projects/{project_id}/statement", json=statement), sentence)
    # The same file again is no new version, so it is still answered.
    assert upload(riley, project_id, "notes.md", NOTE + b"More.\n").status_code == 200
    assert riley.get(f"/api/projects/{project_id}").json()["statement"] is None


def test_a_team_project_has_a_limit_on_parts(riley, monkeypatch):
    monkeypatch.setattr(limits, "MAX_PARTS", 1)
    project_id = create(riley, TEAM)
    add_part(riley, project_id, "Enrollment endpoints")
    response = riley.post(f"/api/projects/{project_id}/contributions", json={"text": "Tests"})
    refused(response, "A team project has up to 1 parts.")


def test_a_student_has_a_limit_on_portfolios_and_requirements(app, riley, monkeypatch):
    monkeypatch.setattr(limits, "MAX_PORTFOLIOS", 1)
    monkeypatch.setattr(limits, "MAX_REQUIREMENTS", 2)
    portfolio_id = new_portfolio(riley)["portfolio_id"]
    refused(riley.post("/api/portfolios", json=DRAFT), "You can have up to 1 portfolios.")

    requirements = f"/api/portfolios/{portfolio_id}/requirements"
    for text in ("Python", "SQL"):
        assert riley.post(requirements, json={"text": text, "priority": "required"}).is_success
    response = riley.post(requirements, json={"text": "Go", "priority": "preferred"})
    refused(response, "A portfolio holds up to 2 requirements.")
    assert len(riley.get("/api/portfolios").json()[0]["requirements"]) == 2


def test_a_portfolio_has_a_limit_on_plan_versions(app, riley, morgan, monkeypatch):
    portfolio_id = ready(riley)
    first = generate(riley, portfolio_id)
    highlight_id = named(first, "Packaged")["highlight_id"]
    comment_id = said(morgan, ask(riley, portfolio_id)["review_id"], WHOLE_PLAN, "Reads well.")
    assert lock(riley, portfolio_id, highlight_id).json()["version"] == 2
    monkeypatch.setattr(limits, "MAX_PLAN_VERSIONS", 2)
    sentence = (
        "This portfolio has 2 plan versions, which is the most it can hold. "
        "Start a new portfolio to go on."
    )

    plan = f"/api/portfolios/{portfolio_id}/plan"
    waiting = next(h for h in first["plan"]["projects"][0]["highlights"] if h["needs_review"])
    for response in (
        riley.post(plan),
        riley.post(f"{plan}/confirm", json={"highlight_ids": [waiting["highlight_id"]]}),
        lock(riley, portfolio_id, highlight_id, locked=False),
        edit(riley, portfolio_id, waiting["highlight_id"], waiting["text"] + " again"),
    ):
        refused(response, sentence)
    assert len(versions(app, portfolio_id)) == 2
    # What saves no version is still answered.
    assert lock(riley, portfolio_id, highlight_id).status_code == 200
    assert propose(riley, portfolio_id, comment_id).status_code == 201


def test_a_plan_has_a_limit_on_reviews_and_a_review_on_comments(riley, morgan, monkeypatch):
    monkeypatch.setattr(limits, "MAX_REVIEWS", 2)
    monkeypatch.setattr(limits, "MAX_COMMENTS", 1)
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    said(morgan, review_id, WHOLE_PLAN, "Reads well.")
    refused(
        comment(morgan, review_id, WHOLE_PLAN, "One more."), "A review holds up to 1 comments."
    )

    ask(riley, portfolio_id, "sam")
    again = riley.put(f"/api/portfolios/{portfolio_id}/review", json={"reviewer_id": "morgan"})
    refused(again, "A plan can be sent to a new reviewer up to 2 times.")
    ask(riley, portfolio_id, "sam")  # the same reviewer again is no new review
