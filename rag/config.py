import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
DATA_DIR = Path("data")
UPLOAD_DIR = DATA_DIR / "uploads"
CHROMA_DIR = DATA_DIR / "chroma"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# ChromaDB
# ---------------------------------------------------------------------------
COLLECTION_NAME = "developer_docs"
CHROMA_DISTANCE_METRIC = "cosine"   # collection space; threshold values are in [0, 2]

# ---------------------------------------------------------------------------
# Embedding  — single source of truth
# ---------------------------------------------------------------------------
EMBEDDING_MODEL = "text-embedding-3-small"          # model sent to OpenRouter
EMBEDDING_URL = "https://openrouter.ai/api/v1/embeddings"
EMBEDDING_TIMEOUT = 60                              # seconds per request
EMBEDDING_MAX_RETRIES = 3

# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------
OPENROUTER_MODEL = "google/gemini-2.5-flash-lite"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
LLM_TIMEOUT = 120
LLM_MAX_RETRIES = 3

# ---------------------------------------------------------------------------
# API key — validated once at startup
# ---------------------------------------------------------------------------
OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
if not OPENROUTER_API_KEY:
    logger.warning(
        "OPENROUTER_API_KEY is not set. "
        "Embedding and LLM calls will fail until the key is provided."
    )
