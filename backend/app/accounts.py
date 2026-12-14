"""The demo accounts. All of them are synthetic people (docs/proposal.md, Data).

They are rows of the users table, added when the application starts. `riley` and `morgan` are
the two accounts of the frontend's demo data; `jordan` is a second student, so that access
tests can show that one student cannot reach another's data.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from .models import User

Role = Literal["student", "reviewer"]


class Account(BaseModel):
    """Also the JSON of GET /api/me (`Me` in frontend/src/api/types.ts)."""

    model_config = ConfigDict(frozen=True, from_attributes=True)

    user_id: str
    display_name: str
    role: Role
    title: str


DEMO_ACCOUNTS = (
    Account(user_id="riley", display_name="Riley", role="student", title="demo student"),
    Account(user_id="jordan", display_name="Jordan", role="student", title="demo student"),
    Account(user_id="morgan", display_name="Morgan", role="reviewer", title="TA (demo account)"),
)


def add_demo_accounts(db: Session) -> None:
    """Add the accounts that are not there yet. The caller commits."""
    for account in DEMO_ACCOUNTS:
        if db.get(User, account.user_id) is None:
            db.add(User(**account.model_dump()))


def find_account(db: Session, user_id: str) -> Account | None:
    user = db.get(User, user_id)
    return None if user is None else Account.model_validate(user)
