"""
app/services/storage_service.py
Storage abstraction supporting local filesystem (dev) and S3-compatible
object storage (production). Never uses user-supplied filenames as keys.
"""
import logging
import os
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)


class StorageError(Exception):
    """Raised when a storage backend operation fails."""


class StorageBackend(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        """Backend identifier ('local' or 's3')."""

    @abstractmethod
    def save(self, key: str, data: bytes, content_type: str | None = None) -> str:
        """Persist bytes under an opaque storage key."""

    @abstractmethod
    def read(self, key: str) -> bytes:
        """Retrieve bytes for the given storage key."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete the object at the given storage key (idempotent)."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if the object exists."""


class LocalStorageBackend(StorageBackend):
    def __init__(self, base_dir: Path | str | None = None) -> None:
        configured = base_dir or os.getenv("LOCAL_STORAGE_DIR", "data/persistent_uploads")
        self._base_dir = Path(configured).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def name(self) -> str:
        return "local"

    def _safe_path(self, key: str) -> Path:
        if not key or key.startswith("/") or key.startswith("\\") or ".." in Path(key).parts:
            raise StorageError("Invalid storage key.")
        candidate = (self._base_dir / key).resolve()
        try:
            candidate.relative_to(self._base_dir)
        except ValueError as exc:
            raise StorageError("Storage key escapes base directory.") from exc
        return candidate

    def save(self, key: str, data: bytes, content_type: str | None = None) -> str:
        path = self._safe_path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            logger.debug("Saved %d bytes to local storage key=%s", len(data), key)
            return key
        except OSError as exc:
            logger.error("Local storage write failed for key=%s: %s", key, exc)
            raise StorageError("Failed to persist file to local storage.") from exc

    def read(self, key: str) -> bytes:
        path = self._safe_path(key)
        if not path.is_file():
            raise StorageError("Stored file not found.")
        try:
            return path.read_bytes()
        except OSError as exc:
            logger.error("Local storage read failed for key=%s: %s", key, exc)
            raise StorageError("Failed to read file from local storage.") from exc

    def delete(self, key: str) -> None:
        path = self._safe_path(key)
        try:
            if path.is_file():
                path.unlink(missing_ok=True)
                logger.debug("Deleted local storage key=%s", key)
        except OSError as exc:
            logger.error("Local storage delete failed for key=%s: %s", key, exc)
            raise StorageError("Failed to delete file from local storage.") from exc

    def exists(self, key: str) -> bool:
        try:
            return self._safe_path(key).is_file()
        except StorageError:
            return False


class S3StorageBackend(StorageBackend):
    def __init__(
        self,
        bucket: str | None = None,
        region: str | None = None,
        endpoint_url: str | None = None,
        client=None,
    ) -> None:
        self._bucket = (bucket or os.getenv("S3_BUCKET", "")).strip()
        if not self._bucket:
            raise StorageError("S3_BUCKET environment variable is not set.")
        self._region = region or os.getenv("S3_REGION", "us-east-1")
        self._endpoint_url = endpoint_url or os.getenv("S3_ENDPOINT_URL") or None

        if client is not None:
            self._client = client
        else:
            import boto3
            self._client = boto3.client(
                "s3",
                region_name=self._region,
                endpoint_url=self._endpoint_url,
            )

    @property
    def name(self) -> str:
        return "s3"

    def save(self, key: str, data: bytes, content_type: str | None = None) -> str:
        kwargs: dict = {"Bucket": self._bucket, "Key": key, "Body": data}
        if content_type:
            kwargs["ContentType"] = content_type
        try:
            self._client.put_object(**kwargs)
            logger.debug("Saved %d bytes to S3 key=%s", len(data), key)
            return key
        except Exception as exc:
            logger.error("S3 put_object failed for key=%s: %s", key, type(exc).__name__)
            raise StorageError("Failed to persist file to object storage.") from exc

    def read(self, key: str) -> bytes:
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            return resp["Body"].read()
        except Exception as exc:
            logger.error("S3 get_object failed for key=%s: %s", key, type(exc).__name__)
            raise StorageError("Failed to read file from object storage.") from exc

    def delete(self, key: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
            logger.debug("Deleted S3 key=%s", key)
        except Exception as exc:
            logger.error("S3 delete_object failed for key=%s: %s", key, type(exc).__name__)
            raise StorageError("Failed to delete file from object storage.") from exc

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except Exception:
            return False


class SupabaseStorageBackend(StorageBackend):
    """
    Private Supabase Storage REST API backend.
    Supports both legacy service_role keys and new `sb_secret_...` Secret API keys.
    Never generates public URLs or logs credentials.
    """

    def __init__(
        self,
        url: str | None = None,
        service_key: str | None = None,
        bucket: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self._url = (url or os.getenv("SUPABASE_URL", "")).strip().rstrip("/")
        self._service_key = (service_key or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")).strip()
        self._bucket = (bucket or os.getenv("SUPABASE_STORAGE_BUCKET", "")).strip()
        self._timeout = timeout or int(os.getenv("SUPABASE_STORAGE_TIMEOUT", "30"))

        if not self._url or not self._service_key or not self._bucket:
            raise StorageError(
                "Supabase storage requires SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, "
                "and SUPABASE_STORAGE_BUCKET."
            )

    @property
    def name(self) -> str:
        return "supabase"

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._service_key,
            "Authorization": f"Bearer {self._service_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _validate_key(self, key: str) -> str:
        clean = key.strip()
        if not clean or clean.startswith("/") or clean.startswith("\\") or ".." in Path(clean).parts:
            raise StorageError("Invalid storage key.")
        return clean

    def _object_url(self, key: str) -> str:
        safe_key = quote(self._validate_key(key), safe="/")
        safe_bucket = quote(self._bucket, safe="")
        return f"{self._url}/storage/v1/object/{safe_bucket}/{safe_key}"

    def check_bucket(self) -> dict:
        """Verify that the configured bucket exists and inspect its privacy flag."""
        safe_bucket = quote(self._bucket, safe="")
        endpoint = f"{self._url}/storage/v1/bucket/{safe_bucket}"
        try:
            resp = requests.get(endpoint, headers=self._headers(), timeout=self._timeout)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            logger.error("Supabase bucket check failed: %s", type(exc).__name__)
            raise StorageError("Failed to verify Supabase storage bucket.") from exc

    def save(self, key: str, data: bytes, content_type: str | None = None) -> str:
        url = self._object_url(key)
        headers = self._headers(
            {
                "Content-Type": content_type or "application/octet-stream",
                "x-upsert": "true",
            }
        )
        try:
            resp = requests.post(url, headers=headers, data=data, timeout=self._timeout)
            resp.raise_for_status()
            logger.debug("Saved %d bytes to Supabase storage key=%s", len(data), key)
            return key
        except requests.RequestException as exc:
            logger.error("Supabase storage upload failed for key=%s: %s", key, type(exc).__name__)
            raise StorageError("Failed to persist file to Supabase storage.") from exc

    def read(self, key: str) -> bytes:
        url = self._object_url(key)
        try:
            resp = requests.get(url, headers=self._headers(), timeout=self._timeout)
            resp.raise_for_status()
            return resp.content
        except requests.RequestException as exc:
            logger.error("Supabase storage download failed for key=%s: %s", key, type(exc).__name__)
            raise StorageError("Failed to read file from Supabase storage.") from exc

    def delete(self, key: str) -> None:
        clean_key = self._validate_key(key)
        safe_bucket = quote(self._bucket, safe="")
        endpoint = f"{self._url}/storage/v1/object/{safe_bucket}"
        try:
            resp = requests.delete(
                endpoint,
                headers=self._headers({"Content-Type": "application/json"}),
                json={"prefixes": [clean_key]},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            logger.debug("Deleted Supabase storage key=%s", clean_key)
        except requests.RequestException as exc:
            logger.error("Supabase storage delete failed for key=%s: %s", clean_key, type(exc).__name__)
            raise StorageError("Failed to delete file from Supabase storage.") from exc

    def exists(self, key: str) -> bool:
        url = self._object_url(key)
        try:
            resp = requests.head(url, headers=self._headers(), timeout=self._timeout)
            return resp.status_code == 200
        except requests.RequestException:
            return False


def generate_storage_key(owner_id: int, extension: str) -> str:
    """Generate a unique, opaque storage key. Never uses user-supplied filenames."""
    clean_ext = extension.lower().lstrip(".")
    return f"users/{owner_id}/{uuid.uuid4().hex}.{clean_ext}"


def get_storage_backend() -> StorageBackend:
    """Instantiate the configured storage backend from STORAGE_BACKEND env var."""
    backend = os.getenv("STORAGE_BACKEND", "local").strip().lower()
    if backend == "supabase":
        return SupabaseStorageBackend()
    if backend == "s3":
        return S3StorageBackend()
    if backend == "local":
        return LocalStorageBackend()
    raise StorageError(f"Unsupported STORAGE_BACKEND: {backend!r}")
