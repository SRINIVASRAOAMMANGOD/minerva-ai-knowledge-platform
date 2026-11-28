# Phase 1 Changelog

## Summary
Phase 1 reliability improvements applied to the Developer Onboarding RAG project.
No application rewrites. No Phase 2 work started.

---

## Modified Files

### `rag/config.py`
- Removed dead `EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"` constant (was never read)
- Added correct `EMBEDDING_MODEL = "text-embedding-3-small"` matching the actual API call
- Added `EMBEDDING_URL`, `EMBEDDING_TIMEOUT`, `EMBEDDING_MAX_RETRIES`
- Added `LLM_TIMEOUT`, `LLM_MAX_RETRIES`
- Added `CHROMA_DISTANCE_METRIC = "cosine"` — single source of truth for vector space
- Added `OPENROUTER_API_KEY` read + startup warning if not set
- Added `import logging` and logger for config-level warnings

### `rag/embeddings.py`
- Replaced hardcoded `"text-embedding-3-small"` and `"https://openrouter.ai/..."` literals with config constants (`EMBEDDING_MODEL`, `EMBEDDING_URL`, `EMBEDDING_TIMEOUT`)
- Added `tenacity` retry decorator: retries on `ConnectionError` / `Timeout`, up to `EMBEDDING_MAX_RETRIES`, exponential backoff
- Added early `ValueError` on missing API key (before making HTTP call)
- Added response validation: raises `ValueError` if API returns fewer embeddings than inputs
- Added structured logging (`logger.debug`)
- Replaced `os.getenv()` call with `OPENROUTER_API_KEY` from config

### `rag/store.py`
- ChromaDB collection now created with `metadata={"hnsw:space": "cosine"}` using `CHROMA_DISTANCE_METRIC` from config
- Removed startup `print(collection.count())` (executed on import)
- Replaced all `print()` calls with `logger.info` / `logger.debug` / `logger.warning`
- Added logging for chunk deletion, indexing counts, collection totals, and empty-search events

### `rag/chain.py`
- Extracted LLM HTTP call into `_call_llm()` with `tenacity` retry (retries on `ConnectionError` / `Timeout`, up to `LLM_MAX_RETRIES`)
- Replaced all `print()` statements with `logger.debug` / `logger.info`
- Replaced `os.getenv("OPENROUTER_API_KEY")` with `OPENROUTER_API_KEY` from config
- Replaced hardcoded `OPENROUTER_URL` and timeout with config constants `LLM_TIMEOUT`
- Removed redundant context/source debug prints after answer generation

### `rag/__init__.py`
- Added `logging.basicConfig()` call to bootstrap structured logging for the entire `rag` package
- Format: `YYYY-MM-DD HH:MM:SS [LEVEL] module: message`
- Level controlled via `LOG_LEVEL` environment variable (default: `INFO`)

### `api.py`
- Added `import logging` and module-level logger
- Wrapped `add_documents()` call in try/except for `ValueError`, `requests.HTTPError`, and `Exception`
- Wrapped `answer_question()` call in try/except for same error types
- Returns HTTP 400 for invalid input, 502 for upstream API errors, 500 for unexpected errors
- Added `import requests` for `HTTPError` type

### `tests/test_phase1.py` *(new file)*
- 32 unit and integration tests across 5 test classes:
  - `TestConfig` (5 tests): config constants, cosine metric, model alignment
  - `TestEmbeddings` (4 tests): mocked HTTP, empty input, missing key, malformed response
  - `TestStoreHelpers` (7 tests): `_doc_name`, `_chunk_id` determinism and format
  - `TestDocuments` (6 tests): chunking, source format, empty chunk guard
  - `TestChain` (4 tests): no matches, threshold filter, missing key, source dedup
  - `TestStoreIntegration` (6 tests): real ChromaDB EphemeralClient, isolated per test via unique collection names

---

## Test Results

```
32 passed, 8 warnings in 2.58s
```

All 32 tests pass. Warnings are from third-party libraries (pytest-asyncio, pydantic v1, python-multipart) — none related to this codebase.

---

## Remaining Issues / Known Limitations

| Item | Status |
|---|---|
| `.env` API key committed to repo | ⚠️ Not addressed in Phase 1 (security) |
| `SCORE_THRESHOLD=1.8` in `.env` with cosine metric | ⚠️ Cosine distance is [0,2] — 1.8 is permissive. Consider lowering to ~0.4 for tighter relevance |
| `api.py` has no CORS middleware | Phase 2 |
| No file size limit on upload | Phase 2 |
| No streaming LLM responses | Phase 2 |
| `devcontainer.json` only starts Streamlit | Phase 2 |
| `requirements.txt` has no pinned versions | Phase 2 |

---

## Run Tests

```bash
python -m pytest tests/test_phase1.py -v
```
