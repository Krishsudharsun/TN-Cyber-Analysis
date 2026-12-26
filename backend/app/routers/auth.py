from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..security import (
    audit,
    create_token,
    current_user,
    hash_password,
    require_admin,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])


class Login(BaseModel):
    username: str
    password: str


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["analyst", "admin"]


class UserChange(BaseModel):
    role: Literal["analyst", "admin"] | None = None
    active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


def _public(user: User) -> dict:
    return {"id": user.id, "username": user.username, "role": user.role, "active": user.active}


@router.post("/login")
def login(body: Login, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        audit(db, body.username[:64], "login_failed")
        db.commit()
        raise HTTPException(401, "Wrong username or password")
    audit(db, user.username, "login")
    db.commit()
    return {"token": create_token(user), "user": _public(user)}


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return _public(user)


@router.get("/users")
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    return [_public(u) for u in db.scalars(select(User).order_by(User.username))]


@router.post("/users", status_code=201)
def add_user(
    body: NewUser, admin: User = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    if db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, "That username already exists")
    user = User(username=body.username, password_hash=hash_password(body.password), role=body.role)
    db.add(user)
    audit(db, admin.username, "settings_change", f"Added user {body.username}", new=body.role)
    db.commit()
    return _public(user)


@router.patch("/users/{user_id}")
def change_user(
    user_id: int,
    body: UserChange,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    old = f"role={user.role}, active={user.active}"
    removes_admin = user.role == "admin" and (body.role == "analyst" or body.active is False)
    admins = db.scalar(
        select(func.count()).select_from(User).where(User.role == "admin", User.active)
    )
    if removes_admin and user.active and admins == 1:
        raise HTTPException(409, "At least one active administrator is needed")
    if body.role:
        user.role = body.role
    if body.active is not None:
        user.active = body.active
    if body.password:
        user.password_hash = hash_password(body.password)
    new = f"role={user.role}, active={user.active}" + (", password reset" if body.password else "")
    audit(db, admin.username, "settings_change", f"Changed user {user.username}", old, new)
    db.commit()
    return _public(user)
