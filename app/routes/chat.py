"""
app/routes/chat.py
Question-answering route.
Preserves /ask compatibility with the existing Streamlit frontend.
"""
import logging

import requests as req
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.dependencies.auth import require_actor
from app.services.chat_service import ask
from database.engine import get_db
from database.models import GuestSession, User
from database.repositories import ConversationRepository
from database.schemas import AnswerResponse, QuestionRequest
from rag.chain import LLMProviderError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


@router.post("/ask", response_model=AnswerResponse)
def ask_question(
    request: QuestionRequest,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Answer a question using the RAG pipeline. Optionally persists to a conversation."""
    user, guest = actor
    if request.conversation_id is not None:
        conv = ConversationRepository(db).get_by_id(request.conversation_id)
        if conv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
        if conv.owner_id is not None:
            if not user or conv.owner_id != user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied for this conversation.",
                )
        elif conv.guest_session_id is not None:
            if not guest or conv.guest_session_id != guest.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied for this conversation.",
                )

    try:
        result = ask(
            request.question,
            db,
            request.conversation_id,
            owner_id=user.id if user else None,
            guest_session_id=guest.id if guest else None,
            user=user,
            guest=guest,
            request_id=request.request_id,
            model_id=request.model_id,
        )
        return AnswerResponse(
            answer=result["answer"],
            sources=result["sources"],
            conversation_id=result.get("conversation_id"),
            model_id=result.get("model_id"),
        )
    except HTTPException:
        raise
    except LLMProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except req.Timeout as exc:
        logger.error("LLM API timeout: %s", exc)
        raise HTTPException(status_code=504, detail="Model request timed out.") from exc
    except req.HTTPError as exc:
        logger.error("LLM API error: %s", exc)
        raise HTTPException(status_code=502, detail="LLM service error.") from exc
    except Exception as exc:
        logger.exception("Unexpected error answering question")
        raise HTTPException(status_code=500, detail="Failed to generate an answer.") from exc
