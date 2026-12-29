"""Authentication routes: login, guest session, and user registration."""

from __future__ import annotations

import re
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.rate_limit import auth_limiter, enforce_rate_limit
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/sessions", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_COMMON_WEAK_PASSWORDS = frozenset(
    {"password", "password123", "12345678", "123456789", "qwerty123", "letmein123", "admin123", "tracepilot"}
)


def _validate_password_strength(pw: str) -> str | None:
    if len(pw) < 8:
        return "Password must be at least 8 characters long."
    if pw.strip().lower() in _COMMON_WEAK_PASSWORDS:
        return "Password is too common. Choose a stronger password."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must include at least one letter and one number."
    return None


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field(default="guest", pattern="^(guest|login)$")
    login: Optional[str] = Field(default=None, max_length=120)
    password: Optional[str] = Field(default=None, max_length=128)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class SessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: str
    login: str
    role: str
    sample_only: bool


@router.post("/register", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, auth_limiter, key_suffix="register")
    req_id = getattr(request.state, "request_id", "unknown")
    if get_settings().upload_mode == "sample_only":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "REGISTRATION_DISABLED",
                "message": "Account registration is disabled in public demo mode. Use the guest demo session.",
                "request_id": req_id,
            },
        )
    normalized_login = payload.login.strip().lower()
    if not _EMAIL_RE.match(normalized_login):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error_code": "INVALID_EMAIL",
                "message": "Enter a valid email address.",
                "request_id": req_id,
            },
        )
    pw_err = _validate_password_strength(payload.password)
    if pw_err is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error_code": "WEAK_PASSWORD",
                "message": pw_err,
                "request_id": req_id,
            },
        )
    existing = db.scalar(select(User).where(User.login == normalized_login))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "ACCOUNT_EXISTS",
                "message": "An account with this email already exists.",
                "request_id": req_id,
            },
        )

    user = User(
        id=f"user-{secrets.token_hex(8)}",
        login=normalized_login,
        password_hash=hash_password(payload.password),
        role="user",
    )
    db.add(user)
    db.commit()
    token, expires_in = create_access_token(user.id, user.login, user.role)
    return SessionResponse(
        access_token=token,
        expires_in=expires_in,
        user_id=user.id,
        login=user.login,
        role=user.role,
        sample_only=False,
    )


@router.post("", response_model=SessionResponse)
def create_session(payload: SessionRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, auth_limiter, key_suffix=payload.mode)
    req_id = getattr(request.state, "request_id", "unknown")

    if payload.mode == "guest":
        guest_id = f"guest-{secrets.token_hex(8)}"
        guest_login = f"guest-{secrets.token_hex(4)}@sample.tracepilot"
        user = User(
            id=guest_id,
            login=guest_login,
            password_hash=hash_password(secrets.token_urlsafe(24)),
            role="guest",
        )
        db.add(user)
        db.commit()
        token, expires_in = create_access_token(user.id, user.login, user.role)
        return SessionResponse(
            access_token=token,
            expires_in=expires_in,
            user_id=user.id,
            login=user.login,
            role=user.role,
            sample_only=True,
        )

    if get_settings().upload_mode == "sample_only":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error_code": "DEMO_GUEST_ONLY",
                "message": "Password sign-in is disabled in public demo mode. Continue as a guest demo session.",
                "request_id": req_id,
            },
        )
    if not payload.login or not payload.password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error_code": "MISSING_CREDENTIALS",
                "message": "Both login and password are required to sign in.",
                "request_id": req_id,
            },
        )

    normalized_login = payload.login.strip().lower()
    user = db.scalar(select(User).where(User.login == normalized_login))
    if user is None or user.role == "guest" or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "INVALID_CREDENTIALS",
                "message": "Invalid email or password.",
                "request_id": req_id,
            },
        )

    token, expires_in = create_access_token(user.id, user.login, user.role)
    return SessionResponse(
        access_token=token,
        expires_in=expires_in,
        user_id=user.id,
        login=user.login,
        role=user.role,
        sample_only=False,
    )
