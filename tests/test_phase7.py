"""
tests/test_phase7.py
Phase 7 test suite — text cleaning, structure-aware chunking, deduplication,
hybrid reranking + fallback, context limits, grounded generation, and evaluation.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
import requests

from evaluation.eval_retrieval import run_evaluation
from rag import chain
from rag.documents import clean_text, split_text
from rag.qdrant_store import _point_id
from rag.reranker import build_context, deduplicate_matches, rerank_matches


# ---------------------------------------------------------------------------
# 1. Ingestion, Cleaning & Chunking
# ---------------------------------------------------------------------------
class TestCleaningAndChunking:
    def test_clean_text_normalizes_and_rejoins_hyphenation(self):
        raw = "Hello   world\r\n\r\n\r\nThis is docu-\nmentation.\x00"
        cleaned = clean_text(raw)
        assert "\r" not in cleaned
        assert "\x00" not in cleaned
        assert "documentation." in cleaned
        assert "\n\n\n" not in cleaned

    def test_split_text_respects_custom_size_and_excludes_empty(self):
        assert split_text("   \n\n  ") == []
        text = "## Section 1\n" + ("Sentence one. " * 40) + "\n## Section 2\n" + ("Sentence two. " * 40)
        chunks = split_text(text, size=300, overlap=50)
        assert len(chunks) > 2
        assert all(len(c) <= 300 for c in chunks)
        assert all(c.strip() for c in chunks)

    def test_stable_point_ids_deterministic(self):
        assert _point_id("user_1::doc", 0) == _point_id("user_1::doc", 0)
        assert _point_id("user_1::doc", 0) != _point_id("user_1::doc", 1)


# ---------------------------------------------------------------------------
# 2. Deduplication, Reranking & Fallback
# ---------------------------------------------------------------------------
class TestDeduplicationAndReranking:
    def test_deduplicate_removes_exact_and_near_duplicates(self):
        matches = [
            {"source": "a.md", "text": "Use POST /auth/refresh to rotate tokens safely.", "distance": 0.2},
            {"source": "a_copy.md", "text": "Use POST /auth/refresh to rotate tokens safely.", "distance": 0.25},
            {"source": "a_near.md", "text": "Use POST /auth/refresh to rotate tokens safely!", "distance": 0.3},
            {"source": "b.md", "text": "Configure QDRANT_URL in your environment file.", "distance": 0.4},
        ]
        deduped = deduplicate_matches(matches, similarity_threshold=0.85)
        assert len(deduped) == 2
        assert [m["source"] for m in deduped] == ["a.md", "b.md"]

    def test_rerank_boosts_lexical_match_and_preserves_order_when_disabled(self):
        matches = [
            {"source": "generic.md", "text": "General backend architecture overview.", "distance": 0.30},
            {"source": "specific.md", "text": "Set QDRANT_API_KEY and QDRANT_URL for remote clusters.", "distance": 0.35},
        ]
        reranked = rerank_matches("Where do I set QDRANT_API_KEY?", matches, enabled=True, vector_weight=0.5)
        assert reranked[0]["source"] == "specific.md"

        disabled = rerank_matches("Where do I set QDRANT_API_KEY?", matches, enabled=False)
        assert [m["source"] for m in disabled] == ["generic.md", "specific.md"]

    def test_rerank_fallback_on_exception(self):
        matches = [
            {"source": "a.md", "text": "First", "distance": 0.1},
            {"source": "b.md", "text": "Second", "distance": 0.2},
        ]
        with patch("rag.reranker._tokenize", side_effect=RuntimeError("boom")):
            result = rerank_matches("query", matches, enabled=True)
        assert [m["source"] for m in result] == ["a.md", "b.md"]


# ---------------------------------------------------------------------------
# 3. Context Limits, Grounded Generation, Citations & Errors
# ---------------------------------------------------------------------------
class TestContextAndGeneration:
    def test_build_context_enforces_char_and_chunk_limits(self):
        matches = [
            {"source": "doc1.md", "text": "A" * 60, "distance": 0.1},
            {"source": "doc2.md", "text": "B" * 60, "distance": 0.2},
            {"source": "doc3.md", "text": "C" * 60, "distance": 0.3},
        ]
        context, used = build_context(matches, max_chars=150, max_chunks=2)
        assert len(used) <= 2
        assert len(context) <= 150
        assert "[Source: doc1.md]" in context

    def test_answer_question_cites_only_used_chunks_and_passes_ownership(self, monkeypatch):
        monkeypatch.setattr(chain, "OPENROUTER_API_KEY", "test-key")
        monkeypatch.setenv("SCORE_THRESHOLD", "1.0")
        monkeypatch.setenv("MAX_CONTEXT_CHUNKS", "1")

        fake_matches = [
            {"source": "doc1.md, page 1", "text": "Argon2 hashes passwords.", "distance": 0.1},
            {"source": "doc2.md, page 2", "text": "Unrelated overflow chunk.", "distance": 0.4},
        ]
        with (
            patch("rag.chain.search", return_value=fake_matches) as mock_search,
            patch("rag.chain._call_llm", return_value="Argon2 is used [Source: doc1.md, page 1].") as mock_llm,
        ):
            res = chain.answer_question("How are passwords hashed?", owner_id=42)

        mock_search.assert_called_once()
        assert mock_search.call_args.kwargs["owner_id"] == 42
        assert res["sources"] == ["doc1.md, page 1"]
        assert "Argon2" in res["answer"]
        assert "doc2.md" not in mock_llm.call_args.args[0]

    def test_provider_malformed_response_and_http_error(self, monkeypatch):
        monkeypatch.setattr(chain, "OPENROUTER_API_KEY", "test-key")
        fake_matches = [{"source": "doc1.md", "text": "Some text", "distance": 0.1}]

        bad_resp = MagicMock()
        bad_resp.json.return_value = {"unexpected": True}
        with (
            patch("rag.chain.search", return_value=fake_matches),
            patch("rag.chain.requests.post", return_value=bad_resp),
        ):
            with pytest.raises(ValueError, match="unexpected response format"):
                chain.answer_question("test")

        err_resp = MagicMock()
        err_resp.raise_for_status.side_effect = requests.HTTPError("502 Bad Gateway")
        with (
            patch("rag.chain.search", return_value=fake_matches),
            patch("rag.chain.requests.post", return_value=err_resp),
        ):
            with pytest.raises(requests.HTTPError):
                chain.answer_question("test")


# ---------------------------------------------------------------------------
# 4. Evaluation Harness Verification
# ---------------------------------------------------------------------------
class TestRetrievalEvaluation:
    def test_eval_script_runs_and_reports_metrics(self):
        report = run_evaluation(k=3)
        assert report["enhanced"]["recall_at_k"] >= report["baseline"]["recall_at_k"]
        assert report["enhanced"]["mrr"] >= report["baseline"]["mrr"]
        assert report["enhanced"]["no_result_accuracy"] == 1.0
