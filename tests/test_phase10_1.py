"""
tests/test_phase10_1.py
Phase 10.1 regression tests — conversation-specific attachments, library attach/detach,
complete & partial deletion, guest TTL retention, model catalog/validation/failures,
and atomic quota/usage accounting.
"""
import os
import shutil
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.models_config import DEFAULT_FREE_MODEL_ID
from app.services.storage_service import StorageError
from database.engine import get_db
from database.models import Base, Document, UsageRecord
from rag.qdrant_store import QdrantVectorStore

TEST_DATABASE_URL = "sqlite:///./data/test_phase10_1.db"
TEST_JWT_SECRET = "phase10-1-test-secret-key-at-least-32-bytes"
TEST_STORAGE_DIR = Path("data/test_phase10_1_uploads")


@pytest.fixture(autouse=True)
def env_setup(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(TEST_STORAGE_DIR))
    monkeypatch.setenv("DISABLE_OPENROUTER_KEY_CHECK", "true")


@pytest.fixture(scope="function")
def qdrant_mem():
    return QdrantVectorStore(
        client=QdrantClient(":memory:"),
        collection_name=f"p101_{uuid.uuid4().hex[:8]}",
        dimension=4,
        distance_metric="cosine",
    )


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    try:
        os.remove("data/test_phase10_1.db")
    except FileNotFoundError:
        pass
    if TEST_STORAGE_DIR.exists():
        shutil.rmtree(TEST_STORAGE_DIR, ignore_errors=True)


@pytest.fixture(scope="function")
def db(engine):
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def make_client(engine, qdrant_mem):
    from app.main import app

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    def override_get_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    clients: list[TestClient] = []

    with patch("rag.qdrant_store.get_qdrant_store", return_value=qdrant_mem):
        def _factory() -> TestClient:
            c = TestClient(app)
            c.__enter__()
            clients.append(c)
            return c

        yield _factory

    for c in clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()


