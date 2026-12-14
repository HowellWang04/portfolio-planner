"""How many rows one account may add.

Nothing can be deleted through the API, and every row is kept for the plan versions that cite
it. Without a limit, one signed-in account could fill the disk, or grow a prompt with every
request. The limits are far above what the screens need, so a student only meets one when
something sends requests in a loop. Sizes of a single value (a file, a posting, a comment)
are checked where the value arrives.

Other modules read them as `limits.MAX_...`, so a test can lower one.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

MAX_PROJECTS = 20  # per student
MAX_DOCUMENT_VERSIONS = 100  # per project: uploads and saved statements, every version
MAX_PARTS = 30  # per team project
MAX_PORTFOLIOS = 20  # per student
MAX_REQUIREMENTS = 30  # per portfolio; extraction keeps at most 15
MAX_PLAN_VERSIONS = 200  # per portfolio
MAX_REVIEWS = 20  # per portfolio: a new one each time the student asks another reviewer
MAX_COMMENTS = 100  # per review


def check_room(
    db: Session, table: type[Any], *where: ColumnElement[bool], limit: int, sentence: str
) -> None:
    """Refuse (409) when the owner already has `limit` rows of this table."""
    count = db.scalar(select(func.count()).select_from(table).where(*where))
    if (count or 0) >= limit:
        raise HTTPException(409, sentence)
