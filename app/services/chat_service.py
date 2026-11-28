"""
app/services/chat_service.py
Business logic for conversation-aware RAG and reliable message persistence.
"""
import logging

from sqlalchemy.orm import Session

from database.repositories import ConversationRepository, MessageRepository
from rag.chain import answer_question
from rag.config import CONVERSATION_HISTORY_TURNS

logger = logging.getLogger(__name__)


def ask(
    question: str,
    db: Session,
    conversation_id: int | None = None,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    request_id: str | None = None,
) -> dict:
    """
    Run the RAG pipeline (with bounded conversation history and associated
    document filters if `conversation_id` is provided) and persist messages
    only after generation succeeds.
    """
    conv = None
    history: list[dict] | None = None
    document_ids: list[int] | None = None

    if conversation_id is not None:
        conv_repo = ConversationRepository(db)
        msg_repo = MessageRepository(db)
        conv = conv_repo.get_by_id(conversation_id)

        if conv is None:
            logger.warning("Conversation id=%d not found; skipping persistence.", conversation_id)
        else:
            # Idempotent retry guard
            if request_id:
                existing = msg_repo.get_assistant_by_request_id(conversation_id, request_id)
                if existing is not None:
                    return {
                        "answer": existing.content,
                        "sources": existing.sources,
                        "conversation_id": conversation_id,
                    }

            recent_msgs = msg_repo.list_recent_for_context(
                conversation_id, limit=CONVERSATION_HISTORY_TURNS
            )
            history = [{"role": m.role, "content": m.content} for m in recent_msgs]
            doc_ids = conv_repo.list_document_ids(conversation_id)
            if doc_ids:
                document_ids = doc_ids

    rag_kwargs: dict = {}
    if owner_id is not None:
        rag_kwargs["owner_id"] = owner_id
    if guest_session_id is not None:
        rag_kwargs["guest_session_id"] = guest_session_id
    if history:
        rag_kwargs["history"] = history
    if document_ids:
        rag_kwargs["document_ids"] = document_ids

    if rag_kwargs:
        result = answer_question(question, **rag_kwargs)
    else:
        result = answer_question(question)

    # Persist user + assistant messages ONLY after answer_question succeeds
    if conv is not None:
        try:
            msg_repo = MessageRepository(db)
            msg_repo.create(conversation_id, role="user", content=question, request_id=request_id)
            msg_repo.create(
                conversation_id,
                role="assistant",
                content=result["answer"],
                sources=result.get("sources") or [],
                request_id=request_id,
            )
            logger.debug("Persisted exchange to conversation id=%d", conversation_id)
        except Exception:
            logger.exception("Failed to persist message to conversation id=%d", conversation_id)

    return {**result, "conversation_id": conversation_id}
