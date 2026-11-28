"""
evaluation/eval_retrieval.py
Reproducible retrieval evaluation comparing Baseline (vector-only) vs
Enhanced (cleaning + deduplication + hybrid lexical/vector reranking) on
an isolated in-memory Qdrant instance using evaluation/dataset.json.
"""
import json
import math
import re
import time
import uuid
from pathlib import Path
from unittest.mock import patch

from qdrant_client import QdrantClient

from rag.documents import clean_text
from rag.qdrant_store import QdrantVectorStore
from rag.reranker import deduplicate_matches, rerank_matches

_DATASET_PATH = Path(__file__).parent / "dataset.json"
_VOCAB = [
    "auth", "register", "argon2", "jwt", "refresh", "token", "rotate", "reuse",
    "qdrant", "chroma", "migrate", "vector", "dimension", "health", "alembic",
    "guest", "session", "cookie", "cleanup", "upload", "s3", "storage", "pdf",
    "bucket", "endpoint", "database", "error", "mismatch",
]


def _eval_embed(texts: list[str]) -> list[list[float]]:
    """Deterministic lightweight semantic/topic embedding for offline evaluation."""
    vecs: list[list[float]] = []
    for text in texts:
        tokens = set(re.findall(r"[a-z0-9_]+", text.lower()))
        vec = [1.0 if term in tokens else 0.0 for term in _VOCAB]
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        vecs.append([x / norm for x in vec])
    return vecs


def _evaluate_pipeline(
    store: QdrantVectorStore,
    queries: list[dict],
    *,
    enhanced: bool,
    k: int = 3,
    threshold: float = 0.85,
) -> dict:
    recalls: list[float] = []
    precisions: list[float] = []
    rrs: list[float] = []
    latencies_ms: list[float] = []
    no_result_correct = 0
    no_result_total = 0

    for q in queries:
        t0 = time.perf_counter()
        raw_matches = store.search(q["question"], limit=5, owner_id=1)
        filtered = [m for m in raw_matches if m["distance"] <= threshold]

        if enhanced:
            processed = rerank_matches(q["question"], deduplicate_matches(filtered), enabled=True)
        else:
            processed = filtered

        top_k = processed[:k]
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        if not q["answerable"]:
            no_result_total += 1
            if len(top_k) == 0:
                no_result_correct += 1
            continue

        rel_set = set(q["relevant_sources"])
        retrieved_sources = [m["source"] for m in top_k]
        hits = [s for s in retrieved_sources if s in rel_set]

        recalls.append(1.0 if hits else 0.0)
        precisions.append(len(hits) / max(1, len(top_k)))

        rr = 0.0
        for rank, src in enumerate(retrieved_sources, start=1):
            if src in rel_set:
                rr = 1.0 / rank
                break
        rrs.append(rr)

    return {
        "recall_at_k": round(sum(recalls) / len(recalls), 4),
        "precision_at_k": round(sum(precisions) / len(precisions), 4),
        "mrr": round(sum(rrs) / len(rrs), 4),
        "avg_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 3),
        "no_result_accuracy": round(no_result_correct / max(1, no_result_total), 4),
    }


def run_evaluation(k: int = 3) -> dict:
    data = json.loads(_DATASET_PATH.read_text(encoding="utf-8"))
    store = QdrantVectorStore(
        client=QdrantClient(":memory:"),
        collection_name=f"eval_{uuid.uuid4().hex[:8]}",
        dimension=len(_VOCAB),
        distance_metric="cosine",
    )

    with patch("rag.qdrant_store.embed", side_effect=_eval_embed):
        for idx, doc in enumerate(data["documents"], start=1):
            cleaned = clean_text(doc["text"])
            store.upsert_documents(
                [{"text": cleaned, "source": doc["source"]}],
                doc_name_override=f"eval::{doc['id']}",
                document_id=idx,
                owner_id=1,
                filename=doc["source"],
            )

        baseline = _evaluate_pipeline(store, data["queries"], enhanced=False, k=k)
        enhanced = _evaluate_pipeline(store, data["queries"], enhanced=True, k=k)

    return {"k": k, "baseline": baseline, "enhanced": enhanced}


if __name__ == "__main__":
    report = run_evaluation(k=3)
    print(json.dumps(report, indent=2))
