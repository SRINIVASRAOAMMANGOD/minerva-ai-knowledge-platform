"""
tests/test_phase5.py
Phase 5 test suite — storage abstraction (local + mocked S3), persistent
registered-user document lifecycle, validation, duplicate filenames, retry,
download, deletion, failure rollback, and guest/user isolation.
"""
import io
import os
import shutil
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
import requests as req
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services.storage_service import (
    LocalStorageBackend,
    S3StorageBackend,
    StorageError,
    generate_storage_key,
)
from database.engine import get_db
from database.models import Base, Document

TEST_DATABASE_URL = "sqlite:///./data/test_phase5.db"
TEST_JWT_SECRET = "phase5-test-secret-key-at-least-32-bytes-long"
TEST_STORAGE_DIR = Path("data/test_persistent_uploads")


@pytest.fixture(autouse=True)
def env_setup(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(TEST_STORAGE_DIR))


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    try:
        os.remove("data/test_phase5.db")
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
def make_client(engine):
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


def _register_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/auth/register", json={"email": email, "password": "StrongPassword123!"}
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# 1. Storage Backend Unit Tests (Local + Mocked S3)
# ---------------------------------------------------------------------------
class TestStorageBackends:
    def test_local_storage_save_read_delete_and_traversal_blocked(self, tmp_path):
        backend = LocalStorageBackend(base_dir=tmp_path)
        key = generate_storage_key(owner_id=7, extension="txt")
        assert key.startswith("users/7/")
        assert key.endswith(".txt")

        backend.save(key, b"hello world")
        assert backend.exists(key) is True
        assert backend.read(key) == b"hello world"

        backend.delete(key)
        assert backend.exists(key) is False

        with pytest.raises(StorageError):
            backend.save("../../etc/passwd", b"bad")
        with pytest.raises(StorageError):
            backend.read("../secret.txt")

    def test_s3_storage_with_mocked_client(self):
        mock_s3 = MagicMock()
        mock_s3.get_object.return_value = {"Body": io.BytesIO(b"s3-content")}
        backend = S3StorageBackend(bucket="test-bucket", client=mock_s3)

        key = generate_storage_key(owner_id=3, extension="pdf")
        backend.save(key, b"%PDF-1.4 test", content_type="application/pdf")
        mock_s3.put_object.assert_called_once_with(
            Bucket="test-bucket",
            Key=key,
            Body=b"%PDF-1.4 test",
            ContentType="application/pdf",
        )

        assert backend.read(key) == b"s3-content"
        assert backend.exists(key) is True

        backend.delete(key)
        mock_s3.delete_object.assert_called_once_with(Bucket="test-bucket", Key=key)


# ---------------------------------------------------------------------------
# 2. Registered-User Lifecycle: Upload, List, Metadata, Download, Delete
# ---------------------------------------------------------------------------
class TestRegisteredDocumentLifecycle:
    def test_upload_list_get_download_and_delete(self, make_client, db):
        client = make_client()
        headers = _register_headers(client, "owner@example.com")

        with patch("app.services.document_service.add_documents", return_value=2):
            up = client.post(
                "/upload",
                files={"file": ("../../evil/notes.txt", b"Persistent content", "application/octet-stream")},
                headers=headers,
            )
        assert up.status_code == 200
        body = up.json()
        doc_id = body["document_id"]
        assert body["status"] == "processed"
        assert body["filename"] == "notes.txt"

        # Metadata never exposes internal storage_key or storage_path
        meta = client.get(f"/documents/{doc_id}", headers=headers).json()
        assert meta["filename"] == "notes.txt"
        assert meta["file_size"] == len(b"Persistent content")
        assert meta["status"] == "processed"
        assert "storage_path" not in meta
        assert "storage_key" not in meta

        # Verify storage key on disk does not use user filename
        db_doc = db.get(Document, doc_id)
        assert db_doc.storage_key is not None
        assert "notes.txt" not in db_doc.storage_key

        # Download returns original bytes
        dl = client.get(f"/documents/{doc_id}/download", headers=headers)
        assert dl.status_code == 200
        assert dl.content == b"Persistent content"
        assert 'filename="notes.txt"' in dl.headers["content-disposition"]

        # Delete removes DB record, file, and ChromaDB chunks
        with patch("app.services.document_service.delete_document_chunks") as mock_del:
            del_resp = client.delete(f"/documents/{doc_id}", headers=headers)
        assert del_resp.status_code == 204
        mock_del.assert_called_once_with(db_doc.chroma_doc_name)
        assert client.get(f"/documents/{doc_id}", headers=headers).status_code == 404
        assert not (TEST_STORAGE_DIR / db_doc.storage_key).exists()

    def test_duplicate_filenames_stored_and_indexed_independently(self, make_client, db):
        client = make_client()
        headers = _register_headers(client, "dupe@example.com")

        with patch("app.services.document_service.add_documents", return_value=1):
            d1 = client.post(
                "/upload", files={"file": ("readme.md", b"# Version 1", "text/markdown")}, headers=headers
            ).json()["document_id"]
            d2 = client.post(
                "/upload", files={"file": ("readme.md", b"# Version 2", "text/markdown")}, headers=headers
            ).json()["document_id"]

        assert d1 != d2
        doc1 = db.get(Document, d1)
        doc2 = db.get(Document, d2)
        assert doc1.storage_key != doc2.storage_key
        assert doc1.chroma_doc_name != doc2.chroma_doc_name

        assert client.get(f"/documents/{d1}/download", headers=headers).content == b"# Version 1"
        assert client.get(f"/documents/{d2}/download", headers=headers).content == b"# Version 2"


