"""The database connection: one engine for the application, one session for each request.

The tables are in `models.py`. They are created when the application starts; there are no
migrations, so a changed column needs the table (or the MySQL volume) to be made again.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


def make_engine(url: URL | str) -> Engine:
    # MySQL closes a connection that has been idle for 8 hours. The ping replaces a dead one.
    return create_engine(url, pool_pre_ping=True)


def get_db(request: Request) -> Iterator[Session]:
    """A session that ends with the request. An endpoint commits what it wants to keep."""
    with request.app.state.sessions() as session:
        yield session