def _register(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/auth/register", json={"email": email, "password": "StrongPassword123!"}
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _fake_embed(texts: list[str]) -> list[list[float]]:
    return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


# ---------------------------------------------------------------------------
# 1. Conversation-Specific Attachments & Library Detach vs Permanent Delete
# ---------------------------------------------------------------------------
class TestConversationDocumentsAndDeletion:
    def test_new_conversation_starts_empty_and_detach_preserves_library_doc(self, make_client, qdrant_mem):
        c = make_client()
        headers = _register(c, "attach@example.com")

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            doc_id = c.post(
                "/upload",
                files={"file": ("dev-guide.txt", b"Developer guide secret", "text/plain")},
                headers=headers,
            ).json()["document_id"]

        conv_a = c.post("/conversations", json={"title": "Conv A"}, headers=headers).json()["id"]
        conv_b = c.post("/conversations", json={"title": "Conv B"}, headers=headers).json()["id"]

        # Attach to Conv A (duplicate attach is idempotent)
        assert c.post(f"/conversations/{conv_a}/documents/{doc_id}", headers=headers).status_code == 201
        assert c.post(f"/conversations/{conv_a}/documents/{doc_id}", headers=headers).status_code == 201
        assert len(c.get(f"/conversations/{conv_a}/documents", headers=headers).json()) == 1

        # New Conv B starts with empty attachments and retrieves no sources
        assert c.get(f"/conversations/{conv_b}/documents", headers=headers).json() == []
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            ask_b = c.post("/ask", json={"question": "guide", "conversation_id": conv_b}, headers=headers)
        assert ask_b.status_code == 200
        assert ask_b.json()["sources"] == []

        # Detaching from Conv A leaves document intact in Document Library
        assert c.delete(f"/conversations/{conv_a}/documents/{doc_id}", headers=headers).status_code == 204
        assert c.get(f"/conversations/{conv_a}/documents", headers=headers).json() == []
        assert c.get(f"/documents/{doc_id}", headers=headers).status_code == 200

        # Permanent delete removes vectors, file, and DB metadata
        assert c.delete(f"/documents/{doc_id}", headers=headers).status_code == 204
        assert qdrant_mem.count() == 0
        assert c.get(f"/documents/{doc_id}", headers=headers).status_code == 404

    def test_partial_deletion_failure_marks_failed_and_does_not_delete_db(self, make_client, db):
        c = make_client()
        headers = _register(c, "partialdel@example.com")

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            doc_id = c.post(
                "/upload",
                files={"file": ("faildel.txt", b"content", "text/plain")},
                headers=headers,
            ).json()["document_id"]

        with patch("app.services.storage_service.LocalStorageBackend.delete", side_effect=StorageError("disk busy")):
            resp = c.delete(f"/documents/{doc_id}", headers=headers)
        assert resp.status_code == 502

        db.expire_all()
        doc = db.get(Document, doc_id)
        assert doc is not None
        assert doc.status == "failed"


# ---------------------------------------------------------------------------
# 2. Model Selection, Validation & Provider Errors
# ---------------------------------------------------------------------------
class TestModelSelection:
    def test_models_endpoint_and_guest_vs_user_validation(self, make_client):
        guest = make_client()
        guest.post("/guest/session")
        g_models = guest.get("/models").json()
        assert g_models["default_model_id"] == DEFAULT_FREE_MODEL_ID
        assert any(m["id"] == DEFAULT_FREE_MODEL_ID and m["eligible"] for m in g_models["models"])

        # Guest rejected from paid model (403) and unknown model (400)
        assert guest.post("/ask", json={"question": "hi", "model_id": "google/gemini-2.5-flash-lite"}).status_code == 403
        assert guest.post("/ask", json={"question": "hi", "model_id": "arbitrary/evil-model"}).status_code == 400

        # Registered user can select balanced/premium models and conversation retains model_id
        user = make_client()
        headers = _register(user, "modeluser@example.com")
        conv = user.post(
            "/conversations",
            json={"title": "Model Chat", "model_id": "anthropic/claude-sonnet-4.6"},
            headers=headers,
        )
        assert conv.status_code == 201
        assert conv.json()["model_id"] == "anthropic/claude-sonnet-4.6"

    def test_provider_rate_limit_429_does_not_fallback_silently(self, make_client):
        user = make_client()
        headers = _register(user, "ratelimit@example.com")
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            doc_id = user.post(
                "/upload", files={"file": ("m.txt", b"Alpha doc", "text/plain")}, headers=headers
            ).json()["document_id"]

        conv_id = user.post("/conversations", json={"title": "RL"}, headers=headers).json()["id"]
        user.post(f"/conversations/{conv_id}/documents/{doc_id}", headers=headers)

        mock_429 = MagicMock(status_code=429)
        with (
            patch("rag.qdrant_store.embed", side_effect=_fake_embed),
            patch("rag.chain.requests.post", return_value=mock_429),
        ):
            resp = user.post(
                "/ask",
                json={"question": "alpha", "conversation_id": conv_id, "model_id": DEFAULT_FREE_MODEL_ID},
                headers=headers,
            )
        assert resp.status_code == 429
        assert "rate-limited" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# 3. Usage Accounting & Atomic Quota Enforcement
# ---------------------------------------------------------------------------
class TestUsageAndQuotas:
    def test_guest_and_user_quota_enforcement_and_usage_summary(self, make_client, monkeypatch, db):
        monkeypatch.setenv("GUEST_FREE_REQUEST_LIMIT", "2")
        guest = make_client()
        guest.post("/guest/session")

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            doc_id = guest.post(
                "/upload", files={"file": ("q.txt", b"Quota doc", "text/plain")}
            ).json()["document_id"]
        conv_id = guest.post("/conversations", json={"title": "Quota"}).json()["id"]
        guest.post(f"/conversations/{conv_id}/documents/{doc_id}")

        with (
            patch("rag.qdrant_store.embed", side_effect=_fake_embed),
            patch("rag.chain._call_llm", return_value={"content": "Ans", "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}),
        ):
            assert guest.post("/ask", json={"question": "q1", "conversation_id": conv_id}).status_code == 200
            assert guest.post("/ask", json={"question": "q2", "conversation_id": conv_id}).status_code == 200
            # 3rd request hits guest quota (429)
            r3 = guest.post("/ask", json={"question": "q3", "conversation_id": conv_id})
            assert r3.status_code == 429

        usage = guest.get("/usage").json()
        assert usage["actor_type"] == "guest"
        assert usage["requests_used"] == 2
        assert usage["requests_remaining"] == 0
        assert usage["total_tokens"] == 30
        assert len(usage["history"]) == 2

    def test_concurrent_quota_reservation_never_exceeds_limit(self, make_client, monkeypatch):
        monkeypatch.setenv("USER_FREE_REQUEST_LIMIT", "2")
        user = make_client()
        headers = _register(user, "concurrent@example.com")
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            user.post(
                "/upload", files={"file": ("c.txt", b"Concurrent quota test doc", "text/plain")}, headers=headers
            )

        def _call():
            return user.post(
                "/ask",
                json={"question": "Concurrent", "model_id": DEFAULT_FREE_MODEL_ID},
                headers=headers,
            ).status_code

        with (
            patch("rag.qdrant_store.embed", side_effect=_fake_embed),
            patch(
                "rag.chain._call_llm",
                return_value={"content": "OK", "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}},
            ),
        ):
            with ThreadPoolExecutor(max_workers=4) as pool:
                codes = list(pool.map(lambda _: _call(), range(4)))

        assert codes.count(200) == 2
        assert codes.count(429) == 2

    def test_usage_isolation_and_no_fabricated_openrouter_data(self, make_client, monkeypatch):
        # Anonymous rejected
        anon = make_client()
        assert anon.get("/usage").status_code == 401

        user_a = make_client()
        user_b = make_client()
        guest = make_client()
        h_a = _register(user_a, "usage_a@example.com")
        h_b = _register(user_b, "usage_b@example.com")
        guest.post("/guest/session")

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            user_a.post(
                "/upload", files={"file": ("ua.txt", b"User A doc content", "text/plain")}, headers=h_a
            )

        with (
            patch("rag.qdrant_store.embed", side_effect=_fake_embed),
            patch(
                "rag.chain._call_llm",
                return_value={
                    "content": "Ans A",
                    "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
                },
            ),
        ):
            assert (
                user_a.post(
                    "/ask",
                    json={"question": "User A", "model_id": DEFAULT_FREE_MODEL_ID},
                    headers=h_a,
                ).status_code
                == 200
            )

        # User B and Guest must not see User A's usage records
        monkeypatch.setenv("DISABLE_OPENROUTER_KEY_CHECK", "true")
        u_a = user_a.get("/usage", headers=h_a).json()
        u_b = user_b.get("/usage", headers=h_b).json()
        u_g = guest.get("/usage").json()

        assert u_a["actor_type"] == "user"
        assert u_a["requests_used"] == 1
        assert u_a["requests_remaining"] == u_a["requests_limit"] - 1
        assert u_a["openrouter_account"] is None
        assert len(u_a["history"]) == 1
        assert u_a["by_model"][0]["pricing_tier"] == "free"

        assert u_b["actor_type"] == "user"
        assert u_b["requests_used"] == 0
        assert u_b["history"] == []
        assert u_b["openrouter_account"] is None

        assert u_g["actor_type"] == "guest"
        assert u_g["requests_used"] == 0
        assert u_g["history"] == []
        assert u_g["openrouter_account"] is None

    def test_guest_retention_defaults_are_30m_and_5m(self):
        from app.main import _CLEANUP_INTERVAL_SECONDS
        from app.services.guest_service import GUEST_SESSION_TTL_MINUTES

        if not os.getenv("GUEST_SESSION_TTL_MINUTES") and not os.getenv("GUEST_SESSION_EXPIRE_HOURS"):
            assert GUEST_SESSION_TTL_MINUTES == 30
        if not os.getenv("GUEST_CLEANUP_INTERVAL_MINUTES"):
            assert _CLEANUP_INTERVAL_SECONDS == 300
