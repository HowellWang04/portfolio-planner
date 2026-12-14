"""The tables. docs/spec.md (Data model) says what each one is for.

IDs are strings that fit `portfolio_ai.domain.Identifier`, because they go into citations and
prompts. A plan is stored whole, as the JSON of `plan_json()`: its highlights and citations
are only ever read and replaced together, and every change is a new row in `plan_versions`.
Code-observed facts have no table: `parse_facts()` reads them from a manifest version.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

ID = String(64)  # domain.Identifier
LINE = String(200)  # domain.OneLine
# A document may have 200,000 characters (domain.MAX_DOCUMENT_CHARS). MySQL's TEXT holds
# 65,535 bytes.
LONG_TEXT = Text().with_variant(mysql.MEDIUMTEXT(), "mysql")
# UTC. MySQL's DATETIME keeps whole seconds unless it is given a precision.
TIME = DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(6)}"


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(ID, primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(16))  # student, reviewer
    title: Mapped[str] = mapped_column(String(100))


class Project(Base):
    __tablename__ = "projects"

    project_id: Mapped[str] = mapped_column(ID, primary_key=True, default=lambda: new_id("p"))
    student_id: Mapped[str] = mapped_column(ID, ForeignKey("users.user_id"), index=True)
    name: Mapped[str] = mapped_column(LINE)
    context: Mapped[str] = mapped_column(String(16))  # course, personal
    is_team: Mapped[bool]
    team_size: Mapped[int | None]
    # The answers of the statement form (purpose, did, tech, results), or NULL. Each save is
    # also a `statement` row in document_versions, which is what a citation points at.
    statement: Mapped[dict[str, str] | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)


class Contribution(Base):
    """One part of a team project, and whose work the student says it is."""

    __tablename__ = "contributions"

    contribution_id: Mapped[str] = mapped_column(
        ID, primary_key=True, default=lambda: new_id("c")
    )
    project_id: Mapped[str] = mapped_column(ID, ForeignKey("projects.project_id"), index=True)
    position: Mapped[int]
    text: Mapped[str] = mapped_column(LINE)
    mark: Mapped[str] = mapped_column(String(16), default="unmarked")  # domain.ContributionMark


class DocumentVersion(Base):
    """One uploaded file as it was. Never updated: the same path again is the next version."""

    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[str] = mapped_column(ID, ForeignKey("projects.project_id"), index=True)
    # The same for every version of one path in a project.
    document_id: Mapped[str] = mapped_column(ID)
    version: Mapped[int]
    path: Mapped[str] = mapped_column(LINE)
    kind: Mapped[str | None] = mapped_column(String(16))  # domain.DocumentKind
    status: Mapped[str] = mapped_column(String(16))  # indexing, used, manifest, excluded, failed
    # A detail of a used file ("text PDF, 9 pages"), or why a file is excluded or failed.
    note: Mapped[str | None] = mapped_column(String(300))
    # Empty for a file that is excluded or could not be read.
    text: Mapped[str] = mapped_column(LONG_TEXT)
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)


class Portfolio(Base):
    """One target role: a posting, its requirements and the plans made for it."""

    __tablename__ = "portfolios"

    portfolio_id: Mapped[str] = mapped_column(ID, primary_key=True, default=lambda: new_id("f"))
    student_id: Mapped[str] = mapped_column(ID, ForeignKey("users.user_id"), index=True)
    role_title: Mapped[str] = mapped_column(LINE)
    posting: Mapped[str] = mapped_column(LONG_TEXT)
    max_projects: Mapped[int]
    max_highlights_per_project: Mapped[int]
    # From the last extraction: the lines it dropped with the reasons, and its run information.
    rejected_requirements: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    extraction_run: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)


class Requirement(Base):
    """The fields of `domain.Requirement`. Its ID is only unique within the portfolio."""

    __tablename__ = "requirements"

    portfolio_id: Mapped[str] = mapped_column(
        ID, ForeignKey("portfolios.portfolio_id"), primary_key=True
    )
    requirement_id: Mapped[str] = mapped_column(ID, primary_key=True)
    position: Mapped[int]
    text: Mapped[str] = mapped_column(LINE)
    priority: Mapped[str] = mapped_column(String(16))
    category: Mapped[str] = mapped_column(String(64))
    shown_by_projects: Mapped[bool]
    posting_quote: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16))
    edited: Mapped[bool]
    looks_like_instruction: Mapped[bool]


class PlanVersion(Base):
    """Every change to a plan: generated, confirmed, edited, locked or revised. Never updated."""

    __tablename__ = "plan_versions"

    portfolio_id: Mapped[str] = mapped_column(
        ID, ForeignKey("portfolios.portfolio_id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    label: Mapped[str] = mapped_column(LINE)  # what changed, in words
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)
    locked_highlight_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Who made the change, and when.
    created_by: Mapped[str] = mapped_column(ID, ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)


class Review(Base):
    """A reviewer asked to read one portfolio's plan."""

    __tablename__ = "reviews"

    review_id: Mapped[str] = mapped_column(ID, primary_key=True, default=lambda: new_id("v"))
    portfolio_id: Mapped[str] = mapped_column(ID, ForeignKey("portfolios.portfolio_id"), index=True)
    reviewer_id: Mapped[str] = mapped_column(ID, ForeignKey("users.user_id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending, ready, changes
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)


class Comment(Base):
    """Written by the reviewer of its review."""

    __tablename__ = "comments"

    comment_id: Mapped[str] = mapped_column(ID, primary_key=True, default=lambda: new_id("m"))
    review_id: Mapped[str] = mapped_column(ID, ForeignKey("reviews.review_id"), index=True)
    # NULL for a comment on the whole plan.
    highlight_id: Mapped[str | None] = mapped_column(ID)
    # The plan version the reviewer was looking at.
    plan_version: Mapped[int]
    text: Mapped[str] = mapped_column(String(400))  # domain.MAX_COMMENT_CHARS
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)


class RevisionProposal(Base):
    """A revision the student has not accepted or rejected yet. Deleted when they do."""

    __tablename__ = "revision_proposals"

    proposal_id: Mapped[str] = mapped_column(ID, primary_key=True, default=lambda: new_id("r"))
    portfolio_id: Mapped[str] = mapped_column(ID, ForeignKey("portfolios.portfolio_id"), index=True)
    # The plan version it was made from. It can only be accepted while that is the latest.
    base_version: Mapped[int]
    revision: Mapped[dict[str, Any]] = mapped_column(JSON)  # domain.Revision
    created_at: Mapped[datetime] = mapped_column(TIME, default=utc_now)
