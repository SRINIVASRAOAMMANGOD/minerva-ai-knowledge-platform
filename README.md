# MINERVA

**Intelligence beyond information.**
*Multi-Domain AI Knowledge Platform*

MINERVA is a full-stack Retrieval-Augmented Generation (RAG) knowledge platform that enables users to upload, organize, and converse with documents across multiple domains using context-aware AI, strict tenant isolation, and real-time usage governance.

Originally started as a Developer Onboarding Assistant, MINERVA has evolved into a general-purpose document intelligence platform supporting engineering, academic, business, legal, personal, and custom knowledge workflows.

---

## Problem & Solution

- **Problem:** Generic AI chat tools lack grounding in private documents, mix unrelated files across conversations, and offer little control over model selection, costs, or data retention.
- **Solution:** MINERVA pairs tenant-isolated vector retrieval (Qdrant Cloud) and persistent cloud file storage (Supabase Storage) with conversation-scoped document attachments, category-specific system prompts, approved OpenRouter model selection, and atomic request/spend quotas.

---

## Key Features

- **Multi-Domain Document Intelligence:** Select from 6 document categories (*Technical / Engineering*, *Academic / Educational*, *Business / Professional*, *Legal / Policies / Regulations*, *General / Personal Documents*, and *Others* with custom purpose descriptions) to tailor AI system prompts without re-embedding.
- **Multi-File Upload & Live Stages:** Upload multiple `.pdf`, `.txt`, and `.md` files simultaneously with real backend stage tracking (`Uploading` → `Extracting` → `Chunking` → `Embedding` → `Indexing` → `Completed` / `Failed`) and per-file retry.
- **Conversation-Scoped Knowledge:** Attach or detach documents per conversation, combine multiple document categories in one chat, and preserve conversation state across navigation.
- **Guest & Registered Workspaces:** Instant guest access with 30-minute expiration, fresh session on page refresh, and automated 5-minute cleanup; persistent libraries, downloads, and history for registered users.
- **Model Selection & Quota Governance:** Switch between administrator-approved OpenRouter models per conversation with atomic PostgreSQL quota enforcement and a live Usage & Quotas dashboard (`/usage`).
- **Grounded Answers with Citations:** Hybrid vector + lexical reranking, cosine-distance threshold filtering, bounded history, and `[Source: ...]` citations.

---

## Supported Domains

| Category | Tailored AI Behavior |
|---|---|
| **Technical / Engineering** | Architecture, codebases, APIs, configuration, and troubleshooting |
| **Academic / Educational** | Step-by-step teaching, structured explanations, and exam prep |
| **Business / Professional** | Executive summaries, report analysis, KPIs, and business terminology |
| **Legal / Policies / Regulations** | Clause and compliance explanations with informational-only disclaimers |
| **General / Personal Documents** | Summarization, information extraction, and direct document Q&A |
| **Others** | Custom system guidance built from your sanitized purpose description |

---

## Architecture

```text
React Frontend (Vite / Vercel)
        │  HTTPS (HttpOnly Cookies / Bearer JWT)
        ▼
FastAPI Backend (Uvicorn / Render)
   ├──▶ Supabase PostgreSQL   (Users, Guest Sessions, Documents, Conversations, Usage)
   ├──▶ Supabase Storage      (Private 'RAG' Bucket for Registered Users)
   ├──▶ Qdrant Cloud          ('developer_docs', 1536-dim Cosine + Payload Indexes)
   └──▶ OpenRouter API        (Embeddings & Approved Chat Models)
```

---

## Technology Stack

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS 4, TanStack Query, React Router 6, Axios
- **Backend:** Python 3.13, FastAPI, Uvicorn, SQLAlchemy 2.x, Alembic, Pydantic
- **Databases & Storage:** Supabase PostgreSQL, Supabase Storage (`RAG` bucket), Qdrant Cloud (ChromaDB preserved read-only for migration)
- **AI & Embeddings:** OpenRouter (`text-embedding-3-small` + approved chat models)
- **Auth & Security:** Argon2id (`argon2-cffi`), PyJWT (`HS256`), `HttpOnly` cookies, PostgreSQL advisory locks
- **Legacy UI:** Streamlit (`app.py`, preserved for guest-only backward compatibility)

---

## Installation & Local Setup

### 1. Backend Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt
```

Copy `.env.example` to `.env` and configure your credentials (`OPENROUTER_API_KEY`, `JWT_SECRET_KEY`, `DATABASE_URL`, `QDRANT_URL`, `QDRANT_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`).

Apply database migrations and start FastAPI:

```bash
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173`.

### 3. Legacy Streamlit UI (Optional)

```bash
streamlit run app.py
```

---

## Testing

### Backend (Pytest)

```bash
python -m pytest tests/ -v
```

### Frontend (Build & Vitest)

```bash
cd frontend
npm run build
npm test
```

### Live Integration Verification

```bash
python -m evaluation.p10_live_verify
```

---

## Deployment Overview

- **Frontend (Vercel):** Configured with `frontend/vercel.json` SPA rewrites; set `VITE_API_BASE_URL` to your backend URL.
- **Backend (Render / Docker):** Run `uvicorn app.main:app --host 0.0.0.0 --port $PORT`; set `CORS_ORIGINS`, `AUTH_COOKIE_SECURE=true`, `AUTH_COOKIE_SAMESITE=none`, `GUEST_COOKIE_SECURE=true`, and `GUEST_COOKIE_SAMESITE=none` for cross-origin HTTPS cookies.
- **Monitoring:** `.github/workflows/qdrant-health-check.yml` (**Qdrant Cloud Health Check**) in this repository runs approximately every 6 days at `06:00 UTC` (`0 6 */6 * *`, plus manual `workflow_dispatch`) using `QDRANT_URL` and `QDRANT_API_KEY` secrets to verify cluster connectivity (`GET /collections`), `developer_docs` availability (`GET /collections/developer_docs`), vector config (`1536` dims, `Cosine`), and `points_count`. A separate `qdrant-keepalive` repository is not required.

---

## Documentation

For complete architecture, database schema, security rules, API endpoints, and Phase 1–10.2 implementation history, see **[PROJECT_DOCUMENTATION.md](PROJECT_DOCUMENTATION.md)** and **[structure.txt](structure.txt)**.

For Qdrant Cloud Free Tier policy, health-check details, inactivity-reset caveats, API key rotation, and cluster reactivation instructions, see **[docs/INFRASTRUCTURE_KEEPALIVE.md](docs/INFRASTRUCTURE_KEEPALIVE.md)**.
