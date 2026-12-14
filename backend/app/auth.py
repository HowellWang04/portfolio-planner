"""Who is asking. Endpoints depend on one of these and never read a user ID from the request.

The session cookie holds only the user ID. The role is looked up again on every request.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .accounts import Account, find_account
from .db import get_db


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> Account:
    user_id = request.session.get("user_id")
    account = find_account(db, user_id) if isinstance(user_id, str) else None
    if account is None:
        raise HTTPException(401, "Sign in to continue.")
    return account


def current_student(user: Annotated[Account, Depends(current_user)]) -> Account:
    if user.role != "student":
        raise HTTPException(403, "Only the student can open this.")
    return user


def current_reviewer(user: Annotated[Account, Depends(current_user)]) -> Account:
    if user.role != "reviewer":
        raise HTTPException(403, "Only a reviewer can open this.")
    return user
