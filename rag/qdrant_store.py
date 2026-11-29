"""
rag/qdrant_store.py
Dedicated Qdrant vector store layer with tenant isolation (owner_id / guest_session_id),
dimension validation, deterministic point IDs, and health checks.
"""
import logging
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    IsNullCondition,
    MatchAny,
    MatchValue,
    PayloadField,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from rag.config import (
    EMBEDDING_DIMENSION,
    QDRANT_API_KEY,
    QDRANT_COLLECTION_NAME,
    QDRANT_DISTANCE_METRIC,
    QDRANT_LOCAL_PATH,
    QDRANT_TIMEOUT,
    QDRANT_URL,
)
from rag.documents import split_text
from rag.embeddings import embed

logger = logging.getLogger(__name__)

_DISTANCE_MAP = {
    "cosine": Distance.COSINE,
    "dot": Distance.DOT,
    "euclid": Distance.EUCLID,
    "l2": Distance.EUCLID,
}

REQUIRED_PAYLOAD_INDEXES: dict[str, PayloadSchemaType] = {
    "owner_id": PayloadSchemaType.INTEGER,
    "guest_session_id": PayloadSchemaType.INTEGER,
    "document_id": PayloadSchemaType.INTEGER,
    "doc_name": PayloadSchemaType.KEYWORD,
}


class VectorStoreError(Exception):
    """Raised on Qdrant connection, schema mismatch, or query failures."""


def _resolve_distance(metric: str) -> Distance:
    dist = _DISTANCE_MAP.get(metric.lower())
    if not dist:
        raise ValueError(f"Unsupported Qdrant distance metric: {metric!r}")
    return dist


