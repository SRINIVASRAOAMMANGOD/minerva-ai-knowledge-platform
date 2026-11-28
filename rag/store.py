import hashlib
import logging

import chromadb

from rag.config import CHROMA_DIR, CHROMA_DISTANCE_METRIC, COLLECTION_NAME
from rag.documents import split_text
from rag.embeddings import embed

logger = logging.getLogger(__name__)

client = chromadb.PersistentClient(path=str(CHROMA_DIR))
collection = client.get_or_create_collection(
    COLLECTION_NAME,
    metadata={"hnsw:space": CHROMA_DISTANCE_METRIC},
)
logger.info("ChromaDB collection '%s' ready. Count: %d", COLLECTION_NAME, collection.count())


def _doc_name(source: str) -> str:
    """Extract the base document name from a source string like 'file.pdf, page 3'."""
    return source.split(",")[0].strip()


def _chunk_id(doc_name: str, chunk_index: int) -> str:
    """Deterministic chunk ID: sha1 of 'docname::index'."""
    raw = f"{doc_name}::{chunk_index}"
    return hashlib.sha1(raw.encode()).hexdigest()


def _delete_document(doc_name: str) -> None:
    """Delete all existing chunks for a document by doc_name."""
    existing = collection.get(include=["metadatas"])
    ids_to_delete = [
        id_
        for id_, meta in zip(existing["ids"], existing["metadatas"])
        if meta.get("doc_name") == doc_name or _doc_name(meta.get("source", "")) == doc_name
    ]
    if ids_to_delete:
        collection.delete(ids=ids_to_delete)
        logger.info("Deleted %d existing chunk(s) for '%s'", len(ids_to_delete), doc_name)


def delete_document_chunks(doc_name: str) -> None:
    """Public helper to delete all chunks belonging to a doc_name."""
    _delete_document(doc_name)


def add_documents(docs: list[dict], doc_name_override: str | None = None) -> int:
    """Index documents. Re-uploading the same document replaces only its chunks."""
    if not docs:
        logger.warning("add_documents called with empty docs list.")
        return 0

    doc_names = (
        {doc_name_override}
        if doc_name_override
        else {_doc_name(doc["source"]) for doc in docs}
    )
    for name in doc_names:
        _delete_document(name)

    chunks: list[str] = []
    metadatas: list[dict] = []
    ids: list[str] = []
    chunk_index = 0

    for doc in docs:
        doc_name = doc_name_override or _doc_name(doc["source"])
        for chunk in split_text(doc["text"]):
            chunks.append(chunk)
            metadatas.append({"source": doc["source"], "doc_name": doc_name})
            ids.append(_chunk_id(doc_name, chunk_index))
            chunk_index += 1

    if not chunks:
        logger.warning("No chunks produced for docs: %s", [d["source"] for d in docs])
        return 0

    embeddings = embed(chunks)
    collection.add(ids=ids, documents=chunks, embeddings=embeddings, metadatas=metadatas)
    logger.info("Indexed %d chunk(s). Collection total: %d", len(chunks), collection.count())
    return len(chunks)


def search(question: str, limit: int = 10) -> list[dict]:
    """Semantic search. Returns empty list if collection is empty."""
    count = collection.count()
    if count == 0:
        logger.debug("Search called on empty collection.")
        return []

    n = min(limit, count)
    logger.debug("Searching (n=%d, collection_count=%d)", n, count)

    result = collection.query(
        query_embeddings=embed([question]),
        n_results=n,
        include=["documents", "metadatas", "distances"],
    )
    documents = result["documents"][0] if result["documents"] else []
    metadatas = result["metadatas"][0] if result["metadatas"] else []
    distances = result["distances"][0] if result["distances"] else []
    return [
        {"text": text, "source": meta["source"], "distance": dist}
        for text, meta, dist in zip(documents, metadatas, distances)
    ]


