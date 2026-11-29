# 🗄️ Database Schema & Data Relationships

> **Developer Onboarding RAG Platform (Phase 2)**
> This document describes the relational PostgreSQL schema, the ChromaDB vector store, and how they work together.

---

## 📦 Storage Overview

The platform uses three storage layers:

| Layer | Technology | Purpose |
|---|---|---|
| **Relational Store** | PostgreSQL (via SQLAlchemy 2.x + Alembic; SQLite fallback for local dev) | Users, document metadata/status, conversations, and chat messages |
| **Vector Store (Primary)** | [Qdrant](https://qdrant.tech/) | Document chunk embeddings (`1536`-dim cosine) + tenant ownership payloads (`owner_id`, `guest_session_id`, `document_id`) |
| **Vector Store (Legacy Migration Source)** | [ChromaDB](https://www.trychroma.com/) (`PersistentClient`) | Preserved read-only for `scripts/migrate_chroma_to_qdrant.py` |
| **File System** | Local disk (`data/uploads/`) | Raw uploaded files (PDF, TXT, MD) |

---

## 🗂️ Relational Schema (PostgreSQL / SQLAlchemy)

Defined in `database/models.py` and managed via Alembic (`alembic/versions/5f0ab13f18a9_initial_phase2_schema.py`).

### 1. `users`
| Column | Type | Constraints / Default | Description |
|---|---|---|---|
| `id` | `Integer` | `PK, autoincrement` | User ID |
| `email` | `String(255)` | `NOT NULL, UNIQUE, INDEX` | User email (or guest placeholder) |
| `password_hash` | `String(255)` | `NULLABLE` | Placeholder for Phase 3 authentication |
| `is_active` | `Boolean` | `NOT NULL, default=True` | Account active flag |
| `is_guest` | `Boolean` | `NOT NULL, default=False` | Guest session indicator |
| `created_at` | `DateTime(tz)` | `NOT NULL, default=utcnow` | Creation timestamp |
| `updated_at` | `DateTime(tz)` | `NOT NULL, onupdate=utcnow` | Last update timestamp |

### 2. `documents`
| Column | Type | Constraints / Default | Description |
|---|---|---|---|
| `id` | `Integer` | `PK, autoincrement` | Document ID |
| `owner_id` | `Integer` | `FK -> users.id (ON DELETE SET NULL), NULLABLE, INDEX` | Owner user ID |
| `guest_session_id` | `Integer` | `FK -> guest_sessions.id (ON DELETE CASCADE), NULLABLE, INDEX` | Guest session ID |
| `filename` | `String(512)` | `NOT NULL` | Display filename (never used as storage key) |
| `file_type` | `Enum('pdf','txt','md')` | `NOT NULL` | File extension type |
| `storage_path` | `String(1024)` | `NOT NULL` | Legacy/guest path or opaque storage key |
| `storage_backend` | `String(32)` | `NOT NULL, default='local'` | `local`, `supabase`, or `s3` |
| `storage_key` | `String(1024)` | `NULLABLE, INDEX` | Opaque persistent storage key (`users/<id>/<uuid>.<ext>`) |
| `file_size` | `Integer` | `NOT NULL, default=0` | File size in bytes |
| `content_type` | `String(255)` | `NULLABLE` | Validated MIME type |
| `chroma_doc_name` | `String(512)` | `NOT NULL` | Cross-reference key matching ChromaDB `doc_name` |
| `chunk_count` | `Integer` | `NOT NULL, default=0` | Number of indexed chunks |
| `status` | `Enum('pending','uploaded','processing','processed','indexed','failed')` | `NOT NULL, default='pending'` | Ingestion lifecycle state |
| `error_message` | `String(512)` | `NULLABLE` | Sanitized processing error message |
| `created_at` | `DateTime(tz)` | `NOT NULL, default=utcnow` | Creation timestamp |
| `updated_at` | `DateTime(tz)` | `NOT NULL, onupdate=utcnow` | Last update timestamp |

**Indexes:** `ix_documents_owner_filename (owner_id, filename)`.

### 3. `conversations`
| Column | Type | Constraints / Default | Description |
|---|---|---|---|
| `id` | `Integer` | `PK, autoincrement` | Conversation ID |
| `owner_id` | `Integer` | `FK -> users.id (ON DELETE SET NULL), NULLABLE, INDEX` | Owner user ID |
| `title` | `String(512)` | `NOT NULL, default='New Conversation'` | Conversation title |
| `created_at` | `DateTime(tz)` | `NOT NULL, default=utcnow` | Creation timestamp |
| `updated_at` | `DateTime(tz)` | `NOT NULL, onupdate=utcnow` | Last update timestamp |

### 4. `messages`
| Column | Type | Constraints / Default | Description |
|---|---|---|---|
| `id` | `Integer` | `PK, autoincrement` | Message ID |
| `conversation_id` | `Integer` | `FK -> conversations.id (ON DELETE CASCADE), NOT NULL, INDEX` | Parent conversation ID |
| `role` | `Enum('user','assistant')` | `NOT NULL` | Turn author |
| `content` | `Text` | `NOT NULL` | Message text |
| `sources_json` | `Text` | `NULLABLE` | JSON-serialized list of cited sources |
| `request_id` | `String(128)` | `NULLABLE, INDEX` | Idempotency key for safe retries |
| `created_at` | `DateTime(tz)` | `NOT NULL, default=utcnow` | Creation timestamp |

### 6. `usage_records`
| Column | Type | Constraints / Default | Description |
|---|---|---|---|
| `id` | `Integer` | `PK, autoincrement` | Usage record ID |
| `owner_id` | `Integer` | `FK -> users.id (ON DELETE CASCADE), NULLABLE, INDEX` | Registered user ID |
| `guest_session_id` | `Integer` | `FK -> guest_sessions.id (ON DELETE CASCADE), NULLABLE, INDEX` | Guest session ID |
| `model_id` | `String(128)` | `NOT NULL, INDEX` | Approved OpenRouter model ID |
| `pricing_tier` | `String(32)` | `NOT NULL` | `free` or `paid` |
| `input_tokens`, `output_tokens`, `total_tokens` | `Integer` | `NOT NULL, default=0` | Token counts |
| `estimated_cost` | `Float` | `NOT NULL, default=0.0` | Provider-reported or locally estimated USD cost |
| `cost_source` | `String(32)` | `NOT NULL, default='estimated'` | `provider` or `estimated` |
| `status` | `String(32)` | `NOT NULL` | `success` or `failed` |
| `error_code` | `String(64)` | `NULLABLE` | Sanitized provider error code |
| `created_at` | `DateTime(tz)` | `NOT NULL, default=utcnow, INDEX` | Timestamp |

### 7. `conversation_documents`
| Column | Type | Constraints / Default | Description |
|---|---|---|---|
| `id` | `Integer` | `PK, autoincrement` | Association ID |
| `conversation_id` | `Integer` | `FK -> conversations.id (ON DELETE CASCADE), NOT NULL, INDEX` | Conversation ID |
| `document_id` | `Integer` | `FK -> documents.id (ON DELETE CASCADE), NOT NULL, INDEX` | Document ID |
| `created_at` | `DateTime(tz)` | `NOT NULL, default=utcnow` | Creation timestamp |

### Entity Relationships

```mermaid
erDiagram
    users ||--o{ documents : "owns (SET NULL)"
    users ||--o{ conversations : "owns (SET NULL)"
    conversations ||--o{ messages : "contains (CASCADE)"
```

---

## 🔍 Vector Store (ChromaDB)

Collection `developer_docs` persisted at `data/chroma/` using `hnsw:space = "cosine"`.

| ChromaDB Field | Type | Description |
|---|---|---|
| `id` | `string (sha1 hex)` | Deterministic chunk ID derived from `doc_name` and chunk index |
| `documents` | `string` | Chunk text (900 chars max, 150 overlap) |
| `embeddings` | `float[384]` | Vector from `BAAI/bge-small-en-v1.5` |
| `metadatas.source` | `string` | Citation string (e.g. `guide.pdf, page 3` or `readme.txt`) |
| `metadatas.doc_name` | `string` | Document identifier matching `documents.chroma_doc_name` |

Multiple documents coexist in `developer_docs`; re-uploading a document replaces only its own chunks without affecting other documents.

---

## 🌐 API Endpoints (Phase 2)

| Endpoint | Method | Description |
|---|---|---|
| `/` | `GET` | Basic liveness message |
| `/health` | `GET` | Database + ChromaDB health status |
| `/upload` | `POST` | Upload, chunk, embed, and track a document |
| `/documents` | `GET` | List tracked documents |
| `/documents/{doc_id}` | `GET` | Get a single document record |
| `/ask` | `POST` | Run RAG query (optionally persists to `conversation_id`) |
| `/conversations` | `POST` | Create a conversation |
| `/conversations/{conv_id}` | `GET` | Get conversation details |
| `/conversations/{conv_id}` | `DELETE` | Delete conversation and cascade messages |
| `/conversations/{conv_id}/messages` | `GET` | List messages in a conversation |
| `/conversations/{conv_id}/messages` | `POST` | Append a message to a conversation |
