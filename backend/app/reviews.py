"""Reviews: the student asks a reviewer to read a plan; the reviewer comments and sets a status.

The student reaches only their own portfolios, with the same 404 as portfolios.py. A reviewer
reaches only the review they are asked for now. A review that is unknown, assigned to someone
else, or replaced because the student asked another reviewer gets one 404, so a reviewer cannot
probe for other reviews. Both see the same plan state: the latest version, with its flags.

Revisions from the comments are in revisions.py.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from portfolio_ai import domain

from . import limits
from .accounts import Account
from .auth import current_reviewer, current_student
from .db import get_db
from .models import Comment, PlanVersion, Portfolio, Review, User
from .portfolios import NO_PLAN, PlanVersionDetail, _latest_plan, _version_detail, owned_portfolio

router = APIRouter()

Student = Annotated[Account, Depends(current_student)]
Reviewer = Annotated[Account, Depends(current_reviewer)]
Db = Annotated[Session, Depends(get_db)]

NO_REVIEW = "No reviewer has been asked to read this plan yet."
NOT_ASSIGNED = "This review does not exist or is not assigned to you."
NOT_A_REVIEWER = "Choose a reviewer from the list."
COMMENT_LENGTH = f"A comment is 1 to {domain.MAX_COMMENT_CHARS} characters."

ReviewStatus = Literal["pending", "ready", "changes"]  # the `status` column of reviews


# ---------------------------------------------------------------- JSON (frontend/src/api/types.ts)


class ReviewerInfo(BaseModel):
    user_id: str
    display_name: str
    title: str


class PlanTarget(BaseModel):
    kind: Literal["plan"]


class HighlightTarget(BaseModel):
    kind: Literal["highlight"]
    highlight_id: domain.Identifier


CommentTarget = Annotated[PlanTarget | HighlightTarget, Field(discriminator="kind")]


class ReviewComment(BaseModel):
    comment_id: str
    target: CommentTarget
    author_name: str
    created_at: datetime
    text: str
    plan_version: int


class ReviewInfo(BaseModel):
    """The same for the student and the reviewer. Never the student's whole library."""

    review_id: str
    portfolio_id: str
    student_name: str
    role_title: str
    reviewer: ReviewerInfo
    status: ReviewStatus
    plan: PlanVersionDetail
    comments: list[ReviewComment]


class AskBody(BaseModel):
    reviewer_id: str = Field(max_length=64)


class CommentBody(BaseModel):
    target: CommentTarget
    text: str = Field(max_length=4000)  # checked again after spaces are trimmed


class StatusBody(BaseModel):
    # `pending` is where every review starts; the reviewer cannot go back to it.
    status: Literal["ready", "changes"]


# ---------------------------------------------------------------- reading


def _reviewer(row: User) -> ReviewerInfo:
    return ReviewerInfo(user_id=row.user_id, display_name=row.display_name, title=row.title)


def _current_review(db: Session, portfolio_id: str) -> Review | None:
    """The newest review of a portfolio. Asking another reviewer replaces the one before."""
    return db.scalars(
        select(Review)
        .where(Review.portfolio_id == portfolio_id)
        .order_by(Review.created_at.desc(), Review.review_id.desc())
        .limit(1)
    ).first()


