# Phase 7 Changelog — RAG Pipeline Enhancement

## 1. Updated RAG Architecture

```
Document Upload -> Text Extraction -> clean_text() Normalization
  -> Structure-Aware Chunking -> Embeddings -> Qdrant Indexing (with ownership)
  -> Query -> Qdrant Ownership-Filtered Search (top-k)
  -> Threshold Filter -> Deduplication -> Hybrid Lexical/Vector Reranking
  -> Bounded Context Construction -> Grounded LLM Generation -> Source Citations
```

---

## 2. Ingestion & Chunking Improvements (`rag/documents.py`, `app/services/document_service.py`)

- Added `clean_text()` for NFKC Unicode normalization, control-character removal, hyphenated PDF line-break rejoining, and whitespace/newline normalization while preserving Markdown headings and structure.
- Updated `split_text()` to read `CHUNK_SIZE` (default `900`) and `CHUNK_OVERLAP` (default `150`) from `rag/config.py`, use structure-aware separators (`\n## `, `\n### `, `\n\n`, `\n`, `. `, ` `), and drop empty chunks.
- Preserved `page N` and `chunk N` source metadata, stable UUID5 point IDs, and ownership metadata (`owner_id`, `guest_session_id`, `document_id`).

---

## 3. Retrieval, Reranking & Context Decisions (`rag/reranker.py`, `rag/chain.py`)

- **Deduplication (`deduplicate_matches`)**: Removes exact and near-duplicate chunks (Jaccard token similarity >= `DEDUP_SIMILARITY_THRESHOLD`, default `0.9`).
- **Reranking (`rerank_matches`)**: Lightweight hybrid vector + lexical-overlap reranker (`RERANKING_ENABLED=true`, `RERANK_VECTOR_WEIGHT=0.7`) with exact-phrase boost for identifiers/endpoints/env vars. Avoids heavy startup ML models (suitable for constrained Render deployments) and falls back cleanly to vector-distance ordering if disabled or on error. Runs strictly after Qdrant ownership filtering.
- **Hybrid Sparse/Dense Decision**: Deferred Qdrant dual sparse+dense index complexity in favor of post-retrieval lexical/vector fusion so existing collections and mocked clients remain 100% compatible.
- **Context Construction (`build_context`)**: Enforces `MAX_CONTEXT_CHARS` (`12000`) and `MAX_CONTEXT_CHUNKS` (`6`), returning only chunks actually included in the prompt so citations match context.
- **Grounded Generation (`rag/chain.py`)**: Uses a strict system prompt instructing the LLM to answer only from context and respond `"I do not know based on the uploaded documents."` when evidence is insufficient. Validates LLM JSON structure without exposing prompts or secrets.

---

## 4. Configuration (`.env.example`)

- `CHUNK_SIZE=900`, `CHUNK_OVERLAP=150`, `RETRIEVAL_TOP_K=10`
- `MAX_CONTEXT_CHARS=12000`, `MAX_CONTEXT_CHUNKS=6`
- `RERANKING_ENABLED=true`, `RERANK_VECTOR_WEIGHT=0.7`, `DEDUP_SIMILARITY_THRESHOLD=0.9`

---

## 5. Evaluation Methodology & Results (`evaluation/dataset.json`, `evaluation/eval_retrieval.py`)

Evaluated on an isolated in-memory Qdrant instance (`k=3`) using 6 synthetic developer-onboarding documents (including 1 duplicate) and 8 queries (6 answerable, 2 unanswerable):

| Metric | Baseline (Vector-only) | Enhanced (Cleaned + Dedup + Rerank) |
|---|---|---|
| `recall_at_k` | `0.8333` | `0.8333` |
| `precision_at_k` | `0.6667` | `0.6667` |
| `mrr` | `0.8333` | `0.8333` |
| `avg_latency_ms` | `2.229` | `0.657` |
| `no_result_accuracy` | `1.0` | `1.0` |

*Note:* Offline evaluation uses a deterministic 28-term vocabulary embedding rather than live OpenRouter `text-embedding-3-small`, so semantic generalization is not measured by this offline run; deduplication and lexical reranking overhead is sub-millisecond.

---

## 6. Files Created & Modified

- **Created:** `rag/reranker.py`, `evaluation/dataset.json`, `evaluation/eval_retrieval.py`, `tests/test_phase7.py`, `PHASE7_CHANGELOG.md`
- **Modified:** `rag/config.py`, `rag/documents.py`, `rag/chain.py`, `app/services/document_service.py`, `.env.example`, `AI_CONTEXT.md`, `README.md`

---

## 7. Test Results

- Command: `python -m pytest tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py tests/test_phase4.py tests/test_phase5.py tests/test_phase6.py tests/test_phase7.py -v --tb=short`
- Result: **143 passed** (32 Phase 1 + 53 Phase 2 + 21 Phase 3 + 11 Phase 4 + 8 Phase 5 + 8 Phase 6 + 10 Phase 7 tests).
