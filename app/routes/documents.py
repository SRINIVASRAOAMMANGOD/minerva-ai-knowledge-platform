"""
app/routes/documents.py
Document upload and listing routes.
Preserves /upload compatibility with the existing Streamlit frontend.
"""
import logging

import requests as req
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.dependencies.auth import get_actor, get_current_active_user, require_actor
from app.services.document_service import (
    delete_document_and_vectors,
    ingest_document,
    read_document_bytes,
    retry_document_processing,
)
from app.services.storage_service import StorageError
from database.engine import get_db
from database.models import Document, GuestSession, User
from database.repositories import DocumentRepository
from database.schemas import DocumentRead, UploadResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])


def _verify_document_ownership(
    doc: Document,
    user: User | None,
    guest: GuestSession | None,
) -> None:
    if user is not None:
        if doc.owner_id != user.id or doc.guest_session_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return
    if guest is not None:
        if doc.guest_session_id != guest.id or doc.owner_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")


@router.post("/upload", response_model=UploadResponse)
async def upload(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(get_actor),
):
    """Upload and index a document for a registered user, guest session, or legacy UI."""
    user, guest = actor
    owner_id = user.id if user else None
    guest_session_id = guest.id if guest else None
    try:
        result = await ingest_document(
            file, db, owner_id=owner_id, guest_session_id=guest_session_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StorageError as exc:
        logger.error("Storage error during upload: %s", exc)
        raise HTTPException(status_code=502, detail="Document storage service error.") from exc
    except req.HTTPError as exc:
        logger.error("Embedding API error for '%s': %s", file.filename, exc)
        raise HTTPException(status_code=502, detail="Embedding service error.") from exc
    except Exception as exc:
        logger.exception("Unexpected error processing '%s'", file.filename)
        raise HTTPException(status_code=500, detail="Failed to process the document.") from exc

    return result


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """List documents owned by the authenticated user or active guest session."""
    user, guest = actor
    repo = DocumentRepository(db)
    if user is not None:
        return repo.list_by_owner(user.id)
    return repo.list_by_guest_session(guest.id)  # type: ignore[union-attr]


@router.get("/documents/{doc_id}", response_model=DocumentRead)
def get_document(
    doc_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    user, guest = actor
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    _verify_document_ownership(doc, user, guest)
    return doc


@router.get("/documents/{doc_id}/download")
def download_document(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Download the original uploaded file for a registered user's document."""
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    _verify_document_ownership(doc, current_user, None)
    try:
        content = read_document_bytes(doc)
    except StorageError as exc:
        logger.error("Failed to read stored document id=%d: %s", doc.id, exc)
        raise HTTPException(status_code=404, detail="Stored file not found.") from exc

    media_type = doc.content_type or "application/octet-stream"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{doc.filename}"'},
    )


@router.post("/documents/{doc_id}/retry", response_model=UploadResponse)
def retry_document(
    doc_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Safely retry indexing for a registered user's document."""
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    _verify_document_ownership(doc, current_user, None)
    try:
        return retry_document_processing(doc, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StorageError as exc:
        raise HTTPException(status_code=502, detail="Document storage service error.") from exc
    except req.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Embedding service error.") from exc
    except Exception as exc:
        logger.exception("Unexpected error retrying doc id=%d", doc.id)
        raise HTTPException(status_code=500, detail="Failed to reprocess the document.") from exc


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: int,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    user, guest = actor
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    _verify_document_ownership(doc, user, guest)
    try:
        delete_document_and_vectors(doc, db)
    except StorageError as exc:
        logger.error("Storage delete failed for doc id=%d: %s", doc.id, exc)
        raise HTTPException(status_code=502, detail="Failed to delete stored document.") from exc
