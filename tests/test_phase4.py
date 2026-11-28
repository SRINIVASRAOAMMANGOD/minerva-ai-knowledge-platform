"""
tests/test_phase4.py
Phase 4 test suite — guest sessions, HttpOnly cookies, expiration,
guest document & conversation isolation, registered-user isolation, and cleanup.
"""
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services.cleanup_service import cleanup_expired_guest_sessions
from app.services.guest_service import GUEST_COOKIE_NAME, GUEST_UPLOAD_ROOT
from database.engine import get_db
from database.models import Base, Conversation, Document, GuestSession, Message

TEST_DATABASE_URL = "sqlite:///./data/test_phase4.db"
TEST_JWT_SECRET = "phase4-test-secret-key-at-least-32-bytes-long"


@pytest.fixture(autouse=True)
def jwt_env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    try:
        os.remove("data/test_phase4.db")
    except FileNotFoundError:
        pass
    if GUEST_UPLOAD_ROOT.exists():
        shutil.rmtree(GUEST_UPLOAD_ROOT, ignore_errors=True)


@pytest.fixture(scope="function")
def db(engine):
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def make_client(engine):
    """Factory returning independent TestClients (separate cookie jars) sharing the test DB."""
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

    def _factory() -> TestClient:
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c

    yield _factory

    for c in clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 1. Guest Session Creation, Validation, Fixation & Expiration
# ---------------------------------------------------------------------------
class TestGuestSessionLifecycle:
    def test_create_and_validate_guest_session(self, make_client):
        client = make_client()
        resp = client.post("/guest/session")
        assert resp.status_code == 201
        data = resp.json()
        assert data["is_active"] is True
        assert "token" not in data
        assert "session_id" not in data
        assert GUEST_COOKIE_NAME in resp.cookies

        # Set-Cookie header uses HttpOnly
        set_cookie = resp.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie

        # Subsequent GET /guest/session validates via cookie
        get_resp = client.get("/guest/session")
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == data["id"]

    def test_session_fixation_prevented(self, make_client):
        client = make_client()
        client.cookies.set(GUEST_COOKIE_NAME, "attacker_supplied_session_id_value_1234567890")
        resp = client.post("/guest/session")
        assert resp.status_code == 201
        assert resp.cookies.get(GUEST_COOKIE_NAME) != "attacker_supplied_session_id_value_1234567890"

    def test_invalid_guest_cookie_rejected(self, make_client):
        client = make_client()
        client.cookies.set(GUEST_COOKIE_NAME, "not-a-valid-token")
        assert client.get("/guest/session").status_code == 401
        assert client.get("/documents").status_code == 401

    def test_expired_guest_session_rejected(self, make_client, db):
        client = make_client()
        resp = client.post("/guest/session")
        sid = resp.json()["id"]

        # Force expiration in DB
        gs = db.get(GuestSession, sid)
        gs.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()

        assert client.get("/guest/session").status_code == 401
        assert client.get("/documents").status_code == 401

    def test_guest_cannot_access_user_me(self, make_client):
        client = make_client()
        client.post("/guest/session")
        assert client.get("/auth/me").status_code == 401

    def test_delete_guest_session_terminates_and_cleans(self, make_client, db):
        client = make_client()
        resp = client.post("/guest/session")
        sid = resp.json()["id"]

        del_resp = client.delete("/guest/session")
        assert del_resp.status_code == 200
        assert db.get(GuestSession, sid) is None
        assert client.get("/guest/session").status_code == 401


