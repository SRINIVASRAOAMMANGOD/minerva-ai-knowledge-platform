"""
tests/test_phase8.py
Phase 8 test suite — conversation CRUD, rename, pagination, message sources,
idempotent retries, LLM failure safety, conversation-aware RAG, document library
filtering/pagination, conversation-document associations, and tenant isolation.
"""
import os
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
import requests
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services.cleanup_service import cleanup_expired_guest_sessions
from database.engine import get_db
from database.models import Base, GuestSession, Message
from rag.qdrant_store import QdrantVectorStore

TEST_DATABASE_URL = "sqlite:///./data/test_phase8.db"
TEST_JWT_SECRET = "phase8-test-secret-key-at-least-32-bytes-long"
TEST_STORAGE_DIR = Path("data/test_phase8_uploads")


@pytest.fixture(autouse=True)
def env_setup(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(TEST_STORAGE_DIR))


@pytest.fixture(scope="function")
def qdrant_mem():
    return QdrantVectorStore(
        client=QdrantClient(":memory:"),
        collection_name=f"p8_{uuid.uuid4().hex[:8]}",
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
        os.remove("data/test_phase8.db")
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
    vecs = []
    for t in texts:
        tl = t.lower()
        if "alpha" in tl:
            vecs.append([1.0, 0.0, 0.0, 0.0])
        elif "beta" in tl:
            vecs.append([0.0, 1.0, 0.0, 0.0])
        else:
            vecs.append([0.0, 0.0, 1.0, 0.0])
    return vecs


# ---------------------------------------------------------------------------
# 1. Conversation CRUD, Rename, Pagination & Persistence Across Login
# ---------------------------------------------------------------------------
class TestConversationManagement:
    def test_create_list_rename_delete_and_deleted_inaccessible_via_ask(self, make_client):
        c = make_client()
        headers = _register(c, "conv@example.com")

        c1 = c.post("/conversations", json={"title": "First"}, headers=headers).json()["id"]
        c2 = c.post("/conversations", json={"title": "Second"}, headers=headers).json()["id"]
        c3 = c.post("/conversations", json={"title": "Third"}, headers=headers).json()["id"]

        # Touch c1 by adding a message -> c1 becomes most recently updated
        c.post(f"/conversations/{c1}/messages", json={"role": "user", "content": "hi"}, headers=headers)

        page1 = c.get("/conversations?limit=2&offset=0", headers=headers).json()
        assert page1["total"] == 3
        assert len(page1["items"]) == 2
        assert page1["items"][0]["id"] == c1

        # Rename c2
        renamed = c.patch(f"/conversations/{c2}", json={"title": "Renamed Second"}, headers=headers)
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Renamed Second"

        # Delete c3 -> /ask with c3 returns 404
        assert c.delete(f"/conversations/{c3}", headers=headers).status_code == 204
        assert c.post("/ask", json={"question": "hello", "conversation_id": c3}, headers=headers).status_code == 404

        # Re-login retains conversations
        login_tok = c.post(
            "/auth/login", json={"email": "conv@example.com", "password": "StrongPassword123!"}
        ).json()["access_token"]
        after_login = c.get("/conversations", headers={"Authorization": f"Bearer {login_tok}"}).json()
        assert after_login["total"] == 2


# ---------------------------------------------------------------------------
# 2. Message Persistence, Sources, Pagination, Retry & LLM Failure Safety
# ---------------------------------------------------------------------------
class TestMessageManagement:
    def test_message_sources_pagination_retry_and_llm_failure(self, make_client, db):
        c = make_client()
        headers = _register(c, "msg@example.com")
        conv_id = c.post("/conversations", json={"title": "Chat"}, headers=headers).json()["id"]

        with (
            patch("rag.qdrant_store.embed", side_effect=_fake_embed),
            patch("rag.chain.search", return_value=[{"text": "Alpha guide", "source": "alpha.md", "distance": 0.1}]),
            patch("rag.chain._call_llm", return_value="Alpha explanation") as mock_llm,
        ):
            r1 = c.post(
                "/ask",
                json={"question": "What is alpha?", "conversation_id": conv_id, "request_id": "req-1"},
                headers=headers,
            )
            assert r1.status_code == 200
            # Duplicate retry with same request_id does not re-call LLM or duplicate rows
            r1_dup = c.post(
                "/ask",
                json={"question": "What is alpha?", "conversation_id": conv_id, "request_id": "req-1"},
                headers=headers,
            )
            assert r1_dup.status_code == 200
            assert mock_llm.call_count == 1

        # LLM failure must NOT persist a misleading assistant message
        with (
            patch("rag.chain.search", return_value=[{"text": "Alpha guide", "source": "alpha.md", "distance": 0.1}]),
            patch("rag.chain._call_llm", side_effect=requests.HTTPError("502")),
        ):
            fail_resp = c.post(
                "/ask",
                json={"question": "Will fail", "conversation_id": conv_id, "request_id": "req-fail"},
                headers=headers,
            )
        assert fail_resp.status_code == 502

        hist = c.get(f"/conversations/{conv_id}/history?limit=10&offset=0", headers=headers).json()
        assert hist["total"] == 2
        assert hist["items"][0]["role"] == "user"
        assert hist["items"][1]["role"] == "assistant"
        assert hist["items"][1]["sources"] == ["alpha.md"]

        # Pagination
        p2 = c.get(f"/conversations/{conv_id}/history?limit=1&offset=1", headers=headers).json()
        assert len(p2["items"]) == 1
        assert p2["items"][0]["role"] == "assistant"


# ---------------------------------------------------------------------------
# 3. Conversation-Aware RAG & Document Associations
# ---------------------------------------------------------------------------
class TestConversationAwareRAGAndAssociations:
    def test_followup_receives_bounded_history_and_associated_doc_filter(self, make_client, qdrant_mem):
        c = make_client()
        headers = _register(c, "ragconv@example.com")

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            d_alpha = c.post(
                "/upload", files={"file": ("alpha.txt", b"Alpha deployment steps", "text/plain")}, headers=headers
            ).json()["document_id"]
            d_beta = c.post(
                "/upload", files={"file": ("beta.txt", b"Beta billing setup", "text/plain")}, headers=headers
            ).json()["document_id"]

        conv_id = c.post("/conversations", json={"title": "Alpha Only"}, headers=headers).json()["id"]

        # Associate only d_alpha with conv_id
        attach = c.post(f"/conversations/{conv_id}/documents/{d_alpha}", headers=headers)
        assert attach.status_code == 201
        assert len(c.get(f"/conversations/{conv_id}/documents", headers=headers).json()) == 1

        with (
            patch("rag.qdrant_store.embed", side_effect=_fake_embed),
            patch("rag.chain._call_llm", return_value="Alpha details") as mock_llm,
        ):
            # Turn 1
            r1 = c.post("/ask", json={"question": "Tell me about alpha", "conversation_id": conv_id}, headers=headers)
            assert r1.status_code == 200
            assert r1.json()["sources"] == ["alpha.txt, chunk 1"]

            # Turn 2 follow-up: receives Conversation History separate from Document Context
            r2 = c.post("/ask", json={"question": "Explain further", "conversation_id": conv_id}, headers=headers)
            assert r2.status_code == 200
            prompt_sent = mock_llm.call_args.args[0]
            assert "Conversation History:" in prompt_sent
            assert "Document Context:" in prompt_sent
            assert "Tell me about alpha" in prompt_sent

        # Detach works
        assert c.delete(f"/conversations/{conv_id}/documents/{d_alpha}", headers=headers).status_code == 204
        assert c.get(f"/conversations/{conv_id}/documents", headers=headers).json() == []


# ---------------------------------------------------------------------------
# 4. Document Library Filtering/Pagination & Cross-Tenant Isolation
# ---------------------------------------------------------------------------
class TestLibraryAndIsolation:
    def test_document_library_pagination_and_search(self, make_client):
        c = make_client()
        headers = _register(c, "lib@example.com")

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            c.post("/upload", files={"file": ("alpha_guide.md", b"# Alpha", "text/markdown")}, headers=headers)
            c.post("/upload", files={"file": ("beta_guide.md", b"# Beta", "text/markdown")}, headers=headers)
            c.post("/upload", files={"file": ("alpha_faq.txt", b"Alpha FAQ", "text/plain")}, headers=headers)

        lib_all = c.get("/documents/library?limit=2&offset=0", headers=headers).json()
        assert lib_all["total"] == 3
        assert len(lib_all["items"]) == 2

        lib_alpha = c.get("/documents/library?search=alpha&status=processed", headers=headers).json()
        assert lib_alpha["total"] == 2
        assert all("alpha" in item["filename"] for item in lib_alpha["items"])

    def test_cross_user_and_guest_isolation_for_conversations_and_associations(self, make_client, db):
        c_user = make_client()
        c_other = make_client()
        c_guest = make_client()

        h_user = _register(c_user, "u1@example.com")
        h_other = _register(c_other, "u2@example.com")
        guest_id = c_guest.post("/guest/session").json()["id"]

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            u_doc = c_user.post("/upload", files={"file": ("u.txt", b"Alpha u", "text/plain")}, headers=h_user).json()["document_id"]
            g_doc = c_guest.post("/upload", files={"file": ("g.txt", b"Alpha g", "text/plain")}).json()["document_id"]

        u_conv = c_user.post("/conversations", json={"title": "User Conv"}, headers=h_user).json()["id"]
        g_conv = c_guest.post("/conversations", json={"title": "Guest Conv"}).json()["id"]

        # Cross-user and guest/user association attempts blocked (403)
        assert c_other.patch(f"/conversations/{u_conv}", json={"title": "Hacked"}, headers=h_other).status_code == 403
        assert c_other.post(f"/conversations/{u_conv}/documents/{u_doc}", headers=h_other).status_code == 403
        assert c_user.post(f"/conversations/{u_conv}/documents/{g_doc}", headers=h_user).status_code == 403
        assert c_guest.post(f"/conversations/{g_conv}/documents/{u_doc}").status_code == 403
        assert c_user.get(f"/conversations/{g_conv}/history", headers=h_user).status_code == 403

        # Guest cleanup deletes guest conversation/messages, preserves user conversation
        c_guest.post(f"/conversations/{g_conv}/messages", json={"role": "user", "content": "temp"})
        gs = db.get(GuestSession, guest_id)
        gs.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
        cleanup_expired_guest_sessions(db)

        assert db.query(Message).filter(Message.conversation_id == g_conv).count() == 0
        assert c_user.get(f"/conversations/{u_conv}", headers=h_user).status_code == 200
