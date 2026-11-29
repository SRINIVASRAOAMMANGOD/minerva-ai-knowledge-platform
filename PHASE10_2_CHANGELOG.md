# Phase 10.2 Changelog — Document Security, Guest Session Isolation & Document-Specific AI Prompts

## 1. Cross-User Document Access Hardening
- **Repository-Level Defense-in-Depth (`database/repositories.py`):**
  - `ConversationRepository.list_documents` and `ConversationRepository.list_document_ids` now accept `owner_id` / `guest_session_id` and join `Document` to filter strictly to documents owned by the caller (`owner_id` with `guest_session_id IS NULL`, or `guest_session_id` with `owner_id IS NULL`).
- **Route & Service Enforcement (`app/routes/conversations.py`, `app/routes/documents.py`, `app/services/chat_service.py`):**
  - `GET /conversations/{conv_id}/documents` and `ask()` pass the caller's `owner_id` / `guest_session_id` into `list_documents`.
  - `_verify_document_ownership` and `_get_owned_document` reject guessed document IDs across Guest A <-> Guest B, Guest <-> Registered User, and User 1 <-> User 2 with `403 Forbidden`.
- **Auth Cookie Transition (`app/routes/auth.py`):**
  - `POST /auth/login` and `POST /auth/register` explicitly clear any stale `guest_session_id` cookie.

---

## 2. Guest Session Behavior on Page Refresh
- **Frontend Session Bootstrap (`frontend/src/contexts/AuthContext.tsx`):**
  - Registered users (`authApi.getMe()` succeeds) retain their authenticated session, conversations, and documents across refreshes.
  - Guests (`authApi.getMe()` fails) no longer call `authApi.getGuestSession()`. Every full page refresh calls `authApi.startGuestSession()` to issue a brand-new guest identity, clears the React Query cache, and redirects `/chat/:conversationId` to `/chat`.
  - Previous guest data continues to be cleaned up automatically on the 30-minute TTL / 5-minute cleanup schedule (`GUEST_SESSION_TTL_MINUTES=30`, `GUEST_CLEANUP_INTERVAL_MINUTES=5`).

---

## 3. Document Category Selection & Metadata
- **Categories (`app/core/prompt_config.py`):**
  1. `technical` — Technical / Engineering
  2. `academic` — Academic / Educational
  3. `business` — Business / Professional
  4. `legal` — Legal / Policies / Regulations
  5. `general` — General / Personal Documents (default for existing/unspecified docs)
  6. `others` — Others (supports custom `category_description`, sanitized and bounded to 500 chars)
- **Database & Migration (`database/models.py`, `alembic/versions/8720899f8996_phase10_2_document_categories.py`):**
  - Added `documents.category` (`String(64)`, `server_default='general'`, `NOT NULL`) and `documents.category_description` (`Text`, `NULLABLE`).
  - Applied cleanly to development Supabase PostgreSQL (`8720899f8996 (head)`).
- **API Endpoints (`app/routes/documents.py`, `app/services/document_service.py`):**
  - `POST /upload` accepts `category` and `category_description`.
  - `GET /documents/categories` returns the category catalog.
  - `PATCH /documents/{doc_id}/category` updates a document's category and description without regenerating embeddings.
- **Frontend UI (`frontend/src/utils/documentCategories.ts`, `frontend/src/pages/ChatPage.tsx`, `frontend/src/pages/DocumentsPage.tsx`):**
  - Added category selector and conditional `Others` purpose text box in the chat `+` attachment menu and Document Library upload bar.
  - Displayed category badges on attachment chips and library picker items, plus inline category editing in the Document Library table.

---

## 4. Category-Specific System Prompts (`app/core/prompt_config.py`, `rag/chain.py`, `app/services/chat_service.py`)
- `build_system_prompt(document_categories)` selects tailored instructions for each category (and combines guidance when a conversation includes multiple categories).
- System-level grounding and security rules remain immutable and non-overridable even when custom `Others` descriptions or document contents contain prompt-injection text.
- Preserved existing retrieval, reranking, conversation history, and model-selection pipelines.

---

## 5. Verification Results
- **Backend pytest suite (`tests/test_phase1.py`–`tests/test_phase10_2.py` + `tests/test_supabase_storage.py`):** **174 passed** in 59.16s (unit/mocked/SQLite integration).
- **Frontend production build (`npm run build`):** `tsc -b && vite build` exited with code `0`.
- **Frontend Vitest suite (`npm test`):** **12 passed** in `frontend/src/test/App.test.tsx` (mocked API).
- **Whitespace/formatting (`git diff --check`):** Exited with code `0`.
