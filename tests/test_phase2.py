"""
tests/test_phase2.py
Phase 2 test suite — database models, repositories, services, API routes.
Uses an in-memory SQLite database; never touches production PostgreSQL or ChromaDB.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from database.engine import get_db
from database.models import Base, Conversation, Document, Message, User
from database.repositories import (
    ConversationRepository,
    DocumentRepository,
    MessageRepository,
    UserRepository,
)
from database.schemas import AnswerResponse, DocumentRead, HealthResponse


# ---------------------------------------------------------------------------
# In-memory SQLite engine for all Phase 2 tests
# ---------------------------------------------------------------------------
TEST_DATABASE_URL = "sqlite:///./data/test_app.db"

@pytest.fixture(scope="function")
def engine():
    eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    Base.metadata.drop_all(bind=eng)
    eng.dispose()
    # Remove the test db file
    import os
    try:
        os.remove("data/test_app.db")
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


# ---------------------------------------------------------------------------
# 1. Database engine / connection
# ---------------------------------------------------------------------------
class TestDatabaseEngine:
    def test_tables_created(self, engine):
        from sqlalchemy import inspect
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        assert "users" in tables
        assert "documents" in tables
        assert "conversations" in tables
        assert "messages" in tables

    def test_check_connection_sqlite(self):
        from database import engine as eng_module
        # Patch engine to use in-memory SQLite
        from sqlalchemy import create_engine as _ce
        test_eng = _ce("sqlite://", connect_args={"check_same_thread": False})
        with patch.object(eng_module, "engine", test_eng):
            assert eng_module.check_connection() is True

    def test_get_db_yields_session(self, engine):
        Session = sessionmaker(bind=engine)
        # Confirm get_db generator yields and closes
        from database import engine as eng_module
        with patch.object(eng_module, "SessionLocal", Session):
            gen = eng_module.get_db()
            session = next(gen)
            assert session is not None
            try:
                next(gen)
            except StopIteration:
                pass


# ---------------------------------------------------------------------------
# 2. Models — relationships and constraints
# ---------------------------------------------------------------------------
class TestModels:
    def test_user_model_defaults(self, db):
        user = User(email="test@example.com")
        db.add(user)
        db.commit()
        db.refresh(user)
        assert user.id is not None
        assert user.is_active is True
        assert user.is_guest is False
        assert user.created_at is not None

    def test_user_email_unique(self, db):
        db.add(User(email="dupe@example.com"))
        db.commit()
        db.add(User(email="dupe@example.com"))
        from sqlalchemy.exc import IntegrityError
        with pytest.raises(IntegrityError):
            db.commit()

    def test_document_defaults(self, db):
        doc = Document(
            filename="test.pdf",
            file_type="pdf",
            storage_path="data/uploads/test.pdf",
            chroma_doc_name="test.pdf",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        assert doc.status == "pending"
        assert doc.chunk_count == 0
        assert doc.owner_id is None

    def test_conversation_cascades_messages(self, db):
        conv = Conversation(title="Test conv")
        db.add(conv)
        db.commit()
        msg = Message(conversation_id=conv.id, role="user", content="hello")
        db.add(msg)
        db.commit()
        db.delete(conv)
        db.commit()
        remaining = db.query(Message).filter(Message.conversation_id == conv.id).count()
        assert remaining == 0

    def test_user_document_relationship(self, db):
        user = User(email="owner@example.com")
        db.add(user)
        db.commit()
        doc = Document(
            filename="guide.pdf",
            file_type="pdf",
            storage_path="data/uploads/guide.pdf",
            chroma_doc_name="guide.pdf",
            owner_id=user.id,
        )
        db.add(doc)
        db.commit()
        db.refresh(user)
        assert len(user.documents) == 1
        assert user.documents[0].filename == "guide.pdf"

    def test_message_role_values(self, db):
        conv = Conversation(title="Roles test")
        db.add(conv)
        db.commit()
        for role in ("user", "assistant"):
            db.add(Message(conversation_id=conv.id, role=role, content=f"{role} text"))
        db.commit()
        msgs = db.query(Message).filter(Message.conversation_id == conv.id).all()
        assert {m.role for m in msgs} == {"user", "assistant"}


# ---------------------------------------------------------------------------
# 3. Repositories — CRUD operations
# ---------------------------------------------------------------------------
class TestUserRepository:
    def test_create_and_get_by_id(self, db):
        repo = UserRepository(db)
        user = repo.create("alice@example.com")
        fetched = repo.get_by_id(user.id)
        assert fetched.email == "alice@example.com"

    def test_get_by_email(self, db):
        repo = UserRepository(db)
        repo.create("bob@example.com")
        found = repo.get_by_email("bob@example.com")
        assert found is not None
        assert found.email == "bob@example.com"

    def test_get_by_email_not_found(self, db):
        assert UserRepository(db).get_by_email("nobody@example.com") is None

    def test_deactivate(self, db):
        repo = UserRepository(db)
        user = repo.create("carol@example.com")
        result = repo.deactivate(user.id)
        assert result.is_active is False

    def test_list_all(self, db):
        repo = UserRepository(db)
        repo.create("x@example.com")
        repo.create("y@example.com")
        assert len(repo.list_all()) >= 2

    def test_create_guest(self, db):
        user = UserRepository(db).create("guest@example.com", is_guest=True)
        assert user.is_guest is True


class TestDocumentRepository:
    def _make_doc(self, repo, name="doc.pdf", owner_id=None):
        return repo.create(
            filename=name,
            file_type="pdf",
            storage_path=f"data/uploads/{name}",
            chroma_doc_name=name,
            owner_id=owner_id,
        )

    def test_create_and_get(self, db):
        repo = DocumentRepository(db)
        doc = self._make_doc(repo)
        assert repo.get_by_id(doc.id).filename == "doc.pdf"

    def test_mark_indexed(self, db):
        repo = DocumentRepository(db)
        doc = self._make_doc(repo)
        updated = repo.mark_indexed(doc.id, chunk_count=12)
        assert updated.status == "indexed"
        assert updated.chunk_count == 12

    def test_mark_failed(self, db):
        repo = DocumentRepository(db)
        doc = self._make_doc(repo)
        updated = repo.mark_failed(doc.id)
        assert updated.status == "failed"

    def test_get_by_chroma_name(self, db):
        repo = DocumentRepository(db)
        self._make_doc(repo, name="guide.pdf")
        found = repo.get_by_chroma_name("guide.pdf")
        assert found is not None

    def test_list_by_owner(self, db):
        user_repo = UserRepository(db)
        doc_repo = DocumentRepository(db)
        user = user_repo.create("owner@example.com")
        self._make_doc(doc_repo, "a.pdf", owner_id=user.id)
        self._make_doc(doc_repo, "b.pdf", owner_id=user.id)
        self._make_doc(doc_repo, "c.pdf", owner_id=None)
        docs = doc_repo.list_by_owner(user.id)
        assert len(docs) == 2

    def test_get_nonexistent_returns_none(self, db):
        assert DocumentRepository(db).get_by_id(9999) is None


class TestConversationRepository:
    def test_create_and_get(self, db):
        repo = ConversationRepository(db)
        conv = repo.create(title="Test chat")
        assert repo.get_by_id(conv.id).title == "Test chat"

    def test_delete(self, db):
        repo = ConversationRepository(db)
        conv = repo.create()
        assert repo.delete(conv.id) is True
        assert repo.get_by_id(conv.id) is None

    def test_delete_nonexistent(self, db):
        assert ConversationRepository(db).delete(99999) is False

    def test_list_by_owner(self, db):
        user = UserRepository(db).create("cowner@example.com")
        repo = ConversationRepository(db)
        repo.create(owner_id=user.id)
        repo.create(owner_id=user.id)
        repo.create(owner_id=None)
        assert len(repo.list_by_owner(user.id)) == 2


class TestMessageRepository:
    def test_create_and_list(self, db):
        conv = ConversationRepository(db).create()
        msg_repo = MessageRepository(db)
        msg_repo.create(conv.id, "user", "hello")
        msg_repo.create(conv.id, "assistant", "hi there")
        msgs = msg_repo.list_by_conversation(conv.id)
        assert len(msgs) == 2
        assert msgs[0].role == "user"
        assert msgs[1].role == "assistant"

    def test_messages_ordered_by_created_at(self, db):
        conv = ConversationRepository(db).create()
        repo = MessageRepository(db)
        for i in range(5):
            repo.create(conv.id, "user", f"msg {i}")
        msgs = repo.list_by_conversation(conv.id)
        timestamps = [m.created_at for m in msgs]
        assert timestamps == sorted(timestamps)


# ---------------------------------------------------------------------------
# 4. API routes — via TestClient with overridden DB dependency
# ---------------------------------------------------------------------------
@pytest.fixture(scope="function")
def client(engine):
    """TestClient with DB dependency overridden to use in-memory SQLite.
    Tables are created on the test engine BEFORE the app starts, so all
    routes see them through the overridden session.
    """
    from app.dependencies.auth import (
        get_actor,
        get_current_active_user,
        get_optional_current_user,
    )
    from app.main import app

    # Ensure tables exist on the test engine
    Base.metadata.create_all(bind=engine)

    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    # Create a default Phase 2 test user for protected route tests
    seed_session = Session()
    test_user = UserRepository(seed_session).create("phase2test@example.com")
    seed_session.close()

    def override_get_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    def override_current_user():
        return test_user

    def override_actor():
        return test_user, None

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_active_user] = override_current_user
    app.dependency_overrides[get_optional_current_user] = override_current_user
    app.dependency_overrides[get_actor] = override_actor
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


class TestHealthRoute:
    def test_health_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["database"] == "ok"
        assert "chromadb" in data

    def test_root(self, client):
        resp = client.get("/")
        assert resp.status_code == 200


class TestDocumentRoutes:
    def test_upload_unsupported_type(self, client):
        resp = client.post(
            "/upload",
            files={"file": ("bad.docx", b"content", "application/octet-stream")},
        )
        assert resp.status_code == 400

    def test_upload_txt_success(self, client):
        content = b"Python is great. " * 50
        with (
            patch("app.services.document_service.save_and_load", new_callable=AsyncMock,
                  return_value=[{"text": "Python is great.", "source": "test.txt, chunk 1"}]),
            patch("app.services.document_service.add_documents", return_value=3),
        ):
            resp = client.post(
                "/upload",
                files={"file": ("test.txt", content, "text/plain")},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["chunks"] == 3
        assert data["message"] == "indexed"
        assert "document_id" in data

    def test_list_documents_empty(self, client):
        resp = client.get("/documents")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_get_document_not_found(self, client):
        resp = client.get("/documents/9999")
        assert resp.status_code == 404

    def test_upload_embedding_error_returns_502(self, client):
        import requests as _req
        with (
            patch("app.services.document_service.save_and_load", new_callable=AsyncMock,
                  return_value=[{"text": "text", "source": "f.txt, chunk 1"}]),
            patch("app.services.document_service.add_documents",
                  side_effect=_req.HTTPError("bad key")),
        ):
            resp = client.post(
                "/upload",
                files={"file": ("f.txt", b"text", "text/plain")},
            )
        assert resp.status_code == 502


class TestChatRoutes:
    def test_ask_no_docs(self, client):
        with patch("app.services.chat_service.answer_question",
                   return_value={"answer": "No indexed documents found.", "sources": []}):
            resp = client.post("/ask", json={"question": "What is Python?"})
        assert resp.status_code == 200
        data = resp.json()
        assert "answer" in data
        assert "sources" in data

    def test_ask_empty_question_rejected(self, client):
        resp = client.post("/ask", json={"question": ""})
        assert resp.status_code == 422

    def test_ask_with_conversation_id(self, client):
        # Create a conversation first
        conv_resp = client.post("/conversations", json={"title": "Chat"})
        conv_id = conv_resp.json()["id"]
        with patch("app.services.chat_service.answer_question",
                   return_value={"answer": "42", "sources": ["doc.txt"]}):
            resp = client.post("/ask", json={"question": "test?", "conversation_id": conv_id})
        assert resp.status_code == 200


class TestConversationRoutes:
    def test_create_conversation(self, client):
        resp = client.post("/conversations", json={"title": "My chat"})
        assert resp.status_code == 201
        assert resp.json()["title"] == "My chat"

    def test_get_conversation(self, client):
        created = client.post("/conversations", json={}).json()
        resp = client.get(f"/conversations/{created['id']}")
        assert resp.status_code == 200

    def test_get_conversation_not_found(self, client):
        assert client.get("/conversations/99999").status_code == 404

    def test_delete_conversation(self, client):
        created = client.post("/conversations", json={}).json()
        del_resp = client.delete(f"/conversations/{created['id']}")
        assert del_resp.status_code == 204
        assert client.get(f"/conversations/{created['id']}").status_code == 404

    def test_add_and_list_messages(self, client):
        conv = client.post("/conversations", json={"title": "msgs"}).json()
        cid = conv["id"]
        client.post(f"/conversations/{cid}/messages", json={"role": "user", "content": "hi"})
        client.post(f"/conversations/{cid}/messages", json={"role": "assistant", "content": "hello"})
        msgs = client.get(f"/conversations/{cid}/messages").json()
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"

    def test_message_on_missing_conversation(self, client):
        resp = client.post(
            "/conversations/99999/messages",
            json={"role": "user", "content": "hi"},
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 5. Schemas
# ---------------------------------------------------------------------------
class TestSchemas:
    def test_health_response_schema(self):
        h = HealthResponse(status="ok", database="ok", chromadb="ok (5 chunks)")
        assert h.status == "ok"

    def test_answer_response_schema(self):
        a = AnswerResponse(answer="42", sources=["doc.pdf, page 1"])
        assert len(a.sources) == 1

    def test_question_min_length(self):
        from pydantic import ValidationError
        from database.schemas import QuestionRequest
        with pytest.raises(ValidationError):
            QuestionRequest(question="")

    def test_document_read_from_orm(self, db):
        doc = Document(
            filename="test.pdf", file_type="pdf",
            storage_path="data/uploads/test.pdf",
            chroma_doc_name="test.pdf",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        read = DocumentRead.model_validate(doc)
        assert read.filename == "test.pdf"


# ---------------------------------------------------------------------------
# 6. Services
# ---------------------------------------------------------------------------
class TestDocumentService:
    @pytest.mark.asyncio
    async def test_ingest_success(self, db):
        from app.services.document_service import ingest_document
        mock_file = MagicMock()
        mock_file.filename = "sample.txt"
        with (
            patch("app.services.document_service.save_and_load", new_callable=AsyncMock,
                  return_value=[{"text": "hello world", "source": "sample.txt, chunk 1"}]),
            patch("app.services.document_service.add_documents", return_value=1),
        ):
            result = await ingest_document(mock_file, db)
        assert result["chunks"] == 1
        assert result["message"] == "indexed"
        assert result["document_id"] is not None

    @pytest.mark.asyncio
    async def test_ingest_unsupported_type(self, db):
        from app.services.document_service import ingest_document
        mock_file = MagicMock()
        mock_file.filename = "bad.docx"
        with pytest.raises(ValueError, match="Unsupported"):
            await ingest_document(mock_file, db)

    @pytest.mark.asyncio
    async def test_ingest_marks_failed_on_indexing_error(self, db):
        from app.services.document_service import ingest_document
        mock_file = MagicMock()
        mock_file.filename = "fail.txt"
        with (
            patch("app.services.document_service.save_and_load", new_callable=AsyncMock,
                  return_value=[{"text": "text", "source": "fail.txt, chunk 1"}]),
            patch("app.services.document_service.add_documents",
                  side_effect=RuntimeError("embed failed")),
        ):
            with pytest.raises(RuntimeError):
                await ingest_document(mock_file, db)

        repo = DocumentRepository(db)
        docs = repo.list_all()
        assert any(d.status == "failed" for d in docs)


class TestChatService:
    def test_ask_returns_answer(self, db):
        from app.services.chat_service import ask
        with patch("app.services.chat_service.answer_question",
                   return_value={"answer": "42", "sources": []}):
            result = ask("What is 6*7?", db)
        assert result["answer"] == "42"

    def test_ask_with_valid_conversation_persists_messages(self, db):
        from app.services.chat_service import ask
        conv = ConversationRepository(db).create(title="Test")
        with patch("app.services.chat_service.answer_question",
                   return_value={"answer": "hello", "sources": []}):
            ask("hi", db, conversation_id=conv.id)
        msgs = MessageRepository(db).list_by_conversation(conv.id)
        assert len(msgs) == 2
        assert msgs[0].role == "user"
        assert msgs[1].role == "assistant"

    def test_ask_with_missing_conversation_does_not_crash(self, db):
        from app.services.chat_service import ask
        with patch("app.services.chat_service.answer_question",
                   return_value={"answer": "ok", "sources": []}):
            result = ask("test", db, conversation_id=99999)
        assert result["answer"] == "ok"
