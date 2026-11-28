"""
database/schemas.py
Pydantic v2 request/response schemas for all database-backed resources.
Keeps validation separate from ORM models.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
class UserCreate(BaseModel):
    email: EmailStr
    is_guest: bool = False


class UserRead(BaseModel):
    id: int
    email: str
    is_active: bool
    is_guest: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class DocumentRead(BaseModel):
    id: int
    owner_id: int | None
    filename: str
    file_type: str
    chroma_doc_name: str
    chunk_count: int
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UploadResponse(BaseModel):
    filename: str
    chunks: int
    message: str
    document_id: int | None = None


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------
class ConversationCreate(BaseModel):
    title: str = Field(default="New Conversation", max_length=512)
    owner_id: int | None = None


class ConversationRead(BaseModel):
    id: int
    owner_id: int | None
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
class MessageCreate(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class MessageRead(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# RAG / Chat
# ---------------------------------------------------------------------------
class QuestionRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    conversation_id: int | None = None


class AnswerResponse(BaseModel):
    answer: str
    sources: list[str]


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str
    database: str
    chromadb: str
