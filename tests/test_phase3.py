"""
tests/test_phase3.py
Phase 3 test suite — Argon2 hashing, JWT tokens, rotation, revocation,
auth endpoints, protected routes, and user isolation.
"""
import os
import sys
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from database.engine import get_db
from database.models import Base, User
from database.repositories import UserRepository

TEST_DATABASE_URL = "sqlite:///./data/test_phase3.db"
TEST_JWT_SECRET = "phase3-test-secret-key-at-least-32-bytes-long"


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
        os.remove("data/test_phase3.db")
    except FileNotFoundError:
        pass


@pytest.fixture(scope="function")
def db(engine):
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def client(engine):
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
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _register_and_headers(client: TestClient, email: str, password: str = "StrongPass123!", full_name: str | None = None):
    payload = {"email": email, "password": password}
    if full_name:
        payload["full_name"] = full_name
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return data, headers


# ---------------------------------------------------------------------------
# 1. Password hashing & JWT security unit tests
# ---------------------------------------------------------------------------
class TestSecurityUtils:
    def test_argon2_hash_and_verify(self):
        hashed = hash_password("MySecretPass99")
        assert hashed != "MySecretPass99"
        assert hashed.startswith("$argon2")
        assert verify_password("MySecretPass99", hashed) is True
        assert verify_password("WrongPassword", hashed) is False
        assert verify_password("anything", None) is False

    def test_jwt_create_and_decode(self):
        token, jti, exp = create_access_token(user_id=42)
        payload = decode_token(token, expected_type="access")
        assert payload["sub"] == "42"
        assert payload["type"] == "access"
        assert payload["jti"] == jti
        assert exp is not None

    def test_jwt_wrong_type_rejected(self):
        refresh_tok, _, _ = create_refresh_token(user_id=42)
        with pytest.raises(jwt.InvalidTokenError):
            decode_token(refresh_tok, expected_type="access")

    def test_jwt_expired_rejected(self):
        expired_tok, _, _ = create_access_token(user_id=1, expires_minutes=-1)
        with pytest.raises(jwt.ExpiredSignatureError):
            decode_token(expired_tok, expected_type="access")

    def test_jwt_missing_secret_raises(self, monkeypatch):
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
            create_access_token(user_id=1)


