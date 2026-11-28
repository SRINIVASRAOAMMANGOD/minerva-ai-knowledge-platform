# Phase 2 Changelog — Backend Architecture & Database Foundation

## 1. Architecture Implemented

Refactored the backend into a modular FastAPI architecture (`app/` + `database/`) while preserving the existing `rag/` pipeline, `api.py` (legacy entry point), and `app.py` (Streamlit UI):

```
app/
├── __init__.py
├── main.py                  # FastAPI app factory & router registration
├── routes/
│   ├── __init__.py
│   ├── health.py            # GET /, GET /health (DB + ChromaDB status)
│   ├── documents.py         # POST /upload, GET /documents, GET /documents/{doc_id}
│   ├── chat.py              # POST /ask (with optional conversation persistence)
│   └── conversations.py     # CRUD for /conversations and /conversations/{id}/messages
└── services/
    ├── __init__.py
    ├── document_service.py  # Document ingestion orchestration (DB record + ChromaDB)
    └── chat_service.py      # RAG query orchestration + message persistence

database/
├── __init__.py
├── engine.py                # SQLAlchemy 2.x engine, SessionLocal, get_db(), check_connection()
├── models.py                # ORM models: User, Document, Conversation, Message
├── schemas.py               # Pydantic v2 request/response schemas
└── repositories.py          # CRUD repositories for User, Document, Conversation, Message

alembic/
├── env.py                   # Configured with Base.metadata and DATABASE_URL env var
├── script.py.mako
└── versions/
    └── 5f0ab13f18a9_initial_phase2_schema.py
```

---

## 2. Files Created & Modified

### Created
- `database/__init__.py`, `database/engine.py`, `database/models.py`, `database/schemas.py`, `database/repositories.py`
- `app/__init__.py`, `app/main.py`
- `app/services/__init__.py`, `app/services/document_service.py`, `app/services/chat_service.py`
- `app/routes/__init__.py`, `app/routes/health.py`, `app/routes/documents.py`, `app/routes/chat.py`, `app/routes/conversations.py`
- `alembic/` (`alembic.ini`, `alembic/env.py`, `alembic/versions/5f0ab13f18a9_initial_phase2_schema.py`)
- `tests/test_phase2.py`
- `pytest.ini`
- `PHASE2_CHANGELOG.md`

### Modified
- `requirements.txt` — added `sqlalchemy>=2.0`, `alembic`, `psycopg2-binary`, `pydantic[email]`
- `.env.example` — added `DATABASE_URL` and `LOG_LEVEL` template entries
- `.gitignore` — added `data/app.db` and `.pytest_cache/`
- `DATABASE_SCHEMA.md` — documented PostgreSQL tables, relationships, and Phase 2 API endpoints
- `AI_CONTEXT.md` — updated project structure and rules

---

## 3. Database Schema

Four SQLAlchemy 2.x tables in `database/models.py`:
- **`users`**: `id`, `email` (unique, indexed), `password_hash` (nullable for Phase 3), `is_active`, `is_guest`, `created_at`, `updated_at`
- **`documents`**: `id`, `owner_id` (FK `users.id`, `ON DELETE SET NULL`), `filename`, `file_type` (`pdf`/`txt`/`md`), `storage_path`, `chroma_doc_name`, `chunk_count`, `status` (`pending`/`indexed`/`failed`), `created_at`, `updated_at` + composite index `ix_documents_owner_filename`
- **`conversations`**: `id`, `owner_id` (FK `users.id`, `ON DELETE SET NULL`), `title`, `created_at`, `updated_at`
- **`messages`**: `id`, `conversation_id` (FK `conversations.id`, `ON DELETE CASCADE`), `role` (`user`/`assistant`), `content`, `created_at`

---

## 4. Dependencies Added

- `sqlalchemy>=2.0`
- `alembic` (`1.20.1`)
- `psycopg2-binary`
- `pydantic[email]` (`email-validator==2.4.0`, `dnspython==2.9.2`)

---

## 5. Environment Variables & Local PostgreSQL Setup

### Environment Variables (`.env.example`)
- `OPENROUTER_API_KEY` — OpenRouter API key (required for embeddings & LLM)
- `OPENROUTER_MODEL` — LLM model identifier (default: `google/gemini-2.5-flash-lite`)
- `SCORE_THRESHOLD` — Max cosine distance for retrieved chunks (default: `1.0`)
- `DATABASE_URL` — SQLAlchemy connection string (optional; defaults to `sqlite:///./data/app.db` if unset)
- `LOG_LEVEL` — Python logging level (optional; default: `INFO`)

### Local PostgreSQL Setup
1. Create a PostgreSQL database (e.g., `ragdb`) and user.
2. Set `DATABASE_URL` in `.env`:
   ```env
   DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/ragdb
   ```
3. Apply Alembic migrations:
   ```bash
   python -m alembic upgrade head
   ```
4. Run the Phase 2 FastAPI app:
   ```bash
   uvicorn app.main:app --reload --port 8000
   ```

---

## 6. Test Results

- Command: `python -m pytest tests/test_phase1.py tests/test_phase2.py -v --tb=short`
- Result: **85 passed** (32 Phase 1 regression tests + 53 Phase 2 tests covering engine, ORM models, repositories, schemas, services, and FastAPI routes).
