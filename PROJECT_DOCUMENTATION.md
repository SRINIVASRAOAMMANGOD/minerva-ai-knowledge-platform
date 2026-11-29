# MINERVA — Project Documentation

> **Tagline:** *Intelligence beyond information.*
> **Product:** Multi-Domain AI Knowledge Platform

---

## 1. Project Overview and Objectives

**MINERVA** is a full-stack, multi-user Retrieval-Augmented Generation (RAG) knowledge platform that enables users to upload documents across multiple domains, organize them into persistent or temporary libraries, attach them to specific conversations, choose approved LLM models, and ask grounded questions with source citations.

Key objectives:
- **Grounded Accuracy:** Answer user questions strictly from uploaded document context with explicit `[Source: ...]` citations and hallucination prevention.
- **Multi-Domain Adaptability:** Tailor AI system prompts to document categories (*Technical / Engineering*, *Academic / Educational*, *Business / Professional*, *Legal / Policies / Regulations*, *General / Personal Documents*, and *Others* with user-defined purpose descriptions).
- **Strict Tenant Isolation:** Isolate every registered user and guest session across PostgreSQL, Supabase Storage, and Qdrant Cloud.
- **Transparent Quotas & Cost Control:** Enforce atomic per-user and per-session request/budget limits while surfacing real OpenRouter provider token/cost metrics.

---

## 2. Evolution from Developer Onboarding Assistant to MINERVA

MINERVA began as a single-user **Developer Onboarding Assistant** built with a minimal FastAPI entrypoint (`api.py`), local ChromaDB, and a Streamlit UI (`app.py`). Over Phases 1–10.2, it evolved into a generalized multi-domain platform:

- **Phase 1:** Stabilized RAG chunking, OpenRouter embeddings/chat calls, retry handling, and evaluation.
- **Phase 2:** Introduced modular FastAPI (`app/`), SQLAlchemy 2.0 ORM (`database/`), and Alembic migrations.
- **Phase 3:** Added Argon2id password hashing, HS256 JWT access/refresh tokens, token rotation, and revocation.
- **Phase 4:** Added cryptographically secure guest sessions (`HttpOnly` cookies), isolated guest temp uploads, and automated cleanup.
- **Phase 5:** Added persistent document lifecycle states, opaque storage keys, MIME/magic-byte validation, and S3/Supabase/local storage backends.
- **Phase 6:** Migrated primary vector storage to Qdrant Cloud (`1536`-dim cosine) with mandatory payload indexes and tenant isolation filters (preserving ChromaDB as a read-only migration source).
- **Phase 7:** Added hybrid vector + lexical reranking, cosine-distance deduplication, bounded context/history assembly, and retrieval evaluation.
- **Phase 8:** Added conversation-scoped document associations (`conversation_documents`), paginated history/library APIs, and idempotent `request_id` retries.
- **Phase 9:** Built the React 18 + TypeScript + Vite + Tailwind CSS + TanStack Query frontend (`frontend/`).
- **Phase 10:** Verified end-to-end integration, security, and latency against live Supabase PostgreSQL, Supabase Storage, Qdrant Cloud, and OpenRouter.
- **Phase 10.1:** Added per-conversation attachment management, `+` attachment menu with Library Picker, approved OpenRouter model catalog (`GET /models`), atomic quota enforcement (`GET /usage`), Usage Dashboard, 30-minute guest TTL / 5-minute advisory-locked cleanup, Qdrant GitHub Actions health checks, and Vercel deployment preparation.
- **Phase 10.2 & Consolidation:** Hardened cross-user/guest isolation, enforced fresh guest sessions on page refresh, added 6 document categories + category-specific system prompts, multi-file upload queue with real backend stage tracking, monochrome MINERVA branding/favicon, and consolidated documentation.

---

## 3. Features and Supported Document Categories

