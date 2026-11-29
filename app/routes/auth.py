"""
app/routes/auth.py
Authentication and user profile routes.
Supports both Bearer JWT headers/JSON bodies and HttpOnly cookies for browser clients.
"""
import os

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.rate_limit import rate_limit_auth
from app.core.security import ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS
from app.dependencies.auth import get_current_active_user
from app.services.guest_service import GUEST_COOKIE_NAME
from app.services.auth_service import (
    login_user,
    logout_user,
    refresh_tokens,
    register_user,
    update_user_profile,
)
from database.engine import get_db
from database.models import User
from database.schemas import (
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserRead,
    UserUpdate,
)

router = APIRouter(prefix="/auth", tags=["auth"])
_optional_bearer = HTTPBearer(auto_error=False)
_COOKIE_SECURE = os.getenv("AUTH_COOKIE_SECURE", os.getenv("GUEST_COOKIE_SECURE", "false")).lower() == "true"
_COOKIE_SAMESITE = os.getenv("AUTH_COOKIE_SAMESITE", "lax").lower()


def _set_auth_cookies(response: Response, tokens: TokenResponse) -> None:
    response.set_cookie(
        key="access_token",
        value=tokens.access_token,
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite=_COOKIE_SAMESITE,
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    response.set_cookie(
        key="refresh_token",
        value=tokens.refresh_token,
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite=_COOKIE_SAMESITE,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key="access_token")
    response.delete_cookie(key="refresh_token")


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    """Register a new user account and return access + refresh tokens."""
    tokens = register_user(payload, db)
    _set_auth_cookies(response, tokens)
    response.delete_cookie(key=GUEST_COOKIE_NAME)
    return tokens


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(rate_limit_auth)])
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    """Authenticate with email and password."""
    tokens = login_user(payload.email, payload.password, db)
    _set_auth_cookies(response, tokens)
    response.delete_cookie(key=GUEST_COOKIE_NAME)
    return tokens


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(rate_limit_auth)])
def refresh(
    response: Response,
    payload: RefreshRequest | None = None,
    refresh_cookie: str | None = Cookie(default=None, alias="refresh_token"),
    db: Session = Depends(get_db),
):
    """Rotate a valid refresh token (from body or HttpOnly cookie) and return a fresh token pair."""
    token_value = payload.refresh_token if payload else refresh_cookie
    if not token_value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required.",
        )
    tokens = refresh_tokens(token_value, db)
    _set_auth_cookies(response, tokens)
    return tokens


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    payload: LogoutRequest | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    access_cookie: str | None = Cookie(default=None, alias="access_token"),
    refresh_cookie: str | None = Cookie(default=None, alias="refresh_token"),
    db: Session = Depends(get_db),
):
    """Revoke the current access token and/or refresh token and clear auth cookies."""
    access_tok = credentials.credentials if credentials else access_cookie
    refresh_tok = (payload.refresh_token if payload and payload.refresh_token else refresh_cookie)
    logout_user(db, access_token=access_tok, refresh_token=refresh_tok)
    _clear_auth_cookies(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserRead)
def get_me(current_user: User = Depends(get_current_active_user)):
    """Return the authenticated user's profile."""
    return current_user


@router.patch("/me", response_model=UserRead)
def patch_me(
    payload: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Update the authenticated user's profile."""
    return update_user_profile(current_user, payload, db)
