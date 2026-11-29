"""
app/services/document_service.py
Business logic for document validation, persistent/guest storage,
indexing lifecycle, download, retry, and deletion.
"""
import io
import logging
import os
import re
import threading
import uuid
from pathlib import Path

from fastapi import UploadFile
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.core.prompt_config import validate_document_category
from app.services.guest_service import get_guest_upload_dir
from app.services.storage_service import (
    StorageError,
    generate_storage_key,
    get_storage_backend,
)
from database.models import Document
from database.repositories import DocumentRepository
from rag.documents import clean_text, save_and_load, split_text
from rag.qdrant_store import (
    VectorStoreError,
    _doc_name,
    add_documents,
    delete_document_chunks,
    get_qdrant_store,
)

logger = logging.getLogger(__name__)
MAX_UPLOAD_SIZE_BYTES: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "10")) * 1024 * 1024
ALLOWED_EXTENSIONS = {"pdf", "txt", "md"}

_DISPLAY_MIME = {
    "pdf": "application/pdf",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}

_STAGE_LABELS = {
    "uploading": "Uploading document",
    "extracting": "Extracting text",
    "chunking": "Splitting into chunks",
    "embedding": "Generating embeddings",
    "indexing": "Indexing document",
    "completed": "Completed",
    "failed": "Failed",
}
_UPLOAD_STAGES: dict[str, dict] = {}
_STAGE_LOCK = threading.Lock()


def set_upload_stage(
    upload_id: str | None,
    *,
    stage: str,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    error: str | None = None,
    document_id: int | None = None,
) -> None:
    """Record the real backend processing stage for an in-flight upload."""
    if not upload_id:
        return
    with _STAGE_LOCK:
        if len(_UPLOAD_STAGES) > 500:
            _UPLOAD_STAGES.clear()
        _UPLOAD_STAGES[upload_id] = {
            "upload_id": upload_id,
            "stage": stage,
            "label": _STAGE_LABELS.get(stage, stage),
            "owner_id": owner_id,
            "guest_session_id": guest_session_id,
            "error": error,
            "document_id": document_id,
        }


def get_upload_stage(
    upload_id: str,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
) -> dict | None:
    """Return upload stage for the owning actor only."""
    with _STAGE_LOCK:
        entry = _UPLOAD_STAGES.get(upload_id)
        if not entry:
            return None
        if owner_id is not None and (entry["owner_id"] != owner_id or entry["guest_session_id"] is not None):
            return {"forbidden": True}
        if guest_session_id is not None and (
            entry["guest_session_id"] != guest_session_id or entry["owner_id"] is not None
        ):
            return {"forbidden": True}
        return {
            "upload_id": entry["upload_id"],
            "stage": entry["stage"],
            "label": entry["label"],
            "error": entry["error"],
            "document_id": entry["document_id"],
        }


def sanitize_filename(raw_name: str | None) -> str:
    """Return a safe display filename with path components and control characters removed."""
    base = Path(raw_name or "document").name
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return cleaned or "document"


def validate_upload_content(filename: str, content: bytes) -> str:
    """
    Validate extension, size, and actual file content (ignoring client MIME type).
    Returns normalized extension ('pdf', 'txt', or 'md').
    """
    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: .{suffix}")

    if not content:
        raise ValueError("Uploaded file is empty.")

    if len(content) > MAX_UPLOAD_SIZE_BYTES:
        raise ValueError("Uploaded file exceeds maximum allowed size.")

    if suffix == "pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise ValueError("Malformed PDF file: invalid PDF header.")
        try:
            reader = PdfReader(io.BytesIO(content))
            _ = len(reader.pages)
        except Exception as exc:
            raise ValueError("Malformed PDF file: unable to parse PDF structure.") from exc
    else:
        if b"\x00" in content:
            raise ValueError("Malformed text file: binary content is not allowed.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Malformed text file: must be valid UTF-8.") from exc

    return suffix


def _extract_docs_from_bytes(display_name: str, file_type: str, content: bytes) -> list[dict]:
    """Extract, clean, and chunk text from validated file bytes."""
    if file_type == "pdf":
        reader = PdfReader(io.BytesIO(content))
        docs = []
        for index, page in enumerate(reader.pages, start=1):
            text = clean_text(page.extract_text() or "")
            if text:
                docs.append({"text": text, "source": f"{display_name}, page {index}"})
        return docs

    text = clean_text(content.decode("utf-8"))
    if not text:
        return []
    chunks = split_text(text)
    return [
        {"text": chunk, "source": f"{display_name}, chunk {i + 1}"}
        for i, chunk in enumerate(chunks)
    ]