def _latest(db: Session, portfolio_id: str) -> PlanVersion:
    latest = _latest_plan(db, portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    return latest


def _comment(row: Comment, author: str) -> ReviewComment:
    target: PlanTarget | HighlightTarget = (
        PlanTarget(kind="plan")
        if row.highlight_id is None
        else HighlightTarget(kind="highlight", highlight_id=row.highlight_id)
    )
    return ReviewComment(
        comment_id=row.comment_id,
        target=target,
        author_name=author,
        # Stored as UTC without a zone, like plan versions.
        created_at=row.created_at.replace(tzinfo=UTC),
        text=row.text,
        plan_version=row.plan_version,
    )


def _review_info(db: Session, review: Review) -> ReviewInfo:
    # The foreign keys keep all three.
    portfolio = db.get_one(Portfolio, review.portfolio_id)
    reviewer = db.get_one(User, review.reviewer_id)
    student = db.get_one(User, portfolio.student_id)
    comments = db.scalars(
        select(Comment)
        .where(Comment.review_id == review.review_id)
        .order_by(Comment.created_at, Comment.comment_id)
    )
    return ReviewInfo(
        review_id=review.review_id,
        portfolio_id=portfolio.portfolio_id,
        student_name=student.display_name,
        role_title=portfolio.role_title,
        reviewer=_reviewer(reviewer),
        status=review.status,  # type: ignore[arg-type]  # only ever "pending" or a StatusBody
        plan=_version_detail(_latest(db, portfolio.portfolio_id)),
        # The author of every comment is the reviewer of its review.
        comments=[_comment(row, reviewer.display_name) for row in comments],
    )


def _assigned(db: Session, review_id: str, reviewer_id: str) -> Review:
    review = db.get(Review, review_id)
    if review is None or review.reviewer_id != reviewer_id or not _is_current(db, review):
        raise HTTPException(404, NOT_ASSIGNED)
    return review


def _is_current(db: Session, review: Review) -> bool:
    current = _current_review(db, review.portfolio_id)
    return current is not None and current.review_id == review.review_id


# ---------------------------------------------------------------- the student


@router.get("/reviewers")
def list_reviewers(user: Student, db: Db) -> list[ReviewerInfo]:
    rows = db.scalars(select(User).where(User.role == "reviewer").order_by(User.display_name))
    return [_reviewer(row) for row in rows]


@router.put("/portfolios/{portfolio_id}/review")
def ask_for_review(portfolio_id: str, body: AskBody, user: Student, db: Db) -> ReviewInfo:
    """Asking the same reviewer again sets the review back to pending and keeps its comments."""
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    _latest(db, portfolio.portfolio_id)  # there is a plan to read
    reviewer = db.get(User, body.reviewer_id)
    if reviewer is None or reviewer.role != "reviewer":
        raise HTTPException(422, NOT_A_REVIEWER)
    review = _current_review(db, portfolio.portfolio_id)
    if review is not None and review.reviewer_id == reviewer.user_id:
        review.status = "pending"
    else:
        limits.check_room(
            db,
            Review,
            Review.portfolio_id == portfolio.portfolio_id,
            limit=limits.MAX_REVIEWS,
            sentence=f"A plan can be sent to a new reviewer up to {limits.MAX_REVIEWS} times.",
        )
        review = Review(portfolio_id=portfolio.portfolio_id, reviewer_id=reviewer.user_id)
        db.add(review)
    db.commit()
    return _review_info(db, review)


@router.get("/portfolios/{portfolio_id}/review")
def get_review(portfolio_id: str, user: Student, db: Db) -> ReviewInfo:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    review = _current_review(db, portfolio.portfolio_id)
    if review is None:
        raise HTTPException(404, NO_REVIEW)
    return _review_info(db, review)


# ---------------------------------------------------------------- the reviewer


@router.get("/reviews")
def list_assigned_reviews(user: Reviewer, db: Db) -> list[ReviewInfo]:
    """Only reviews that are still the current one of their portfolio, newest first."""
    rows = db.scalars(
        select(Review)
        .where(Review.reviewer_id == user.user_id)
        .order_by(Review.created_at.desc(), Review.review_id.desc())
    )
    return [_review_info(db, review) for review in rows if _is_current(db, review)]


@router.post("/reviews/{review_id}/comments", status_code=201)
def add_comment(review_id: str, body: CommentBody, user: Reviewer, db: Db) -> ReviewComment:
    """A comment on one highlight or the whole plan, on the version the reviewer sees now."""
    review = _assigned(db, review_id, user.user_id)
    text = body.text.strip()
    if not 1 <= len(text) <= domain.MAX_COMMENT_CHARS or "\x00" in text:
        raise HTTPException(422, COMMENT_LENGTH)
    latest = _latest(db, review.portfolio_id)
    highlight_id = None
    if isinstance(body.target, HighlightTarget):
        highlight_id = body.target.highlight_id
        plan = domain.PortfolioPlan.model_validate(latest.plan)
        if plan.find(highlight_id) is None:
            raise HTTPException(404, f"This plan has no highlight {highlight_id}.")
    limits.check_room(
        db,
        Comment,
        Comment.review_id == review.review_id,
        limit=limits.MAX_COMMENTS,
        sentence=f"A review holds up to {limits.MAX_COMMENTS} comments.",
    )
    row = Comment(
        review_id=review.review_id,
        highlight_id=highlight_id,
        plan_version=latest.version,
        text=text,
    )
    db.add(row)
    db.commit()
    return _comment(row, user.display_name)


@router.put("/reviews/{review_id}/status", status_code=204)
def set_review_status(review_id: str, body: StatusBody, user: Reviewer, db: Db) -> None:
    review = _assigned(db, review_id, user.user_id)
    review.status = body.status
    db.commit()
