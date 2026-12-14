"""Reviews: asking a reviewer, comments, the review status, and who can reach what.

The plan is generated the way the student makes one (test_portfolios.py), so the reviewer
reads a real plan version.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_app_auth import SETTINGS
from test_index import MemoryIndex
from test_portfolios import add_library, generate, highlights, new_portfolio, ready
from test_projects import client_for

from app.main import create_app
from app.models import User
from app.portfolios import NO_PLAN, NOT_FOUND
from app.reviews import COMMENT_LENGTH, NO_REVIEW, NOT_A_REVIEWER, NOT_ASSIGNED

MORGAN = {"user_id": "morgan", "display_name": "Morgan", "title": "TA (demo account)"}
SAM = {"user_id": "sam", "display_name": "Sam", "title": "career advisor"}


@pytest.fixture
def app():
    app = create_app(SETTINGS, index=MemoryIndex())
    # A second reviewer, so that the student has a choice.
    with app.state.sessions.begin() as db:
        db.add(User(**SAM, role="reviewer"))
    return app


@pytest.fixture
def riley(app) -> TestClient:
    return client_for(app, "riley")


@pytest.fixture
def morgan(app) -> TestClient:
    return client_for(app, "morgan")


@pytest.fixture
def sam(app) -> TestClient:
    return client_for(app, "sam")


def planned(client: TestClient) -> tuple[str, dict[str, Any]]:
    """A portfolio with its first plan version."""
    portfolio_id = ready(client)
    return portfolio_id, generate(client, portfolio_id)


def ask(client: TestClient, portfolio_id: str, reviewer_id: str = "morgan") -> dict[str, Any]:
    response = client.put(
        f"/api/portfolios/{portfolio_id}/review", json={"reviewer_id": reviewer_id}
    )
    assert response.status_code == 200, response.text
    return response.json()


def comment(client: TestClient, review_id: str, target: dict[str, str], text: str):
    return client.post(f"/api/reviews/{review_id}/comments", json={"target": target, "text": text})


def status(client: TestClient, review_id: str, value: str):
    return client.put(f"/api/reviews/{review_id}/status", json={"status": value})


WHOLE_PLAN = {"kind": "plan"}


# ---------------------------------------------------------------- asking for a review


def test_the_student_chooses_from_the_reviewers(riley: TestClient):
    response = riley.get("/api/reviewers")
    assert response.status_code == 200
    assert response.json() == [MORGAN, SAM]


def test_asking_a_reviewer_shares_the_latest_plan(riley: TestClient, morgan: TestClient):
    portfolio_id, version = planned(riley)
    portfolio = riley.get("/api/portfolios").json()[0]

    review = ask(riley, portfolio_id)
    assert review == {
        "review_id": review["review_id"],
        "portfolio_id": portfolio_id,
        "student_name": "Riley",
        "role_title": portfolio["role_title"],
        "reviewer": MORGAN,
        "status": "pending",
        "plan": version,
        "comments": [],
    }
    assert riley.get(f"/api/portfolios/{portfolio_id}/review").json() == review
    assert morgan.get("/api/reviews").json() == [review]


def test_a_review_needs_a_plan(riley: TestClient, morgan: TestClient):
    portfolio_id = new_portfolio(riley)["portfolio_id"]
    response = riley.put(f"/api/portfolios/{portfolio_id}/review", json={"reviewer_id": "morgan"})
    assert (response.status_code, response.json()["detail"]) == (404, NO_PLAN)
    assert morgan.get("/api/reviews").json() == []


def test_there_is_no_review_until_the_student_asks(riley: TestClient):
    portfolio_id, _ = planned(riley)
    response = riley.get(f"/api/portfolios/{portfolio_id}/review")
    assert (response.status_code, response.json()["detail"]) == (404, NO_REVIEW)


@pytest.mark.parametrize("reviewer_id", ["riley", "jordan", "nobody", ""])
def test_only_a_reviewer_can_be_asked(riley: TestClient, reviewer_id: str):
    portfolio_id, _ = planned(riley)
    response = riley.put(
        f"/api/portfolios/{portfolio_id}/review", json={"reviewer_id": reviewer_id}
    )
    assert (response.status_code, response.json()["detail"]) == (422, NOT_A_REVIEWER)
    assert riley.get(f"/api/portfolios/{portfolio_id}/review").status_code == 404


def test_the_reviewer_sees_the_plan_as_it_is_now(riley: TestClient, morgan: TestClient):
    portfolio_id, _ = planned(riley)
    ask(riley, portfolio_id)
    again = generate(riley, portfolio_id)
    assert again["version"] == 2
    assert morgan.get("/api/reviews").json()[0]["plan"] == again


# ---------------------------------------------------------------- comments and status


def test_the_reviewer_comments_and_the_student_reads_them(riley: TestClient, morgan: TestClient):
    portfolio_id, version = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    first = highlights(version)[0]["highlight_id"]

    on_highlight = comment(
        morgan, review_id, {"kind": "highlight", "highlight_id": first}, "  Say what you measured. "
    )
    assert on_highlight.status_code == 201, on_highlight.text
    on_plan = comment(morgan, review_id, WHOLE_PLAN, "Lead with the backend work.")
    assert on_plan.status_code == 201

    saved = on_highlight.json()
    assert saved == {
        "comment_id": saved["comment_id"],
        "target": {"kind": "highlight", "highlight_id": first},
        "author_name": "Morgan",
        "created_at": saved["created_at"],
        "text": "Say what you measured.",
        "plan_version": 1,
    }
    assert saved["created_at"].endswith("Z") or saved["created_at"].endswith("+00:00")
    comments = riley.get(f"/api/portfolios/{portfolio_id}/review").json()["comments"]
    assert comments == [saved, on_plan.json()]
    assert comments[1]["target"] == WHOLE_PLAN


@pytest.mark.parametrize("text", ["", "   ", "x" * 401, "x\x00"])
def test_a_comment_has_1_to_400_characters(riley: TestClient, morgan: TestClient, text: str):
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    response = comment(morgan, review_id, WHOLE_PLAN, text)
    assert (response.status_code, response.json()["detail"]) == (422, COMMENT_LENGTH)
    assert comment(morgan, review_id, WHOLE_PLAN, "x" * 400).status_code == 201


@pytest.mark.parametrize(
    "target",
    [{"kind": "project"}, {"kind": "highlight"}, {"kind": "highlight", "highlight_id": "a b"}],
)
def test_a_comment_names_the_plan_or_a_highlight(riley, morgan, target: dict[str, str]):
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    assert comment(morgan, review_id, target, "Fine.").status_code == 422


def test_a_comment_on_a_highlight_the_plan_does_not_have_is_refused(riley, morgan):
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    response = comment(morgan, review_id, {"kind": "highlight", "highlight_id": "H99"}, "Hm.")
    assert (response.status_code, response.json()["detail"]) == (
        404,
        "This plan has no highlight H99.",
    )
    assert riley.get(f"/api/portfolios/{portfolio_id}/review").json()["comments"] == []


def test_the_reviewer_sets_a_status_and_asking_again_resets_it(riley, morgan):
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    assert comment(morgan, review_id, WHOLE_PLAN, "Good.").status_code == 201

    for value in ("changes", "ready"):
        assert status(morgan, review_id, value).status_code == 204
        assert riley.get(f"/api/portfolios/{portfolio_id}/review").json()["status"] == value
    assert status(morgan, review_id, "pending").status_code == 422

    again = ask(riley, portfolio_id)
    assert again["review_id"] == review_id
    assert again["status"] == "pending"
    assert len(again["comments"]) == 1


def test_another_reviewer_starts_a_new_review(riley, morgan: TestClient, sam: TestClient):
    portfolio_id, _ = planned(riley)
    old = ask(riley, portfolio_id)["review_id"]
    assert comment(morgan, old, WHOLE_PLAN, "Shorter, please.").status_code == 201

    new = ask(riley, portfolio_id, "sam")
    assert new["review_id"] != old
    assert (new["reviewer"], new["status"], new["comments"]) == (SAM, "pending", [])
    assert [r["review_id"] for r in sam.get("/api/reviews").json()] == [new["review_id"]]

    # Morgan was not asked again, so the old review is closed to them.
    assert morgan.get("/api/reviews").json() == []
    for response in (
        comment(morgan, old, WHOLE_PLAN, "One more thing."),
        status(morgan, old, "ready"),
    ):
        assert (response.status_code, response.json()["detail"]) == (404, NOT_ASSIGNED)


# ---------------------------------------------------------------- who can reach what


def test_a_reviewer_reaches_only_the_reviews_assigned_to_them(riley, morgan, sam):
    portfolio_id, _ = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    assert sam.get("/api/reviews").json() == []

    for other in (review_id, "v-000000000000"):  # someone else's, and one that is unknown
        for response in (comment(sam, other, WHOLE_PLAN, "Hi."), status(sam, other, "ready")):
            assert (response.status_code, response.json()["detail"]) == (404, NOT_ASSIGNED)
    review = riley.get(f"/api/portfolios/{portfolio_id}/review").json()
    assert (review["status"], review["comments"]) == ("pending", [])


def test_another_student_cannot_reach_a_review(app, riley: TestClient):
    portfolio_id, _ = planned(riley)
    ask(riley, portfolio_id)
    jordan = client_for(app, "jordan")
    add_library(jordan)

    for other in (portfolio_id, "f-000000000000"):
        url = f"/api/portfolios/{other}/review"
        for response in (jordan.get(url), jordan.put(url, json={"reviewer_id": "sam"})):
            assert (response.status_code, response.json()["detail"]) == (404, NOT_FOUND)
    assert riley.get(f"/api/portfolios/{portfolio_id}/review").json()["reviewer"] == MORGAN


STUDENT_ROUTES = [
    ("GET", "/api/reviewers", None),
    ("GET", "/api/portfolios/f-000000000000/review", None),
    ("PUT", "/api/portfolios/f-000000000000/review", {"reviewer_id": "morgan"}),
]
REVIEWER_ROUTES = [
    ("GET", "/api/reviews", None),
    ("POST", "/api/reviews/v-000000000000/comments", {"target": WHOLE_PLAN, "text": "Hi."}),
    ("PUT", "/api/reviews/v-000000000000/status", {"status": "ready"}),
]


@pytest.mark.parametrize(("method", "url", "body"), STUDENT_ROUTES)
def test_the_student_routes_are_for_a_signed_in_student(app, method, url, body):
    assert client_for(app, None).request(method, url, json=body).status_code == 401
    assert client_for(app, "morgan").request(method, url, json=body).status_code == 403


@pytest.mark.parametrize(("method", "url", "body"), REVIEWER_ROUTES)
def test_the_reviewer_routes_are_for_a_signed_in_reviewer(app, method, url, body):
    assert client_for(app, None).request(method, url, json=body).status_code == 401
    assert client_for(app, "riley").request(method, url, json=body).status_code == 403
