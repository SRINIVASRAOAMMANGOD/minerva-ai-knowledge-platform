"""
rag/reranker.py
Lightweight lexical + vector fusion reranker, near-duplicate filter,
and token-budgeted context builder. Zero heavy startup model dependencies.
"""
import logging
import os
import re

from rag.config import (
    DEDUP_SIMILARITY_THRESHOLD,
    MAX_CONTEXT_CHARS,
    MAX_CONTEXT_CHUNKS,
    RERANKING_ENABLED,
    RERANK_VECTOR_WEIGHT,
)

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "how", "in", "is", "it", "of", "on", "or", "that", "the", "this",
        "to", "was", "what", "when", "where", "which", "who", "why", "with",
    }
)


def _tokenize(text: str, *, drop_stopwords: bool = True) -> set[str]:
    tokens = set(_TOKEN_RE.findall(text.lower()))
    if drop_stopwords:
        filtered = tokens - _STOPWORDS
        if filtered:
            return filtered
    return tokens


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union)


def deduplicate_matches(
    matches: list[dict],
    similarity_threshold: float | None = None,
) -> list[dict]:
    """
    Remove exact and near-duplicate retrieved chunks while preserving rank order.
    """
    if len(matches) <= 1:
        return list(matches)

    threshold = (
        similarity_threshold
        if similarity_threshold is not None
        else float(os.getenv("DEDUP_SIMILARITY_THRESHOLD", str(DEDUP_SIMILARITY_THRESHOLD)))
    )

    kept: list[dict] = []
    kept_source_texts: set[tuple[str, str]] = set()
    kept_tokens: list[set[str]] = []

    for match in matches:
        raw_text = match.get("text", "")
        source = match.get("source", "")
        norm = re.sub(r"\s+", " ", raw_text.strip().lower())
        if not norm or (source, norm) in kept_source_texts:
            continue

        tokens = _tokenize(raw_text, drop_stopwords=False)
        # Only deduplicate across different sources when text is substantive (>= 5 tokens)
        if len(tokens) >= 5 and any(_jaccard_similarity(tokens, prev) >= threshold for prev in kept_tokens):
            continue

        kept.append(match)
        kept_source_texts.add((source, norm))
        kept_tokens.append(tokens)

    return kept


def rerank_matches(
    question: str,
    matches: list[dict],
    *,
    enabled: bool | None = None,
    vector_weight: float | None = None,
) -> list[dict]:
    """
    Rerank ownership-filtered matches using hybrid vector + lexical overlap scoring.
    Falls back safely to original vector ordering if disabled or on error.
    """
    is_enabled = (
        enabled
        if enabled is not None
        else os.getenv("RERANKING_ENABLED", str(RERANKING_ENABLED)).strip().lower() == "true"
    )
    if not is_enabled or len(matches) <= 1:
        return list(matches)

    w_vec = (
        vector_weight
        if vector_weight is not None
        else float(os.getenv("RERANK_VECTOR_WEIGHT", str(RERANK_VECTOR_WEIGHT)))
    )
    w_vec = max(0.0, min(1.0, w_vec))
    w_lex = 1.0 - w_vec

    try:
        query_tokens = _tokenize(question, drop_stopwords=True)
        q_lower = question.strip().lower()
        scored: list[tuple[float, int, dict]] = []

        for idx, match in enumerate(matches):
            dist = float(match.get("distance", 1.0))
            vec_sim = max(0.0, min(1.0, 1.0 - (dist / 2.0)))

            text = match.get("text", "")
            doc_tokens = _tokenize(text, drop_stopwords=True)
            if query_tokens:
                coverage = len(query_tokens & doc_tokens) / len(query_tokens)
            else:
                coverage = 0.0

            # Small exact-phrase boost for identifiers/endpoints/env vars
            phrase_boost = 0.15 if (len(q_lower) >= 4 and q_lower in text.lower()) else 0.0
            lex_score = min(1.0, coverage + phrase_boost)

            combined = (w_vec * vec_sim) + (w_lex * lex_score)
            scored.append((combined, -idx, {**match, "rerank_score": round(combined, 4)}))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored]
    except Exception as exc:
        logger.warning("Reranking failed (%s); falling back to vector order.", type(exc).__name__)
        return list(matches)


def build_context(
    matches: list[dict],
    *,
    max_chars: int | None = None,
    max_chunks: int | None = None,
) -> tuple[str, list[dict]]:
    """
    Construct bounded LLM context from ranked matches, preserving source citations
    and ensuring only chunks included in the context are cited.
    """
    char_limit = (
        max_chars
        if max_chars is not None
        else int(os.getenv("MAX_CONTEXT_CHARS", str(MAX_CONTEXT_CHARS)))
    )
    chunk_limit = (
        max_chunks
        if max_chunks is not None
        else int(os.getenv("MAX_CONTEXT_CHUNKS", str(MAX_CONTEXT_CHUNKS)))
    )

    blocks: list[str] = []
    used_matches: list[dict] = []
    total_chars = 0

    for match in matches:
        if len(used_matches) >= chunk_limit:
            break
        source = match.get("source", "unknown")
        text = match.get("text", "").strip()
        if not text:
            continue

        block = f"[Source: {source}]\n{text}"
        sep_len = 2 if blocks else 0
        if total_chars + sep_len + len(block) > char_limit:
            if not blocks:
                # Truncate first block safely rather than returning empty context
                available = max(100, char_limit - len(f"[Source: {source}]\n"))
                block = f"[Source: {source}]\n{text[:available]}"
                blocks.append(block)
                used_matches.append(match)
            break

        blocks.append(block)
        used_matches.append(match)
        total_chars += sep_len + len(block)

    return "\n\n".join(blocks), used_matches
