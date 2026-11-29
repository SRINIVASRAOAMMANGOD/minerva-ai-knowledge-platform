"""
tests/test_supabase_storage.py
Automated tests for SupabaseStorageBackend (mocked HTTP), configuration errors,
timeouts, duplicate filenames, user/guest isolation, and guest cleanup.
"""
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
import requests
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services.cleanup_service import cleanup_expired_guest_sessions
from app.services.storage_service import (
    StorageError,
    SupabaseStorageBackend,
    generate_storage_key,
    get_storage_backend,
)
from database.engine import get_db
from database.models import Base, Document, GuestSession
from rag.qdrant_store import QdrantVectorStore

TEST_DATABASE_URL = "sqlite:///./data/test_supabase_storage.db"
TEST_JWT_SECRET = "supabase-storage-test-secret-key-32-bytes"


@pytest.fixture(autouse=True)
def env_setup(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_mock_key_never_logged")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "RAG")


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    try:
        os.remove("data/test_supabase_storage.db")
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
def make_client(engine):
    from app.main import app

    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    qdrant_mem = QdrantVectorStore(
        client=QdrantClient(":memory:"),
        collection_name=f"sb_{uuid.uuid4().hex[:8]}",
        dimension=4,
        distance_metric="cosine",
    )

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


# ---------------------------------------------------------------------------
# 1. Unit Tests: Config, Upload, Download, Delete, Failures & Path Traversal
# ---------------------------------------------------------------------------
class TestSupabaseStorageUnit:
    def test_invalid_config_raises_storage_error(self, monkeypatch):
        monkeypatch.delenv("SUPABASE_URL", raising=False)
        with pytest.raises(StorageError, match="SUPABASE_URL"):
            get_storage_backend()

        monkeypatch.setenv("STORAGE_BACKEND", "unknown_backend")
        with pytest.raises(StorageError, match="Unsupported STORAGE_BACKEND"):
            get_storage_backend()

    def test_upload_download_delete_and_exists(self):
        backend = get_storage_backend()
        assert isinstance(backend, SupabaseStorageBackend)
        assert backend.name == "supabase"

        key = generate_storage_key(owner_id=1, extension="txt")

        ok_resp = MagicMock(status_code=200, content=b"hello supabase")
        ok_resp.raise_for_status.return_value = None

        with patch("app.services.storage_service.requests.post", return_value=ok_resp) as mock_post:
            assert backend.save(key, b"hello supabase", content_type="text/plain") == key
            assert mock_post.call_args.kwargs["headers"]["apikey"] == "sb_secret_mock_key_never_logged"
            assert "/storage/v1/object/RAG/" in mock_post.call_args.args[0]

        with patch("app.services.storage_service.requests.get", return_value=ok_resp):
            assert backend.read(key) == b"hello supabase"

        with patch("app.services.storage_service.requests.head", return_value=ok_resp):
            assert backend.exists(key) is True

        with patch("app.services.storage_service.requests.delete", return_value=ok_resp) as mock_del:
            backend.delete(key)
            assert mock_del.call_args.kwargs["json"] == {"prefixes": [key]}

    def test_path_traversal_and_api_timeout_or_error_do_not_leak_secrets(self):
        backend = SupabaseStorageBackend()
        with pytest.raises(StorageError, match="Invalid storage key"):
            backend.save("../secret.txt", b"bad")

        with patch(
            "app.services.storage_service.requests.post",
            side_effect=requests.Timeout("timed out"),
        ):
            with pytest.raises(StorageError) as exc_info:
                backend.save("users/1/abc.txt", b"data")
            assert "sb_secret" not in str(exc_info.value)

        err_resp = MagicMock()
        err_resp.raise_for_status.side_effect = requests.HTTPError("403 Forbidden")
        with patch("app.services.storage_service.requests.get", return_value=err_resp):
            with pytest.raises(StorageError) as exc_info:
                backend.read("users/1/abc.txt")
            assert "sb_secret" not in str(exc_info.value)


# ---------------------------------------------------------------------------
# 2. API Lifecycle, Duplicate Filenames, User/Guest Isolation & Cleanup
# ---------------------------------------------------------------------------
class TestSupabaseStorageIntegration:
    def test_duplicate_filenames_download_delete_and_isolation(self, make_client, db):
        in_memory_objects: dict[str, bytes] = {}

        def fake_post(url, headers=None, data=None, timeout=None):
            key = url.split("/storage/v1/object/RAG/", 1)[1]
            in_memory_objects[key] = data
            r = MagicMock(status_code=200)
            r.raise_for_status.return_value = None
            return r

        def fake_get(url, headers=None, timeout=None):
            key = url.split("/storage/v1/object/RAG/", 1)[1]
            r = MagicMock(status_code=200, content=in_memory_objects[key])
            r.raise_for_status.return_value = None
            return r

        def fake_delete(url, headers=None, json=None, timeout=None):
            for k in (json or {}).get("prefixes", []):
                in_memory_objects.pop(k, None)
            r = MagicMock(status_code=200)
            r.raise_for_status.return_value = None
            return r

        c_a = make_client()
        c_b = make_client()
        c_guest = make_client()

        h_a = {"Authorization": f"Bearer {c_a.post('/auth/register', json={'email': 'a@sb.com', 'password': 'Password123!'}).json()['access_token']}"}
        h_b = {"Authorization": f"Bearer {c_b.post('/auth/register', json={'email': 'b@sb.com', 'password': 'Password123!'}).json()['access_token']}"}
        c_guest.post("/guest/session")

        with (
            patch("app.services.storage_service.requests.post", side_effect=fake_post),
            patch("app.services.storage_service.requests.get", side_effect=fake_get),
            patch("app.services.storage_service.requests.delete", side_effect=fake_delete),
            patch("rag.qdrant_store.embed", return_value=[[1.0, 0.0, 0.0, 0.0]]),
        ):
            d1 = c_a.post("/upload", files={"file": ("notes.txt", b"Version one", "text/plain")}, headers=h_a).json()["document_id"]
            d2 = c_a.post("/upload", files={"file": ("notes.txt", b"Version two", "text/plain")}, headers=h_a).json()["document_id"]

            assert len(in_memory_objects) == 2
            assert c_a.get(f"/documents/{d1}/download", headers=h_a).content == b"Version one"
            assert c_a.get(f"/documents/{d2}/download", headers=h_a).content == b"Version two"

            # User B and Guest cannot download or delete User A's documents
            assert c_b.get(f"/documents/{d1}/download", headers=h_b).status_code == 403
            assert c_b.delete(f"/documents/{d1}", headers=h_b).status_code == 403
            assert c_guest.get(f"/documents/{d1}/download").status_code == 401

            # Delete d1 removes only d1 from Supabase Storage
            assert c_a.delete(f"/documents/{d1}", headers=h_a).status_code == 204
            assert len(in_memory_objects) == 1

    def test_cleanup_removes_guest_supabase_objects_if_present(self, db):
        gs = GuestSession(
            token_hash="hash_" + uuid.uuid4().hex,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        )
        db.add(gs)
        db.commit()
        db.refresh(gs)

        doc = Document(
            guest_session_id=gs.id,
            filename="guest.txt",
            file_type="txt",
            storage_path="guests/1/file.txt",
            storage_backend="supabase",
            storage_key="guests/1/file.txt",
            chroma_doc_name="guest_1::guest.txt",
            status="indexed",
        )
        db.add(doc)
        db.commit()

        ok_resp = MagicMock(status_code=200)
        ok_resp.raise_for_status.return_value = None
        with (
            patch("app.services.cleanup_service.delete_document_chunks"),
            patch("app.services.storage_service.requests.delete", return_value=ok_resp) as mock_del,
        ):
            stats = cleanup_expired_guest_sessions(db)

        assert stats == {"sessions_cleaned": 1, "documents_cleaned": 1}
        mock_del.assert_called_once()
