import logging

import requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from rag.config import (
    EMBEDDING_MAX_RETRIES,
    EMBEDDING_MODEL,
    EMBEDDING_TIMEOUT,
    EMBEDDING_URL,
    OPENROUTER_API_KEY,
)

logger = logging.getLogger(__name__)


@retry(
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
    stop=stop_after_attempt(EMBEDDING_MAX_RETRIES),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def embed(texts: list[str]) -> list[list[float]]:
    """Return embeddings for a list of texts via OpenRouter.

    Raises:
        ValueError: If OPENROUTER_API_KEY is not set or the response is malformed.
        requests.HTTPError: On 4xx/5xx responses (not retried).
        requests.Timeout / requests.ConnectionError: Retried up to EMBEDDING_MAX_RETRIES.
    """
    if not texts:
        return []

    api_key = OPENROUTER_API_KEY
    if not api_key:
        raise ValueError(
            "OPENROUTER_API_KEY is not set. Cannot call the embedding API."
        )

    logger.debug("Embedding %d text(s) with model '%s'", len(texts), EMBEDDING_MODEL)

    response = requests.post(
        EMBEDDING_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json={"model": EMBEDDING_MODEL, "input": texts},
        timeout=EMBEDDING_TIMEOUT,
    )
    response.raise_for_status()

    data = response.json().get("data")
    if not data or len(data) != len(texts):
        raise ValueError(
            f"Embedding API returned unexpected response: "
            f"expected {len(texts)} items, got {len(data) if data else 0}."
        )

    embeddings = [item["embedding"] for item in data]
    logger.debug("Received %d embedding(s)", len(embeddings))
    return embeddings
