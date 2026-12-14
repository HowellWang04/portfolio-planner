"""The application: session cookie, sign-in and the routes under /api."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.sessions import SessionMiddleware

from .accounts import Account, add_demo_accounts, find_account
from .auth import current_user
from .db import Base, get_db, make_engine
from .index import ChromaIndex, PassageStore, collection_name
from .indexing import Indexer
from .portfolios import router as portfolios_router
from .projects import router as projects_router
from .reviews import router as reviews_router
from .revisions import router as revisions_router
from .settings import AppSettings, load_settings

# The cookie is signed, not stored, so it cannot be withdrawn before it expires.
SESSION_SECONDS = 8 * 60 * 60

router = APIRouter(prefix="/api")


class LoginBody(BaseModel):
    user_id: str = Field(max_length=64)
    password: str = Field(max_length=200)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/login")
def login(body: LoginBody, request: Request, db: Annotated[Session, Depends(get_db)]) -> Account:
    settings: AppSettings = request.app.state.settings
    account = find_account(db, body.user_id)
    password_ok = hmac.compare_digest(
        body.password.encode("utf-8"), settings.demo_password.encode("utf-8")
    )
    if account is None or not password_ok:
        # One sentence for both, so the answer does not say which accounts exist.
        raise HTTPException(401, "Wrong account or password.")
    request.session.clear()
    request.session["user_id"] = account.user_id
    return account


@router.post("/logout", status_code=204)
def logout(request: Request) -> None:
    request.session.clear()


@router.get("/me")
def me(user: Annotated[Account, Depends(current_user)]) -> Account:
    return user


router.include_router(projects_router)
router.include_router(portfolios_router)
router.include_router(reviews_router)
router.include_router(revisions_router)


def create_app(settings: AppSettings | None = None, index: PassageStore | None = None) -> FastAPI:
    """`index` replaces Chroma, for tests that run without it."""
    if settings is None:
        settings = load_settings()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)  # every table of models.py that is not there yet
    sessions = sessionmaker(engine)
    with sessions.begin() as db:
        add_demo_accounts(db)
    if index is None:
        name = collection_name(settings.ai)
        index = ChromaIndex(settings.chroma_host, settings.chroma_port, name)

    app = FastAPI(title="Portfolio Planner")
    app.state.settings = settings
    app.state.sessions = sessions
    app.state.index = index
    app.state.indexer = Indexer(sessions, index, settings.ai)
    app.state.ai = None  # the AIService, made on first use (portfolios.py)
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie="session",
        max_age=SESSION_SECONDS,
        same_site="lax",
        https_only=settings.cookie_secure,
    )
    app.include_router(router)
    return app
