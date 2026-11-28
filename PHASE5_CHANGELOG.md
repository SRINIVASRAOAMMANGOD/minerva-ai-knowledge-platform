# Phase 5 Changelog — Persistent Document Management

## 1. Architectural Decisions

- **Storage Abstraction (`app/services/storage_service.py`)**:
  - `StorageBackend` interface with `LocalStorageBackend` (`data/persistent_uploads/` by default) and `S3StorageBackend` (using `boto3` for S3-compatible object storage).
  - Backend selected via `STORAGE_BACKEND` (`local` or `s3`).
  - Opaque storage keys generated via `generate_storage_key(owner_id, ext)` (`users/<owner_id>/<uuid>.<ext>`). User-supplied filenames are never used in filesystem paths or S3 object keys, and path traversal is blocked.
- **Upload Validation & Lifecycle (`app/services/document_service.py`)**:
  - Validates extension (`.pdf`, `.txt`, `.md`), non-empty content, `MAX_UPLOAD_SIZE_MB`, and actual file content (`%PDF-` header + `pypdf.PdfReader` for PDFs; UTF-8 decode + no `\x00` bytes for TXT/MD) without trusting client MIME types.
  - Registered-user uploads transition `uploaded` -> `processing` -> `processed` (or `failed` with sanitized `error_message` without stack traces or secrets).
  - Rollback deletes the stored file if DB creation fails; storage errors fail before creating DB records.
  - Duplicate filenames receive unique `storage_key` and `chroma_doc_name` (`user_<id>::<uuid>`) values so they coexist independently.
  - Safe retries (`POST /documents/{doc_id}/retry`) re-read from `storage_backend` and re-index using deterministic `doc_name_override`.
- **Guest Isolation Preserved**: Guest uploads continue using temporary `data/guest_uploads/<session_id>/` storage and Phase 4 cleanup; registered-user and guest operations remain strictly isolated (`403`/`401`).

---

## 2. Storage Configuration & Environment Variables (`.env.example`)

- `STORAGE_BACKEND` — `local` (default) or `s3`
- `LOCAL_STORAGE_DIR` — local persistent root (default `data/persistent_uploads`)
- `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` — S3-compatible object storage configuration

---

## 3. Migration Details

- Revision `efad980102d4` (`phase5_persistent_documents`, parent `f66ded1373e1`):
  - Adds `documents.storage_backend` (`server_default='local'`), `documents.storage_key` (indexed), `documents.file_size` (`server_default='0'`), `documents.content_type`, `documents.error_message`.
  - Expands `documents.status` enum to `('pending', 'uploaded', 'processing', 'processed', 'indexed', 'failed')` using `batch_alter_table` for non-destructive SQLite and PostgreSQL compatibility.

---

## 4. API Changes

- `GET /documents/{doc_id}/download` — download original file for registered-user owner (`403` for other users/guests, `401` if unauthenticated).
- `POST /documents/{doc_id}/retry` — safely retry indexing for a registered-user document.
- `DELETE /documents/{doc_id}` — deletes ChromaDB chunks, persistent storage object (or guest temp file), and DB record.
- `DocumentRead` excludes internal `storage_path` and `storage_key`; includes `file_size`, `content_type`, `error_message`.
- `UploadResponse` preserves `message="indexed"` for Phase 2/Streamlit compatibility and includes `status`.

---

## 5. Files Created & Modified

### Created
- `app/services/storage_service.py`
- `alembic/versions/efad980102d4_phase5_persistent_documents.py`
- `tests/test_phase5.py`
- `PHASE5_CHANGELOG.md`

### Modified
- `database/models.py`, `database/schemas.py`, `database/repositories.py`
- `app/services/document_service.py`, `app/routes/documents.py`
- `requirements.txt` (added `boto3`), `.env.example`, `.gitignore`
- `AI_CONTEXT.md`, `DATABASE_SCHEMA.md`

---

## 6. Test Results & Known Limitations

- Command: `python -m pytest tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py tests/test_phase4.py tests/test_phase5.py -v --tb=short`
- Result: **125 passed** (32 Phase 1 + 53 Phase 2 + 21 Phase 3 + 11 Phase 4 + 8 Phase 5 tests).
- Known limitation: `S3StorageBackend` was verified against mocked `boto3` clients; live cloud bucket connectivity is not tested locally without credentials.
