"""Portfolios: a target role, its requirements, the evidence for them, and the plan versions.

Every route is for the signed-in student and reaches only that student's portfolios and
projects. The student comes from the session. A portfolio that is unknown and one that belongs
to someone else get the same 404.

The AI steps go through `AIService` (docs/ai-service.md). This module loads the rows, passes
the session's student, and stores what comes back. When a step fails, nothing is stored: the
last plan stays the student's plan. The routes are plain `def`, so FastAPI runs them in a
thread and a model call does not hold up other requests.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from portfolio_ai import domain
from portfolio_ai.errors import PipelineError
from portfolio_ai.extraction import MAX_POSTING_CHARS
from portfolio_ai.service import AIService, error_response, evidence_json, plan_json

from . import limits
from .accounts import Account
from .auth import current_student
from .db import get_db
from .models import PlanVersion, Portfolio, Requirement
from .projects import load_projects

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/portfolios")

Student = Annotated[Account, Depends(current_student)]
Db = Annotated[Session, Depends(get_db)]

NOT_FOUND = "This portfolio does not exist or is not yours."
NO_PLAN = "There is no plan yet. Generate one first."
NO_PROJECTS = "Add a project to your library first."
ONE_LINE = "A requirement is one line of up to 200 characters."
PLAN_CHANGED = "The plan changed while this was being made. Nothing was saved. Try again."
MAX_LIMIT = 8  # domain.PlanLimits
MAX_ROLE_TITLE_CHARS = 120


# ---------------------------------------------------------------- JSON (frontend/src/api/types.ts)


class Limits(BaseModel):
    max_projects: int
    max_highlights_per_project: int


class PortfolioUpdate(BaseModel):
    posting: str
    limits: Limits


class PortfolioInfo(BaseModel):
    portfolio_id: str
    role_title: str
    posting: str
    limits: Limits
    requirements: list[domain.Requirement]
    rejected_requirements: list[dict[str, Any]]
    latest_plan_version: int | None


class NewRequirement(BaseModel):
    text: str
    priority: domain.RequirementPriority


class RequirementChange(BaseModel):
    text: str | None = None
    status: domain.RequirementStatus | None = None


class PlanVersionInfo(BaseModel):
    version: int
    label: str
    created_at: datetime


class PlanVersionDetail(PlanVersionInfo):
    plan: dict[str, Any]
    locked_highlight_ids: list[str]


class ConfirmBody(BaseModel):
    highlight_ids: list[str]


class EditBody(BaseModel):
    text: str = Field(max_length=4000)  # the pipeline checks the cleaned wording


class LockBody(BaseModel):
    locked: bool


# ---------------------------------------------------------------- reading


def owned_portfolio(db: Session, portfolio_id: str, student_id: str) -> Portfolio:
    portfolio = db.get(Portfolio, portfolio_id)
    if portfolio is None or portfolio.student_id != student_id:
        raise HTTPException(404, NOT_FOUND)
    return portfolio


def _requirement_rows(db: Session, portfolio_id: str) -> list[Requirement]:
    rows = db.scalars(
        select(Requirement)
        .where(Requirement.portfolio_id == portfolio_id)
        .order_by(Requirement.position)
    )
    return list(rows)


def _requirement(row: Requirement) -> domain.Requirement:
    return domain.Requirement(
        **{name: getattr(row, name) for name in domain.Requirement.model_fields}
    )


def _requirements(db: Session, portfolio_id: str) -> list[domain.Requirement]:
    return [_requirement(row) for row in _requirement_rows(db, portfolio_id)]


def _latest_plan(db: Session, portfolio_id: str) -> PlanVersion | None:
    return db.scalars(
        select(PlanVersion)
        .where(PlanVersion.portfolio_id == portfolio_id)
        .order_by(PlanVersion.version.desc())
        .limit(1)
    ).first()


def _portfolio_info(db: Session, portfolio: Portfolio) -> PortfolioInfo:
    latest = _latest_plan(db, portfolio.portfolio_id)
    return PortfolioInfo(
        portfolio_id=portfolio.portfolio_id,
        role_title=portfolio.role_title,
        posting=portfolio.posting,
        limits=Limits(
            max_projects=portfolio.max_projects,
            max_highlights_per_project=portfolio.max_highlights_per_project,
        ),
        requirements=_requirements(db, portfolio.portfolio_id),
        rejected_requirements=portfolio.rejected_requirements,
        latest_plan_version=None if latest is None else latest.version,
    )


def _version_info(row: PlanVersion) -> PlanVersionInfo:
    # Stored as UTC without a zone. With it, the browser shows the student's own time.
    return PlanVersionInfo(
        version=row.version, label=row.label, created_at=row.created_at.replace(tzinfo=UTC)
    )


def _version_detail(row: PlanVersion) -> PlanVersionDetail:
    return PlanVersionDetail(
        **_version_info(row).model_dump(),
        plan=row.plan,
        locked_highlight_ids=row.locked_highlight_ids,
    )


def _projects(db: Session, student_id: str) -> list[domain.Project]:
    projects = load_projects(db, student_id)
    if not projects:
        raise HTTPException(422, NO_PROJECTS)
    return projects


# ---------------------------------------------------------------- checks and the AI service


def _check_draft(body: PortfolioUpdate) -> None:
    limits = (body.limits.max_projects, body.limits.max_highlights_per_project)
    if not all(1 <= limit <= MAX_LIMIT for limit in limits):
        raise HTTPException(422, f"Limits must be whole numbers from 1 to {MAX_LIMIT}.")
    if len(body.posting) > MAX_POSTING_CHARS:
        raise HTTPException(422, f"Keep the posting under {MAX_POSTING_CHARS:,} characters.")


def _role_title(posting: str) -> str:
    """The first line of the posting, for the top bar. Code copies it; no model words it."""
    first = next((line for line in posting.replace("\x00", "").splitlines() if line.strip()), "")
    title = " ".join(first.split()).lstrip("-*• ")
    return title[:MAX_ROLE_TITLE_CHARS].strip() or "Untitled role"


def _one_line(text: str) -> str:
    """A requirement in the student's own words. It goes into a prompt, so it stays one line."""
    text = text.strip()
    if not text or len(text) > 200 or re.search(r"[\r\n\x00]", text):
        raise HTTPException(422, ONE_LINE)
    return text