- **Document Formats:** PDF (`.pdf`), Plain Text (`.txt`), and Markdown (`.md`) with magic-byte/MIME validation (`MAX_UPLOAD_SIZE_MB=10`).
- **6 Document Categories (`app/core/prompt_config.py`):**
  1. `technical` — *Technical / Engineering* (architecture, codebases, APIs, troubleshooting)
  2. `academic` — *Academic / Educational* (step-by-step teaching, study guides, exam prep)
  3. `business` — *Business / Professional* (executive summaries, metrics, report analysis)
  4. `legal` — *Legal / Policies / Regulations* (clauses, obligations, compliance with informational-only disclaimer)
  5. `general` — *General / Personal Documents* (summarization, extraction, general Q&A; default for existing docs)
  6. `others` — *Others* (custom purpose description, sanitized and bounded to 500 characters)
- **Multi-File Upload & Real-Time Stages:** Select multiple files at once; track real backend stages (`Uploading document` → `Extracting text` → `Splitting into chunks` → `Generating embeddings` → `Indexing document` → `Completed` / `Failed`) with independent per-file retry.
- **Conversation-Scoped Knowledge:** Attach/detach documents per conversation; combine multiple categories in one conversation; update categories via `PATCH /documents/{id}/category` without re-embedding.

---

## 4. Technology Stack

| Layer | Technology |
|---|---|
| **Backend API** | Python 3.13, FastAPI, Uvicorn |
| **Frontend (Primary)** | React 18, TypeScript, Vite 6, Tailwind CSS 4, TanStack Query, React Router 6, Axios |
| **Frontend (Legacy)** | Streamlit (`app.py`, guest-only compatibility) |
| **Relational DB & Migrations** | Supabase PostgreSQL (SQLite fallback in unit tests), SQLAlchemy 2.x, Alembic |
| **Vector Database** | Qdrant Cloud (`developer_docs`, 1536-dim Cosine); ChromaDB preserved read-only for migration |
| **Object Storage** | Supabase Storage (private `RAG` bucket); local & S3 backends also supported |
| **LLM & Embeddings** | OpenRouter (`text-embedding-3-small` embeddings; approved chat models) |
| **Auth & Security** | PyJWT (`HS256`), Argon2id (`argon2-cffi`), `HttpOnly` cookies, PostgreSQL advisory locks |

---

## 5. High-Level System Architecture

```text
React Frontend (Vite / Vercel) ──HTTPS + Cookies/Bearer──▶ FastAPI Backend (Uvicorn / Render)
                                                              ├──▶ Supabase PostgreSQL (Users, Docs, Convs, Usage)
                                                              ├──▶ Supabase Storage (Private 'RAG' Bucket - Registered Users)
                                                              ├──▶ Local Ephemeral Dir (data/guest_uploads/ - Guests)
                                                              ├──▶ Qdrant Cloud ('developer_docs' - 1536-dim Cosine Vectors)
                                                              └──▶ OpenRouter API (Embeddings & Approved Chat Models)
```

---

## 6. Detailed RAG Pipeline

1. **Ingestion (`app/services/document_service.py`, `rag/documents.py`):**
   - Validates filename, extension, MIME/magic bytes, and size.
   - Extracts text (`pypdf.PdfReader` for PDFs; UTF-8 decode for TXT/MD) and cleans whitespace/control artifacts.
   - Splits text with `RecursiveCharacterTextSplitter` (`CHUNK_SIZE=900`, `CHUNK_OVERLAP=150`).
   - Generates 1536-dim embeddings via `rag/embeddings.py` (`text-embedding-3-small`).
   - Upserts deterministic UUID5 points into Qdrant (`rag/qdrant_store.py`) with payload (`document_id`, `owner_id`, `guest_session_id`, `chunk_index`, `filename`, `source`, `doc_name`, `text`).
