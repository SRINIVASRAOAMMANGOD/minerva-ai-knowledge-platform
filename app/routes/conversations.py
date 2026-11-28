"""
app/routes/conversations.py
Conversation and message management routes.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database.engine import get_db
from database.repositories import ConversationRepository, MessageRepository
from database.schemas import (
    ConversationCreate,
    ConversationRead,
    MessageCreate,
    MessageRead,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    db: Session = Depends(get_db),
):
    return ConversationRepository(db).create(
        title=payload.title, owner_id=payload.owner_id
    )


@router.get("/{conv_id}", response_model=ConversationRead)
def get_conversation(conv_id: int, db: Session = Depends(get_db)):
    conv = ConversationRepository(db).get_by_id(conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


@router.delete("/{conv_id}", status_code=204)
def delete_conversation(conv_id: int, db: Session = Depends(get_db)):
    deleted = ConversationRepository(db).delete(conv_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found.")


@router.get("/{conv_id}/messages", response_model=list[MessageRead])
def list_messages(conv_id: int, db: Session = Depends(get_db)):
    conv = ConversationRepository(db).get_by_id(conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return MessageRepository(db).list_by_conversation(conv_id)


@router.post("/{conv_id}/messages", response_model=MessageRead, status_code=201)
def add_message(conv_id: int, payload: MessageCreate, db: Session = Depends(get_db)):
    conv = ConversationRepository(db).get_by_id(conv_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return MessageRepository(db).create(conv_id, payload.role, payload.content)
