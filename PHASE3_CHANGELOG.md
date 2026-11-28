# Phase 3 Changelog — Authentication & User Management

## 1. Architecture Implemented

Added JWT authentication, Argon2 password hashing, refresh token rotation, token revocation, and per-user authorization while preserving the Phase 1/2 modular FastAPI architecture and Streamlit compatibility:

```
app/
├── core/
│   ├── __init__.py
│   └── security.py          # Argon2 hashing + JWT access/refresh creation & validation
├── dependencies/
│   ├── __init__.py
│   └── auth.py              # get_current_user, get_current_active_user, get_optional_current_user
├── routes/
│   ├── auth.py              # /auth/register, /login, /refresh, /logout, /me (GET/PATCH)
│   ├── documents.py         # Protected /documents and /documents/{id}; optional auth on /upload
│   ├── conversations.py     # Protected /conversations/* with strict owner checks
│   └── chat.py              # Optional auth on /ask; enforces ownership when conversation_id is owned
└── services/
    └── auth_service.py      # Registration, login, refresh rotation + reuse detection, logout, profile updates
```

---

## 2. Authentication & Authorization APIs

| Endpoint | Method | Auth | Description |
|---|---|---|---|
| `/auth/register` | `POST` | Public | Register with email + Argon2 password (`201 Created`, `409` on duplicate email) |
| `/auth/login` | `POST` | Public | Authenticate email + password (`200 OK`, `401` invalid, `403` inactive) |
| `/auth/refresh` | `POST` | Public | Rotate refresh token; revokes all user refresh tokens on reuse (`200 OK`, `401` invalid/revoked) |
| `/auth/logout` | `POST` | Optional Bearer + body | Revoke current access token `jti` and/or `refresh_token` (`200 OK`) |
| `/auth/me` | `GET` | Bearer (`get_current_active_user`) | Return authenticated user profile (`200 OK`) |
| `/auth/me` | `PATCH` | Bearer (`get_current_active_user`) | Update `full_name`, `email`, or `password` (`200 OK`, `409` duplicate email) |
| `/documents`, `/documents/{id}` | `GET` | Bearer (`get_current_active_user`) | List/get only caller's documents (`403` on cross-user access) |
| `/conversations/*` | `POST/GET/DELETE` | Bearer (`get_current_active_user`) | Full user isolation (`403` on cross-user access) |
| `/upload`, `/ask` | `POST` | Optional Bearer (`get_optional_current_user`) | Preserves Streamlit compatibility; binds `owner_id` and enforces conversation ownership when authenticated |
| `/`, `/health` | `GET` | Public | Remain publicly accessible |

---

## 3. Files Created & Modified

### Created
- `app/core/__init__.py`, `app/core/security.py`
- `app/dependencies/__init__.py`, `app/dependencies/auth.py`
- `app/services/auth_service.py`
- `app/routes/auth.py`
- `alembic/versions/d0a141f7f82b_phase3_auth_and_tokens.py`
- `tests/test_phase3.py`
- `PHASE3_CHANGELOG.md`

### Modified
- `database/models.py` — added `User.full_name`, `RefreshToken`, `RevokedToken`
- `database/schemas.py` — added `RegisterRequest`, `LoginRequest`, `RefreshRequest`, `LogoutRequest`, `UserUpdate`, `TokenResponse`, `MessageResponse`, and `UserRead.full_name`
- `database/repositories.py` — updated `UserRepository.create`/`update`; added `RefreshTokenRepository` and `RevokedTokenRepository`
- `app/main.py` — registered `auth.router`
- `app/routes/documents.py`, `app/routes/conversations.py`, `app/routes/chat.py` — added auth dependencies and ownership checks
- `tests/test_phase2.py` — added `get_current_active_user` and `get_optional_current_user` overrides in the Phase 2 `client` fixture
- `requirements.txt` — added `argon2-cffi` and `PyJWT`
- `.env.example` — added `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`

---

## 4. Database Migrations

- Revision `d0a141f7f82b` (`phase3_auth_and_tokens`, parent `5f0ab13f18a9`):
  - Adds nullable `users.full_name` (`String(255)`) preserving existing user records.
  - Adds `refresh_tokens` (`id`, `jti` unique indexed, `user_id` FK `users.id` `ON DELETE CASCADE`, `expires_at`, `revoked_at`, `replaced_by_jti`, `created_at`).
  - Adds `revoked_tokens` (`id`, `jti` unique indexed, `token_type`, `expires_at`, `revoked_at`).
- Applied locally with `python -m alembic upgrade head`.

---

## 5. Test Results

- Command: `python -m pytest tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py -v --tb=short`
- Result: **106 passed** (32 Phase 1 + 53 Phase 2 + 21 Phase 3 tests).
