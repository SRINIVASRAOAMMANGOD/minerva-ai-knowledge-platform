"""
app/main.py
FastAPI application factory.
Run: uvicorn app.main:app --reload --port 8000
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.routes import auth, chat, conversations, documents, guest, health, models_usage
from app.services.cleanup_service import cleanup_expired_guest_sessions
from database.engine import DATABASE_URL, SessionLocal, engine
from database.models import Base

logger = logging.getLogger(__name__)
_CLEANUP_INTERVAL_SECONDS = int(os.getenv("GUEST_CLEANUP_INTERVAL_MINUTES", "5")) * 60


async def _scheduled_guest_cleanup() -> None:
    """Periodically clean up expired guest sessions in the background."""
    while True:
        await asyncio.sleep(_CLEANUP_INTERVAL_SECONDS)
        db = SessionLocal()
        try:
            cleanup_expired_guest_sessions(db)
        except Exception:
            logger.exception("Scheduled guest cleanup failed")
        finally:
            db.close()


@asynccontextmanager
async def _lifespan(_: FastAPI):
    task = asyncio.create_task(_scheduled_guest_cleanup())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def create_app() -> FastAPI:
    application = FastAPI(
        title="MINERVA API",
        version="2.0.0",
        description="MINERVA — Multi-Domain AI Knowledge Platform.",
        lifespan=_lifespan,
    )

    # Create tables if they don't exist (dev convenience; production uses Alembic)
    Base.metadata.create_all(bind=engine)

    cors_origins = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()
    ]
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def csrf_origin_check(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and "*" not in cors_origins and origin not in cors_origins:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin request rejected by CSRF Origin check."},
                )
        return await call_next(request)

    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(guest.router)
    application.include_router(models_usage.router)
    application.include_router(documents.router)
    application.include_router(chat.router)
    application.include_router(conversations.router)

    logger.info("MINERVA API ready. DB: %s", DATABASE_URL.split(":")[0])
    return application


app = create_app()