2. **Retrieval & Reranking (`rag/qdrant_store.py`, `rag/reranker.py`):**
   - Builds strict `Filter` enforcing `(owner_id == user.id AND guest_session_id IS NULL)` or `(guest_session_id == guest.id AND owner_id IS NULL)`, narrowed by `document_ids` when inside a conversation.
   - Empty attached document list (`document_ids == []`) returns `[]` immediately (no cross-document leak).
   - Filters by `SCORE_THRESHOLD`, deduplicates near-identical chunks (`DEDUP_SIMILARITY_THRESHOLD=0.9`), and reranks via hybrid vector + lexical scoring (`RERANK_VECTOR_WEIGHT=0.7`).
3. **Context & Generation (`rag/chain.py`):**
   - Assembles bounded `Document Context` (`MAX_CONTEXT_CHARS=12000`, `MAX_CONTEXT_CHUNKS=6`) and `Conversation History` (`CONVERSATION_HISTORY_TURNS=6`, `MAX_HISTORY_CHARS=3000`).
   - Builds category-specific system prompt (`build_system_prompt`), calls OpenRouter with `tenacity` retries on network errors, and returns answer, sorted deduplicated sources, and provider token/cost usage.

---

## 7. Backend Architecture and Module Responsibilities

- `app/main.py`: FastAPI app factory, CORS middleware, lifespan scheduler for 5-minute guest cleanup, router registration.
- `app/core/security.py`: Argon2id hashing/verification, HS256 JWT encode/decode with `jti`.
- `app/core/models_config.py`: Approved OpenRouter model catalog, pricing, eligibility, and quota getters.
- `app/core/prompt_config.py`: 6 document categories, description sanitization, and immutable-security prompt builder.
- `app/dependencies/auth.py`: `get_actor`, `require_actor`, `get_current_active_user`, `get_current_guest_session`.
- `app/routes/`: `auth.py`, `guest.py`, `documents.py`, `conversations.py`, `chat.py`, `models_usage.py`, `health.py`.
- `app/services/`: `auth_service.py`, `guest_service.py`, `document_service.py`, `storage_service.py`, `cleanup_service.py`, `chat_service.py`, `usage_service.py`.
- `database/`: `engine.py`, `models.py`, `repositories.py`, `schemas.py`.
- `rag/`: `config.py`, `documents.py`, `embeddings.py`, `qdrant_store.py`, `reranker.py`, `chain.py`, `store.py` (legacy ChromaDB).

---

## 8. Frontend Architecture and Page Responsibilities

- `frontend/src/contexts/AuthContext.tsx`: Checks `GET /auth/me` on mount; preserves registered sessions across refresh, while starting a fresh isolated guest session (`POST /guest/session`) on every full page refresh for guests.
- `frontend/src/layouts/AppLayout.tsx` & `Sidebar.tsx`: Collapsible sidebar, mobile drawer, `last_chat_path` tracking, `Back` button, monochrome `<BrandLogo />`.
- `frontend/src/pages/ChatPage.tsx`: Lovable-inspired ambient empty state with centered floating composer, active conversation cards with Markdown & citations, `+` category/upload menu, multi-file upload queue with live stage polling & per-file retry, Library Picker modal, Model Selector, and live Quota badge.
- `frontend/src/pages/DocumentsPage.tsx`: Paginated library, filename search, status filter, multi-file upload with category + stages, inline category editing, attach-to-new-chat, download (registered), retry, and delete.
- `frontend/src/pages/UsagePage.tsx`: Application quota progress, token consumption, paid budget tracking, approved model cards, per-model breakdown, recent history, and labeled platform-wide OpenRouter key stats.
- `frontend/src/pages/ProfilePage.tsx`, `LoginPage.tsx`, `RegisterPage.tsx`: Profile management with `Back to Chat`, plus sign-in/registration/guest entry.

---

## 9. Database Schema and Entity Relationships

