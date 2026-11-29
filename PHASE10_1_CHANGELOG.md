# Phase 10.1 Changelog — UI, Document Management, Model Selection & Usage Management

## 1. Conversation-Specific Document Management & Library Enhancements

- **Frontend (`frontend/src/pages/ChatPage.tsx`, `frontend/src/pages/DocumentsPage.tsx`)**:
  - Each conversation loads its own attachments via `GET /conversations/{id}/documents` (`['conv-docs', activeConvId]`). Starting a **New Conversation** begins with an empty attachment list and never inherits previous conversation documents.
  - Added a `+` attachment menu beside the chat composer with **Upload from device** and **Choose from Document Library** (searchable library modal).
  - Selected documents render above the composer with `filename`, `status`, and a detach (`X`) action (`DELETE /conversations/{id}/documents/{docId}`), which removes only the conversation association without deleting the library document.
  - Added **Attach to Chat** action in `DocumentsPage.tsx` to start a conversation from any processed library document.
- **Document Deletion Consistency (`app/services/document_service.py`)**:
  - Permanent deletion (`DELETE /documents/{id}`) verifies ownership, removes Qdrant vectors (`doc_name` and `document_id`), deletes the original file from Supabase Storage (`storage_key`) or local storage, and removes the PostgreSQL record (cascading `conversation_documents`).
  - Partial external deletion failures mark `status='failed'` with a safe error message and return `502` so deletion can be retried without leaving misleading state.

---

## 2. Guest & Registered-User Storage Lifecycle

- **Previous defaults verified before modification:** `GUEST_SESSION_EXPIRE_HOURS=24` (1440 min) and `GUEST_CLEANUP_INTERVAL_MINUTES=60`.
- **Updated defaults:** `GUEST_SESSION_TTL_MINUTES=30` (`app/services/guest_service.py`) and `GUEST_CLEANUP_INTERVAL_MINUTES=5` (`app/main.py`).
- **Multi-worker safe cleanup (`app/services/cleanup_service.py`):** Uses PostgreSQL `pg_try_advisory_lock(847291)` during scheduled cleanup, removing expired guest sessions, conversations, messages, usage records, Supabase Storage objects (if any), local temp files, and Qdrant vectors while preserving registered-user and active guest data.

---

## 3. Model Selection (`app/core/models_config.py`, `rag/chain.py`)

Verified OpenRouter models in the administrator-approved catalog:
- `nvidia/nemotron-3.5-lightning:free` — Free (`is_free=True`, `guest_allowed=True`, `user_allowed=True`)
- `google/gemini-2.5-flash-lite` — Balanced (`is_free=False`, `guest_allowed=False`, `user_allowed=True`)
- `anthropic/claude-sonnet-4.6` — Premium (`is_free=False`, `guest_allowed=False`, `user_allowed=True`)

- Backend validates `model_id` on `POST /conversations`, `PATCH /conversations/{id}`, and `POST /ask` (`400` for unknown models, `403` for guest paid-model attempts).
- Conversation `model_id` is persisted and retained when switching conversations.
- Provider errors (`429` rate limit, `402` credits, `400` context length, `504` timeout) surface clear messages without silently switching to a paid model.

---

## 4. Usage Accounting & Quotas (`app/services/usage_service.py`, `app/routes/models_usage.py`, `frontend/src/pages/UsagePage.tsx`)

- **Endpoints:** `GET /models` and `GET /usage`.
- **Environment variables (`.env.example`):**
  - `GUEST_FREE_REQUEST_LIMIT=20`
  - `USER_FREE_REQUEST_LIMIT=100`
  - `USER_PAID_REQUEST_BUDGET=5.0`
  - `ENABLE_GUEST_PAID_MODELS=false`
- **Atomic quota enforcement:** Conditional SQL `UPDATE ... WHERE ... < limit` prevents concurrent requests from exceeding quotas.
- **Usage Dashboard (`/usage`):** Shows free requests used/remaining, total tokens, paid spending vs budget, per-model breakdown, recent history, and optional platform-wide OpenRouter account info (explicitly separated from personal quotas).

---

## 5. Database Migration & Streamlit

- **Migration:** `4fd7bdfc4a4b_phase10_1_models_and_usage.py` applied cleanly to Supabase PostgreSQL (`conversations.model_id`, `messages.model_id`, `guest_sessions.requests_used`, `users.free_requests_used`, `users.paid_spend_usd`, `usage_records`).
- **Streamlit (`app.py`):** Preserved as a guest-only interface using `requests.Session()`, creating a guest session + guest conversation and attaching uploaded documents to that conversation.

---

## 6. Monitoring & Vercel Deployment Prep

- **Qdrant Cloud Health Check (`.github/workflows/qdrant-health-check.yml`):** Daily GitHub Actions check (using `QDRANT_URL` and `QDRANT_API_KEY` secrets, never printing credentials) verifying `/collections` and `developer_docs` (1536 dims, `Cosine` distance) in read-only mode. Per Qdrant Cloud's Free Tier policy, clusters suspend after 1 week without use (deleted after 4 weeks), and read-only API requests count as qualifying activity.
- **Vercel Frontend Preparation (`frontend/vercel.json`, `app/routes/auth.py`, `app/routes/guest.py`, `.env.example`):** Added SPA fallback rewrite (`/(.*) -> /index.html`), documented `VITE_API_BASE_URL` and `CORS_ORIGINS`, and added configurable `AUTH_COOKIE_SAMESITE` / `GUEST_COOKIE_SAMESITE` (default `lax`; set `none` with `*_COOKIE_SECURE=true` for cross-origin HTTPS Vercel -> Render cookies).

---

## 7. Test & Build Results

- **Backend (`tests/test_phase1.py`–`test_phase10_1.py` + `test_supabase_storage.py`):** **165 passed** (mocked/unit/SQLite integration).
- **Frontend (`npm run build` & `npm test`):** TypeScript + Vite production build succeeded; **9 passed** in `src/test/App.test.tsx` (mocked API).
- **Live Dev Verification:** Verified 3-layer guest cleanup (local temp files, PostgreSQL records, Qdrant vectors filtered by `guest_session_id` + `document_id`) while preserving registered-user Supabase Storage objects, PostgreSQL records, and Qdrant vectors.
