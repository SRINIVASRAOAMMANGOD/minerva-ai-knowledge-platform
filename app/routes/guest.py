"""
app/routes/guest.py
Guest session creation, validation, and termination routes.
Uses HttpOnly cookies and never exposes raw session secrets in responses.
"""
import os
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.rate_limit import rate_limit_auth
from app.dependencies.auth import get_current_guest_session
from app.services.cleanup_service import cleanup_guest_session_data
from app.services.guest_service import (
    GUEST_COOKIE_NAME,
    GUEST_COOKIE_SECURE,
    GUEST_SESSION_TTL_MINUTES,
    create_guest_session,
)
from database.engine import get_db
from database.models import GuestSession
from database.schemas import GuestSessionRead, MessageResponse

router = APIRouter(prefix="/guest", tags=["guest"])


@router.post(
    "/session",
    response_model=GuestSessionRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
def start_guest_session(response: Response, db: Session = Depends(get_db)):
    """
    Create a new anonymous guest session and set a secure HttpOnly cookie.
    Always issues a fresh session ID to prevent session fixation.
    """
    session, raw_token = create_guest_session(db)
    samesite = os.getenv("GUEST_COOKIE_SAMESITE", "lax").lower()
    response.set_cookie(
        key=GUEST_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        secure=GUEST_COOKIE_SECURE,
        samesite=samesite,
        max_age=GUEST_SESSION_TTL_MINUTES * 60,
    )
    return session


@router.get("/session", response_model=GuestSessionRead)
def get_guest_session(
    guest_session: GuestSession = Depends(get_current_guest_session),
):
    """Validate and return metadata for the active guest session."""
    return guest_session


@router.delete("/session", response_model=MessageResponse)
def end_guest_session(
    response: Response,
    guest_session: GuestSession = Depends(get_current_guest_session),
    db: Session = Depends(get_db),
):
    """Terminate the current guest session, clean up its data, and clear the cookie."""
    cleanup_guest_session_data(guest_session.id, db)
    response.delete_cookie(key=GUEST_COOKIE_NAME)
    return MessageResponse(message="Guest session terminated.")
