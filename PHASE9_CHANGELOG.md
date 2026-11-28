# Phase 9 Changelog — React Frontend Development

## 1. React Architecture (`frontend/`)

Built a responsive, production-oriented React + TypeScript + Vite + Tailwind CSS + TanStack Query frontend in `frontend/`:

```
frontend/
├── package.json
├── tsconfig.json
├── vite.config.ts
├── .env.example
├── index.html
└── src/
    ├── api/
    │   ├── client.ts          # Axios instance (withCredentials: true), error normalization, 401 refresh interceptor
    │   ├── auth.ts            # /auth/* and /guest/session APIs
    │   ├── chat.ts            # /conversations/* and /ask APIs
    │   └── documents.ts       # /documents/library, /upload, /download, /retry, /delete
    ├── components/
    │   ├── MarkdownRenderer.tsx  # Safe react-markdown + remark-gfm (no raw HTML injection)
    │   └── Sidebar.tsx           # Branding, new chat, search, rename/delete, library/profile nav, logout
    ├── contexts/
    │   └── AuthContext.tsx       # Cookie-backed user & guest session state (no localStorage tokens)
    ├── layouts/
    │   └── AppLayout.tsx         # Desktop sidebar + mobile navigation drawer
    ├── pages/
    │   ├── LoginPage.tsx         # Email/password login + "Continue as Guest"
    │   ├── RegisterPage.tsx      # Account registration
    │   ├── ChatPage.tsx          # Markdown chat, source citations, Enter-to-send, auto-scroll
    │   ├── DocumentsPage.tsx     # Upload validation/progress, search/filter, download, retry, delete
    │   └── ProfilePage.tsx       # View & update user profile (PATCH /auth/me)
    ├── types/api.ts
    ├── utils/fileValidation.ts
    └── test/App.test.tsx
```

---

## 2. Backend Compatibility & Minimal Additions

- **CORS (`app/main.py`, `.env.example`)**: Added `CORSMiddleware` configured via `CORS_ORIGINS` (default `http://localhost:5173,http://127.0.0.1:5173`) with `allow_credentials=True`.
- **HttpOnly Auth Cookies (`app/routes/auth.py`, `app/dependencies/auth.py`)**: `/auth/register`, `/auth/login`, and `/auth/refresh` now set `HttpOnly`, `SameSite=lax` cookies (`access_token`, `refresh_token`) and `/auth/logout` clears them, while preserving full Bearer JWT header/JSON body compatibility. React never stores tokens in `localStorage`.
- **Streamlit (`app.py`)**: Preserved unchanged and operational against the same FastAPI backend.

---

## 3. Build, Run & Test Commands

### Frontend
```bash
cd frontend
npm install
npm run dev      # http://localhost:5173
npm run build    # tsc -b && vite build
npm test         # Vitest + React Testing Library
```

### Results
- **Frontend build (`npm run build`)**: TypeScript check + Vite production bundle succeeded.
- **Frontend tests (`npm test`)**: **6 passed** (`src/test/App.test.tsx`).
- **Backend tests (`tests/test_phase1.py`–`tests/test_phase9_backend.py`)**: **150 passed** (148 Phase 1–8 + 2 Phase 9 CORS/cookie auth tests).

---

## 4. Known Limitations
- Frontend tests mock the API client modules (`authApi`, `chatApi`, `documentsApi`); live browser-to-backend integration requires running `uvicorn app.main:app` and `npm run dev` together.
