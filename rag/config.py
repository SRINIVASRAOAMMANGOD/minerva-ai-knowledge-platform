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
QDRANT_LOCAL_PATH = Path(os.getenv("QDRANT_LOCAL_PATH", str(DATA_DIR / "qdrant")))

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# ChromaDB (preserved as migration source)
# ---------------------------------------------------------------------------
COLLECTION_NAME = "developer_docs"
CHROMA_DISTANCE_METRIC = "cosine"   # collection space; threshold values are in [0, 2]

# ---------------------------------------------------------------------------
# Qdrant (Phase 6 vector store)
# ---------------------------------------------------------------------------
QDRANT_URL: str = os.getenv("QDRANT_URL", "").strip()
QDRANT_API_KEY: str = os.getenv("QDRANT_API_KEY", "").strip()
QDRANT_COLLECTION_NAME: str = os.getenv("QDRANT_COLLECTION_NAME", COLLECTION_NAME)
QDRANT_DISTANCE_METRIC: str = os.getenv("QDRANT_DISTANCE_METRIC", "cosine").lower()
QDRANT_TIMEOUT: int = int(os.getenv("QDRANT_TIMEOUT", "10"))

# ---------------------------------------------------------------------------
# Embedding  — single source of truth
# ---------------------------------------------------------------------------
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
EMBEDDING_DIMENSION = int(os.getenv("EMBEDDING_DIMENSION", "1536"))
EMBEDDING_URL = "https://openrouter.ai/api/v1/embeddings"
EMBEDDING_TIMEOUT = 60                              # seconds per request
EMBEDDING_MAX_RETRIES = 3

# ---------------------------------------------------------------------------
# RAG Pipeline Tuning (Phase 7)
# ---------------------------------------------------------------------------
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "900"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RETRIEVAL_TOP_K = int(os.getenv("RETRIEVAL_TOP_K", "10"))
MAX_CONTEXT_CHARS = int(os.getenv("MAX_CONTEXT_CHARS", "12000"))
MAX_CONTEXT_CHUNKS = int(os.getenv("MAX_CONTEXT_CHUNKS", "6"))
RERANKING_ENABLED = os.getenv("RERANKING_ENABLED", "true").strip().lower() == "true"
RERANK_VECTOR_WEIGHT = float(os.getenv("RERANK_VECTOR_WEIGHT", "0.7"))
DEDUP_SIMILARITY_THRESHOLD = float(os.getenv("DEDUP_SIMILARITY_THRESHOLD", "0.9"))

# ---------------------------------------------------------------------------
# Conversation History (Phase 8)
# ---------------------------------------------------------------------------
CONVERSATION_HISTORY_TURNS = int(os.getenv("CONVERSATION_HISTORY_TURNS", "6"))
MAX_HISTORY_CHARS = int(os.getenv("MAX_HISTORY_CHARS", "3000"))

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
