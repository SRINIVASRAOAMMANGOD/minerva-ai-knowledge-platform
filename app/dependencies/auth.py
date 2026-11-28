"""
app/dependencies/auth.py
Reusable FastAPI authentication and authorization dependencies.
"""
import logging

import jwt
from fastapi import Cookie, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_token
from app.services.guest_service import GUEST_COOKIE_NAME, validate_guest_session
from database.engine import get_db
from database.models import GuestSession, User
from database.repositories import RevokedTokenRepository, UserRepository

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_user_from_token(token: str, db: Session) -> User:
    """Validate an access JWT, check revocation, and load the User."""
    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    jti = payload.get("jti")
    if jti and RevokedTokenRepository(db).is_revoked(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = UserRepository(db).get_by_id(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    access_cookie: str | None = Cookie(default=None, alias="access_token"),
    db: Session = Depends(get_db),
) -> User:
    """Require a valid, non-revoked JWT access token (Bearer header or HttpOnly cookie)."""
    token = credentials.credentials if (credentials and credentials.credentials) else access_cookie
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _resolve_user_from_token(token, db)


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Require the authenticated user to be active."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    return current_user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """
    Identify the user if a Bearer token is supplied; return None if no token is present.
    Invalid/expired tokens still raise 401 so callers don't silently fall back to anonymous.
    """
    if not credentials or not credentials.credentials:
        return None
    user = _resolve_user_from_token(credentials.credentials, db)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    return user


def get_current_guest_session(
    guest_token: str | None = Cookie(default=None, alias=GUEST_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> GuestSession:
    """Require a valid, active, non-expired guest session cookie."""
    session = validate_guest_session(guest_token, db)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired guest session.",
        )
    return session


def get_optional_guest_session(
    guest_token: str | None = Cookie(default=None, alias=GUEST_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> GuestSession | None:
    """Return GuestSession if cookie is present and valid; 401 if cookie is invalid/expired."""
    if guest_token is None:
        return None
    session = validate_guest_session(guest_token, db)
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired guest session.",
        )
    return session


def get_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    access_cookie: str | None = Cookie(default=None, alias="access_token"),
    guest_token: str | None = Cookie(default=None, alias=GUEST_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> tuple[User | None, GuestSession | None]:
    """
    Resolve either an authenticated User (via Bearer JWT or access_token cookie)
    or a GuestSession (via HttpOnly cookie). JWT takes precedence.
    """
    jwt_token = credentials.credentials if (credentials and credentials.credentials) else access_cookie
    if jwt_token:
        user = _resolve_user_from_token(jwt_token, db)
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is inactive.",
            )
        return user, None

    if guest_token is not None:
        guest = validate_guest_session(guest_token, db)
        if not guest:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired guest session.",
            )
        return None, guest

    return None, None


def require_actor(
    actor: tuple[User | None, GuestSession | None] = Depends(get_actor),
) -> tuple[User | None, GuestSession | None]:
    """Require either an authenticated User or a valid GuestSession."""
    user, guest = actor
    if user is None and guest is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication or active guest session required.",
        )
    return actor
