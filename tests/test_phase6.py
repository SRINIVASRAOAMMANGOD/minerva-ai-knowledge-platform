"""
tests/test_phase6.py
Phase 6 test suite — Qdrant integration, tenant ownership filtering,
dimension validation, lifecycle/retry/cleanup, and ChromaDB migration.
"""
import os
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import chromadb
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services.cleanup_service import cleanup_expired_guest_sessions
from database.engine import get_db
from database.models import Base, GuestSession
from rag.qdrant_store import QdrantVectorStore, VectorStoreError
from scripts.migrate_chroma_to_qdrant import migrate_chroma_to_qdrant

TEST_DATABASE_URL = "sqlite:///./data/test_phase6.db"
TEST_JWT_SECRET = "phase6-test-secret-key-at-least-32-bytes-long"
TEST_STORAGE_DIR = Path("data/test_phase6_uploads")
TEST_DIM = 4


@pytest.fixture(autouse=True)
def env_setup(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(TEST_STORAGE_DIR))


@pytest.fixture(scope="function")
def qdrant_mem():
    """Isolated in-memory Qdrant store with 4-dim vectors."""
    client = QdrantClient(":memory:")
    store = QdrantVectorStore(
        client=client,
        collection_name=f"test_docs_{uuid.uuid4().hex[:8]}",
        dimension=TEST_DIM,
        distance_metric="cosine",
    )
    return store


@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    try:
        os.remove("data/test_phase6.db")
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


def _fake_embed(texts: list[str]) -> list[list[float]]:
    vecs = []
    for t in texts:
        tl = t.lower()
        if "alpha" in tl:
            vecs.append([1.0, 0.0, 0.0, 0.0])
        elif "beta" in tl:
            vecs.append([0.0, 1.0, 0.0, 0.0])
        elif "guest" in tl:
            vecs.append([0.0, 0.0, 1.0, 0.0])
        else:
            vecs.append([0.0, 0.0, 0.0, 1.0])
    return vecs


# ---------------------------------------------------------------------------
# 1. Mocked Qdrant Unit Tests (init, dimension/metric mismatch, health)
# ---------------------------------------------------------------------------
class TestQdrantUnit:
    def test_collection_dimension_mismatch_raises(self):
        mock_client = MagicMock()
        mock_client.collection_exists.return_value = True
        mock_info = MagicMock()
        mock_info.config.params.vectors = VectorParams(size=384, distance=Distance.COSINE)
        mock_client.get_collection.return_value = mock_info

        store = QdrantVectorStore(client=mock_client, collection_name="c", dimension=1536)
        with pytest.raises(VectorStoreError, match="dimension mismatch"):
            store.ensure_collection()

    def test_collection_distance_mismatch_raises(self):
        mock_client = MagicMock()
        mock_client.collection_exists.return_value = True
        mock_info = MagicMock()
        mock_info.config.params.vectors = VectorParams(size=1536, distance=Distance.EUCLID)
        mock_client.get_collection.return_value = mock_info

        store = QdrantVectorStore(client=mock_client, collection_name="c", dimension=1536, distance_metric="cosine")
        with pytest.raises(VectorStoreError, match="distance mismatch"):
            store.ensure_collection()

    def test_validate_embeddings_rejects_wrong_dimension(self, qdrant_mem):
        with pytest.raises(ValueError, match="dimension mismatch"):
            qdrant_mem.validate_embeddings([[0.1, 0.2]])

    def test_health_check_ok_and_error(self, qdrant_mem):
        assert qdrant_mem.check_health() == "ok (0 points)"
        bad_client = MagicMock()
        bad_client.collection_exists.side_effect = RuntimeError("timeout")
        bad_store = QdrantVectorStore(client=bad_client, collection_name="bad", dimension=4)
        assert bad_store.check_health() == "error"


