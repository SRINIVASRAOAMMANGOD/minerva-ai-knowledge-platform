"""
database/repositories.py
Thin CRUD layer over SQLAlchemy models.
No business logic — that belongs in services.py.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from database.models import (
    Conversation,
    Document,
    GuestSession,
    Message,
    RefreshToken,
    RevokedToken,
    User,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        email: str,
        is_guest: bool = False,
        password_hash: str | None = None,
        full_name: str | None = None,
    ) -> User:
        user = User(
            email=email,
            is_guest=is_guest,
            password_hash=password_hash,
            full_name=full_name,
        )
        self._db.add(user)
        self._db.commit()
        self._db.refresh(user)
        logger.info("Created user id=%d email=%s", user.id, user.email)
        return user

    def update(
        self,
        user_id: int,
        *,
        email: str | None = None,
        full_name: str | None = None,
        password_hash: str | None = None,
    ) -> User | None:
        user = self.get_by_id(user_id)
        if not user:
            return None
        if email is not None:
            user.email = email
        if full_name is not None:
            user.full_name = full_name
        if password_hash is not None:
            user.password_hash = password_hash
        user.updated_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(user)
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
        guest_session_id: int | None = None,
        storage_backend: str = "local",
        storage_key: str | None = None,
        file_size: int = 0,
        content_type: str | None = None,
        status: str = "pending",
    ) -> Document:
        doc = Document(
            filename=filename,
            file_type=file_type,
            storage_path=storage_path,
            storage_backend=storage_backend,
            storage_key=storage_key,
            file_size=file_size,
            content_type=content_type,
            chroma_doc_name=chroma_doc_name,
            owner_id=owner_id,
            guest_session_id=guest_session_id,
            status=status,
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

    def list_by_guest_session(self, guest_session_id: int) -> list[Document]:
        return (
            self._db.query(Document)
            .filter(Document.guest_session_id == guest_session_id)
            .order_by(Document.created_at.desc())
            .all()
        )

    def delete(self, doc_id: int) -> bool:
        doc = self.get_by_id(doc_id)
        if doc:
            self._db.delete(doc)
            self._db.commit()
            return True
        return False

    def mark_processing(self, doc_id: int) -> Document | None:
        doc = self.get_by_id(doc_id)
        if doc:
            doc.status = "processing"
            doc.error_message = None
            doc.updated_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(doc)
        return doc

    def mark_processed(self, doc_id: int, chunk_count: int) -> Document | None:
        doc = self.get_by_id(doc_id)
        if doc:
            doc.status = "processed"
            doc.chunk_count = chunk_count
            doc.error_message = None
            doc.updated_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(doc)
        return doc

    def mark_indexed(self, doc_id: int, chunk_count: int) -> Document | None:
        doc = self.get_by_id(doc_id)
        if doc:
            doc.status = "indexed"
            doc.chunk_count = chunk_count
            doc.error_message = None
            doc.updated_at = datetime.now(timezone.utc)
            self._db.commit()
            self._db.refresh(doc)
        return doc

    def mark_failed(self, doc_id: int, error_message: str | None = None) -> Document | None:
        doc = self.get_by_id(doc_id)
        if doc:
            doc.status = "failed"
            doc.error_message = error_message[:512] if error_message else None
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

    def create(
        self,
        title: str = "New Conversation",
        owner_id: int | None = None,
        guest_session_id: int | None = None,
    ) -> Conversation:
        conv = Conversation(
            title=title, owner_id=owner_id, guest_session_id=guest_session_id
        )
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

    def list_by_guest_session(self, guest_session_id: int) -> list[Conversation]:
        return (
            self._db.query(Conversation)
            .filter(Conversation.guest_session_id == guest_session_id)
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


# ---------------------------------------------------------------------------
# Refresh & Revoked Tokens
# ---------------------------------------------------------------------------
class RefreshTokenRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, jti: str, user_id: int, expires_at: datetime) -> RefreshToken:
        record = RefreshToken(jti=jti, user_id=user_id, expires_at=expires_at)
        self._db.add(record)
        self._db.commit()
        self._db.refresh(record)
        return record

    def get_by_jti(self, jti: str) -> RefreshToken | None:
        return self._db.query(RefreshToken).filter(RefreshToken.jti == jti).first()

    def revoke(self, jti: str, replaced_by_jti: str | None = None) -> RefreshToken | None:
        record = self.get_by_jti(jti)
        if record and record.revoked_at is None:
            record.revoked_at = datetime.now(timezone.utc)
            record.replaced_by_jti = replaced_by_jti
            self._db.commit()
            self._db.refresh(record)
        return record

    def revoke_all_for_user(self, user_id: int) -> int:
        now = datetime.now(timezone.utc)
        count = (
            self._db.query(RefreshToken)
            .filter(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .update({"revoked_at": now})
        )
        self._db.commit()
        return count


class RevokedTokenRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def revoke(self, jti: str, expires_at: datetime, token_type: str = "access") -> RevokedToken:
        existing = self._db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
        if existing:
            return existing
        record = RevokedToken(jti=jti, expires_at=expires_at, token_type=token_type)
        self._db.add(record)
        self._db.commit()
        self._db.refresh(record)
        return record

    def is_revoked(self, jti: str) -> bool:
        return self._db.query(RevokedToken).filter(RevokedToken.jti == jti).first() is not None


# ---------------------------------------------------------------------------
# Guest Sessions
# ---------------------------------------------------------------------------
class GuestSessionRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create(self, token_hash: str, expires_at: datetime) -> GuestSession:
        session = GuestSession(token_hash=token_hash, expires_at=expires_at)
        self._db.add(session)
        self._db.commit()
        self._db.refresh(session)
        logger.info("Created guest session id=%d", session.id)
        return session

    def get_by_id(self, session_id: int) -> GuestSession | None:
        return self._db.get(GuestSession, session_id)

    def get_by_token_hash(self, token_hash: str) -> GuestSession | None:
        return (
            self._db.query(GuestSession)
            .filter(GuestSession.token_hash == token_hash)
            .first()
        )

    def touch(self, session: GuestSession) -> GuestSession:
        session.last_seen_at = datetime.now(timezone.utc)
        self._db.commit()
        self._db.refresh(session)
        return session

    def deactivate(self, session_id: int) -> GuestSession | None:
        session = self.get_by_id(session_id)
        if session:
            session.is_active = False
            self._db.commit()
            self._db.refresh(session)
        return session

    def list_expired_or_inactive(self, now: datetime) -> list[GuestSession]:
        return (
            self._db.query(GuestSession)
            .filter((GuestSession.expires_at <= now) | (GuestSession.is_active.is_(False)))
            .all()
        )

    def delete(self, session_id: int) -> bool:
        session = self.get_by_id(session_id)
        if session:
            self._db.delete(session)
            self._db.commit()
            return True
        return False