def _point_id(doc_name: str, chunk_index: int) -> str:
    """Deterministic UUID5 point ID for idempotent upserts without duplicates."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_name}::{chunk_index}"))


def _doc_name(source: str) -> str:
    return source.split(",")[0].strip()


def build_ownership_filter(
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    document_ids: list[int] | None = None,
) -> Filter:
    """
    Build a strict Qdrant payload filter enforcing tenant isolation at query time:
    - Registered user: owner_id == user_id AND guest_session_id IS NULL
    - Guest session:   guest_session_id == sid AND owner_id IS NULL
    Anonymous/unowned searches are rejected to prevent shared-namespace leaks.
    Optionally narrows to `document_ids` without ever bypassing ownership.
    """
    if owner_id is not None and guest_session_id is not None:
        raise ValueError("Cannot filter by both owner_id and guest_session_id.")
    if owner_id is None and guest_session_id is None:
        raise ValueError("Either owner_id or guest_session_id is required for vector search.")

    if owner_id is not None:
        must: list = [
            FieldCondition(key="owner_id", match=MatchValue(value=owner_id)),
            IsNullCondition(is_null=PayloadField(key="guest_session_id")),
        ]
    else:
        must = [
            FieldCondition(key="guest_session_id", match=MatchValue(value=guest_session_id)),
            IsNullCondition(is_null=PayloadField(key="owner_id")),
        ]

    if document_ids:
        must.append(FieldCondition(key="document_id", match=MatchAny(any=document_ids)))

    return Filter(must=must)


class QdrantVectorStore:
    def __init__(
        self,
        client: QdrantClient | None = None,
        collection_name: str | None = None,
        dimension: int | None = None,
        distance_metric: str | None = None,
    ) -> None:
        self.collection_name = collection_name or QDRANT_COLLECTION_NAME
        self.dimension = dimension or EMBEDDING_DIMENSION
        self.distance_metric = distance_metric or QDRANT_DISTANCE_METRIC
        self.distance = _resolve_distance(self.distance_metric)

        if client is not None:
            self.client = client
        elif QDRANT_URL:
            self.client = QdrantClient(
                url=QDRANT_URL,
                api_key=QDRANT_API_KEY or None,
                timeout=QDRANT_TIMEOUT,
            )
        else:
            QDRANT_LOCAL_PATH.mkdir(parents=True, exist_ok=True)
            self.client = QdrantClient(path=str(QDRANT_LOCAL_PATH))

        self._initialized = False

    def ensure_collection(self) -> None:
        """Create collection if missing, or validate vector size and distance metric."""
        if self._initialized:
            return
        try:
            exists = self.client.collection_exists(self.collection_name)
            if not exists:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=self.dimension, distance=self.distance),
                )
                logger.info(
                    "Created Qdrant collection '%s' (dim=%d, distance=%s)",
                    self.collection_name, self.dimension, self.distance.value,
                )
            else:
                info = self.client.get_collection(self.collection_name)
                vectors_cfg = info.config.params.vectors
                if isinstance(vectors_cfg, VectorParams):
                    if vectors_cfg.size != self.dimension:
                        raise VectorStoreError(
                            f"Qdrant collection '{self.collection_name}' dimension mismatch: "
                            f"expected {self.dimension}, got {vectors_cfg.size}."
                        )
                    if vectors_cfg.distance != self.distance:
                        raise VectorStoreError(
                            f"Qdrant collection '{self.collection_name}' distance mismatch: "
                            f"expected {self.distance.value}, got {vectors_cfg.distance.value}."
                        )

            self.ensure_payload_indexes()
            self._initialized = True
        except VectorStoreError:
            raise
        except Exception as exc:
            logger.error("Failed to initialize Qdrant collection: %s", type(exc).__name__)
            raise VectorStoreError("Failed to initialize vector store collection.") from exc

    def ensure_payload_indexes(self) -> list[str]:
        """Create missing payload indexes idempotently without modifying vectors."""
        info = self.client.get_collection(self.collection_name)
        existing = set((info.payload_schema or {}).keys())
        created: list[str] = []
        for field_name, field_schema in REQUIRED_PAYLOAD_INDEXES.items():
            if field_name not in existing:
                try:
                    self.client.create_payload_index(
                        collection_name=self.collection_name,
                        field_name=field_name,
                        field_schema=field_schema,
                    )
                    created.append(field_name)
                    logger.info(
                        "Created Qdrant payload index '%s' (%s) on '%s'",
                        field_name, field_schema.value, self.collection_name,
                    )
                except NotImplementedError:
                    # In-memory QdrantClient may not support payload index creation
                    pass
        return created

    def validate_embeddings(self, embeddings: list[list[float]]) -> None:
        """Ensure every embedding vector matches the configured collection dimension."""
        for idx, vec in enumerate(embeddings):
            if len(vec) != self.dimension:
                raise ValueError(
                    f"Embedding dimension mismatch at index {idx}: "
                    f"expected {self.dimension}, got {len(vec)}."
                )

    def delete_by_doc_name(self, doc_name: str) -> None:
        self.ensure_collection()
        try:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=Filter(
                    must=[FieldCondition(key="doc_name", match=MatchValue(value=doc_name))]
                ),
            )
            logger.debug("Deleted Qdrant vectors for doc_name=%s", doc_name)
        except Exception as exc:
            logger.error("Qdrant delete failed for doc_name=%s: %s", doc_name, type(exc).__name__)
            raise VectorStoreError("Failed to delete document vectors.") from exc

    def delete_by_document_id(self, document_id: int) -> None:
        self.ensure_collection()
        try:
            self.client.delete(
                collection_name=self.collection_name,
                points_selector=Filter(
                    must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
                ),
            )
            logger.debug("Deleted Qdrant vectors for document_id=%d", document_id)
        except Exception as exc:
            logger.error("Qdrant delete failed for document_id=%d: %s", document_id, type(exc).__name__)
            raise VectorStoreError("Failed to delete document vectors.") from exc

    def upsert_documents(
        self,
        docs: list[dict],
        *,
        doc_name_override: str | None = None,
        document_id: int | None = None,
        owner_id: int | None = None,
        guest_session_id: int | None = None,
        filename: str | None = None,
        on_stage=None,
    ) -> int:
        """Chunk, embed, validate dimensions, and idempotently upsert points into Qdrant."""
        if not docs:
            return 0

        self.ensure_collection()

        doc_names = (
            {doc_name_override}
            if doc_name_override
            else {_doc_name(d["source"]) for d in docs}
        )
        for name in doc_names:
            self.delete_by_doc_name(name)

        if on_stage:
            on_stage("chunking")

        chunks: list[str] = []
        payloads: list[dict] = []
        ids: list[str] = []
        chunk_index = 0

        for doc in docs:
            d_name = doc_name_override or _doc_name(doc["source"])
            display_filename = filename or _doc_name(doc["source"])
            for chunk in split_text(doc["text"]):
                chunks.append(chunk)
                ids.append(_point_id(d_name, chunk_index))
                payloads.append(
                    {
                        "document_id": document_id,
                        "owner_id": owner_id,
                        "guest_session_id": guest_session_id,
                        "chunk_index": chunk_index,
                        "filename": display_filename,
                        "source": doc["source"],
                        "doc_name": d_name,
                        "text": chunk,
                    }
                )
                chunk_index += 1

        if not chunks:
            return 0

        if on_stage:
            on_stage("embedding")
        embeddings = embed(chunks)
        self.validate_embeddings(embeddings)

        points = [
            PointStruct(id=pid, vector=vec, payload=payload)
            for pid, vec, payload in zip(ids, embeddings, payloads)
        ]
        if on_stage:
            on_stage("indexing")
        try:
            self.client.upsert(collection_name=self.collection_name, points=points)
            logger.info("Indexed %d chunk(s) into Qdrant '%s'", len(points), self.collection_name)
            return len(points)
        except Exception as exc:
            logger.error("Qdrant upsert failed: %s", type(exc).__name__)
            raise VectorStoreError("Failed to upsert document vectors.") from exc

    def upsert_precomputed_points(self, points: list[PointStruct]) -> None:
        """Upsert precomputed PointStruct records (used by ChromaDB migration)."""
        if not points:
            return
        self.ensure_collection()
        self.validate_embeddings([list(p.vector) for p in points])  # type: ignore[arg-type]
        self.client.upsert(collection_name=self.collection_name, points=points)

    def search(
        self,
        question: str,
        limit: int = 10,
        *,
        owner_id: int | None = None,
        guest_session_id: int | None = None,
        document_ids: list[int] | None = None,
    ) -> list[dict]:
        """Semantic search in Qdrant with mandatory ownership filtering."""
        self.ensure_collection()
        if document_ids is not None and len(document_ids) == 0:
            return []
        if self.count() == 0:
            return []

        query_vecs = embed([question])
        self.validate_embeddings(query_vecs)

        flt = build_ownership_filter(
            owner_id=owner_id,
            guest_session_id=guest_session_id,
            document_ids=document_ids,
        )
        try:
            response = self.client.query_points(
                collection_name=self.collection_name,
                query=query_vecs[0],
                query_filter=flt,
                limit=limit,
                with_payload=True,
            )
        except Exception as exc:
            logger.error("Qdrant search failed: %s", type(exc).__name__)
            raise VectorStoreError("Vector search failed.") from exc

        results: list[dict] = []
        for hit in response.points:
            payload = hit.payload or {}
            # Convert cosine similarity [-1, 1] to cosine distance [0, 2] to preserve SCORE_THRESHOLD
            distance = (
                1.0 - float(hit.score)
                if self.distance == Distance.COSINE
                else float(hit.score)
            )
            results.append(
                {
                    "text": payload.get("text", ""),
                    "source": payload.get("source", ""),
                    "distance": distance,
                    "document_id": payload.get("document_id"),
                    "filename": payload.get("filename"),
                }
            )
        return results

    def count(self) -> int:
        self.ensure_collection()
        res = self.client.count(collection_name=self.collection_name, exact=True)
        return int(res.count)

    def check_health(self) -> str:
        try:
            c = self.count()
            return f"ok ({c} points)"
        except Exception as exc:
            logger.error("Qdrant health check failed: %s", type(exc).__name__)
            return "error"


# Lazy singleton for application runtime
_default_store: QdrantVectorStore | None = None


def get_qdrant_store() -> QdrantVectorStore:
    global _default_store
    if _default_store is None:
        _default_store = QdrantVectorStore()
    return _default_store


def add_documents(
    docs: list[dict],
    *,
    doc_name_override: str | None = None,
    document_id: int | None = None,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    filename: str | None = None,
    on_stage=None,
) -> int:
    return get_qdrant_store().upsert_documents(
        docs,
        doc_name_override=doc_name_override,
        document_id=document_id,
        owner_id=owner_id,
        guest_session_id=guest_session_id,
        filename=filename,
        on_stage=on_stage,
    )


def delete_document_chunks(doc_name: str) -> None:
    get_qdrant_store().delete_by_doc_name(doc_name)


def search(
    question: str,
    limit: int = 10,
    *,
    owner_id: int | None = None,
    guest_session_id: int | None = None,
    document_ids: list[int] | None = None,
) -> list[dict]:
    return get_qdrant_store().search(
        question,
        limit=limit,
        owner_id=owner_id,
        guest_session_id=guest_session_id,
        document_ids=document_ids,
    )


def check_qdrant_health() -> str:
    return get_qdrant_store().check_health()
