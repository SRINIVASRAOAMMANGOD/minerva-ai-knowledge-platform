"""
app/services/document_service.py
Business logic for document upload, indexing, and tracking in PostgreSQL + ChromaDB.
"""
import logging
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from database.repositories import DocumentRepository
from rag.documents import save_and_load
from rag.store import _doc_name, add_documents

logger = logging.getLogger(__name__)


async def ingest_document(
    file: UploadFile,
    db: Session,
    owner_id: int | None = None,
) -> dict:
    """
    Full upload pipeline:
    1. Save file to disk and extract text chunks.
    2. Embed and index chunks into ChromaDB.
    3. Record document metadata in PostgreSQL.

    Returns a dict with filename, chunks, message, document_id.
    """
    repo = DocumentRepository(db)

    # Determine file type from extension
    suffix = Path(file.filename).suffix.lower().lstrip(".")
    if suffix not in {"pdf", "txt", "md"}:
        raise ValueError(f"Unsupported file type: .{suffix}")

    # Load and chunk the document (raises ValueError / Exception on error)
    docs = await save_and_load(file)

    if not docs:
        raise ValueError("Document produced no content after parsing.")

    # Derive the ChromaDB doc name from the first doc's source
    chroma_doc_name = _doc_name(docs[0]["source"])
    storage_path = str(Path("data") / "uploads" / file.filename)

    # Create a pending DB record
    doc_record = repo.create(
        filename=file.filename,
        file_type=suffix,
        storage_path=storage_path,
        chroma_doc_name=chroma_doc_name,
        owner_id=owner_id,
    )

    # Index into ChromaDB
    try:
        chunk_count = add_documents(docs)
        repo.mark_indexed(doc_record.id, chunk_count)
        logger.info(
            "Document '%s' indexed: %d chunks (db_id=%d)",
            file.filename, chunk_count, doc_record.id,
        )
        return {
            "filename": file.filename,
            "chunks": chunk_count,
            "message": "indexed",
            "document_id": doc_record.id,
        }
    except Exception:
        repo.mark_failed(doc_record.id)
        raise
