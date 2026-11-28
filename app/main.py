"""
app/main.py
FastAPI application factory.
Run: uvicorn app.main:app --reload --port 8000
"""
import logging

from fastapi import FastAPI

from app.routes import chat, conversations, documents, health
from database.engine import DATABASE_URL, check_connection
from database.models import Base
from database.engine import engine

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    application = FastAPI(
        title="RAG Platform API",
        version="2.0.0",
        description="Production-ready generalized RAG platform.",
    )

    # Create tables if they don't exist (dev convenience; production uses Alembic)
    Base.metadata.create_all(bind=engine)

    application.include_router(health.router)
    application.include_router(documents.router)
    application.include_router(chat.router)
    application.include_router(conversations.router)

    logger.info("RAG Platform app ready. DB: %s", DATABASE_URL.split(":")[0])
    return application


app = create_app()
