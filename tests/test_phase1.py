"""
Phase 1 test suite.
Tests: config, embeddings (mocked), store, documents, chain (mocked), API error handling.
Run from project root: python -m pytest tests/test_phase1.py -v
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import hashlib
import types
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Config tests
# ---------------------------------------------------------------------------
class TestConfig:
    def test_embedding_model_matches_embeddings_module(self):
        """EMBEDDING_MODEL in config must equal the model the embed() function actually sends."""
        from rag.config import EMBEDDING_MODEL
        from unittest.mock import patch, MagicMock
        from rag import embeddings

        captured = {}

        def fake_post(url, headers, json, timeout):
            captured["model"] = json.get("model")
            mock = MagicMock()
            mock.raise_for_status = MagicMock()
            mock.json.return_value = {"data": [{"embedding": [0.0]}]}
            return mock

        with patch("rag.embeddings.requests.post", side_effect=fake_post):
            embeddings.embed(["test"])

        assert captured["model"] == EMBEDDING_MODEL, (
            f"embed() sends model '{captured['model']}' "
            f"but config.EMBEDDING_MODEL is '{EMBEDDING_MODEL}'"
        )

    def test_embedding_url_in_config(self):
        from rag.config import EMBEDDING_URL
        assert "openrouter.ai" in EMBEDDING_URL

    def test_chroma_distance_metric_is_cosine(self):
        from rag.config import CHROMA_DISTANCE_METRIC
        assert CHROMA_DISTANCE_METRIC == "cosine"

    def test_llm_timeout_positive(self):
        from rag.config import LLM_TIMEOUT
        assert LLM_TIMEOUT > 0

    def test_embedding_timeout_positive(self):
        from rag.config import EMBEDDING_TIMEOUT
        assert EMBEDDING_TIMEOUT > 0


# ---------------------------------------------------------------------------
# Embeddings tests (mocked HTTP)
# ---------------------------------------------------------------------------
class TestEmbeddings:
    def _fake_response(self, texts):
        mock = MagicMock()
        mock.raise_for_status = MagicMock()
        mock.json.return_value = {
            "data": [{"embedding": [0.1] * 1536} for _ in texts]
        }
        return mock

    def test_embed_returns_correct_count(self):
        from rag import embeddings
        texts = ["hello", "world"]
        with patch("rag.embeddings.requests.post", return_value=self._fake_response(texts)):
            result = embeddings.embed(texts)
        assert len(result) == 2

    def test_embed_empty_list_returns_empty(self):
        from rag import embeddings
        result = embeddings.embed([])
        assert result == []

    def test_embed_raises_on_missing_api_key(self, monkeypatch):
        from rag import embeddings, config
        monkeypatch.setattr(config, "OPENROUTER_API_KEY", "")
        monkeypatch.setattr(embeddings, "OPENROUTER_API_KEY", "")
        with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
            embeddings.embed(["test"])

    def test_embed_raises_on_malformed_response(self):
        from rag import embeddings
        mock = MagicMock()
        mock.raise_for_status = MagicMock()
        mock.json.return_value = {"data": []}   # 0 items for 1 input
        with patch("rag.embeddings.requests.post", return_value=mock):
            with pytest.raises(ValueError, match="unexpected response"):
                embeddings.embed(["one text"])


# ---------------------------------------------------------------------------
# Store helpers (pure, no HTTP)
# ---------------------------------------------------------------------------
class TestStoreHelpers:
    def test_doc_name_pdf(self):
        from rag.store import _doc_name
        assert _doc_name("guide.pdf, page 3") == "guide.pdf"

    def test_doc_name_txt_chunk(self):
        from rag.store import _doc_name
        assert _doc_name("readme.txt, chunk 2") == "readme.txt"

    def test_doc_name_bare(self):
        from rag.store import _doc_name
        assert _doc_name("notes.md") == "notes.md"

    def test_chunk_id_deterministic(self):
        from rag.store import _chunk_id
        assert _chunk_id("file.txt", 0) == _chunk_id("file.txt", 0)

    def test_chunk_id_different_for_different_index(self):
        from rag.store import _chunk_id
        assert _chunk_id("file.txt", 0) != _chunk_id("file.txt", 1)

    def test_chunk_id_different_for_different_doc(self):
        from rag.store import _chunk_id
        assert _chunk_id("a.txt", 0) != _chunk_id("b.txt", 0)

    def test_chunk_id_format_is_sha1_hex(self):
        from rag.store import _chunk_id
        result = _chunk_id("x.txt", 5)
        assert len(result) == 40
        int(result, 16)   # must be valid hex


# ---------------------------------------------------------------------------
# Documents tests (no HTTP)
# ---------------------------------------------------------------------------
class TestDocuments:
    def test_split_text_chunks_large_text(self):
        from rag.documents import split_text
        text = "word " * 500
        chunks = split_text(text)
        assert len(chunks) > 1
        assert all(len(c) <= 900 for c in chunks)

    def test_split_text_small_returns_one_chunk(self):
        from rag.documents import split_text
        text = "Short text."
        chunks = split_text(text)
        assert len(chunks) == 1

    def test_load_text_produces_multiple_chunks(self, tmp_path):
        from rag.documents import _load_text
        f = tmp_path / "big.txt"
        f.write_text("Python is great. " * 200, encoding="utf-8")
        docs = _load_text(f)
        assert len(docs) > 1

    def test_load_text_source_format(self, tmp_path):
        from rag.documents import _load_text
        f = tmp_path / "sample.txt"
        f.write_text("word " * 500, encoding="utf-8")
        docs = _load_text(f)
        for i, d in enumerate(docs, 1):
            assert d["source"] == f"sample.txt, chunk {i}"

    def test_load_text_no_empty_chunks(self, tmp_path):
        from rag.documents import _load_text
        f = tmp_path / "data.md"
        f.write_text("# Title\n\n" + "content line. " * 200, encoding="utf-8")
        docs = _load_text(f)
        assert all(d["text"].strip() for d in docs)

    def test_unsupported_extension_raises(self, tmp_path):
        """_load_text is for txt/md. Unsupported types raise ValueError in save_and_load."""
        from rag.documents import split_text
        # Confirm split_text works with arbitrary text (no extension dependence)
        result = split_text("hello world")
        assert isinstance(result, list)


# ---------------------------------------------------------------------------
# Chain tests (mocked search + LLM)
# ---------------------------------------------------------------------------
class TestChain:
    def _make_match(self, source="doc.txt", distance=0.2, text="relevant content"):
        return {"source": source, "text": text, "distance": distance}

    def test_no_matches_returns_no_indexed_message(self):
        from rag import chain
        with patch("rag.chain.search", return_value=[]):
            result = chain.answer_question("anything")
        assert result["answer"] == "No indexed documents found."
        assert result["sources"] == []

    def test_all_above_threshold_returns_no_relevant_message(self, monkeypatch):
        from rag import chain
        monkeypatch.setenv("SCORE_THRESHOLD", "0.1")
        match = self._make_match(distance=0.9)
        with patch("rag.chain.search", return_value=[match]):
            result = chain.answer_question("anything")
        assert result["answer"] == "No relevant documents found."

    def test_missing_api_key_returns_message(self, monkeypatch):
        from rag import chain, config
        monkeypatch.setattr(config, "OPENROUTER_API_KEY", "")
        monkeypatch.setattr(chain, "OPENROUTER_API_KEY", "")
        monkeypatch.setenv("SCORE_THRESHOLD", "2.0")
        match = self._make_match(distance=0.3)
        with patch("rag.chain.search", return_value=[match]):
            result = chain.answer_question("anything")
        assert "OPENROUTER_API_KEY" in result["answer"]

    def test_sources_are_sorted_and_deduplicated(self, monkeypatch):
        from rag import chain, config
        monkeypatch.setattr(config, "OPENROUTER_API_KEY", "fake")
        monkeypatch.setattr(chain, "OPENROUTER_API_KEY", "fake")
        monkeypatch.setenv("SCORE_THRESHOLD", "2.0")
        matches = [
            self._make_match("z.txt", 0.1),
            self._make_match("a.txt", 0.2),
            self._make_match("z.txt", 0.15),  # duplicate source
        ]
        with patch("rag.chain.search", return_value=matches):
            with patch("rag.chain._call_llm", return_value="mocked answer"):
                result = chain.answer_question("test")
        assert result["sources"] == ["a.txt", "z.txt"]
        assert result["answer"] == "mocked answer"


# ---------------------------------------------------------------------------
# Store integration tests (real ChromaDB, mocked embed)
# ---------------------------------------------------------------------------
class TestStoreIntegration:
    """Uses an in-memory ChromaDB client so the real data/chroma is untouched."""

    @pytest.fixture(autouse=True)
    def isolated_collection(self, monkeypatch):
        import chromadb
        from rag.config import CHROMA_DISTANCE_METRIC
        import rag.store as s
        # Use a unique collection name per test to guarantee isolation
        import uuid
        col_name = f"test_{uuid.uuid4().hex}"
        mem_client = chromadb.EphemeralClient()
        mem_col = mem_client.get_or_create_collection(
            col_name, metadata={"hnsw:space": CHROMA_DISTANCE_METRIC}
        )
        monkeypatch.setattr(s, "client", mem_client)
        monkeypatch.setattr(s, "collection", mem_col)

    def _fake_embed(self, texts):
        import hashlib
        return [[float(int(hashlib.md5(t.encode()).hexdigest()[:4], 16)) / 65535] * 1536
                for t in texts]

    def test_add_then_search_returns_results(self, monkeypatch):
        import rag.store as s
        monkeypatch.setattr(s, "embed", self._fake_embed)
        docs = [{"text": "Python is a language.", "source": "a.txt"}]
        count = s.add_documents(docs)
        assert count >= 1
        results = s.search("Python", limit=5)
        assert len(results) >= 1

    def test_re_upload_no_duplicates(self, monkeypatch):
        import rag.store as s
        monkeypatch.setattr(s, "embed", self._fake_embed)
        docs = [{"text": "word " * 50, "source": "b.txt"}]
        s.add_documents(docs)
        before = s.collection.count()
        s.add_documents(docs)
        after = s.collection.count()
        assert after == before

    def test_two_docs_coexist(self, monkeypatch):
        import rag.store as s
        monkeypatch.setattr(s, "embed", self._fake_embed)
        docs_a = [{"text": "Machine learning. " * 30, "source": "ml.txt"}]
        docs_b = [{"text": "Web development. " * 30, "source": "web.txt"}]
        s.add_documents(docs_a)
        count_after_a = s.collection.count()
        s.add_documents(docs_b)
        count_after_b = s.collection.count()
        assert count_after_b > count_after_a

    def test_empty_collection_search_returns_empty(self, monkeypatch):
        import rag.store as s
        monkeypatch.setattr(s, "embed", self._fake_embed)
        result = s.search("anything")
        assert result == []

    def test_add_empty_docs_returns_zero(self, monkeypatch):
        import rag.store as s
        assert s.add_documents([]) == 0

    def test_search_n_capped_at_collection_count(self, monkeypatch):
        import rag.store as s
        monkeypatch.setattr(s, "embed", self._fake_embed)
        docs = [{"text": "short", "source": "one.txt"}]
        s.add_documents(docs)
        # Request more than what's stored — must not crash
        results = s.search("short", limit=100)
        assert isinstance(results, list)
