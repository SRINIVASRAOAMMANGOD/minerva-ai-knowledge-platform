"""
app/core/security.py
Argon2 password hashing and JWT access/refresh token utilities.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_password_hasher = PasswordHasher()

JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))


def get_jwt_secret() -> str:
    """Read JWT_SECRET_KEY from environment; raise if missing."""
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if not secret:
        raise RuntimeError("JWT_SECRET_KEY environment variable is not set.")
    return secret


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str | None) -> bool:
    """Verify a plaintext password against an Argon2 hash."""
    if not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _build_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    jti: str | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT and return (encoded_jwt, jti, expires_at)."""
    now = datetime.now(timezone.utc)
    expire = now + expires_delta
    token_jti = jti or str(uuid.uuid4())
    payload = {
        "sub": subject,
        "type": token_type,
        "jti": token_jti,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    encoded = jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)
    return encoded, token_jti, expire


def create_access_token(user_id: int, expires_minutes: int | None = None) -> tuple[str, str, datetime]:
    """Create a short-lived JWT access token."""
    minutes = expires_minutes if expires_minutes is not None else ACCESS_TOKEN_EXPIRE_MINUTES
    return _build_token(
        subject=str(user_id),
        token_type="access",
        expires_delta=timedelta(minutes=minutes),
    )


def create_refresh_token(user_id: int, expires_days: int | None = None) -> tuple[str, str, datetime]:
    """Create a JWT refresh token with a unique jti for rotation."""
    days = expires_days if expires_days is not None else REFRESH_TOKEN_EXPIRE_DAYS
    return _build_token(
        subject=str(user_id),
        token_type="refresh",
        expires_delta=timedelta(days=days),
    )


def decode_token(token: str, expected_type: str | None = None) -> dict:
    """
    Decode and validate a JWT signature, expiration, and required claims.
    Raises jwt.InvalidTokenError (or subclass) on failure.
    """
    payload = jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=[JWT_ALGORITHM],
        options={"require": ["sub", "type", "jti", "exp", "iat"]},
    )
    if expected_type and payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"Expected token type '{expected_type}'.")
    return payload