Managed by SQLAlchemy (`database/models.py`) and Alembic (`8720899f8996 (head)`):
1. `users`: `id`, `email` (unique), `full_name`, `password_hash`, `is_active`, `is_guest`, `free_requests_used`, `paid_spend_usd`, timestamps.
2. `guest_sessions`: `id`, `session_token_hash` (unique SHA-256), `is_active`, `requests_used`, `expires_at`, `created_at`.
3. `documents`: `id`, `owner_id` (FK `users`), `guest_session_id` (FK `guest_sessions`, CASCADE), `filename`, `file_type`, `storage_path`, `storage_backend`, `storage_key`, `file_size`, `content_type`, `chroma_doc_name`, `chunk_count`, `category` (default `'general'`), `category_description`, `status`, `error_message`, timestamps.
4. `conversations`: `id`, `owner_id`, `guest_session_id`, `title`, `model_id`, timestamps.
5. `messages`: `id`, `conversation_id` (CASCADE), `role` (`user`/`assistant`), `content`, `sources_json`, `model_id`, `request_id`, `created_at`.
6. `conversation_documents`: `id`, `conversation_id` (CASCADE), `document_id` (CASCADE), `created_at`.
7. `usage_records`: `id`, `owner_id`, `guest_session_id`, `model_id`, `pricing_tier` (`free`/`paid`), `input_tokens`, `output_tokens`, `total_tokens`, `estimated_cost`, `cost_source` (`provider`/`estimated`), `status` (`success`/`failed`), `error_code`, `created_at`.
8. `refresh_tokens` & `revoked_tokens`: JWT refresh rotation and JTI revocation tracking.

**Alembic Revision Chain:**
`5f0ab13f18a9` (Phase 2) → `d0a141f7f82b` (Phase 3) → `f66ded1373e1` (Phase 4) → `efad980102d4` (Phase 5) → `1339dd4aaad1` (Phase 8) → `923ebde84212` (Phase 10 enum) → `4fd7bdfc4a4b` (Phase 10.1 models/usage) → `8720899f8996` (Phase 10.2 document categories).

---

## 10. Qdrant Collections, Vectors and Metadata

- **Collection:** `developer_docs` (`dimension=1536`, `distance=Cosine`).
- **Payload Indexes:** `owner_id` (integer), `guest_session_id` (integer), `document_id` (integer), `doc_name` (keyword).
- **Legacy ChromaDB:** Preserved read-only; migrate existing chunks via `python -m scripts.migrate_chroma_to_qdrant`.

---

## 11. Supabase Database and Storage Integration

