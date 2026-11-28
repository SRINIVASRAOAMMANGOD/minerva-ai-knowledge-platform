"""
app/routes/documents.py
Document upload and listing routes.
Preserves /upload compatibility with the existing Streamlit frontend.
"""
import logging

import requests as req
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.services.document_service import ingest_document
from database.engine import get_db
from database.repositories import DocumentRepository
from database.schemas import DocumentRead, UploadResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])


@router.post("/upload", response_model=UploadResponse)
async def upload(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload and index a document. Compatible with the existing Streamlit frontend."""
    try:
        result = await ingest_document(file, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except req.HTTPError as exc:
        logger.error("Embedding API error for '%s': %s", file.filename, exc)
        raise HTTPException(status_code=502, detail="Embedding service error.") from exc
    except Exception as exc:
        logger.exception("Unexpected error processing '%s'", file.filename)
        raise HTTPException(status_code=500, detail="Failed to process the document.") from exc

    return result


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(db: Session = Depends(get_db)):
    """List all indexed documents tracked in PostgreSQL."""
    return DocumentRepository(db).list_all()


@router.get("/documents/{doc_id}", response_model=DocumentRead)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc
