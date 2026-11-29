"""
app/routes/documents.py
Document upload and listing routes.
Preserves /upload compatibility with the existing Streamlit frontend.
"""
import logging

import requests as req
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.prompt_config import list_document_categories, validate_document_category
from app.core.rate_limit import rate_limit_upload
from app.dependencies.auth import get_actor, get_current_active_user, require_actor
from app.services.document_service import (
    delete_document_and_vectors,
    get_upload_stage,
    ingest_document,
    read_document_bytes,
    retry_document_processing,
)
from app.services.storage_service import StorageError
from database.engine import get_db
from database.models import Document, GuestSession, User
from database.repositories import DocumentRepository
from database.schemas import DocumentCategoryUpdate, DocumentRead, PaginatedDocuments, UploadResponse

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


@router.post("/upload", response_model=UploadResponse, dependencies=[Depends(rate_limit_upload)])
async def upload(
    file: UploadFile = File(...),
    category: str = Form(default="general"),
    category_description: str | None = Form(default=None),
    upload_id: str | None = Form(default=None),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Upload and index a document for an authenticated user or active guest session."""
    user, guest = actor
    owner_id = user.id if user else None
    guest_session_id = guest.id if guest else None
    try:
        result = await ingest_document(
            file,
            db,
            owner_id=owner_id,
            guest_session_id=guest_session_id,
            category=category,
            category_description=category_description,
            upload_id=upload_id,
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


@router.get("/upload/status/{upload_id}")
def get_upload_progress_status(
    upload_id: str,
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Return the real backend processing stage for an in-flight upload."""
    user, guest = actor
    status_data = get_upload_stage(
        upload_id,
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
    )
    if status_data is None:
        return {"upload_id": upload_id, "stage": "uploading", "label": "Uploading document", "error": None}
    if status_data.get("forbidden"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return status_data


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(
    search: str | None = Query(default=None, max_length=255),
    doc_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """List documents owned by the authenticated user or active guest session."""
    user, guest = actor
    repo = DocumentRepository(db)
    items, _ = repo.list_filtered(
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
        search=search,
        status=doc_status,
        limit=limit,
        offset=offset,
    )
    return items


@router.get("/documents/categories")
def get_document_categories(
    _: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Return all supported document categories for upload and library UI."""
    return {"categories": list_document_categories()}


@router.get("/documents/library", response_model=PaginatedDocuments)
def get_document_library(
    search: str | None = Query(default=None, max_length=255),
    doc_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Paginated document library with filename search and status filtering."""
    user, guest = actor
    items, total = DocumentRepository(db).list_filtered(
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
        search=search,
        status=doc_status,
        limit=limit,
        offset=offset,
    )
    return PaginatedDocuments(items=items, total=total, limit=limit, offset=offset)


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


@router.patch("/documents/{doc_id}/category", response_model=DocumentRead)
def update_document_category(
    doc_id: int,
    payload: DocumentCategoryUpdate,
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Update a document's category and optional custom description without re-embedding."""
    user, guest = actor
    doc = DocumentRepository(db).get_by_id(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    _verify_document_ownership(doc, user, guest)
    try:
        cat, cat_desc = validate_document_category(
            payload.category,
            payload.category_description,
            require_others_description=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    updated = DocumentRepository(db).update_category(
        doc.id, category=cat, category_description=cat_desc
    )
    return updated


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
