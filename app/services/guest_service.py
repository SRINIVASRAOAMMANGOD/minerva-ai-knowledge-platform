"""
app/services/guest_service.py
Cryptographically secure guest session creation, validation, and cookie helpers.
Never logs or returns raw session secrets.
"""
import hashlib
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from database.models import GuestSession
from database.repositories import GuestSessionRepository

logger = logging.getLogger(__name__)

GUEST_COOKIE_NAME: str = os.getenv("GUEST_COOKIE_NAME", "guest_session_id")
_LEGACY_HOURS = os.getenv("GUEST_SESSION_EXPIRE_HOURS")
GUEST_SESSION_TTL_MINUTES: int = int(
    os.getenv("GUEST_SESSION_TTL_MINUTES")
    or (str(int(_LEGACY_HOURS) * 60) if _LEGACY_HOURS else "30")
)
GUEST_COOKIE_SECURE: bool = os.getenv("GUEST_COOKIE_SECURE", "false").lower() == "true"
GUEST_UPLOAD_ROOT: Path = Path("data") / "guest_uploads"

_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")


def hash_session_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a guest session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_valid_token_format(raw_token: str | None) -> bool:
    """Validate that a guest session token has expected URL-safe length and characters."""
    if not raw_token:
        return False
    return bool(_TOKEN_RE.match(raw_token))


def create_guest_session(db: Session) -> tuple[GuestSession, str]:
    """
    Create a new guest session with a fresh 256-bit cryptographic token.
    Always generates a brand-new token to prevent session fixation.
    Returns (GuestSession, raw_token).
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=GUEST_SESSION_TTL_MINUTES)
    session = GuestSessionRepository(db).create(token_hash=token_hash, expires_at=expires_at)
    return session, raw_token


def validate_guest_session(raw_token: str | None, db: Session) -> GuestSession | None:
    """Validate a raw guest session token; return active non-expired GuestSession or None."""
    if not is_valid_token_format(raw_token):
        return None
    token_hash = hash_session_token(raw_token)  # type: ignore[arg-type]
    session = GuestSessionRepository(db).get_by_token_hash(token_hash)
    if not session or not session.is_active:
        return None

    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        return None

    return session


def invalidate_guest_session(raw_token: str | None, db: Session) -> bool:
    """
    Immediately expire and deactivate an existing guest session token so it
    can no longer be used on any endpoint, even before physical cleanup runs.
    Returns True if a session was invalidated.
    """
    if not is_valid_token_format(raw_token):
        return False
    token_hash = hash_session_token(raw_token)  # type: ignore[arg-type]
    session = GuestSessionRepository(db).get_by_token_hash(token_hash)
    if not session:
        return False
    now = datetime.now(timezone.utc)
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if session.is_active or expires_at > now:
        session.is_active = False
        session.expires_at = now
        db.commit()
        return True
    return False


def get_guest_upload_dir(guest_session_id: int) -> Path:
    """Return the isolated temporary upload directory for a guest session."""
    return GUEST_UPLOAD_ROOT / str(guest_session_id)
