"""
app/routes/conversations.py
Conversation, message history, and conversation-document association routes.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.models_config import get_default_model_id, validate_model_selection
from app.dependencies.auth import require_actor
from database.engine import get_db
from database.models import Conversation, Document, GuestSession, User
from database.repositories import (
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
)
from database.schemas import (
    ConversationCreate,
    ConversationRead,
    ConversationUpdate,
    DocumentRead,
    MessageCreate,
    MessageRead,
    PaginatedConversations,
    PaginatedMessages,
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


def _get_owned_document(
    doc_id: int,
    actor: tuple[User | None, GuestSession | None],
    db: Session,
) -> Document:
    user, guest = actor
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if user is not None:
        if doc.owner_id != user.id or doc.guest_session_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return doc
    if guest is not None:
        if doc.guest_session_id != guest.id or doc.owner_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return doc
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")


@router.get("", response_model=PaginatedConversations)
def list_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """List conversations belonging to the current user or guest, sorted by recent activity."""
    user, guest = actor
    repo = ConversationRepository(db)
    if user is not None:
        items = repo.list_by_owner(user.id, limit=limit, offset=offset)
        total = repo.count_by_owner(user.id)
    else:
        items = repo.list_by_guest_session(guest.id, limit=limit, offset=offset)  # type: ignore[union-attr]
        total = repo.count_by_guest_session(guest.id)  # type: ignore[union-attr]
    return PaginatedConversations(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    user, guest = actor
    is_guest = user is None
    chosen_model = (
        validate_model_selection(payload.model_id, is_guest=is_guest).id
        if payload.model_id
        else get_default_model_id(is_guest=is_guest)
    )
    return ConversationRepository(db).create(
        title=payload.title,
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
        model_id=chosen_model,
    )


@router.get("/{conv_id}", response_model=ConversationRead)
def get_conversation(
    conv_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    return _get_owned_conversation(conv_id, actor, db)


@router.patch("/{conv_id}", response_model=ConversationRead)
def rename_conversation(
    conv_id: int,
    payload: ConversationUpdate,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    user, _ = actor
    validated_model = (
        validate_model_selection(payload.model_id, is_guest=user is None).id
        if payload.model_id is not None
        else None
    )
    updated = ConversationRepository(db).update(
        conv_id, title=payload.title, model_id=validated_model
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return updated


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
    limit: int | None = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    return MessageRepository(db).list_by_conversation(conv_id, limit=limit, offset=offset)


@router.get("/{conv_id}/history", response_model=PaginatedMessages)
def get_message_history(
    conv_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    repo = MessageRepository(db)
    items = repo.list_by_conversation(conv_id, limit=limit, offset=offset)
    total = repo.count_by_conversation(conv_id)
    return PaginatedMessages(items=items, total=total, limit=limit, offset=offset)


@router.post("/{conv_id}/messages", response_model=MessageRead, status_code=201)
def add_message(
    conv_id: int,
    payload: MessageCreate,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    return MessageRepository(db).create(conv_id, payload.role, payload.content)


@router.get("/{conv_id}/documents", response_model=list[DocumentRead])
def list_conversation_documents(
    conv_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    user, guest = actor
    return ConversationRepository(db).list_documents(
        conv_id,
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
    )


@router.post("/{conv_id}/documents/{doc_id}", status_code=201)
def attach_document_to_conversation(
    conv_id: int,
    doc_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    _get_owned_document(doc_id, actor, db)
    ConversationRepository(db).attach_document(conv_id, doc_id)
    return {"conversation_id": conv_id, "document_id": doc_id}


@router.delete("/{conv_id}/documents/{doc_id}", status_code=204)
def detach_document_from_conversation(
    conv_id: int,
    doc_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    _get_owned_conversation(conv_id, actor, db)
    _get_owned_document(doc_id, actor, db)
    ConversationRepository(db).detach_document(conv_id, doc_id)
