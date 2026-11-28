"""
database/repositories.py
Thin CRUD layer over SQLAlchemy models.
No business logic — that belongs in services.py.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from database.models import Conversation, Document, Message, User

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, email: str, is_guest: bool = False) -> User:
        user = User(email=email, is_guest=is_guest)
        self._db.add(user)
        self._db.commit()
        self._db.refresh(user)
        logger.info("Created user id=%d email=%s", user.id, user.email)
        return user

    def get_by_id(self, user_id: int) -> User | None:
        return self._db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self._db.query(User).filter(User.email == email).first()

    def list_all(self) -> list[User]:
        return self._db.query(User).order_by(User.id).all()

    def deactivate(self, user_id: int) -> User | None:
        user = self.get_by_id(user_id)
        if user:
            user.is_active = False
            user.updated_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(user)
        return user


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class DocumentRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        filename: str,
        file_type: str,
        storage_path: str,
        chroma_doc_name: str,
        owner_id: int | None = None,
    ) -> Document:
        doc = Document(
            filename=filename,
            file_type=file_type,
            storage_path=storage_path,
            chroma_doc_name=chroma_doc_name,
            owner_id=owner_id,
            status="pending",
        )
        self._db.add(doc)
        self._db.commit()
        self._db.refresh(doc)
        return doc

    def get_by_id(self, doc_id: int) -> Document | None:
        return self._db.get(Document, doc_id)

    def get_by_chroma_name(self, chroma_doc_name: str) -> Document | None:
        return (
            self._db.query(Document)
            .filter(Document.chroma_doc_name == chroma_doc_name)
            .first()
        )

    def list_all(self) -> list[Document]:
        return self._db.query(Document).order_by(Document.created_at.desc()).all()

    def list_by_owner(self, owner_id: int) -> list[Document]:
        return (
            self._db.query(Document)
            .filter(Document.owner_id == owner_id)
            .order_by(Document.created_at.desc())
            .all()
        )

    def mark_indexed(self, doc_id: int, chunk_count: int) -> Document | None:
        doc = self.get_by_id(doc_id)
        if doc:
            doc.status = "indexed"
            doc.chunk_count = chunk_count
            doc.updated_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(doc)
        return doc

    def mark_failed(self, doc_id: int) -> Document | None:
        doc = self.get_by_id(doc_id)
        if doc:
            doc.status = "failed"
            doc.updated_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(doc)
        return doc


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------
class ConversationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, title: str = "New Conversation", owner_id: int | None = None) -> Conversation:
        conv = Conversation(title=title, owner_id=owner_id)
        self._db.add(conv)
        self._db.commit()
        self._db.refresh(conv)
        return conv

    def get_by_id(self, conv_id: int) -> Conversation | None:
        return self._db.get(Conversation, conv_id)

    def list_by_owner(self, owner_id: int) -> list[Conversation]:
        return (
            self._db.query(Conversation)
            .filter(Conversation.owner_id == owner_id)
            .order_by(Conversation.updated_at.desc())
            .all()
        )

    def delete(self, conv_id: int) -> bool:
        conv = self.get_by_id(conv_id)
        if conv:
            self._db.delete(conv)
            self._db.commit()
            return True
        return False


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
class MessageRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, conversation_id: int, role: str, content: str) -> Message:
        msg = Message(conversation_id=conversation_id, role=role, content=content)
        self._db.add(msg)
        self._db.commit()
        self._db.refresh(msg)
        return msg

    def list_by_conversation(self, conversation_id: int) -> list[Message]:
        return (
            self._db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
            .all()
        )
