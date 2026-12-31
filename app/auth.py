from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

COOKIE_NAME = "financeiro_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 180_000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hash_password(password, salt)
    return hmac.compare_digest(candidate, stored)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def session_expiry() -> str:
    return (utcnow() + timedelta(days=SESSION_DAYS)).isoformat()


def secret_key() -> str:
    return os.environ.get("SECRET_KEY", "dev-secret-change-me")
