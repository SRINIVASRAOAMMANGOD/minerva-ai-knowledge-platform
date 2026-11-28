"""
app/services/auth_service.py
Business logic for user registration, login, JWT rotation, logout, and profile updates.
"""
import logging
from datetime import datetime, timezone

import jwt
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from database.models import User
from database.repositories import (
    RefreshTokenRepository,
    RevokedTokenRepository,
    UserRepository,
)
from database.schemas import RegisterRequest, TokenResponse, UserRead, UserUpdate

logger = logging.getLogger(__name__)


def _issue_token_pair(user: User, db: Session) -> TokenResponse:
    """Issue a new access + refresh token pair and persist the refresh token jti."""
    access_token, _, _ = create_access_token(user.id)
    refresh_token, refresh_jti, refresh_exp = create_refresh_token(user.id)
    RefreshTokenRepository(db).create(jti=refresh_jti, user_id=user.id, expires_at=refresh_exp)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        user=UserRead.model_validate(user),
    )


def register_user(payload: RegisterRequest, db: Session) -> TokenResponse:
    """Register a new user with Argon2 password hashing and return tokens."""
    user_repo = UserRepository(db)
    if user_repo.get_by_email(payload.email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    pw_hash = hash_password(payload.password)
    user = user_repo.create(
        email=payload.email,
        is_guest=False,
        password_hash=pw_hash,
        full_name=payload.full_name,
    )
    return _issue_token_pair(user, db)


def login_user(email: str, password: str, db: Session) -> TokenResponse:
    """Authenticate an existing user by email and password."""
    user = UserRepository(db).get_by_email(email)
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    return _issue_token_pair(user, db)


def refresh_tokens(refresh_token: str, db: Session) -> TokenResponse:
    """
    Validate a refresh token, rotate it (revoke old + issue new),
    and revoke all user refresh tokens if reuse of a revoked token is detected.
    """
    try:
        payload = decode_token(refresh_token, expected_type="refresh")
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
        ) from exc

    jti = payload["jti"]
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        ) from exc

    rt_repo = RefreshTokenRepository(db)
    stored = rt_repo.get_by_jti(jti)
    if not stored:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is not recognized.",
        )

    if stored.revoked_at is not None:
        # Reuse detected: revoke all active refresh tokens for this user
        logger.warning("Refresh token reuse detected for user_id=%d; revoking all tokens.", user_id)
        rt_repo.revoke_all_for_user(user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has already been revoked.",
        )

    expires_at = stored.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired.",
        )

    user = UserRepository(db).get_by_id(user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is unavailable.",
        )

    # Rotate: issue new pair and mark old refresh token as revoked & replaced
    new_access, _, _ = create_access_token(user.id)
    new_refresh, new_jti, new_exp = create_refresh_token(user.id)
    rt_repo.revoke(jti, replaced_by_jti=new_jti)
    rt_repo.create(jti=new_jti, user_id=user.id, expires_at=new_exp)

    return TokenResponse(
        access_token=new_access,
        refresh_token=new_refresh,
        token_type="bearer",
        user=UserRead.model_validate(user),
    )


def logout_user(
    db: Session,
    *,
    access_token: str | None = None,
    refresh_token: str | None = None,
) -> None:
    """Revoke the provided access token and/or refresh token."""
    if access_token:
        try:
            payload = decode_token(access_token, expected_type="access")
            exp_dt = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
            RevokedTokenRepository(db).revoke(
                jti=payload["jti"], expires_at=exp_dt, token_type="access"
            )
        except jwt.InvalidTokenError:
            pass

    if refresh_token:
        try:
            payload = decode_token(refresh_token, expected_type="refresh")
            RefreshTokenRepository(db).revoke(payload["jti"])
        except jwt.InvalidTokenError:
            pass


def update_user_profile(user: User, payload: UserUpdate, db: Session) -> User:
    """Update the authenticated user's profile fields."""
    user_repo = UserRepository(db)

    if payload.email is not None and payload.email != user.email:
        existing = user_repo.get_by_email(payload.email)
        if existing and existing.id != user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

    pw_hash = hash_password(payload.password) if payload.password is not None else None
    updated = user_repo.update(
        user.id,
        email=payload.email,
        full_name=payload.full_name,
        password_hash=pw_hash,
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return updated
