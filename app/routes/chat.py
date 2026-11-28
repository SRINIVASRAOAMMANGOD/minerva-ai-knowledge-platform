"""
app/routes/chat.py
Question-answering route.
Preserves /ask compatibility with the existing Streamlit frontend.
"""
import logging

import requests as req
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.services.chat_service import ask
from database.engine import get_db
from database.schemas import AnswerResponse, QuestionRequest

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])


@router.post("/ask", response_model=AnswerResponse)
def ask_question(
    request: QuestionRequest,
    db: Session = Depends(get_db),
):
    """Answer a question using the RAG pipeline. Optionally persists to a conversation."""
    try:
        result = ask(request.question, db, request.conversation_id)
        return AnswerResponse(answer=result["answer"], sources=result["sources"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except req.HTTPError as exc:
        logger.error("LLM API error: %s", exc)
        raise HTTPException(status_code=502, detail="LLM service error.") from exc
    except Exception as exc:
        logger.exception("Unexpected error answering question")
        raise HTTPException(status_code=500, detail="Failed to generate an answer.") from exc
