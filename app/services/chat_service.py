"""
app/services/chat_service.py
Business logic for question answering and conversation persistence.
"""
import logging

from sqlalchemy.orm import Session

from database.repositories import ConversationRepository, MessageRepository
from rag.chain import answer_question

logger = logging.getLogger(__name__)


def ask(
    question: str,
    db: Session,
    conversation_id: int | None = None,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
) -> dict:
    """
    Run the RAG pipeline and optionally persist the exchange to a conversation.
    Returns {"answer": str, "sources": list[str], "conversation_id": int | None}.
    """
    if owner_id is not None or guest_session_id is not None:
        result = answer_question(
            question, owner_id=owner_id, guest_session_id=guest_session_id
        )
    else:
        result = answer_question(question)

    if conversation_id is not None:
        try:
            conv_repo = ConversationRepository(db)
            msg_repo = MessageRepository(db)

            conv = conv_repo.get_by_id(conversation_id)
            if conv is None:
                logger.warning("Conversation id=%d not found; skipping persistence.", conversation_id)
            else:
                msg_repo.create(conversation_id, role="user", content=question)
                msg_repo.create(conversation_id, role="assistant", content=result["answer"])
                logger.debug("Persisted exchange to conversation id=%d", conversation_id)
        except Exception:
            logger.exception("Failed to persist message to conversation id=%d", conversation_id)

    return {**result, "conversation_id": conversation_id}