# ---------------------------------------------------------------------------
# 3. Validation, Failures & Safe Retries
# ---------------------------------------------------------------------------
class TestValidationAndFailures:
    def test_rejects_malformed_pdf_and_binary_txt(self, make_client):
        client = make_client()
        headers = _register_headers(client, "val@example.com")

        # Spoofed PDF (wrong magic bytes even with application/pdf MIME)
        r1 = client.post(
            "/upload",
            files={"file": ("fake.pdf", b"not a pdf at all", "application/pdf")},
            headers=headers,
        )
        assert r1.status_code == 400

        # Binary null bytes masquerading as .txt
        r2 = client.post(
            "/upload",
            files={"file": ("bin.txt", b"hello\x00world", "text/plain")},
            headers=headers,
        )
        assert r2.status_code == 400

        # Empty file
        r3 = client.post(
            "/upload",
            files={"file": ("empty.md", b"", "text/markdown")},
            headers=headers,
        )
        assert r3.status_code == 400

    def test_storage_failure_leaves_no_db_record(self, make_client, db):
        client = make_client()
        headers = _register_headers(client, "sfail@example.com")

        with patch("app.services.storage_service.LocalStorageBackend.save", side_effect=StorageError("disk full")):
            resp = client.post(
                "/upload",
                files={"file": ("doc.txt", b"some text", "text/plain")},
                headers=headers,
            )
        assert resp.status_code == 502
        assert db.query(Document).count() == 0

    def test_processing_failure_marks_failed_and_retry_succeeds(self, make_client, db):
        client = make_client()
        headers = _register_headers(client, "retry@example.com")

        with patch("app.services.document_service.add_documents", side_effect=req.HTTPError("upstream 503")):
            resp = client.post(
                "/upload",
                files={"file": ("retry.txt", b"Retryable content", "text/plain")},
                headers=headers,
            )
        assert resp.status_code == 502

        docs = client.get("/documents", headers=headers).json()
        assert len(docs) == 1
        doc_id = docs[0]["id"]
        assert docs[0]["status"] == "failed"
        assert docs[0]["error_message"] is not None

        # Retry succeeds and transitions status -> processed without duplicating
        with patch("app.services.document_service.add_documents", return_value=3) as mock_add:
            retry_resp = client.post(f"/documents/{doc_id}/retry", headers=headers)
        assert retry_resp.status_code == 200
        assert retry_resp.json()["status"] == "processed"
        assert retry_resp.json()["chunks"] == 3
        mock_add.assert_called_once()


# ---------------------------------------------------------------------------
# 4. Cross-User & Guest Isolation
# ---------------------------------------------------------------------------
class TestPhase5Isolation:
    def test_user_cannot_download_retry_or_delete_other_users_or_guest_docs(self, make_client):
        c_a = make_client()
        c_b = make_client()
        guest = make_client()

        headers_a = _register_headers(c_a, "ua@example.com")
        headers_b = _register_headers(c_b, "ub@example.com")
        guest.post("/guest/session")

        with patch("app.services.document_service.add_documents", return_value=1):
            a_doc = c_a.post(
                "/upload", files={"file": ("a.txt", b"User A", "text/plain")}, headers=headers_a
            ).json()["document_id"]
            g_doc = guest.post(
                "/upload", files={"file": ("g.txt", b"Guest", "text/plain")}
            ).json()["document_id"]

        # User B blocked from User A's document
        assert c_b.get(f"/documents/{a_doc}/download", headers=headers_b).status_code == 403
        assert c_b.post(f"/documents/{a_doc}/retry", headers=headers_b).status_code == 403
        assert c_b.delete(f"/documents/{a_doc}", headers=headers_b).status_code == 403

        # User B blocked from Guest's document; Guest blocked from User A's download/retry
        assert c_b.get(f"/documents/{g_doc}/download", headers=headers_b).status_code == 403
        assert guest.get(f"/documents/{a_doc}/download").status_code == 401
        assert guest.post(f"/documents/{a_doc}/retry").status_code == 401