# ---------------------------------------------------------------------------
# 2. Local Qdrant Integration: Upsert, Search, Deletion, Ownership Isolation
# ---------------------------------------------------------------------------
class TestQdrantIntegrationAndIsolation:
    def test_upsert_search_retry_no_duplicates_and_delete(self, qdrant_mem):
        docs = [{"text": "Alpha onboarding guide", "source": "alpha.txt, chunk 1"}]
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            c1 = qdrant_mem.upsert_documents(
                docs, doc_name_override="user_1::d1", document_id=10, owner_id=1, filename="alpha.txt"
            )
            # Re-indexing same document must not create duplicate points
            c2 = qdrant_mem.upsert_documents(
                docs, doc_name_override="user_1::d1", document_id=10, owner_id=1, filename="alpha.txt"
            )
            assert c1 == 1 and c2 == 1
            assert qdrant_mem.count() == 1

            hits = qdrant_mem.search("alpha", owner_id=1)
            assert len(hits) == 1
            assert hits[0]["document_id"] == 10
            assert hits[0]["distance"] < 0.1

        qdrant_mem.delete_by_document_id(10)
        assert qdrant_mem.count() == 0

    def test_strict_cross_user_and_guest_isolation_during_search(self, qdrant_mem):
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            qdrant_mem.upsert_documents(
                [{"text": "Alpha secret for user 1", "source": "a.txt"}],
                doc_name_override="u1::a", document_id=1, owner_id=1, filename="a.txt",
            )
            qdrant_mem.upsert_documents(
                [{"text": "Alpha secret for user 2", "source": "b.txt"}],
                doc_name_override="u2::b", document_id=2, owner_id=2, filename="b.txt",
            )
            qdrant_mem.upsert_documents(
                [{"text": "Alpha secret for guest 10", "source": "g10.txt"}],
                doc_name_override="g10::g", document_id=3, guest_session_id=10, filename="g10.txt",
            )
            qdrant_mem.upsert_documents(
                [{"text": "Alpha secret for guest 20", "source": "g20.txt"}],
                doc_name_override="g20::g", document_id=4, guest_session_id=20, filename="g20.txt",
            )

            # Each actor retrieves ONLY their own vector
            u1_hits = qdrant_mem.search("alpha", owner_id=1)
            u2_hits = qdrant_mem.search("alpha", owner_id=2)
            g10_hits = qdrant_mem.search("alpha", guest_session_id=10)
            g20_hits = qdrant_mem.search("alpha", guest_session_id=20)
            with pytest.raises(ValueError, match="Either owner_id or guest_session_id"):
                qdrant_mem.search("alpha")

        assert [h["document_id"] for h in u1_hits] == [1]
        assert [h["document_id"] for h in u2_hits] == [2]
        assert [h["document_id"] for h in g10_hits] == [3]
        assert [h["document_id"] for h in g20_hits] == [4]


# ---------------------------------------------------------------------------
# 3. End-to-End API + Guest Cleanup + Retry with Qdrant
# ---------------------------------------------------------------------------
class TestEndToEndQdrantWorkflows:
    def test_upload_ask_retry_and_guest_cleanup_with_qdrant(self, make_client, db, qdrant_mem):
        user_c = make_client()
        guest_c = make_client()

        headers = {
            "Authorization": f"Bearer {user_c.post('/auth/register', json={'email': 'q@example.com', 'password': 'Password123!'}).json()['access_token']}"
        }
        gs_id = guest_c.post("/guest/session").json()["id"]

        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            u_up = user_c.post(
                "/upload",
                files={"file": ("alpha.txt", b"Alpha user manual", "text/plain")},
                headers=headers,
            )
            assert u_up.status_code == 200
            g_up = guest_c.post(
                "/upload",
                files={"file": ("guest.txt", b"Guest session notes", "text/plain")},
            )
            assert g_up.status_code == 200
            assert qdrant_mem.count() == 2

            # Registered user /ask only sees user's vector, not guest's
            with patch("rag.chain._call_llm", return_value="User answer"):
                ask_u = user_c.post("/ask", json={"question": "alpha"}, headers=headers)
            assert ask_u.status_code == 200
            assert "alpha.txt" in ask_u.json()["sources"][0]

            # Expire guest session & run cleanup -> removes guest vector, keeps user vector
            gs = db.get(GuestSession, gs_id)
            gs.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
            cleanup_expired_guest_sessions(db)
            assert qdrant_mem.count() == 1

            # Retry user doc -> still 1 point (no duplicates)
            u_doc_id = u_up.json()["document_id"]
            retry_resp = user_c.post(f"/documents/{u_doc_id}/retry", headers=headers)
            assert retry_resp.status_code == 200
            assert qdrant_mem.count() == 1


