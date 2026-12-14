"""Application settings, read from environment variables.

The secrets have no default in code, so the application cannot start with a value that is
in the repository. `.env.template` lists the names.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import URL

from portfolio_ai.config import Settings, load_env_file

# The session cookie is only as hard to forge as this key is to guess.
MIN_SECRET_LENGTH = 32

# The MySQL user and database have one name, also in the Compose files.
MYSQL_NAME = "portfolio"


@dataclass(frozen=True)
class AppSettings:
    session_secret: str
    demo_password: str
    # A URL object does not show its password when it is printed.
    database_url: URL | str
    # The model provider and the embedding model (portfolio_ai/config.py).
    ai: Settings
    # Where Chroma is. It is asked on first use, so the application starts without it.
    chroma_host: str
    chroma_port: int = 8000
    # False only for local development over plain http, where a Secure cookie is never sent back.
    cookie_secure: bool = True

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> AppSettings:
        values = os.environ if env is None else env
        session_secret = values.get("SESSION_SECRET", "").strip()
        demo_password = values.get("DEMO_PASSWORD", "").strip()
        if len(session_secret) < MIN_SECRET_LENGTH:
            raise RuntimeError(
                f"Set SESSION_SECRET to at least {MIN_SECRET_LENGTH} random characters "
                "(see backend/.env.template)."
            )
        if not demo_password:
            raise RuntimeError("Set DEMO_PASSWORD (see backend/.env.template).")
        secure = values.get("SESSION_COOKIE_SECURE", "").strip().lower()
        if secure not in ("", "true", "false"):
            raise RuntimeError("SESSION_COOKIE_SECURE must be true or false.")
        chroma_host = values.get("CHROMA_HOST", "").strip()
        chroma_port = values.get("CHROMA_PORT", "").strip() or "8000"
        if not chroma_host:
            raise RuntimeError("Set CHROMA_HOST (see backend/.env.template).")
        if not chroma_port.isdecimal():
            raise RuntimeError("CHROMA_PORT must be a number.")
        return cls(
            session_secret,
            demo_password,
            _mysql_url(values),
            ai=Settings.from_env(values),
            chroma_host=chroma_host,
            chroma_port=int(chroma_port),
            cookie_secure=secure != "false",
        )


def load_settings() -> AppSettings:
    """The settings of the backend and of the worker: the environment, then `.env` here."""
    env_file = Path(".env")
    if env_file.is_file():  # as the command line demo does; the real environment wins
        load_env_file(env_file)
    return AppSettings.from_env()


def _mysql_url(values: Mapping[str, str]) -> URL:
    host = values.get("MYSQL_HOST", "").strip()
    password = values.get("MYSQL_PASSWORD", "").strip()
    port = values.get("MYSQL_PORT", "").strip() or "3306"
    if not host or not password:
        raise RuntimeError("Set MYSQL_HOST and MYSQL_PASSWORD (see backend/.env.template).")
    if not port.isdecimal():
        raise RuntimeError("MYSQL_PORT must be a number.")
    return URL.create(
        "mysql+pymysql",
        username=MYSQL_NAME,
        password=password,
        host=host,
        port=int(port),
        database=MYSQL_NAME,
    )
