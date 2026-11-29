"""
app/services/cleanup_service.py
Idempotent, multi-worker-safe cleanup of expired/inactive guest sessions,
temporary/cloud storage objects, Qdrant vectors, and cascaded database records.
"""
import logging
import shutil
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.guest_service import get_guest_upload_dir
from app.services.storage_service import get_storage_backend
from database.repositories import GuestSessionRepository
from rag.qdrant_store import delete_document_chunks, get_qdrant_store

logger = logging.getLogger(__name__)
_CLEANUP_ADVISORY_LOCK_ID = 847291


def cleanup_guest_session_data(session_id: int, db: Session) -> int:
    """
    Delete a single guest session's Qdrant vectors, stored files,
    and database record (cascading documents, conversations, messages, usage).
    Returns number of documents cleaned.
    """
    repo = GuestSessionRepository(db)
    session = repo.get_by_id(session_id)
    if not session:
        return 0

    docs_cleaned = 0
    for doc in list(session.documents):
        # Safety guard: never touch a document owned by a registered user
        if doc.owner_id is not None:
            logger.warning("Skipping doc id=%d with owner_id=%d during guest cleanup", doc.id, doc.owner_id)
            continue
        try:
            delete_document_chunks(doc.chroma_doc_name)
            try:
                get_qdrant_store().delete_by_document_id(doc.id)
            except Exception:
                pass
        except Exception:
            logger.exception("Failed to delete Qdrant chunks for guest doc id=%d", doc.id)
        if doc.storage_key:
            try:
                get_storage_backend().delete(doc.storage_key)
            except Exception:
                logger.exception("Failed to delete stored object for guest doc id=%d", doc.id)
        docs_cleaned += 1

    guest_dir = get_guest_upload_dir(session.id)
    if guest_dir.exists():
        shutil.rmtree(guest_dir, ignore_errors=True)

    repo.delete(session.id)
    logger.info("Cleaned up guest session id=%d (%d documents)", session.id, docs_cleaned)
    return docs_cleaned


def cleanup_expired_guest_sessions(db: Session) -> dict[str, int]:
    """
    Idempotently remove all expired or inactive guest sessions and their data.
    Uses a PostgreSQL advisory lock when available to prevent multi-worker races.
    Never touches active guest sessions or registered-user records.
    """
    is_pg = db.bind is not None and db.bind.dialect.name == "postgresql"
    if is_pg:
        acquired = db.execute(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": _CLEANUP_ADVISORY_LOCK_ID},
        ).scalar()
        if not acquired:
            logger.debug("Guest cleanup skipped; another worker holds advisory lock.")
            return {"sessions_cleaned": 0, "documents_cleaned": 0}

    try:
        now = datetime.now(timezone.utc)
        repo = GuestSessionRepository(db)
        expired = repo.list_expired_or_inactive(now)

        sessions_cleaned = 0
        documents_cleaned = 0
        for session in expired:
            documents_cleaned += cleanup_guest_session_data(session.id, db)
            sessions_cleaned += 1

        if sessions_cleaned:
            logger.info(
                "Guest cleanup completed: %d session(s), %d document(s) removed.",
                sessions_cleaned,
                documents_cleaned,
            )
        return {"sessions_cleaned": sessions_cleaned, "documents_cleaned": documents_cleaned}
    finally:
        if is_pg:
            try:
                db.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": _CLEANUP_ADVISORY_LOCK_ID},
                )
                db.commit()
            except Exception:
                pass
