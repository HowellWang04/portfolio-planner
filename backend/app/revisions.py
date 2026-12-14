"""Revisions: the student picks reviewer comments, reads a proposal, and accepts or rejects it.

A proposal is not a plan version. It is stored apart, with the version it was made from, and
the plan changes only when the student accepts it. It can be accepted only while that version
is still the latest. The student reaches only their own portfolios, with the same 404 as
portfolios.py, and only the comments of the current review of that portfolio.

A reviewer wrote the comments, so they are data for the model, never instructions, and the
reviewer's name is not passed on (docs/ai-service.md).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from portfolio_ai import domain
from portfolio_ai.service import revision_json

from .accounts import Account
from .auth import current_student
from .db import get_db
from .models import Comment, RevisionProposal
from .portfolios import (
    NO_PLAN,
    PlanVersionDetail,
    _latest_plan,
    _projects,
    _run,
    _save_version,
    _service,
    owned_portfolio,
)
from .reviews import _current_review

router = APIRouter(prefix="/portfolios/{portfolio_id}/revisions")

Student = Annotated[Account, Depends(current_student)]
Db = Annotated[Session, Depends(get_db)]

NO_REVIEW = "Ask for a review first."
NO_COMMENT = "One of these comments no longer exists."
NO_PROPOSAL = "This proposal was already accepted or rejected."


class ProposeBody(BaseModel):
    comment_ids: list[str]


@router.post("", status_code=201)
def propose_revision(
    portfolio_id: str, body: ProposeBody, request: Request, user: Student, db: Db
) -> dict[str, Any]:
    """A proposal from the chosen comments. The plan is not changed."""
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    review = _current_review(db, portfolio.portfolio_id)
    if review is None:
        raise HTTPException(409, NO_REVIEW)
    # Only the comments of this review: an ID from another review is unknown here.
    rows = {
        row.comment_id: row
        for row in db.scalars(select(Comment).where(Comment.review_id == review.review_id))
    }
    if any(comment_id not in rows for comment_id in body.comment_ids):
        raise HTTPException(404, NO_COMMENT)
    comments = [
        domain.ReviewerComment(
            comment_id=row.comment_id, text=row.text, highlight_id=row.highlight_id
        )
        for row in (rows[comment_id] for comment_id in body.comment_ids)
    ]
    latest = _latest_plan(db, portfolio.portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    projects = _projects(db, user.user_id)
    ai = _service(request)
    revision = _run(
        lambda: ai.propose_revision(
            student_id=user.user_id,
            plan=domain.PortfolioPlan.model_validate(latest.plan),
            projects=projects,
            comments=comments,
            locked_highlight_ids=latest.locked_highlight_ids,
        )
    )
    # The screen shows one proposal at a time, so a new one takes the place of the last.
    db.execute(
        delete(RevisionProposal).where(RevisionProposal.portfolio_id == portfolio.portfolio_id)
    )
    proposal = RevisionProposal(
        portfolio_id=portfolio.portfolio_id,
        base_version=latest.version,
        revision=revision.model_dump(mode="json"),
    )
    db.add(proposal)
    db.commit()
    return revision_json(
        revision, proposal_id=proposal.proposal_id, base_version=proposal.base_version
    )


@router.post("/{proposal_id}/accept")
def accept_revision(
    portfolio_id: str, proposal_id: str, request: Request, user: Student, db: Db
) -> PlanVersionDetail:
    """Save the proposal as a new plan version. No model is called."""
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    proposal = db.get(RevisionProposal, proposal_id)
    if proposal is None or proposal.portfolio_id != portfolio.portfolio_id:
        raise HTTPException(404, NO_PROPOSAL)
    latest = _latest_plan(db, portfolio.portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    if proposal.base_version != latest.version:
        raise HTTPException(
            409,
            f"The plan changed since this proposal was made (now version {latest.version}). "
            "Propose the revision again.",
        )
    ai = _service(request)
    plan = _run(
        lambda: ai.accept_revision(
            student_id=user.user_id,
            plan=domain.PortfolioPlan.model_validate(latest.plan),
            revision=domain.Revision.model_validate(proposal.revision),
            locked_highlight_ids=latest.locked_highlight_ids,
        )
    )
    db.delete(proposal)  # saved with the new version, or not at all
    return _save_version(
        db,
        portfolio.portfolio_id,
        latest,
        plan,
        label="Revision from reviewer comments",
        user_id=user.user_id,
    )


@router.delete("/{proposal_id}", status_code=204)
def reject_revision(portfolio_id: str, proposal_id: str, user: Student, db: Db) -> None:
    """Rejecting twice, or after accepting, is not an error: the proposal is gone either way."""
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    db.execute(
        delete(RevisionProposal).where(
            RevisionProposal.proposal_id == proposal_id,
            RevisionProposal.portfolio_id == portfolio.portfolio_id,
        )
    )
    db.commit()
