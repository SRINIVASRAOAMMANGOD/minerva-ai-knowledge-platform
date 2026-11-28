"""
app/routes/health.py
Health check routes — database + ChromaDB liveness.
"""
import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database.engine import check_connection, get_db
from database.schemas import HealthResponse
from rag.store import collection

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/", include_in_schema=False)
def root():
    return {"message": "RAG Platform API running"}


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)):
    db_ok = check_connection()

    try:
        chroma_count = collection.count()
        chroma_status = f"ok ({chroma_count} chunks)"
    except Exception as exc:
        logger.error("ChromaDB health check failed: %s", exc)
        chroma_status = "error"

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        database="ok" if db_ok else "error",
        chromadb=chroma_status,
    )