# ---------------------------------------------------------------------------
# 2. Registration & Login
# ---------------------------------------------------------------------------
class TestAuthRegistrationAndLogin:
    def test_register_success_and_no_plaintext_password(self, client, db):
        resp = client.post(
            "/auth/register",
            json={"email": "Alice@Example.com", "password": "Password123!", "full_name": "Alice"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["token_type"] == "bearer"
        assert data["access_token"]
        assert data["refresh_token"]
        assert data["user"]["email"] == "alice@example.com"
        assert data["user"]["full_name"] == "Alice"
        assert "password" not in data["user"]

        user = db.query(User).filter(User.email == "alice@example.com").first()
        assert user is not None
        assert user.password_hash is not None
        assert user.password_hash != "Password123!"
        assert user.password_hash.startswith("$argon2")

    def test_duplicate_email_rejected(self, client):
        client.post("/auth/register", json={"email": "dup@example.com", "password": "Password123!"})
        resp = client.post("/auth/register", json={"email": "DUP@example.com", "password": "Password123!"})
        assert resp.status_code == 409

    def test_short_password_rejected(self, client):
        resp = client.post("/auth/register", json={"email": "short@example.com", "password": "123"})
        assert resp.status_code == 422

    def test_invalid_email_rejected(self, client):
        resp = client.post("/auth/register", json={"email": "not-an-email", "password": "Password123!"})
        assert resp.status_code == 422

    def test_login_success(self, client):
        client.post("/auth/register", json={"email": "bob@example.com", "password": "Password123!"})
        resp = client.post("/auth/login", json={"email": "bob@example.com", "password": "Password123!"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["access_token"]
        assert body["refresh_token"]
        assert body["user"]["email"] == "bob@example.com"

    def test_login_invalid_credentials(self, client):
        client.post("/auth/register", json={"email": "bob2@example.com", "password": "Password123!"})
        resp = client.post("/auth/login", json={"email": "bob2@example.com", "password": "WrongPassword!"})
        assert resp.status_code == 401

        resp2 = client.post("/auth/login", json={"email": "nobody@example.com", "password": "Password123!"})
        assert resp2.status_code == 401

    def test_login_inactive_user_rejected(self, client, db):
        data, _ = _register_and_headers(client, "inactive@example.com")
        UserRepository(db).deactivate(data["user"]["id"])
        resp = client.post("/auth/login", json={"email": "inactive@example.com", "password": "StrongPass123!"})
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# 3. Refresh Token Rotation & Logout Revocation
# ---------------------------------------------------------------------------
class TestRefreshAndLogout:
    def test_refresh_rotates_token_and_blocks_reuse(self, client):
        data, _ = _register_and_headers(client, "rotator@example.com")
        old_refresh = data["refresh_token"]

        # First refresh succeeds and returns a new refresh token
        resp = client.post("/auth/refresh", json={"refresh_token": old_refresh})
        assert resp.status_code == 200
        new_data = resp.json()
        assert new_data["refresh_token"] != old_refresh
        assert new_data["access_token"]

        # Reusing the old refresh token fails (401) and revokes the new token too
        reuse_resp = client.post("/auth/refresh", json={"refresh_token": old_refresh})
        assert reuse_resp.status_code == 401

        after_reuse = client.post("/auth/refresh", json={"refresh_token": new_data["refresh_token"]})
        assert after_reuse.status_code == 401

    def test_logout_revokes_access_and_refresh_tokens(self, client):
        data, headers = _register_and_headers(client, "logout@example.com")

        # Confirm /auth/me works before logout
        assert client.get("/auth/me", headers=headers).status_code == 200

        # Logout
        resp = client.post(
            "/auth/logout",
            json={"refresh_token": data["refresh_token"]},
            headers=headers,
        )
        assert resp.status_code == 200

        # Access token is now revoked
        me_after = client.get("/auth/me", headers=headers)
        assert me_after.status_code == 401

        # Refresh token is now revoked
        ref_after = client.post("/auth/refresh", json={"refresh_token": data["refresh_token"]})
        assert ref_after.status_code == 401

    def test_expired_access_token_rejected(self, client):
        data, _ = _register_and_headers(client, "expired@example.com")
        expired_tok, _, _ = create_access_token(data["user"]["id"], expires_minutes=-5)
        resp = client.get("/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# 4. /auth/me GET and PATCH
# ---------------------------------------------------------------------------
class TestProfileEndpoints:
    def test_get_me_requires_auth(self, client):
        assert client.get("/auth/me").status_code == 401

    def test_get_and_patch_me(self, client):
        _, headers = _register_and_headers(client, "me@example.com", full_name="Before")

        me_resp = client.get("/auth/me", headers=headers)
        assert me_resp.status_code == 200
        assert me_resp.json()["full_name"] == "Before"

        patch_resp = client.patch(
            "/auth/me",
            json={"full_name": "After", "password": "NewStrongPassword123!"},
            headers=headers,
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["full_name"] == "After"

        # Can log in with new password
        login_resp = client.post(
            "/auth/login",
            json={"email": "me@example.com", "password": "NewStrongPassword123!"},
        )
        assert login_resp.status_code == 200


# ---------------------------------------------------------------------------
# 5. Protected Endpoints & User Isolation
# ---------------------------------------------------------------------------
class TestAuthorizationAndIsolation:
    def test_public_health_endpoints_accessible(self, client):
        assert client.get("/").status_code == 200
        assert client.get("/health").status_code == 200

    def test_protected_endpoints_require_auth(self, client):
        assert client.get("/documents").status_code == 401
        assert client.get("/documents/1").status_code == 401
        assert client.post("/conversations", json={"title": "Test"}).status_code == 401
        assert client.get("/conversations/1").status_code == 401
        assert client.delete("/conversations/1").status_code == 401
        assert client.get("/conversations/1/messages").status_code == 401
        assert client.post("/conversations/1/messages", json={"role": "user", "content": "hi"}).status_code == 401

    def test_user_cannot_access_another_users_conversation(self, client):
        _, headers_a = _register_and_headers(client, "usera@example.com")
        _, headers_b = _register_and_headers(client, "userb@example.com")

        conv_resp = client.post("/conversations", json={"title": "A's chat"}, headers=headers_a)
        assert conv_resp.status_code == 201
        conv_id = conv_resp.json()["id"]

        # User B cannot view, message, delete, or /ask with User A's conversation
        assert client.get(f"/conversations/{conv_id}", headers=headers_b).status_code == 403
        assert client.get(f"/conversations/{conv_id}/messages", headers=headers_b).status_code == 403
        assert client.post(
            f"/conversations/{conv_id}/messages",
            json={"role": "user", "content": "intrude"},
            headers=headers_b,
        ).status_code == 403
        assert client.delete(f"/conversations/{conv_id}", headers=headers_b).status_code == 403
        assert client.post(
            "/ask",
            json={"question": "test", "conversation_id": conv_id},
            headers=headers_b,
        ).status_code == 403

        # User A still has full access
        assert client.get(f"/conversations/{conv_id}", headers=headers_a).status_code == 200

    def test_user_cannot_access_another_users_document(self, client):
        _, headers_a = _register_and_headers(client, "doca@example.com")
        _, headers_b = _register_and_headers(client, "docb@example.com")

        with patch("app.services.document_service.add_documents", return_value=2):
            up_resp = client.post(
                "/upload",
                files={"file": ("secret_a.txt", b"Secret content for user A", "text/plain")},
                headers=headers_a,
            )
        assert up_resp.status_code == 200
        doc_id = up_resp.json()["document_id"]

        # User A sees their document; User B sees empty list and gets 403 on direct access
        list_a = client.get("/documents", headers=headers_a).json()
        list_b = client.get("/documents", headers=headers_b).json()
        assert len(list_a) == 1
        assert list_a[0]["id"] == doc_id
        assert len(list_b) == 0
        assert client.get(f"/documents/{doc_id}", headers=headers_b).status_code == 403
