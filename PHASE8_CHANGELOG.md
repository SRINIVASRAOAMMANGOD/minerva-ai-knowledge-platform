# Phase 8 Changelog — Conversation & Knowledge Management

## 1. Architecture & Behavior

- **Conversation Management (`app/routes/conversations.py`, `database/repositories.py`)**:
  - Added `GET /conversations` (paginated, sorted by `updated_at.desc()`) and `PATCH /conversations/{conv_id}` (rename).
  - Conversation `updated_at` automatically updates whenever messages are added.
  - Deleted conversations return `404` on `/ask` and are inaccessible through all chat endpoints.
  - Registered users retain conversations across logins; guest conversations remain isolated to their active `GuestSession` and are removed by Phase 4 cleanup.
- **Message Persistence & Idempotency (`database/models.py`, `app/services/chat_service.py`)**:
  - Added `messages.sources_json` (exposed as `sources: list[str]` on `MessageRead`) and `messages.request_id` (indexed) for idempotent retry handling.
  - Failed LLM requests never persist misleading assistant messages; messages are written only after `answer_question()` succeeds.
  - Added `GET /conversations/{conv_id}/history` (`PaginatedMessages`) and pagination query params on `GET /conversations/{conv_id}/messages`.
- **Conversation-Aware RAG (`rag/chain.py`, `rag/qdrant_store.py`)**:
  - `chat_service.ask` fetches up to `CONVERSATION_HISTORY_TURNS` (default `6`) recent turns and formats them within `MAX_HISTORY_CHARS` (default `3000`) in a `Conversation History:` block strictly separate from `Document Context:`.
  - Short follow-up questions are enriched with the previous user turn for retrieval without bypassing ownership filters.
- **Document Library & Associations (`app/routes/documents.py`, `database/models.py`)**:
  - Added `GET /documents/library` (`PaginatedDocuments`) and `search` / `status` / `limit` / `offset` filtering on `GET /documents` and `GET /documents/library`.
  - Added `conversation_documents` association table with `POST /conversations/{conv_id}/documents/{doc_id}`, `GET /conversations/{conv_id}/documents`, and `DELETE /conversations/{conv_id}/documents/{doc_id}`. Ownership of both conversation and document is verified; Qdrant filters by `document_id` alongside mandatory `owner_id` / `guest_session_id`.

---

## 2. Database Changes & Migrations

- Revision `1339dd4aaad1` (`phase8_conversation_and_knowledge`, parent `efad980102d4`):
  - Adds `messages.sources_json` (`Text`, nullable) and `messages.request_id` (`String(128)`, nullable, indexed).
  - Creates `conversation_documents` (`id`, `conversation_id` FK `conversations.id` `ON DELETE CASCADE`, `document_id` FK `documents.id` `ON DELETE CASCADE`, `created_at`, unique constraint `uq_conversation_document`).
  - Verified `upgrade head` -> `downgrade -1` -> `upgrade head` cleanly.

---

## 3. API Examples

- Rename conversation: `PATCH /conversations/1` with `{"title": "Onboarding Auth"}`
- Paginated history: `GET /conversations/1/history?limit=20&offset=0`
- Document library search: `GET /documents/library?search=guide&status=processed&limit=20&offset=0`
- Attach document to conversation: `POST /conversations/1/documents/5`
- Conversation-aware ask: `POST /ask` with `{"question": "Explain that further", "conversation_id": 1, "request_id": "uuid"}`

---

## 4. Files Created & Modified

- **Created:** `alembic/versions/1339dd4aaad1_phase8_conversation_and_knowledge.py`, `tests/test_phase8.py`, `PHASE8_CHANGELOG.md`
- **Modified:** `database/models.py`, `database/schemas.py`, `database/repositories.py`, `rag/config.py`, `rag/qdrant_store.py`, `rag/chain.py`, `app/services/chat_service.py`, `app/routes/chat.py`, `app/routes/conversations.py`, `app/routes/documents.py`, `.env.example`, `AI_CONTEXT.md`, `DATABASE_SCHEMA.md`, `README.md`

---

## 5. Test Results & Known Limitations

- Command: `python -m pytest tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py tests/test_phase4.py tests/test_phase5.py tests/test_phase6.py tests/test_phase7.py tests/test_phase8.py -v --tb=short`
- Result: **148 passed** (32 Phase 1 + 53 Phase 2 + 21 Phase 3 + 11 Phase 4 + 8 Phase 5 + 8 Phase 6 + 10 Phase 7 + 5 Phase 8 tests).
- Known limitation: End-to-end tests use SQLite, in-memory Qdrant, and mocked LLM/embedding responses; live PostgreSQL + Qdrant Cloud + OpenRouter latency and concurrency were not benchmarked in this run.
