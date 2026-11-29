"""
rag/chain.py
Enhanced RAG pipeline: retrieval -> threshold filtering -> deduplication ->
reranking -> bounded context & conversation history -> grounded LLM generation.
"""
import logging
import os
import time

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.prompt_config import build_system_prompt
from rag.config import (
    LLM_MAX_RETRIES,
    LLM_TIMEOUT,
    MAX_HISTORY_CHARS,
    OPENROUTER_API_KEY,
    OPENROUTER_MODEL,
    OPENROUTER_URL,
    RETRIEVAL_TOP_K,
)
from rag.qdrant_store import search
from rag.reranker import build_context, deduplicate_matches, rerank_matches

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are a precise technical assistant. Answer the user's question using ONLY "
    "the provided Document Context (and Conversation History only to resolve follow-up "
    "references). Do not invent facts, APIs, or source citations. "
    "Cite the exact source labels (e.g. [Source: ...]) when relevant. "
    'If the Document Context does not contain enough information, reply exactly: '
    '"I do not know based on the uploaded documents."'
)


class LLMProviderError(Exception):
    """Structured error from the LLM provider with safe user-facing detail."""

    def __init__(self, status_code: int, message: str, error_code: str = "provider_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.error_code = error_code


@retry(
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
    stop=stop_after_attempt(LLM_MAX_RETRIES),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
def _call_llm(
    prompt: str,
    model: str,
    api_key: str,
    system_prompt: str = _SYSTEM_PROMPT,
) -> dict | str:
    """POST to OpenRouter chat completions. Retried on network errors only."""
    response = requests.post(
        OPENROUTER_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=LLM_TIMEOUT,
    )
    if response.status_code == 429:
        raise LLMProviderError(429, "Selected model is rate-limited. Please wait or switch models.", "rate_limit")
    if response.status_code == 402:
        raise LLMProviderError(402, "Provider credits exhausted for this model.", "insufficient_credits")
    if response.status_code == 400:
        raise LLMProviderError(400, "Request rejected by model provider (e.g. context length exceeded).", "context_length")
    response.raise_for_status()

    data = response.json()
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("LLM provider returned an unexpected response format.") from exc

    return {"content": content, "usage": data.get("usage") or {}}


def build_history_block(
    history: list[dict] | None,
    *,
    max_chars: int | None = None,
) -> str:
    """Format bounded conversation history, keeping most recent turns within max_chars."""
    if not history:
        return ""
    limit = max_chars if max_chars is not None else int(os.getenv("MAX_HISTORY_CHARS", str(MAX_HISTORY_CHARS)))
    lines: list[str] = []
    total = 0
    for msg in reversed(history):
        role = msg.get("role", "user").capitalize()
        content = str(msg.get("content", "")).strip()
        if not content:
            continue
        entry = f"{role}: {content}"
        if total + len(entry) + 1 > limit:
            break
        lines.append(entry)
        total += len(entry) + 1
    return "\n".join(reversed(lines))


def _build_retrieval_query(question: str, history: list[dict] | None) -> str:
    """Enrich short follow-up questions with the previous user turn for retrieval."""
    if not history or len(question.split()) >= 6:
        return question
    for msg in reversed(history):
        if msg.get("role") == "user" and msg.get("content"):
            prev = str(msg["content"]).strip()[:200]
            return f"{prev} {question}".strip()
    return question


def answer_question(
    question: str,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    history: list[dict] | None = None,
    document_ids: list[int] | None = None,
    model_id: str | None = None,
    document_categories: list[tuple[str, str | None]] | None = None,
) -> dict:
    top_k = int(os.getenv("RETRIEVAL_TOP_K", str(RETRIEVAL_TOP_K)))
    retrieval_query = _build_retrieval_query(question, history)
    t0 = time.time()

    search_kwargs: dict = {}
    if owner_id is not None:
        search_kwargs["owner_id"] = owner_id
    if guest_session_id is not None:
        search_kwargs["guest_session_id"] = guest_session_id
    if document_ids is not None:
        search_kwargs["document_ids"] = document_ids

    if search_kwargs:
        matches = search(retrieval_query, limit=top_k, **search_kwargs)
    else:
        matches = search(retrieval_query)
    logger.debug("Search completed in %.3fs, %d match(es)", time.time() - t0, len(matches))

    if not matches:
        return {"answer": "No indexed documents found.", "sources": [], "usage": {}, "llm_called": False}

    threshold = float(os.getenv("SCORE_THRESHOLD", "1.0"))
    relevant_matches = [m for m in matches if m["distance"] <= threshold]

    if not relevant_matches:
        logger.info(
            "No matches within threshold %.2f. Best distance: %.4f",
            threshold, matches[0]["distance"],
        )
        return {"answer": "No relevant documents found.", "sources": [], "usage": {}, "llm_called": False}

    deduped = deduplicate_matches(relevant_matches)
    reranked = rerank_matches(question, deduped)
    context, used_matches = build_context(reranked)

    if not context:
        return {"answer": "No relevant documents found.", "sources": [], "usage": {}, "llm_called": False}

    api_key = OPENROUTER_API_KEY
    if not api_key:
        return {"answer": "Set OPENROUTER_API_KEY in your environment first.", "sources": [], "usage": {}, "llm_called": False}

    model = model_id or os.getenv("OPENROUTER_MODEL", OPENROUTER_MODEL)
    history_block = build_history_block(history)
    if history_block:
        prompt = (
            f"Conversation History:\n{history_block}\n\n"
            f"Document Context:\n{context}\n\n"
            f"Question:\n{question}\n\nAnswer:"
        )
    else:
        prompt = f"Document Context:\n{context}\n\nQuestion:\n{question}\n\nAnswer:"

    t1 = time.time()
    if document_categories is not None:
        sys_prompt = build_system_prompt(document_categories)
        raw_result = _call_llm(prompt, model, api_key, system_prompt=sys_prompt)
    else:
        raw_result = _call_llm(prompt, model, api_key)
    if isinstance(raw_result, dict):
        answer = raw_result["content"]
        usage = raw_result.get("usage") or {}
    else:
        answer = raw_result
        usage = {}
    logger.debug("LLM response in %.3fs (model=%s)", time.time() - t1, model)

    sources = sorted({m["source"] for m in used_matches if m.get("source")})
    logger.info("Answered question using %d chunk(s). Sources: %s", len(used_matches), sources)

    return {"answer": answer, "sources": sources, "usage": usage, "model_id": model, "llm_called": True}