def _service(request: Request) -> AIService:
    """Made on first use, so the application starts while the model settings are wrong."""
    state = request.app.state
    if state.ai is None:
        state.ai = _run(lambda: AIService.from_settings(state.settings.ai))
    service: AIService = state.ai
    return service


def _run[T](step: Callable[[], T]) -> T:
    """Run an AI step, or refuse the request with the sentence for the student."""
    try:
        return step()
    except PipelineError as error:
        # `detail` may hold the provider's words, so it goes to the log and never to the browser.
        logger.warning(
            "%s: %s (%s)", type(error).__name__, error.user_message, error.detail or "no detail"
        )
        status, sentence = error_response(error)
        raise HTTPException(status, sentence) from None


def _room_for_version(previous: PlanVersion | None) -> None:
    """Every version is kept, so their number has a limit (limits.py)."""
    if previous is not None and previous.version >= limits.MAX_PLAN_VERSIONS:
        raise HTTPException(
            409,
            f"This portfolio has {limits.MAX_PLAN_VERSIONS} plan versions, which is the most it "
            "can hold. Start a new portfolio to go on.",
        )


def _save_version(
    db: Session,
    portfolio_id: str,
    previous: PlanVersion | None,
    plan: domain.PortfolioPlan,
    *,
    label: str,
    user_id: str,
    locked: list[str] | None = None,
) -> PlanVersionDetail:
    """Every change to a plan is a new row. The locked highlights go with it, unless `locked`
    gives new ones."""
    _room_for_version(previous)
    if locked is None:
        locked = [] if previous is None else list(previous.locked_highlight_ids)
    row = PlanVersion(
        portfolio_id=portfolio_id,
        version=1 if previous is None else previous.version + 1,
        label=label,
        plan=plan_json(plan),
        locked_highlight_ids=locked,
        created_by=user_id,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # another request saved this version number first
        db.rollback()
        raise HTTPException(409, PLAN_CHANGED) from None
    return _version_detail(row)


# ---------------------------------------------------------------- portfolios


@router.get("")
def list_portfolios(user: Student, db: Db) -> list[PortfolioInfo]:
    portfolios = db.scalars(
        select(Portfolio)
        .where(Portfolio.student_id == user.user_id)
        .order_by(Portfolio.created_at.desc(), Portfolio.portfolio_id)
    )
    return [_portfolio_info(db, portfolio) for portfolio in portfolios]


@router.post("", status_code=201)
def create_portfolio(body: PortfolioUpdate, user: Student, db: Db) -> PortfolioInfo:
    _check_draft(body)
    limits.check_room(
        db,
        Portfolio,
        Portfolio.student_id == user.user_id,
        limit=limits.MAX_PORTFOLIOS,
        sentence=f"You can have up to {limits.MAX_PORTFOLIOS} portfolios.",
    )
    portfolio = Portfolio(
        student_id=user.user_id,
        role_title=_role_title(body.posting),
        posting=body.posting,
        max_projects=body.limits.max_projects,
        max_highlights_per_project=body.limits.max_highlights_per_project,
    )
    db.add(portfolio)
    db.commit()
    return _portfolio_info(db, portfolio)


@router.put("/{portfolio_id}")
def update_portfolio(
    portfolio_id: str, body: PortfolioUpdate, user: Student, db: Db
) -> PortfolioInfo:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    _check_draft(body)
    portfolio.posting = body.posting
    portfolio.max_projects = body.limits.max_projects
    portfolio.max_highlights_per_project = body.limits.max_highlights_per_project
    db.commit()
    return _portfolio_info(db, portfolio)


# ---------------------------------------------------------------- requirements


@router.post("/{portfolio_id}/requirements/extract")
def extract_requirements(
    portfolio_id: str, request: Request, user: Student, db: Db
) -> PortfolioInfo:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    ai = _service(request)
    result = _run(lambda: ai.extract_requirements(portfolio.posting))

    # The new list takes the place of the old one. Every row is unconfirmed: only the student
    # confirms, and a line that reads like an instruction is flagged by the pipeline.
    db.execute(delete(Requirement).where(Requirement.portfolio_id == portfolio.portfolio_id))
    for position, requirement in enumerate(result.requirements, start=1):
        db.add(
            Requirement(
                portfolio_id=portfolio.portfolio_id,
                position=position,
                **requirement.model_dump(mode="json"),
            )
        )
    portfolio.role_title = _role_title(portfolio.posting)
    portfolio.rejected_requirements = [r.model_dump(mode="json") for r in result.rejected]
    portfolio.extraction_run = result.run.model_dump(mode="json")
    db.commit()
    return _portfolio_info(db, portfolio)


@router.post("/{portfolio_id}/requirements", status_code=201)
def add_requirement(
    portfolio_id: str, body: NewRequirement, user: Student, db: Db
) -> domain.Requirement:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    text = _one_line(body.text)
    rows = _requirement_rows(db, portfolio.portfolio_id)
    if len(rows) >= limits.MAX_REQUIREMENTS:
        raise HTTPException(
            409, f"A portfolio holds up to {limits.MAX_REQUIREMENTS} requirements."
        )
    numbers = [int(r.requirement_id[1:]) for r in rows if re.fullmatch(r"R\d+", r.requirement_id)]
    row = Requirement(
        portfolio_id=portfolio.portfolio_id,
        requirement_id=f"R{max(numbers, default=0) + 1}",
        position=max((r.position for r in rows), default=0) + 1,
        text=text,
        priority=body.priority,
        category="other",
        shown_by_projects=True,
        posting_quote="",  # not from the posting
        status=domain.RequirementStatus.CONFIRMED,  # the student wrote it
        edited=True,
        looks_like_instruction=False,
    )
    db.add(row)
    db.commit()
    return _requirement(row)


@router.patch("/{portfolio_id}/requirements/{requirement_id}")
def change_requirement(
    portfolio_id: str, requirement_id: str, body: RequirementChange, user: Student, db: Db
) -> domain.Requirement:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    row = db.get(Requirement, (portfolio.portfolio_id, requirement_id))
    if row is None:
        raise HTTPException(404, f"There is no requirement {requirement_id}.")
    if body.text is not None:
        text = _one_line(body.text)
        if text != row.text:
            row.text, row.edited = text, True
        row.status = domain.RequirementStatus.CONFIRMED  # saving the wording confirms it
    if body.status is not None:
        row.status = body.status
    db.commit()
    return _requirement(row)


# ---------------------------------------------------------------- evidence


@router.get("/{portfolio_id}/evidence")
def get_evidence(portfolio_id: str, request: Request, user: Student, db: Db) -> dict[str, Any]:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    projects = _projects(db, user.user_id)
    requirements = _requirements(db, portfolio.portfolio_id)
    ai = _service(request)
    report = _run(
        lambda: ai.retrieve_evidence(
            student_id=user.user_id,
            projects=projects,
            requirements=requirements,
            index=request.app.state.index,
        )
    )
    return evidence_json(report)


# ---------------------------------------------------------------- the plan


@router.get("/{portfolio_id}/plan")
def get_plan(portfolio_id: str, user: Student, db: Db) -> PlanVersionDetail:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    latest = _latest_plan(db, portfolio.portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    return _version_detail(latest)


@router.get("/{portfolio_id}/plan/versions")
def list_plan_versions(portfolio_id: str, user: Student, db: Db) -> list[PlanVersionInfo]:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    rows = db.scalars(
        select(PlanVersion)
        .where(PlanVersion.portfolio_id == portfolio.portfolio_id)
        .order_by(PlanVersion.version.desc())
    )
    return [_version_info(row) for row in rows]


@router.post("/{portfolio_id}/plan", status_code=201)
def generate_plan(portfolio_id: str, request: Request, user: Student, db: Db) -> PlanVersionDetail:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    projects = _projects(db, user.user_id)
    requirements = _requirements(db, portfolio.portfolio_id)
    previous = _latest_plan(db, portfolio.portfolio_id)
    _room_for_version(previous)  # before the model is called
    locked = [] if previous is None else previous.locked_highlight_ids
    ai = _service(request)
    plan = _run(
        lambda: ai.create_plan(
            student_id=user.user_id,
            projects=projects,
            requirements=requirements,
            limits=domain.PlanLimits(
                max_projects=portfolio.max_projects,
                max_highlights_per_project=portfolio.max_highlights_per_project,
            ),
            index=request.app.state.index,
            previous_plan=(
                None if previous is None else domain.PortfolioPlan.model_validate(previous.plan)
            ),
            locked_highlight_ids=locked,
        )
    )
    confirmed = sum(r.status == domain.RequirementStatus.CONFIRMED for r in requirements)
    label = (
        "Regenerated, locked highlights kept"
        if locked
        else f"Generated from {confirmed} confirmed requirement{'' if confirmed == 1 else 's'}"
    )
    return _save_version(
        db, portfolio.portfolio_id, previous, plan, label=label, user_id=user.user_id
    )


@router.post("/{portfolio_id}/plan/confirm")
def confirm_highlights(
    portfolio_id: str, body: ConfirmBody, request: Request, user: Student, db: Db
) -> PlanVersionDetail:
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    latest = _latest_plan(db, portfolio.portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    ai = _service(request)
    plan = _run(
        lambda: ai.confirm_highlights(
            student_id=user.user_id,
            plan=domain.PortfolioPlan.model_validate(latest.plan),
            highlight_ids=body.highlight_ids,
        )
    )
    confirmed = sorted(set(body.highlight_ids))
    label = (
        f"You confirmed {confirmed[0]}"
        if len(confirmed) == 1
        else f"You confirmed {len(confirmed)} highlights"
    )
    return _save_version(
        db, portfolio.portfolio_id, latest, plan, label=label, user_id=user.user_id
    )


@router.patch("/{portfolio_id}/plan/highlights/{highlight_id}")
def edit_highlight(
    portfolio_id: str, highlight_id: str, body: EditBody, request: Request, user: Student, db: Db
) -> PlanVersionDetail:
    """The student's own wording, checked against the highlight's citations. No model is called."""
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    latest = _latest_plan(db, portfolio.portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    projects = _projects(db, user.user_id)
    before = domain.PortfolioPlan.model_validate(latest.plan)
    ai = _service(request)
    plan = _run(
        lambda: ai.edit_highlight(
            student_id=user.user_id,
            plan=before,
            projects=projects,
            highlight_id=highlight_id,
            text=body.text,
            locked_highlight_ids=latest.locked_highlight_ids,
        )
    )
    if plan == before:  # the same wording: no new version
        return _version_detail(latest)
    return _save_version(
        db,
        portfolio.portfolio_id,
        latest,
        plan,
        label=f"You edited {highlight_id}",
        user_id=user.user_id,
    )


@router.put("/{portfolio_id}/plan/highlights/{highlight_id}/lock")
def lock_highlight(
    portfolio_id: str, highlight_id: str, body: LockBody, user: Student, db: Db
) -> PlanVersionDetail:
    """Lock or unlock a highlight: a new version with the same plan. No AI call."""
    portfolio = owned_portfolio(db, portfolio_id, user.user_id)
    latest = _latest_plan(db, portfolio.portfolio_id)
    if latest is None:
        raise HTTPException(404, NO_PLAN)
    plan = domain.PortfolioPlan.model_validate(latest.plan)
    if plan.find(highlight_id) is None:
        raise HTTPException(404, f"This plan has no highlight {highlight_id}.")
    locked = list(latest.locked_highlight_ids)
    if body.locked == (highlight_id in locked):
        return _version_detail(latest)
    if body.locked:
        locked.append(highlight_id)
    else:
        locked.remove(highlight_id)
    return _save_version(
        db,
        portfolio.portfolio_id,
        latest,
        plan,
        label=f"You {'locked' if body.locked else 'unlocked'} {highlight_id}",
        user_id=user.user_id,
        locked=locked,
    )