- **PostgreSQL:** Connected via `DATABASE_URL` (`psycopg2-binary`), supporting Alembic migrations and PostgreSQL advisory lock `pg_try_advisory_lock(847291)` for multi-worker guest cleanup.
- **Supabase Storage (`app/services/storage_service.py`):** Enabled when `STORAGE_BACKEND=supabase` using `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (supports `sb_secret_...` and legacy service-role JWTs), and private bucket `SUPABASE_STORAGE_BUCKET=RAG`. Registered users store files under opaque keys `users/<owner_id>/<uuid>.<ext>`. Never generates public URLs.

---

## 12. Authentication and Guest-Session Management

- **Registered Users:** Argon2id password hashing; short-lived `access_token` (`15m`) + rotated `refresh_token` (`7d`) in `HttpOnly` cookies and Bearer headers; reuse of rotated refresh tokens revokes active sessions.
- **Guest Sessions:** 256-bit `secrets.token_urlsafe(32)` stored as SHA-256 hash in `guest_sessions` with `GUEST_SESSION_TTL_MINUTES=30`. Full page refresh creates a fresh guest session in React. Expired guests immediately receive `401` and are cleaned up every `5` minutes (`GUEST_CLEANUP_INTERVAL_MINUTES=5`).

---

## 13. Document Upload, Processing and Deletion Lifecycle

- **Upload:** Validated -> saved (`SupabaseStorageBackend` for registered users; `data/guest_uploads/<id>/` for guests) -> extracted -> chunked -> embedded -> indexed in Qdrant.
- **Deletion (`DELETE /documents/{id}`):** Verifies ownership -> deletes Qdrant vectors (`doc_name` and `document_id`) -> deletes Supabase Storage object / local file -> deletes PostgreSQL row (cascading `conversation_documents`). If an external deletion step fails, marks `status='failed'` and returns `502` so deletion remains retryable.

---

## 14. Document-Specific System Prompts

`build_system_prompt` in `app/core/prompt_config.py` prepends immutable grounding and anti-prompt-injection rules, then appends guidance tailored to the category (or multiple categories) of documents attached to the conversation.

---

## 15. Model Selection and Usage Tracking

- **Approved Models (`app/core/models_config.py`):**
  - `nvidia/nemotron-3.5-lightning:free` (Free, guests & users)
  - `google/gemini-2.5-flash-lite` (Balanced paid, users only)
  - `anthropic/claude-sonnet-4.6` (Premium paid, users only)
- **Quotas:** `GUEST_FREE_REQUEST_LIMIT=10`, `USER_FREE_REQUEST_LIMIT=50`, `USER_PAID_REQUEST_BUDGET=5.0`, `ENABLE_GUEST_PAID_MODELS=false`.
- **Atomic Enforcement (`app/services/usage_service.py`):** Conditional SQL `UPDATE` reserves quota before LLM calls and releases reservations if the LLM is skipped (empty context) or fails (`429`/`402`/`400`/network error). `by_model` aggregates only `status == "success"` requests.

---

## 16. Security and Tenant-Isolation Rules

- Anonymous requests are rejected (`401`) on all document, conversation, chat, model, and usage endpoints.
- Registered-user and guest namespaces are mutually exclusive across API dependencies, SQLAlchemy repository queries, Supabase Storage keys, and Qdrant payload filters.
- `CORS_ORIGINS`, `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_SAMESITE`, `GUEST_COOKIE_SECURE`, and `GUEST_COOKIE_SAMESITE` are configurable for cross-origin HTTPS deployments.

---

## 17. Environment Variables and Local Setup

See `.env.example` and `frontend/.env.example` for all supported variables (`OPENROUTER_API_KEY`, `DATABASE_URL`, `QDRANT_URL`, `QDRANT_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`, `JWT_SECRET_KEY`, `GUEST_SESSION_TTL_MINUTES`, `GUEST_CLEANUP_INTERVAL_MINUTES`, `GUEST_FREE_REQUEST_LIMIT`, `USER_FREE_REQUEST_LIMIT`, `USER_PAID_REQUEST_BUDGET`, `CORS_ORIGINS`, `VITE_API_BASE_URL`).

---

## 18. API Endpoint Overview

- `GET /health` — DB, Qdrant, and legacy ChromaDB health status.
- `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/me`
- `POST /guest/session`, `GET /guest/session`, `DELETE /guest/session`
- `POST /upload`, `GET /upload/status/{upload_id}`
- `GET /documents`, `GET /documents/library`, `GET /documents/categories`, `GET /documents/{id}`, `PATCH /documents/{id}/category`, `GET /documents/{id}/download`, `POST /documents/{id}/retry`, `DELETE /documents/{id}`
- `GET /conversations`, `POST /conversations`, `GET /conversations/{id}`, `PATCH /conversations/{id}`, `DELETE /conversations/{id}`
- `GET /conversations/{id}/messages`, `GET /conversations/{id}/history`, `POST /conversations/{id}/messages`
- `GET /conversations/{id}/documents`, `POST /conversations/{id}/documents/{doc_id}`, `DELETE /conversations/{id}/documents/{doc_id}`
- `POST /ask`, `GET /models`, `GET /usage`

---

## 19. Testing and Evaluation Methodology

- **Backend Tests (`tests/`):** Pytest suite using in-memory SQLite + in-memory Qdrant + mocked HTTP calls (`test_phase1.py`–`test_phase10_2.py`, `test_supabase_storage.py`).
- **Frontend Tests (`frontend/src/test/App.test.tsx`):** Vitest + React Testing Library with mocked API clients.
- **Live Verification (`evaluation/p10_live_verify.py`, `evaluation/eval_retrieval.py`):** End-to-end verification against live Supabase PostgreSQL, Supabase Storage, Qdrant Cloud, and OpenRouter.

---

## 20. Docker and Deployment Architecture

- **Frontend (Vercel):** `frontend/vercel.json` provides SPA rewrite (`/(.*) -> /index.html`); configure `VITE_API_BASE_URL` to the production FastAPI URL.
- **Backend (Render / Docker):** Run `uvicorn app.main:app --host 0.0.0.0 --port $PORT`; set `CORS_ORIGINS`, `AUTH_COOKIE_SECURE=true`, `AUTH_COOKIE_SAMESITE=none`, `GUEST_COOKIE_SECURE=true`, `GUEST_COOKIE_SAMESITE=none` for cross-origin HTTPS cookies.
- **Dev Container:** `.devcontainer/devcontainer.json` included.

---

## 21. GitHub Actions and Infrastructure Monitoring

- **Main-Repository Workflow (`.github/workflows/qdrant-health-check.yml`):** Named **Qdrant Cloud Health Check** in `SRINIVASRAOAMMANGOD/minerva-ai-knowledge-platform`. Runs approximately every 6 days at `06:00 UTC` (`0 6 */6 * *`) and supports manual `workflow_dispatch` execution using repository-level GitHub Actions Secrets (`QDRANT_URL`, `QDRANT_API_KEY` — never hardcoded or printed).
- **Checks Performed (Read-Only):** Verifies Qdrant cluster connectivity (`GET /collections`), `developer_docs` collection availability (`GET /collections/developer_docs`), vector configuration (`1536` dimensions, `Cosine` distance), and reads `points_count` from the collection information response.
- **No Separate Repo Required:** A separate `qdrant-keepalive` repository is not required for the current setup, and no duplicate workflow should be created.
- **Inactivity Clarification:** While the scheduled read-only health check is verified in the workflow definition, whether these read-only requests reset Qdrant Cloud's Free Tier inactivity timer and prevent cluster suspension/deletion has **not yet been verified** with official Qdrant documentation or support. See [`docs/INFRASTRUCTURE_KEEPALIVE.md`](docs/INFRASTRUCTURE_KEEPALIVE.md) for full details, troubleshooting, API key rotation, and cluster reactivation procedures.

---

## 22. Implementation History (Phases 1–10.2)

- Phases 1–10 established the RAG pipeline, PostgreSQL/Alembic schema, JWT auth, guest sessions, Supabase Storage, Qdrant Cloud isolation, hybrid reranking, conversation-document scoping, React UI, and live verification (including fixing PostgreSQL `doc_status_enum` values in `923ebde84212`).
- Phase 10.1 added approved model selection, atomic quota accounting, Usage Dashboard, 30m/5m guest retention with PostgreSQL advisory locks, Qdrant monitoring workflow, and Vercel prep.
- Phase 10.2 fixed cross-user/guest defense-in-depth, enforced fresh guest sessions on page refresh, added 6 document categories & category-specific prompts, real-time multi-file upload stages, usage reservation release on skipped/failed LLM calls, Lovable-inspired UI redesign, back navigation, and MINERVA branding.

---

## 23. Known Limitations and Future Improvements

- FastAPI reverse-proxy or `slowapi` rate limiting on `/auth/*` and `/upload` is recommended before public production launch.
- Explicit CSRF `Origin`/token validation should accompany `SameSite=None` cross-origin cookies in production.
- Guest uploads currently use local ephemeral storage (`data/guest_uploads/`), which is reset on container restarts in stateless hosts (a 5-minute cleanup still handles running instances).
- Vite bundle emits a `>500 kB` chunk warning; route-level code splitting can optimize initial load further.
