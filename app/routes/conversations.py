"""
app/routes/conversations.py
Conversation and message management routes.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.dependencies.auth import require_actor
from database.engine import get_db
from database.models import Conversation, GuestSession, User
from database.repositories import ConversationRepository, MessageRepository
from database.schemas import (
    ConversationCreate,
    ConversationRead,
    MessageCreate,
    MessageRead,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/conversations", tags=["conversations"])


def _get_owned_conversation(
    conv_id: int,
    actor: tuple[User | None, GuestSession | None],
    db: Session,
) -> Conversation:
    user, guest = actor
    conv = ConversationRepository(db).get_by_id(conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if user is not None:
        if conv.owner_id != user.id or conv.guest_session_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return conv
    if guest is not None:
        if conv.guest_session_id != guest.id or conv.owner_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return conv
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    user, guest = actor
    return ConversationRepository(db).create(
        title=payload.title,
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
    )


@router.get("/{conv_id}", response_model=ConversationRead)
def get_conversation(
    conv_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    return _get_owned_conversation(conv_id, actor, db)


@router.delete("/{conv_id}", status_code=204)
def delete_conversation(
    conv_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    ConversationRepository(db).delete(conv_id)


@router.get("/{conv_id}/messages", response_model=list[MessageRead])
def list_messages(
    conv_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    return MessageRepository(db).list_by_conversation(conv_id)


@router.post("/{conv_id}/messages", response_model=MessageRead, status_code=201)
def add_message(
    conv_id: int,
    payload: MessageCreate,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    return MessageRepository(db).create(conv_id, payload.role, payload.content)