# ---------------------------------------------------------------------------
# 4. ChromaDB -> Qdrant Migration
# ---------------------------------------------------------------------------
class TestChromaToQdrantMigration:
    def test_migration_preserves_embeddings_is_idempotent_and_handles_missing_ownership(self, qdrant_mem):
        chroma = chromadb.EphemeralClient()
        col = chroma.get_or_create_collection(f"mig_test_{uuid.uuid4().hex[:8]}")

        col.add(
            ids=["c1", "c2", "c3"],
            documents=["Owned doc", "Missing ownership doc", "Bad dim doc"],
            embeddings=[
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
            ],
            metadatas=[
                {"source": "owned.txt", "doc_name": "owned.txt", "owner_id": 7, "document_id": 99},
                {"source": "legacy.txt", "doc_name": "legacy.txt"},
                {"source": "bad.txt", "doc_name": "bad.txt", "owner_id": 8},
            ],
        )

        # Require ownership -> c2 skipped, c1 and c3 migrated
        summary1 = migrate_chroma_to_qdrant(col, qdrant_store=qdrant_mem, require_ownership=True)
        assert summary1["discovered"] == 3
        assert summary1["migrated"] == 2
        assert summary1["skipped"] == 1
        assert summary1["missing_ownership"] == 1
        assert summary1["failed"] == 0
        assert summary1["qdrant_count_after"] == 2

        # Idempotent re-run -> count remains 2
        summary2 = migrate_chroma_to_qdrant(col, qdrant_store=qdrant_mem, require_ownership=True)
        assert summary2["qdrant_count_after"] == 2

        # Source ChromaDB collection was NOT modified
        assert col.count() == 3

        # Verify retrieval of migrated vector for owner_id=7
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            hits = qdrant_mem.search("alpha", owner_id=7)
        assert len(hits) == 1
        assert hits[0]["document_id"] == 99


# ---------------------------------------------------------------------------
# 5. Payload Indexes, Anonymous Rejection & Conversation Scoping Regressions
# ---------------------------------------------------------------------------
class TestQdrantCorrectiveRegressions:
    def test_ensure_collection_creates_missing_payload_indexes_only(self):
        mock_client = MagicMock()
        mock_client.collection_exists.return_value = True
        mock_info = MagicMock()
        mock_info.config.params.vectors = VectorParams(size=4, distance=Distance.COSINE)
        mock_info.payload_schema = {"owner_id": MagicMock()}
        mock_client.get_collection.return_value = mock_info

        store = QdrantVectorStore(client=mock_client, collection_name="dev", dimension=4)
        created = store.ensure_payload_indexes()
        assert set(created) == {"guest_session_id", "document_id", "doc_name"}
        assert mock_client.create_payload_index.call_count == 3

    def test_anonymous_upload_and_ask_rejected_and_empty_conv_scoped(self, make_client):
        anon = make_client()
        assert anon.post(
            "/upload",
            files={"file": ("a.txt", b"hello", "text/plain")},
        ).status_code == 401
        assert anon.post("/ask", json={"question": "hello"}).status_code == 401

        # Registered user uploads a doc, creates a conversation WITHOUT attaching it
        user_c = make_client()
        headers = {
            "Authorization": f"Bearer {user_c.post('/auth/register', json={'email': 'scoped@example.com', 'password': 'Password123!'}).json()['access_token']}"
        }
        with patch("rag.qdrant_store.embed", side_effect=_fake_embed):
            doc_id = user_c.post(
                "/upload",
                files={"file": ("alpha.txt", b"Alpha secret", "text/plain")},
                headers=headers,
            ).json()["document_id"]

            conv_id = user_c.post("/conversations", json={"title": "Empty Conv"}, headers=headers).json()["id"]
            # Empty conversation-document association must NOT expose unrelated docs
            empty_ask = user_c.post(
                "/ask",
                json={"question": "alpha", "conversation_id": conv_id},
                headers=headers,
            )
            assert empty_ask.status_code == 200
            assert empty_ask.json()["sources"] == []
            assert "No indexed documents found" in empty_ask.json()["answer"]

            # Attaching doc_id allows retrieval of that doc
            assert user_c.post(f"/conversations/{conv_id}/documents/{doc_id}", headers=headers).status_code == 201
            with patch("rag.chain._call_llm", return_value="Found alpha"):
                scoped_ask = user_c.post(
                    "/ask",
                    json={"question": "alpha", "conversation_id": conv_id},
                    headers=headers,
                )
            assert scoped_ask.status_code == 200
            assert scoped_ask.json()["sources"] == ["alpha.txt, chunk 1"]
