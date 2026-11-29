"""
app/services/chat_service.py
Business logic for conversation-aware RAG, model validation, quota enforcement,
usage accounting, and reliable message persistence.
"""
import logging

import requests
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.models_config import validate_model_selection
from app.services.usage_service import check_and_reserve_quota, record_usage, release_quota_reservation
from database.models import GuestSession, User
from database.repositories import ConversationRepository, MessageRepository
from rag.chain import LLMProviderError, answer_question
from rag.config import CONVERSATION_HISTORY_TURNS

logger = logging.getLogger(__name__)


def ask(
    question: str,
    db: Session,
    conversation_id: int | None = None,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    user: User | None = None,
    guest: GuestSession | None = None,
    request_id: str | None = None,
    model_id: str | None = None,
) -> dict:
    """
    Run the RAG pipeline with model validation, atomic quota enforcement,
    usage tracking, bounded history, and conversation-scoped document filters.
    """
    conv = None
    history: list[dict] | None = None
    document_ids: list[int] | None = None
    document_categories: list[tuple[str, str | None]] | None = None

    if conversation_id is not None:
        conv_repo = ConversationRepository(db)
        msg_repo = MessageRepository(db)
        conv = conv_repo.get_by_id(conversation_id)

        if conv is None:
            logger.warning("Conversation id=%d not found; skipping persistence.", conversation_id)
        else:
            if request_id:
                existing = msg_repo.get_assistant_by_request_id(conversation_id, request_id)
                if existing is not None:
                    return {
                        "answer": existing.content,
                        "sources": existing.sources,
                        "conversation_id": conversation_id,
                        "model_id": existing.model_id,
                    }

            recent_msgs = msg_repo.list_recent_for_context(
                conversation_id, limit=CONVERSATION_HISTORY_TURNS
            )
            history = [{"role": m.role, "content": m.content} for m in recent_msgs]
            attached_docs = conv_repo.list_documents(
                conversation_id,
                owner_id=owner_id,
                guest_session_id=guest_session_id,
            )
            if any(getattr(d, "status", None) in ("pending", "processing") for d in attached_docs):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Documents attached to this conversation are still indexing. Please wait until indexing completes.",
                )
            if any(getattr(d, "status", None) == "failed" for d in attached_docs):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="One or more attached documents failed indexing. Retry or remove the failed document before asking.",
                )
            document_ids = [d.id for d in attached_docs]
            if attached_docs:
                document_categories = [
                    (getattr(d, "category", "general"), getattr(d, "category_description", None))
                    for d in attached_docs
                ]

    is_guest = guest is not None or (user is None and guest_session_id is not None)
    requested_or_conv_model = model_id or (conv.model_id if conv else None)

    actor_user = user or (db.get(User, owner_id) if owner_id is not None else None)
    actor_guest = guest or (db.get(GuestSession, guest_session_id) if guest_session_id is not None else None)

    model_info = validate_model_selection(requested_or_conv_model, is_guest=is_guest)

    if actor_user is not None or actor_guest is not None:
        check_and_reserve_quota(db, user=actor_user, guest=actor_guest, model_info=model_info)

    rag_kwargs: dict = {}
    if owner_id is not None:
        rag_kwargs["owner_id"] = owner_id
    if guest_session_id is not None:
        rag_kwargs["guest_session_id"] = guest_session_id
    if history:
        rag_kwargs["history"] = history
    if document_ids is not None:
        rag_kwargs["document_ids"] = document_ids
    if document_categories is not None:
        rag_kwargs["document_categories"] = document_categories

    try:
        if rag_kwargs:
            result = answer_question(question, model_id=model_info.id, **rag_kwargs)
        else:
            result = answer_question(question)
    except LLMProviderError as exc:
        if actor_user is not None or actor_guest is not None:
            release_quota_reservation(db, user=actor_user, guest=actor_guest, model_info=model_info)
            record_usage(
                db,
                user=actor_user,
                guest=actor_guest,
                model_info=model_info,
                usage_data=None,
                call_status="failed",
                error_code=exc.error_code,
            )
        raise
    except (requests.Timeout, requests.RequestException) as exc:
        if actor_user is not None or actor_guest is not None:
            release_quota_reservation(db, user=actor_user, guest=actor_guest, model_info=model_info)
            record_usage(
                db,
                user=actor_user,
                guest=actor_guest,
                model_info=model_info,
                usage_data=None,
                call_status="failed",
                error_code=type(exc).__name__,
            )
        raise
    except Exception:
        if actor_user is not None or actor_guest is not None:
            release_quota_reservation(db, user=actor_user, guest=actor_guest, model_info=model_info)
        raise

    llm_called = bool(result.get("llm_called", True))
    if actor_user is not None or actor_guest is not None:
        if not llm_called:
            release_quota_reservation(db, user=actor_user, guest=actor_guest, model_info=model_info)
        else:
            record_usage(
                db,
                user=actor_user,
                guest=actor_guest,
                model_info=model_info,
                usage_data=result.get("usage"),
                call_status="success",
            )

    if conv is not None:
        try:
            conv_repo = ConversationRepository(db)
            msg_repo = MessageRepository(db)
            if conv.model_id != model_info.id:
                conv_repo.update(conversation_id, model_id=model_info.id)  # type: ignore[arg-type]
            msg_repo.create(conversation_id, role="user", content=question, request_id=request_id)
            msg_repo.create(
                conversation_id,
                role="assistant",
                content=result["answer"],
                sources=result.get("sources") or [],
                model_id=model_info.id,
                request_id=request_id,
            )
            logger.debug("Persisted exchange to conversation id=%d", conversation_id)
        except Exception:
            logger.exception("Failed to persist message to conversation id=%d", conversation_id)

    return {
        "answer": result["answer"],
        "sources": result["sources"],
        "conversation_id": conversation_id,
        "model_id": model_info.id,
    }
