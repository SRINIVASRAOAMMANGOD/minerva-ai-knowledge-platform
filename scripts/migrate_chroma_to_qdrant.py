"""
scripts/migrate_chroma_to_qdrant.py
Idempotent, resumable, non-destructive migration from ChromaDB to Qdrant.
Never modifies, deletes, or recreates the source ChromaDB collection.
"""
import argparse
import logging
import uuid
from typing import Any

from qdrant_client.models import PointStruct

from rag.qdrant_store import QdrantVectorStore, get_qdrant_store

logger = logging.getLogger(__name__)


def _deterministic_migration_id(chroma_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"chroma::{chroma_id}"))


def migrate_chroma_to_qdrant(
    chroma_collection: Any,
    qdrant_store: QdrantVectorStore | None = None,
    *,
    require_ownership: bool = False,
    batch_size: int = 100,
) -> dict[str, Any]:
    """
    Transfer chunks and embeddings from ChromaDB to Qdrant safely.

    - Preserves original embeddings if dimension matches qdrant_store.dimension.
    - Never invents missing ownership metadata.
    - Idempotent via deterministic UUID5 point IDs.
    - Never modifies the source ChromaDB collection.
    """
    store = qdrant_store or get_qdrant_store()
    store.ensure_collection()

    total_count = chroma_collection.count()
    if total_count == 0:
        return {
            "discovered": 0,
            "migrated": 0,
            "skipped": 0,
            "failed": 0,
            "missing_ownership": 0,
            "qdrant_count_after": store.count(),
            "warnings": [],
        }

    data = chroma_collection.get(include=["documents", "metadatas", "embeddings"])
    ids = data.get("ids")
    documents = data.get("documents")
    metadatas = data.get("metadatas")
    embeddings = data.get("embeddings")
    if ids is None:
        ids = []
    if documents is None:
        documents = []
    if metadatas is None:
        metadatas = []
    if embeddings is None:
        embeddings = []

    discovered = len(ids)
    migrated = 0
    skipped = 0
    failed = 0
    missing_ownership = 0
    warnings: list[str] = []
    batch: list[PointStruct] = []

    for idx, chroma_id in enumerate(ids):
        text = documents[idx] if idx < len(documents) else None
        meta = (metadatas[idx] if idx < len(metadatas) else None) or {}
        vec = embeddings[idx] if idx < len(embeddings) else None

        if vec is None or text is None:
            failed += 1
            warnings.append(f"Record '{chroma_id}' missing embedding or document text.")
            continue

        vec_list = [float(x) for x in vec]
        if len(vec_list) != store.dimension:
            failed += 1
            warnings.append(
                f"Record '{chroma_id}' dimension mismatch: expected {store.dimension}, got {len(vec_list)}."
            )
            continue

        owner_id = meta.get("owner_id")
        guest_session_id = meta.get("guest_session_id")
        if owner_id is None and guest_session_id is None:
            missing_ownership += 1
            if require_ownership:
                skipped += 1
                warnings.append(
                    f"Record '{chroma_id}' skipped: missing owner_id and guest_session_id."
                )
                continue

        source = meta.get("source", "")
        doc_name = meta.get("doc_name") or (source.split(",")[0].strip() if source else "unknown")
        payload = {
            "document_id": meta.get("document_id"),
            "owner_id": owner_id,
            "guest_session_id": guest_session_id,
            "chunk_index": meta.get("chunk_index", idx),
            "filename": meta.get("filename") or doc_name,
            "source": source,
            "doc_name": doc_name,
            "text": text,
            "migrated_from_chroma_id": chroma_id,
        }

        batch.append(
            PointStruct(
                id=_deterministic_migration_id(chroma_id),
                vector=vec_list,
                payload=payload,
            )
        )

        if len(batch) >= batch_size:
            store.upsert_precomputed_points(batch)
            migrated += len(batch)
            batch.clear()

    if batch:
        store.upsert_precomputed_points(batch)
        migrated += len(batch)

    return {
        "discovered": discovered,
        "migrated": migrated,
        "skipped": skipped,
        "failed": failed,
        "missing_ownership": missing_ownership,
        "qdrant_count_after": store.count(),
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate ChromaDB vectors to Qdrant safely.")
    parser.add_argument(
        "--require-ownership",
        action="store_true",
        help="Skip records that lack owner_id and guest_session_id metadata.",
    )
    args = parser.parse_args()

    from rag.store import collection as chroma_collection

    summary = migrate_chroma_to_qdrant(
        chroma_collection,
        require_ownership=args.require_ownership,
    )
    print("Migration Summary:", summary)


if __name__ == "__main__":
    main()
