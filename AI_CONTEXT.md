# AI Context

This is a Python-based RAG platform with a modular FastAPI backend, SQLAlchemy/PostgreSQL relational metadata store, Qdrant vector store (with ChromaDB preserved as migration source), S3/local persistent document storage, and Streamlit UI.

## Important Files

- `app.py`: Legacy Streamlit UI (preserved operational; compatible with `/upload`, `/ask`, `/health`).
- `frontend/`: Production-oriented React + TypeScript + Vite + Tailwind + TanStack Query frontend.
- `app/main.py`: Modular FastAPI application factory (Phase 2 entry point: `uvicorn app.main:app`).
- `app/routes/`: API route handlers (`health.py`, `auth.py`, `guest.py`, `documents.py`, `chat.py`, `conversations.py`).
- `app/services/`: Business logic (`auth_service.py`, `guest_service.py`, `cleanup_service.py`, `storage_service.py` [local, Supabase Storage REST, S3], `document_service.py`, `chat_service.py`).
- `app/core/` & `app/dependencies/`: Argon2/JWT security (`security.py`) and FastAPI auth/guest dependencies (`auth.py`).
- `database/`: SQLAlchemy 2.x engine (`engine.py`), ORM models (`models.py`: `User`, `Document`, `Conversation`, `Message`, `ConversationDocument`, `RefreshToken`, `RevokedToken`, `GuestSession`), Pydantic schemas (`schemas.py`), and CRUD repositories (`repositories.py`).
- `alembic/`: Database migration scripts (`alembic/versions/`, current head `4fd7bdfc4a4b`).
- `PHASE10_TEST_REPORT.md` & `PHASE10_1_CHANGELOG.md`: Integration/security/performance report and Phase 10.1 enhancements changelog.
- `rag/`: Core RAG pipeline (`config.py`, `documents.py`, `embeddings.py`, `reranker.py`, `qdrant_store.py`, `store.py`, `chain.py`).
- `evaluation/`: Retrieval evaluation dataset and benchmark (`dataset.json`, `eval_retrieval.py`).
- `scripts/`: Migration utilities (`migrate_chroma_to_qdrant.py`).
- `api.py`: Legacy Phase 1 FastAPI entry point (preserved for backward compatibility).

## Rules

- Keep code modular, clear, and maintainable without unnecessary abstraction.
- Preserve backward compatibility for `/upload`, `/ask`, `/health`, and the Streamlit frontend.
- Do not delete or recreate existing ChromaDB collections or production data.
- Keep docs synced with the application.
