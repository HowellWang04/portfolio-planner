"""The tables, and the settings that find the database.

These run on SQLite, in a file of the test's own folder. With TEST_DATABASE_URL set (CI sets it
to a MySQL service), the tests of the tables run there instead, because the column types
differ: MySQL's TEXT is too small for a document, and its DATETIME drops fractions of a second.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_app_auth import DATABASE, PASSWORD, SETTINGS

from app import models
from app.accounts import DEMO_ACCOUNTS, add_demo_accounts
from app.db import Base, make_engine
from app.main import create_app
from app.settings import AppSettings
from portfolio_ai.domain import MAX_DOCUMENT_CHARS, PortfolioPlan
from portfolio_ai.service import AIService, plan_json

TABLES = {
    "users",
    "projects",
    "contributions",
    "document_versions",
    "portfolios",
    "requirements",
    "plan_versions",
    "reviews",
    "comments",
    "revision_proposals",
}


@pytest.fixture
def engine() -> Iterator[Engine]:
    engine = make_engine(os.environ.get("TEST_DATABASE_URL", DATABASE))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        add_demo_accounts(session)
        session.commit()
        yield session


def add_project(db: Session, student_id: str = "riley") -> models.Project:
    project = models.Project(
        student_id=student_id, name="Course Planner API", context="course", is_team=True,
        team_size=3,
    )
    db.add(project)
    db.flush()
    return project


def add_portfolio(db: Session) -> models.Portfolio:
    portfolio = models.Portfolio(
        student_id="riley", role_title="Backend intern", posting="Python and SQL.",
        max_projects=3, max_highlights_per_project=3,
    )
    db.add(portfolio)
    db.flush()
    return portfolio


def test_every_table_is_created(engine: Engine):
    assert set(inspect(engine).get_table_names()) == TABLES


def test_a_project_gets_an_id_that_can_go_into_a_citation(db: Session):
    project = add_project(db)
    db.commit()
    assert project.project_id.startswith("p-")
    assert project.statement is None
    assert project.created_at is not None
    # The pipeline's own type accepts it as it is.
    from portfolio_ai.domain import Project

    Project(
        project_id=project.project_id, student_id=project.student_id, name=project.name,
        is_team=project.is_team, team_size=project.team_size,
    )


def test_a_document_of_the_largest_size_comes_back_unchanged(db: Session):
    project = add_project(db)
    line = "Réduit le temps de 40 %. 学生 🙂\n"  # 2, 3 and 4 bytes per character in UTF-8
    text = (line * MAX_DOCUMENT_CHARS)[:MAX_DOCUMENT_CHARS]
    db.add(
        models.DocumentVersion(
            project_id=project.project_id, document_id="d-1", version=1, path="README.md",
            kind="readme", status="used", text=text,
        )
    )
    db.commit()
    db.expire_all()
    stored = db.scalars(select(models.DocumentVersion)).one()
    assert len(text) == MAX_DOCUMENT_CHARS
    assert stored.text == text


def test_a_document_version_cannot_be_stored_twice(db: Session):
    project = add_project(db)
    for _ in range(2):
        db.add(
            models.DocumentVersion(
                project_id=project.project_id, document_id="d-1", version=1, path="README.md",
                kind="readme", status="used", text="x",
            )
        )
    with pytest.raises(IntegrityError):
        db.commit()


def test_a_plan_is_stored_whole_and_loads_as_the_pipeline_type(db: Session, riley, limits):
    from conftest import make_requirement

    requirements = [make_requirement("R1", "Python"), make_requirement("R2", "SQL")]
    ai = AIService.from_settings(_mock_settings())
    plan = ai.create_plan(
        student_id="riley", projects=riley.projects, requirements=requirements, limits=limits
    )
    portfolio = add_portfolio(db)
    locked = [plan.highlights[0].highlight_id] if plan.highlights else []
    db.add(
        models.PlanVersion(
            portfolio_id=portfolio.portfolio_id, version=1, label="Generated",
            plan=plan_json(plan), locked_highlight_ids=locked, created_by="riley",
        )
    )
    db.commit()
    db.expire_all()
    stored = db.get(models.PlanVersion, (portfolio.portfolio_id, 1))
    assert stored is not None
    assert PortfolioPlan.model_validate(stored.plan) == plan
    assert stored.locked_highlight_ids == locked


def test_two_plans_cannot_get_the_same_version_number(db: Session):
    portfolio = add_portfolio(db)
    for _ in range(2):
        db.add(
            models.PlanVersion(
                portfolio_id=portfolio.portfolio_id, version=1, label="Generated", plan={},
                created_by="riley",
            )
        )
    with pytest.raises(IntegrityError):
        db.commit()


def test_requirement_ids_repeat_between_portfolios_but_not_within_one(db: Session):
    def requirement(portfolio: models.Portfolio) -> models.Requirement:
        return models.Requirement(
            portfolio_id=portfolio.portfolio_id, requirement_id="R1", position=1, text="Python",
            priority="required", category="language", shown_by_projects=True, posting_quote="",
            status="unconfirmed", edited=False, looks_like_instruction=False,
        )

    first, second = add_portfolio(db), add_portfolio(db)
    db.add_all([requirement(first), requirement(second)])
    db.commit()
    db.add(requirement(first))
    with pytest.raises(IntegrityError):
        db.commit()


def test_comments_keep_the_order_they_were_written_in(db: Session):
    portfolio = add_portfolio(db)
    review = models.Review(portfolio_id=portfolio.portfolio_id, reviewer_id="morgan")
    db.add(review)
    db.flush()
    for text, highlight_id in (("first", "H1"), ("second", None), ("third", "H2")):
        db.add(
            models.Comment(
                review_id=review.review_id, highlight_id=highlight_id, plan_version=1, text=text
            )
        )
        db.commit()
    db.expire_all()
    assert review.status == "pending"
    comments = db.scalars(select(models.Comment).order_by(models.Comment.created_at)).all()
    assert [c.text for c in comments] == ["first", "second", "third"]
    assert [c.highlight_id for c in comments] == ["H1", None, "H2"]


def test_a_row_needs_an_owner_that_exists(db: Session):
    if db.get_bind().dialect.name == "sqlite":
        pytest.skip("SQLite does not check foreign keys unless it is asked to")
    with pytest.raises(IntegrityError):
        add_project(db, student_id="nobody")


# ---------------------------------------------------------------- the application


def test_the_demo_accounts_are_added_once(engine: Engine):
    with Session(engine) as db:
        for _ in range(2):
            add_demo_accounts(db)
            db.commit()
        users = db.scalars(select(models.User)).all()
    assert {u.user_id: u.role for u in users} == {a.user_id: a.role for a in DEMO_ACCOUNTS}


def test_starting_twice_keeps_what_is_stored():
    client = TestClient(create_app(SETTINGS))
    assert client.post("/api/login", json={"user_id": "riley", "password": PASSWORD}).is_success
    with client.app.state.sessions.begin() as db:  # type: ignore[attr-defined]
        add_project(db)

    again = create_app(SETTINGS)
    with again.state.sessions() as db:
        assert len(db.scalars(select(models.Project)).all()) == 1
        assert len(db.scalars(select(models.User)).all()) == len(DEMO_ACCOUNTS)


# ---------------------------------------------------------------- settings


ENV = {"SESSION_SECRET": "k" * 32, "DEMO_PASSWORD": "pw", "CHROMA_HOST": "chroma.example"}


def test_the_database_address_comes_from_the_environment():
    url = make_url(
        AppSettings.from_env({**ENV, "MYSQL_HOST": "db.example", "MYSQL_PASSWORD": "p@ss/w:rd"})
        .database_url
    )
    assert (url.drivername, url.host, url.port) == ("mysql+pymysql", "db.example", 3306)
    assert (url.username, url.database) == ("portfolio", "portfolio")
    assert url.password == "p@ss/w:rd"  # not cut at the @, the / or the :
    assert "p@ss" not in str(url)  # printing or logging it does not show the password

    other = AppSettings.from_env(
        {**ENV, "MYSQL_HOST": "127.0.0.1", "MYSQL_PASSWORD": "x", "MYSQL_PORT": "3307"}
    )
    assert make_url(other.database_url).port == 3307


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"MYSQL_HOST": ""}, "MYSQL_HOST"),
        ({"MYSQL_PASSWORD": ""}, "MYSQL_PASSWORD"),
        ({"MYSQL_PORT": "3306; DROP"}, "MYSQL_PORT"),
    ],
)
def test_the_application_does_not_start_without_a_database(changes: dict[str, str], message: str):
    env = {**ENV, "MYSQL_HOST": "db.example", "MYSQL_PASSWORD": "x", **changes}
    with pytest.raises(RuntimeError, match=message):
        AppSettings.from_env(env)


def _mock_settings():
    from portfolio_ai.config import Settings

    return Settings.from_env({"MODEL_PROVIDER": "mock"})
