"""
database/engine.py
SQLAlchemy engine and session factory.

Environment variables:
  DATABASE_URL   - Full PostgreSQL DSN.  Falls back to SQLite for local dev.
  TEST_DATABASE_URL - Overrides DATABASE_URL in tests.
"""
import logging
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

load_dotenv()

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Connection URL — prefer env var; fall back to local SQLite
# ---------------------------------------------------------------------------
_DEFAULT_SQLITE = "sqlite:///./data/app.db"
DATABASE_URL: str = os.getenv("DATABASE_URL", _DEFAULT_SQLITE)

# SQLite needs a special connect_args; PostgreSQL does not
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=_connect_args,
    echo=False,          # set True to log SQL in development
    pool_pre_ping=True,  # detects stale connections
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)

logger.info("Database engine created. URL scheme: %s", DATABASE_URL.split(":")[0])


def get_db():
    """FastAPI dependency — yields a DB session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_connection() -> bool:
    """Return True if the database is reachable."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.error("Database connection failed: %s", exc)
        return False
