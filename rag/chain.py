import logging
import os
import time

import requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from rag.config import LLM_MAX_RETRIES, LLM_TIMEOUT, OPENROUTER_API_KEY, OPENROUTER_MODEL, OPENROUTER_URL
from rag.qdrant_store import search

logger = logging.getLogger(__name__)


@retry(
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
    stop=stop_after_attempt(LLM_MAX_RETRIES),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _call_llm(prompt: str, model: str, api_key: str) -> str:
    """POST to OpenRouter chat completions. Retried on network errors only."""
    response = requests.post(
        OPENROUTER_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json={"model": model, "messages": [{"role": "user", "content": prompt}]},
        timeout=LLM_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def answer_question(
    question: str,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
) -> dict:
    t0 = time.time()
    if owner_id is not None or guest_session_id is not None:
        matches = search(question, owner_id=owner_id, guest_session_id=guest_session_id)
    else:
        matches = search(question)
    logger.debug("Search completed in %.3fs, %d match(es)", time.time() - t0, len(matches))

    for i, m in enumerate(matches, 1):
        logger.debug(
            "Chunk %d | source=%s | distance=%.4f | preview=%.120s",
            i, m["source"], m["distance"], m["text"],
        )

    if not matches:
        return {"answer": "No indexed documents found.", "sources": []}

    threshold = float(os.getenv("SCORE_THRESHOLD", "1.0"))
    relevant_matches = [m for m in matches if m["distance"] <= threshold]

    if not relevant_matches:
        logger.info(
            "No matches within threshold %.2f. Best distance: %.4f | question: %s",
            threshold, matches[0]["distance"], question,
        )
        return {"answer": "No relevant documents found.", "sources": []}

    context = "\n\n".join(
        f"Source: {m['source']}\n{m['text']}"
        for m in relevant_matches
    )

    api_key = OPENROUTER_API_KEY
    if not api_key:
        return {"answer": "Set OPENROUTER_API_KEY in your environment first.", "sources": []}

    model = os.getenv("OPENROUTER_MODEL", OPENROUTER_MODEL)

    prompt = f"""You are a helpful assistant.

Answer the question using the provided context.

If the answer is not found in the context, say:
"I do not know based on the uploaded documents."

Context:
{context}

Question:
{question}

Answer:
"""

    t1 = time.time()
    answer = _call_llm(prompt, model, api_key)
    logger.debug("LLM response in %.3fs", time.time() - t1)

    sources = sorted({m["source"] for m in relevant_matches})
    logger.info("Answered question. Sources: %s", sources)

    return {"answer": answer, "sources": sources}
