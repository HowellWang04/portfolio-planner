"""Revisions: a proposal from the comments the student chose, then accept or reject.

The plan and the review are made the way the student and the reviewer make them
(test_portfolios.py, test_reviews.py). The offline stand-in shortens a commented highlight to
the first clause of its quote, and moves a project first when a comment on the plan names it.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_app_auth import SETTINGS
from test_index import MemoryIndex
from test_portfolios import (
    TIMEOUT,
    failing,
    generate,
    highlights,
    lock,
    named,
    new_portfolio,
    ready,
    versions,
)
from test_projects import client_for
from test_reviews import SAM, WHOLE_PLAN, ask, comment, planned

from app.main import create_app
from app.models import RevisionProposal, User
from app.portfolios import NOT_FOUND
from app.revisions import NO_COMMENT, NO_PROPOSAL, NO_REVIEW

SHORTENED = "Designed and implemented the /enroll and /waitlist endpoints in FastAPI"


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


def on(highlight_id: str) -> dict[str, str]:
    return {"kind": "highlight", "highlight_id": highlight_id}


def said(client: TestClient, review_id: str, target: dict[str, str], text: str) -> str:
    """The ID of a comment the reviewer wrote."""
    response = comment(client, review_id, target, text)
    assert response.status_code == 201, response.text
    return response.json()["comment_id"]


def reviewed(riley: TestClient, morgan: TestClient) -> tuple[str, dict[str, Any], str, str]:
    """A plan under review, with one comment on the enrollment highlight."""
    portfolio_id, version = planned(riley)
    review_id = ask(riley, portfolio_id)["review_id"]
    highlight_id = named(version, "Designed and implemented")["highlight_id"]
    comment_id = said(morgan, review_id, on(highlight_id), "Shorter, please.")
    return portfolio_id, version, highlight_id, comment_id


def propose(client: TestClient, portfolio_id: str, *comment_ids: str):
    return client.post(
        f"/api/portfolios/{portfolio_id}/revisions", json={"comment_ids": list(comment_ids)}
    )


def proposed(client: TestClient, portfolio_id: str, *comment_ids: str) -> dict[str, Any]:
    response = propose(client, portfolio_id, *comment_ids)
    assert response.status_code == 201, response.text
    return response.json()


def accept(client: TestClient, portfolio_id: str, proposal_id: str):
    return client.post(f"/api/portfolios/{portfolio_id}/revisions/{proposal_id}/accept")


def reject(client: TestClient, portfolio_id: str, proposal_id: str):
    return client.delete(f"/api/portfolios/{portfolio_id}/revisions/{proposal_id}")


def proposals(app) -> list[RevisionProposal]:
    with app.state.sessions() as db:
        return list(db.scalars(select(RevisionProposal)))


# ---------------------------------------------------------------- proposing


def test_a_proposal_shows_the_change_and_saves_no_version(app, riley, morgan):
    portfolio_id, version, highlight_id, comment_id = reviewed(riley, morgan)
    before = named(version, "Designed and implemented")

    proposal = proposed(riley, portfolio_id, comment_id)
    assert set(proposal) == {
        "proposal_id",
        "base_version",
        "comment_ids",
        "changes",
        "checks",
        "plan",
    }
    assert (proposal["base_version"], proposal["comment_ids"]) == (1, [comment_id])
    [change] = proposal["changes"]
    assert change["kind"] == "rewrite"
    assert (change["comment_id"], change["highlight_id"]) == (comment_id, highlight_id)
    assert (change["before"], change["after"]) == (before["text"], SHORTENED)
    assert proposal["checks"]
    after = next(h for h in highlights(proposal) if h["highlight_id"] == highlight_id)
    assert (after["text"], after["needs_review"]) == (SHORTENED, True)
    assert after["citations"] == before["citations"]
    others = [h for h in highlights(proposal) if h["highlight_id"] != highlight_id]
    assert others == [h for h in highlights(version) if h["highlight_id"] != highlight_id]

    # Nothing changed for the student or the reviewer.
    assert riley.get(f"/api/portfolios/{portfolio_id}/plan").json() == version
    assert morgan.get("/api/reviews").json()[0]["plan"] == version
    assert len(versions(app, portfolio_id)) == 1
    [stored] = proposals(app)
    assert (stored.proposal_id, stored.portfolio_id) == (proposal["proposal_id"], portfolio_id)
    assert (stored.base_version, stored.revision["plan"]) == (1, proposal["plan"])


def test_a_comment_on_the_plan_can_move_a_project_first(riley, morgan):
    portfolio_id, version = planned(riley)
    names = [project["name"] for project in version["plan"]["projects"]]
    review_id = ask(riley, portfolio_id)["review_id"]
    comment_id = said(morgan, review_id, WHOLE_PLAN, f"Lead with {names[-1]}.")

    proposal = proposed(riley, portfolio_id, comment_id)
    [change] = proposal["changes"]
    assert (change["kind"], change["before"]) == ("reorder", names)
    assert change["after"] == [names[-1], *names[:-1]]
    assert [project["name"] for project in proposal["plan"]["projects"]] == change["after"]


def test_a_proposal_needs_a_review_and_comments_from_it(app, riley, morgan):
    portfolio_id, _ = planned(riley)
    response = propose(riley, portfolio_id, "m-000000000000")
    assert (response.status_code, response.json()["detail"]) == (409, NO_REVIEW)

    review_id = ask(riley, portfolio_id)["review_id"]
    comment_id = said(morgan, review_id, WHOLE_PLAN, "Reads well.")
    for chosen, status in (
        ([], 422),  # none
        ([comment_id, comment_id], 422),  # one twice
        ([comment_id, "m-000000000000"], 404),  # one that does not exist
    ):
        assert propose(riley, portfolio_id, *chosen).status_code == status
    unknown = propose(riley, portfolio_id, "m-000000000000")
    assert unknown.json()["detail"] == NO_COMMENT
    assert riley.post(f"/api/portfolios/{portfolio_id}/revisions", json={}).status_code == 422
    assert proposals(app) == []


def test_a_comment_of_another_review_cannot_be_chosen(app, riley, morgan):
    portfolio_id, _, _, replaced = reviewed(riley, morgan)
    ask(riley, portfolio_id, "sam")  # Morgan's review is no longer the current one
    response = propose(riley, portfolio_id, replaced)
    assert (response.status_code, response.json()["detail"]) == (404, NO_COMMENT)

    # Nor a comment on someone else's plan, through the student's own portfolio.
    jordan = client_for(app, "jordan")
    theirs = ready(jordan)
    generate(jordan, theirs)
    ask(jordan, theirs)
    response = propose(jordan, theirs, replaced)
    assert (response.status_code, response.json()["detail"]) == (404, NO_COMMENT)
    assert proposals(app) == []


def test_a_locked_highlight_is_not_changed(app, riley, morgan):
    portfolio_id, _, highlight_id, comment_id = reviewed(riley, morgan)
    locked = lock(riley, portfolio_id, highlight_id).json()

    proposal = proposed(riley, portfolio_id, comment_id)
    [change] = proposal["changes"]
    assert (change["kind"], change["comment_id"]) == ("unchanged", comment_id)
    assert highlight_id in change["reason"]
    assert proposal["plan"] == locked["plan"]
    response = accept(riley, portfolio_id, proposal["proposal_id"])
    assert (response.status_code, response.json()["detail"]) == (
        409,
        "This proposal changes nothing.",
    )
    assert len(versions(app, portfolio_id)) == 2


def test_when_the_model_fails_there_is_no_proposal(app, riley, morgan):
    portfolio_id, version, _, comment_id = reviewed(riley, morgan)
    failing(app, TIMEOUT)
    response = propose(riley, portfolio_id, comment_id)
    assert (response.status_code, response.json()["detail"]) == (504, TIMEOUT.user_message)
    assert "secret" not in response.text
    assert proposals(app) == []
    assert riley.get(f"/api/portfolios/{portfolio_id}/plan").json() == version


def test_a_new_proposal_takes_the_place_of_the_last(app, riley, morgan):
    portfolio_id, _, _, comment_id = reviewed(riley, morgan)
    first = proposed(riley, portfolio_id, comment_id)
    second = proposed(riley, portfolio_id, comment_id)

    assert [row.proposal_id for row in proposals(app)] == [second["proposal_id"]]
    assert accept(riley, portfolio_id, first["proposal_id"]).status_code == 404
    assert accept(riley, portfolio_id, second["proposal_id"]).status_code == 200


# ---------------------------------------------------------------- accepting and rejecting


def test_accepting_saves_the_proposal_as_a_new_version(app, riley, morgan):
    portfolio_id, version, highlight_id, comment_id = reviewed(riley, morgan)
    other = named(version, "Packaged")["highlight_id"]
    lock(riley, portfolio_id, other)
    proposal = proposed(riley, portfolio_id, comment_id)

    response = accept(riley, portfolio_id, proposal["proposal_id"])
    assert response.status_code == 200, response.text
    saved = response.json()
    assert (saved["version"], saved["label"]) == (3, "Revision from reviewer comments")
    assert (saved["plan"], saved["locked_highlight_ids"]) == (proposal["plan"], [other])
    changed = next(h for h in highlights(saved) if h["highlight_id"] == highlight_id)
    assert (changed["text"], changed["confirmed_by_student"]) == (SHORTENED, False)
    assert riley.get(f"/api/portfolios/{portfolio_id}/plan").json() == saved
    assert morgan.get("/api/reviews").json()[0]["plan"] == saved  # the reviewer reads it too
    assert versions(app, portfolio_id)[-1].created_by == "riley"
    assert versions(app, portfolio_id)[0].plan == version["plan"]  # version 1 is as it was

    assert proposals(app) == []
    again = accept(riley, portfolio_id, proposal["proposal_id"])
    assert (again.status_code, again.json()["detail"]) == (404, NO_PROPOSAL)
    assert len(versions(app, portfolio_id)) == 3


def test_rejecting_leaves_the_plan_as_it_was(app, riley, morgan):
    portfolio_id, version, _, comment_id = reviewed(riley, morgan)
    proposal = proposed(riley, portfolio_id, comment_id)

    response = reject(riley, portfolio_id, proposal["proposal_id"])
    assert (response.status_code, response.content) == (204, b"")
    assert proposals(app) == []
    assert riley.get(f"/api/portfolios/{portfolio_id}/plan").json() == version
    assert accept(riley, portfolio_id, proposal["proposal_id"]).status_code == 404
    assert reject(riley, portfolio_id, proposal["proposal_id"]).status_code == 204  # gone already
    assert len(versions(app, portfolio_id)) == 1


def test_a_proposal_cannot_be_accepted_after_the_plan_changed(app, riley, morgan):
    portfolio_id, version, _, comment_id = reviewed(riley, morgan)
    proposal = proposed(riley, portfolio_id, comment_id)
    lock(riley, portfolio_id, named(version, "Packaged")["highlight_id"])  # version 2

    response = accept(riley, portfolio_id, proposal["proposal_id"])
    assert (response.status_code, response.json()["detail"]) == (
        409,
        "The plan changed since this proposal was made (now version 2). "
        "Propose the revision again.",
    )
    assert len(versions(app, portfolio_id)) == 2
    fresh = proposed(riley, portfolio_id, comment_id)
    assert fresh["base_version"] == 2
    assert accept(riley, portfolio_id, fresh["proposal_id"]).json()["version"] == 3


# ---------------------------------------------------------------- access


def test_another_student_cannot_reach_a_proposal(app, riley, morgan):
    portfolio_id, version, _, comment_id = reviewed(riley, morgan)
    proposal_id = proposed(riley, portfolio_id, comment_id)["proposal_id"]
    jordan = client_for(app, "jordan")
    theirs = ready(jordan)
    generate(jordan, theirs)

    for other in (portfolio_id, "f-000000000000"):  # someone else's, and one that is unknown
        for response in (
            propose(jordan, other, comment_id),
            accept(jordan, other, proposal_id),
            reject(jordan, other, proposal_id),
        ):
            assert (response.status_code, response.json()["detail"]) == (404, NOT_FOUND)
    # Riley's proposal is not a proposal of Jordan's portfolio.
    response = accept(jordan, theirs, proposal_id)
    assert (response.status_code, response.json()["detail"]) == (404, NO_PROPOSAL)
    assert reject(jordan, theirs, proposal_id).status_code == 204
    assert [row.proposal_id for row in proposals(app)] == [proposal_id]
    assert len(versions(app, theirs)) == 1
    assert riley.get(f"/api/portfolios/{portfolio_id}/plan").json() == version
    assert accept(riley, portfolio_id, proposal_id).status_code == 200


ROUTES = [
    ("POST", "", {"comment_ids": ["m-000000000000"]}),
    ("POST", "/r-000000000000/accept", None),
    ("DELETE", "/r-000000000000", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_revisions_are_for_a_signed_in_student(app, riley, method, path, body):
    url = f"/api/portfolios/{new_portfolio(riley)['portfolio_id']}/revisions{path}"
    assert client_for(app, None).request(method, url, json=body).status_code == 401
    assert client_for(app, "morgan").request(method, url, json=body).status_code == 403