# ---------------------------------------------------------------------------
# 2. Guest Documents & File Size Validation
# ---------------------------------------------------------------------------
class TestGuestDocuments:
    def test_guest_upload_list_get_delete_own_document(self, make_client):
        guest = make_client()
        sid = guest.post("/guest/session").json()["id"]

        with patch("app.services.document_service.add_documents", return_value=1):
            up = guest.post(
                "/upload",
                files={"file": ("guest_notes.md", b"# Guest Notes\nHello world", "text/markdown")},
            )
        assert up.status_code == 200
        doc_id = up.json()["document_id"]

        # Stored in temporary guest directory, not registered users' data/uploads
        expected_path = GUEST_UPLOAD_ROOT / str(sid) / "guest_notes.md"
        assert expected_path.exists()

        # List & get
        docs = guest.get("/documents").json()
        assert len(docs) == 1
        assert docs[0]["id"] == doc_id
        assert docs[0]["guest_session_id"] == sid
        assert guest.get(f"/documents/{doc_id}").status_code == 200

        # Delete
        with patch("app.services.document_service.delete_document_chunks") as mock_del:
            del_resp = guest.delete(f"/documents/{doc_id}")
        assert del_resp.status_code == 204
        mock_del.assert_called_once()
        assert not expected_path.exists()
        assert guest.get(f"/documents/{doc_id}").status_code == 404

    def test_upload_exceeding_size_limit_rejected(self, make_client, monkeypatch):
        guest = make_client()
        guest.post("/guest/session")
        monkeypatch.setattr("app.services.document_service.MAX_UPLOAD_SIZE_BYTES", 10)
        resp = guest.post(
            "/upload",
            files={"file": ("big.txt", b"x" * 50, "text/plain")},
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# 3. Cross-Guest & Guest-vs-User Isolation
# ---------------------------------------------------------------------------
class TestGuestIsolation:
    def test_cross_guest_document_and_conversation_isolation(self, make_client):
        guest_a = make_client()
        guest_b = make_client()
        guest_a.post("/guest/session")
        guest_b.post("/guest/session")

        with patch("app.services.document_service.add_documents", return_value=1):
            doc_id = guest_a.post(
                "/upload",
                files={"file": ("a.txt", b"Guest A doc", "text/plain")},
            ).json()["document_id"]

        conv_id = guest_a.post("/conversations", json={"title": "Guest A chat"}).json()["id"]

        # Guest B cannot list, view, or delete Guest A's resources
        assert guest_b.get("/documents").json() == []
        assert guest_b.get(f"/documents/{doc_id}").status_code == 403
        assert guest_b.delete(f"/documents/{doc_id}").status_code == 403
        assert guest_b.get(f"/conversations/{conv_id}").status_code == 403
        assert guest_b.delete(f"/conversations/{conv_id}").status_code == 403
        assert guest_b.post(
            "/ask", json={"question": "hi", "conversation_id": conv_id}
        ).status_code == 403

    def test_guest_and_registered_user_isolation(self, make_client):
        guest = make_client()
        user_client = make_client()
        guest.post("/guest/session")

        reg = user_client.post(
            "/auth/register",
            json={"email": "reg@example.com", "password": "Password123!"},
        ).json()
        user_headers = {"Authorization": f"Bearer {reg['access_token']}"}

        with patch("app.services.document_service.add_documents", return_value=1):
            guest_doc_id = guest.post(
                "/upload", files={"file": ("g.txt", b"guest text", "text/plain")}
            ).json()["document_id"]
            user_doc_id = user_client.post(
                "/upload",
                files={"file": ("u.txt", b"user text", "text/plain")},
                headers=user_headers,
            ).json()["document_id"]

        guest_conv_id = guest.post("/conversations", json={"title": "G"}).json()["id"]
        user_conv_id = user_client.post(
            "/conversations", json={"title": "U"}, headers=user_headers
        ).json()["id"]

        # Registered user cannot access guest resources
        assert user_client.get(f"/documents/{guest_doc_id}", headers=user_headers).status_code == 403
        assert user_client.get(f"/conversations/{guest_conv_id}", headers=user_headers).status_code == 403

        # Guest cannot access registered user resources
        assert guest.get(f"/documents/{user_doc_id}").status_code == 403
        assert guest.get(f"/conversations/{user_conv_id}").status_code == 403

        # Guest /ask works with own conversation
        with patch("app.services.chat_service.answer_question", return_value={"answer": "ok", "sources": []}):
            ask_resp = guest.post(
                "/ask", json={"question": "What is in my doc?", "conversation_id": guest_conv_id}
            )
        assert ask_resp.status_code == 200
        msgs = guest.get(f"/conversations/{guest_conv_id}/messages").json()
        assert len(msgs) == 2


# ---------------------------------------------------------------------------
# 4. Scheduled Cleanup & Idempotency
# ---------------------------------------------------------------------------
class TestGuestCleanup:
    def test_cleanup_expired_preserves_active_and_registered_data(self, make_client, db):
        expired_guest = make_client()
        active_guest = make_client()
        user_client = make_client()

        exp_sid = expired_guest.post("/guest/session").json()["id"]
        act_sid = active_guest.post("/guest/session").json()["id"]
        reg = user_client.post(
            "/auth/register",
            json={"email": "persist@example.com", "password": "Password123!"},
        ).json()
        user_headers = {"Authorization": f"Bearer {reg['access_token']}"}

        with patch("app.services.document_service.add_documents", return_value=1):
            exp_doc = expired_guest.post(
                "/upload", files={"file": ("exp.txt", b"expired", "text/plain")}
            ).json()["document_id"]
            act_doc = active_guest.post(
                "/upload", files={"file": ("act.txt", b"active", "text/plain")}
            ).json()["document_id"]
            usr_doc = user_client.post(
                "/upload",
                files={"file": ("usr.txt", b"user", "text/plain")},
                headers=user_headers,
            ).json()["document_id"]

        exp_conv = expired_guest.post("/conversations", json={"title": "Expired"}).json()["id"]
        expired_guest.post(f"/conversations/{exp_conv}/messages", json={"role": "user", "content": "bye"})

        # Expire only the first guest session
        gs = db.get(GuestSession, exp_sid)
        gs.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()

        with patch("app.services.cleanup_service.delete_document_chunks") as mock_del_vec:
            stats = cleanup_expired_guest_sessions(db)
            # Second run must be idempotent
            stats_second = cleanup_expired_guest_sessions(db)

        assert stats == {"sessions_cleaned": 1, "documents_cleaned": 1}
        assert stats_second == {"sessions_cleaned": 0, "documents_cleaned": 0}
        mock_del_vec.assert_called_once()

        # Expired session, its doc, temp dir, and conversation/messages are gone
        assert db.get(GuestSession, exp_sid) is None
        assert db.get(Document, exp_doc) is None
        assert db.get(Conversation, exp_conv) is None
        assert db.query(Message).filter(Message.conversation_id == exp_conv).count() == 0
        assert not (GUEST_UPLOAD_ROOT / str(exp_sid)).exists()

        # Active guest and registered user data remain intact
        assert db.get(GuestSession, act_sid) is not None
        assert db.get(Document, act_doc) is not None
        assert db.get(Document, usr_doc) is not None
