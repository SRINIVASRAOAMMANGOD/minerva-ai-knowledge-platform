# Phase 4 Changelog — Guest & Session Management

## 1. Architecture & Session Lifecycle

Added anonymous, ephemeral guest session management isolated from registered-user JWT authentication and data:

```
app/
├── dependencies/
│   └── auth.py                  # Added get_current_guest_session, get_optional_guest_session, get_actor, require_actor
├── routes/
│   ├── guest.py                 # POST /guest/session, GET /guest/session, DELETE /guest/session
│   ├── documents.py             # Guest + user document isolation + DELETE /documents/{doc_id}
│   ├── conversations.py         # Guest + user conversation isolation
│   └── chat.py                  # Ownership checks for both user and guest conversations on /ask
├── services/
│   ├── guest_service.py         # 256-bit cryptographic tokens, SHA-256 hashing, HttpOnly cookie config
│   ├── cleanup_service.py       # Idempotent cleanup of expired/inactive guest sessions, files & vectors
│   └── document_service.py      # Size validation, temp guest upload dir, namespaced ChromaDB doc_name
└── main.py                      # Registered guest.router + background scheduled cleanup lifespan task
```

### Session Lifecycle
1. **Creation (`POST /guest/session`)**: Always generates a fresh `secrets.token_urlsafe(32)` token (preventing session fixation), stores only its SHA-256 hash in `guest_sessions`, and sets an `HttpOnly`, `SameSite=lax` cookie (`guest_session_id`). Raw secrets are never logged or returned in JSON responses.
2. **Validation (`GET /guest/session`)**: Validates token format, SHA-256 lookup, `is_active`, and `expires_at > now`.
3. **Termination (`DELETE /guest/session`)**: Deletes the session's ChromaDB chunks, temporary upload directory (`data/guest_uploads/<id>/`), DB records, and clears the cookie.
4. **Scheduled Cleanup**: FastAPI `lifespan` runs `cleanup_expired_guest_sessions` every `GUEST_CLEANUP_INTERVAL_MINUTES` (default `60`). Cleanup is idempotent and skips any record with `owner_id IS NOT NULL`.

---

## 2. APIs & Environment Variables

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/guest/session` | `POST` | Public | Create guest session & set `HttpOnly` cookie (`201 Created`) |
| `/guest/session` | `GET` | Guest cookie | Validate & return active guest session metadata (`200 OK` / `401`) |
| `/guest/session` | `DELETE` | Guest cookie | Terminate guest session, clean data, clear cookie (`200 OK`) |
| `/upload` | `POST` | Optional JWT or Guest cookie | Validates file type & `MAX_UPLOAD_SIZE_MB`; isolates guest files in `data/guest_uploads/<id>/` |
| `/documents`, `/documents/{doc_id}` | `GET`, `DELETE` | JWT or Guest cookie | Strict ownership enforcement (`403` on cross-guest or guest/user access) |
| `/conversations/*` | `POST/GET/DELETE` | JWT or Guest cookie | Strict ownership enforcement for both users and guests |

### Environment Variables (`.env.example`)
- `GUEST_SESSION_EXPIRE_HOURS` (default `24`)
- `GUEST_COOKIE_NAME` (default `guest_session_id`)
- `GUEST_COOKIE_SECURE` (default `false`; set `true` behind HTTPS)
- `GUEST_CLEANUP_INTERVAL_MINUTES` (default `60`)
- `MAX_UPLOAD_SIZE_MB` (default `10`)

---

## 3. Created & Modified Files

### Created
- `app/services/guest_service.py`
- `app/services/cleanup_service.py`
- `app/routes/guest.py`
- `alembic/versions/f66ded1373e1_phase4_guest_sessions.py`
- `tests/test_phase4.py`
- `PHASE4_CHANGELOG.md`

### Modified
- `database/models.py` — added `GuestSession` and nullable `guest_session_id` FK (`ON DELETE CASCADE`) on `Document` and `Conversation`
- `database/schemas.py` — added `GuestSessionRead` and `guest_session_id` on `DocumentRead` / `ConversationRead`
- `database/repositories.py` — added `GuestSessionRepository`, `DocumentRepository.list_by_guest_session`/`delete`, `ConversationRepository.list_by_guest_session`
- `rag/documents.py`, `rag/store.py` — added `target_dir`/`max_size_bytes` support and `delete_document_chunks`/`doc_name_override`
- `app/dependencies/auth.py`, `app/services/document_service.py`, `app/routes/documents.py`, `app/routes/conversations.py`, `app/routes/chat.py`, `app/main.py`
- `tests/test_phase2.py`, `.env.example`

---

## 4. Test Results

- Command: `python -m pytest tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py tests/test_phase4.py -v --tb=short`
- Result: **117 passed** (32 Phase 1 + 53 Phase 2 + 21 Phase 3 + 11 Phase 4 tests).