def _sanitize_processing_error(exc: Exception) -> str:
    """Return a safe, concise error message without stack traces or secrets."""
    if isinstance(exc, ValueError):
        return str(exc)[:512]
    if isinstance(exc, StorageError):
        return "Storage operation failed."
    return "Document processing failed."


async def ingest_document(
    file: UploadFile,
    db: Session,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    category: str = "general",
    category_description: str | None = None,
    upload_id: str | None = None,
) -> dict:
    """
    Full upload pipeline:
    - Registered users (`owner_id` set): persistent StorageBackend (local/S3) + lifecycle states.
    - Guest sessions (`guest_session_id` set): temporary guest dir + ChromaDB namespacing.
    - Anonymous legacy (`owner_id` & `guest_session_id` None): Phase 1/2 compatible flow.
    """
    set_upload_stage(
        upload_id,
        stage="uploading",
        owner_id=owner_id,
        guest_session_id=guest_session_id,
    )
    cat, cat_desc = validate_document_category(category, category_description)
    display_name = sanitize_filename(file.filename)
    repo = DocumentRepository(db)

    if owner_id is not None:
        return await _ingest_registered_user_document(
            file,
            display_name,
            owner_id,
            repo,
            category=cat,
            category_description=cat_desc,
            upload_id=upload_id,
        )

    # Guest or legacy anonymous flow
    suffix = Path(display_name).suffix.lower().lstrip(".")
    if suffix not in ALLOWED_EXTENSIONS:
        set_upload_stage(
            upload_id,
            stage="failed",
            guest_session_id=guest_session_id,
            error=f"Unsupported file type: .{suffix}",
        )
        raise ValueError(f"Unsupported file type: .{suffix}")

    set_upload_stage(upload_id, stage="extracting", guest_session_id=guest_session_id)
    target_dir = get_guest_upload_dir(guest_session_id) if guest_session_id is not None else None
    docs = await save_and_load(file, target_dir=target_dir, max_size_bytes=MAX_UPLOAD_SIZE_BYTES)
    if not docs:
        set_upload_stage(
            upload_id,
            stage="failed",
            guest_session_id=guest_session_id,
            error="Document produced no content after parsing.",
        )
        raise ValueError("Document produced no content after parsing.")

    base_name = _doc_name(docs[0]["source"])
    chroma_doc_name = (
        f"guest_{guest_session_id}::{base_name}" if guest_session_id is not None else base_name
    )
    storage_dir = target_dir if target_dir is not None else Path("data") / "uploads"
    storage_path = str(storage_dir / display_name)

    doc_record = repo.create(
        filename=display_name,
        file_type=suffix,
        storage_path=storage_path,
        chroma_doc_name=chroma_doc_name,
        owner_id=None,
        guest_session_id=guest_session_id,
        category=cat,
        category_description=cat_desc,
        status="pending",
    )

    try:
        doc_override = chroma_doc_name if guest_session_id is not None else None
        chunk_count = add_documents(
            docs,
            doc_name_override=doc_override,
            document_id=doc_record.id,
            guest_session_id=guest_session_id,
            filename=display_name,
            on_stage=lambda st: set_upload_stage(
                upload_id, stage=st, guest_session_id=guest_session_id, document_id=doc_record.id
            ),
        )
        repo.mark_indexed(doc_record.id, chunk_count)
        set_upload_stage(
            upload_id, stage="completed", guest_session_id=guest_session_id, document_id=doc_record.id
        )
        return {
            "filename": display_name,
            "chunks": chunk_count,
            "message": "indexed",
            "document_id": doc_record.id,
            "status": "indexed",
            "category": cat,
            "category_description": cat_desc,
        }
    except Exception as exc:
        err_msg = _sanitize_processing_error(exc)
        repo.mark_failed(doc_record.id, err_msg)
        set_upload_stage(
            upload_id, stage="failed", guest_session_id=guest_session_id, error=err_msg, document_id=doc_record.id
        )
        raise


