"""
database/schemas.py
Pydantic v2 request/response schemas for all database-backed resources.
Keeps validation separate from ORM models.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator


# ---------------------------------------------------------------------------
# Users & Authentication
# ---------------------------------------------------------------------------
class UserCreate(BaseModel):
    email: EmailStr
    is_guest: bool = False


class UserRead(BaseModel):
    id: int
    email: str
    full_name: str | None = None
    is_active: bool
    is_guest: bool
    created_at: datetime

    model_config = {"from_attributes": True}


def _validate_password_strength(v: str) -> str:
    if not v or not v.strip():
        raise ValueError("Password cannot be blank.")
    if len(v) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(v) > 128:
        raise ValueError("Password must be at most 128 characters long.")
    return v


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _validate_password_strength(v)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr) -> str:
        return str(v).strip().lower()


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: EmailStr | None) -> str | None:
        return str(v).strip().lower() if v is not None else None

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _validate_password_strength(v)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserRead


class MessageResponse(BaseModel):
    message: str


# ---------------------------------------------------------------------------
# Guest Sessions
# ---------------------------------------------------------------------------
class GuestSessionRead(BaseModel):
    id: int
    is_active: bool
    expires_at: datetime
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class DocumentRead(BaseModel):
    id: int
    owner_id: int | None
    guest_session_id: int | None = None
    filename: str
    file_type: str
    file_size: int = 0
    content_type: str | None = None
    chroma_doc_name: str
    chunk_count: int
    category: str = "general"
    category_description: str | None = None
    status: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentCategoryUpdate(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    category_description: str | None = Field(default=None, max_length=500)


class UploadResponse(BaseModel):
    filename: str
    chunks: int
    message: str
    document_id: int | None = None
    status: str | None = None
    category: str = "general"
    category_description: str | None = None


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------
class ConversationCreate(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=512)
    owner_id: int | None = None
    model_id: str | None = Field(default=None, max_length=128)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=512)
    model_id: str | None = Field(default=None, max_length=128)


class ConversationRead(BaseModel):
    id: int
    owner_id: int | None
    guest_session_id: int | None = None
    title: str
    model_id: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PaginatedConversations(BaseModel):
    items: list[ConversationRead]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
class MessageCreate(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class MessageRead(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    sources: list[str] = Field(default_factory=list)
    model_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class PaginatedMessages(BaseModel):
    items: list[MessageRead]
    total: int
    limit: int
    offset: int


class PaginatedDocuments(BaseModel):
    items: list[DocumentRead]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# RAG / Chat
# ---------------------------------------------------------------------------
class QuestionRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    conversation_id: int | None = None
    request_id: str | None = Field(default=None, max_length=128)
    model_id: str | None = Field(default=None, max_length=128)


class AnswerResponse(BaseModel):
    answer: str
    sources: list[str]
    conversation_id: int | None = None
    model_id: str | None = None


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    database: str
    chromadb: str
    qdrant: str | None = None
