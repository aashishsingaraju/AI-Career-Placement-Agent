"""Sign-in: password hashing, JWT tokens and the current-user dependency.

Flow:
  POST /auth/register or /auth/login  ->  {"token": "<JWT>", "user": {...}}
  Every protected request sends       ->  Authorization: Bearer <JWT>
  get_current_user() decodes the token and loads the user from the `users` collection.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings
from .database import get_db

log = logging.getLogger(__name__)

ALGORITHM = "HS256"
_bearer = HTTPBearer(auto_error=False)

if settings.JWT_SECRET:
    _SECRET = settings.JWT_SECRET
else:
    # Dev convenience: a random secret per process. Tokens stop working on restart,
    # so production must set JWT_SECRET.
    _SECRET = secrets.token_urlsafe(48)
    log.warning("JWT_SECRET is not set - using a temporary secret (logins reset on restart). Set it in .env.")


# ----------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    # bcrypt only uses the first 72 bytes; the API caps passwords at 72 characters.
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except ValueError:
        return False


# -------------------------------------------------------------------- tokens
def create_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "iat": now, "exp": now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)}
    return jwt.encode(payload, _SECRET, algorithm=ALGORITHM)


def decode_token(token: str) -> str | None:
    """Return the user id inside a valid token, else None."""
    try:
        return jwt.decode(token, _SECRET, algorithms=[ALGORITHM]).get("sub")
    except jwt.PyJWTError:
        return None


# --------------------------------------------------------------------- users
def public_user(user: dict) -> dict:
    """User fields that are safe to return to the browser / send to n8n."""
    return {"id": user["_id"], "email": user["email"], "name": user.get("name", "")}


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Please sign in again", headers={"WWW-Authenticate": "Bearer"}
    )
    if creds is None or creds.scheme.lower() != "bearer":
        raise unauthorized
    user_id = decode_token(creds.credentials)
    user = get_db().get("users", user_id) if user_id else None
    if not user:
        raise unauthorized
    return user