async def _ingest_registered_user_document(
    file: UploadFile,
    display_name: str,
    owner_id: int,
    repo: DocumentRepository,
    *,
    category: str = "general",
    category_description: str | None = None,
    upload_id: str | None = None,
) -> dict:
    """Persistent upload, validation, storage, and indexing for registered users."""
    content = await file.read()
    file_type = validate_upload_content(display_name, content)

    set_upload_stage(upload_id, stage="extracting", owner_id=owner_id)
    docs = _extract_docs_from_bytes(display_name, file_type, content)
    if not docs:
        set_upload_stage(
            upload_id, stage="failed", owner_id=owner_id, error="Document produced no content after parsing."
        )
        raise ValueError("Document produced no content after parsing.")

    storage = get_storage_backend()
    storage_key = generate_storage_key(owner_id, file_type)
    detected_mime = _DISPLAY_MIME[file_type]

    # Persist bytes first; if this fails, no DB record is created
    storage.save(storage_key, content, content_type=detected_mime)

    # Unique ChromaDB doc_name per registered document prevents duplicate-filename collisions
    chroma_doc_name = f"user_{owner_id}::{uuid.uuid4().hex}"

    try:
        doc_record = repo.create(
            filename=display_name,
            file_type=file_type,
            storage_path=storage_key,
            storage_backend=storage.name,
            storage_key=storage_key,
            file_size=len(content),
            content_type=detected_mime,
            chroma_doc_name=chroma_doc_name,
            owner_id=owner_id,
            category=category,
            category_description=category_description,
            status="uploaded",
        )
    except Exception:
        # Roll back stored file to prevent orphaned storage objects
        try:
            storage.delete(storage_key)
        except Exception:
            logger.exception("Failed to roll back storage key=%s after DB error", storage_key)
        raise

    try:
        repo.mark_processing(doc_record.id)
        chunk_count = add_documents(
            docs,
            doc_name_override=chroma_doc_name,
            document_id=doc_record.id,
            owner_id=owner_id,
            filename=display_name,
            on_stage=lambda st: set_upload_stage(
                upload_id, stage=st, owner_id=owner_id, document_id=doc_record.id
            ),
        )
        repo.mark_processed(doc_record.id, chunk_count)
        set_upload_stage(upload_id, stage="completed", owner_id=owner_id, document_id=doc_record.id)
        logger.info(
            "Processed user document id=%d owner=%d chunks=%d",
            doc_record.id, owner_id, chunk_count,
        )
        return {
            "filename": display_name,
            "chunks": chunk_count,
            "message": "indexed",
            "document_id": doc_record.id,
            "status": "processed",
            "category": category,
            "category_description": category_description,
        }
    except Exception as exc:
        err_msg = _sanitize_processing_error(exc)
        repo.mark_failed(doc_record.id, err_msg)
        set_upload_stage(
            upload_id, stage="failed", owner_id=owner_id, error=err_msg, document_id=doc_record.id
        )
        raise


def retry_document_processing(doc: Document, db: Session) -> dict:
    """Safely retry indexing for a registered user's failed or uploaded document."""
    if not doc.storage_key:
        raise ValueError("Document does not have persistent storage metadata.")

    storage = get_storage_backend()
    content = storage.read(doc.storage_key)
    docs = _extract_docs_from_bytes(doc.filename, doc.file_type, content)
    if not docs:
        raise ValueError("Document produced no content after parsing.")

    repo = DocumentRepository(db)
    try:
        repo.mark_processing(doc.id)
        chunk_count = add_documents(
            docs,
            doc_name_override=doc.chroma_doc_name,
            document_id=doc.id,
            owner_id=doc.owner_id,
            filename=doc.filename,
        )
        repo.mark_processed(doc.id, chunk_count)
        return {
            "filename": doc.filename,
            "chunks": chunk_count,
            "message": "processed",
            "document_id": doc.id,
            "status": "processed",
        }
    except Exception as exc:
        repo.mark_failed(doc.id, _sanitize_processing_error(exc))
        raise


def read_document_bytes(doc: Document) -> bytes:
    """Read raw file bytes for download."""
    if doc.storage_key:
        return get_storage_backend().read(doc.storage_key)
    path = Path(doc.storage_path)
    if not path.is_file():
        raise StorageError("Stored file not found.")
    return path.read_bytes()


def delete_document_and_vectors(doc: Document, db: Session) -> None:
    """
    Remove a document's Qdrant vectors, stored file, and DB record (cascading
    conversation associations). On external failure, marks status='failed' so
    deletion can be safely retried without leaving misleading state.
    """
    repo = DocumentRepository(db)
    try:
        delete_document_chunks(doc.chroma_doc_name)
        try:
            get_qdrant_store().delete_by_document_id(doc.id)
        except VectorStoreError:
            raise
        except Exception:
            pass

        if doc.storage_key:
            get_storage_backend().delete(doc.storage_key)
        else:
            file_path = Path(doc.storage_path)
            if file_path.exists() and file_path.is_file():
                file_path.unlink(missing_ok=True)
    except Exception as exc:
        repo.mark_failed(doc.id, "Partial deletion failed; please retry delete.")
        logger.error("Partial deletion failure for doc id=%d: %s", doc.id, type(exc).__name__)
        raise

    repo.delete(doc.id)
