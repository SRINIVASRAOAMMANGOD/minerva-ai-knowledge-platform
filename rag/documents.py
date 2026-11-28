"""
rag/documents.py
Document extraction, text normalization/cleaning, and structure-aware chunking.
"""
import re
import unicodedata
from pathlib import Path

from fastapi import UploadFile
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from rag.config import CHUNK_OVERLAP, CHUNK_SIZE, UPLOAD_DIR


def clean_text(text: str) -> str:
    """
    Normalize extracted text while preserving meaningful document structure
    (Markdown headings, paragraphs, lists).
    """
    if not text:
        return ""
    # Normalize Unicode compatibility characters (ligatures, full-width, etc.)
    cleaned = unicodedata.normalize("NFKC", text)
    # Remove non-printable control characters except newline and tab
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    # Normalize line endings
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    # Rejoin hyphenated line breaks commonly produced by PDF extractors
    cleaned = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", cleaned)
    # Trim trailing spaces on each line and collapse excess horizontal spaces
    lines = [re.sub(r"[ \t]+", " ", line).rstrip() for line in cleaned.split("\n")]
    cleaned = "\n".join(lines)
    # Collapse 3+ consecutive newlines into 2
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


async def save_and_load(
    file: UploadFile,
    target_dir: Path | None = None,
    max_size_bytes: int | None = None,
) -> list[dict]:
    dest_dir = target_dir or UPLOAD_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename).name
    content = await file.read()
    if max_size_bytes is not None and len(content) > max_size_bytes:
        raise ValueError("Uploaded file exceeds maximum allowed size.")

    path = dest_dir / safe_name
    path.write_bytes(content)

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _load_pdf(path)
    if suffix in {".txt", ".md"}:
        return _load_text(path)
    raise ValueError("Only PDF, TXT, and Markdown files are supported.")


def _load_pdf(path: Path) -> list[dict]:
    reader = PdfReader(path)
    docs = []

    for index, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        text = clean_text(raw_text)
        if text:
            docs.append(
                {
                    "text": text,
                    "source": f"{path.name}, page {index}",
                }
            )

    return docs


def _load_text(path: Path) -> list[dict]:
    raw_text = path.read_text(encoding="utf-8")
    text = clean_text(raw_text)
    if not text:
        return []
    chunks = split_text(text)
    return [
        {"text": chunk, "source": f"{path.name}, chunk {i + 1}"}
        for i, chunk in enumerate(chunks)
    ]


def split_text(
    text: str,
    size: int | None = None,
    overlap: int | None = None,
) -> list[str]:
    """Split text into non-empty, structure-aware chunks."""
    if not text or not text.strip():
        return []
    chunk_size = size if size is not None else CHUNK_SIZE
    chunk_overlap = overlap if overlap is not None else CHUNK_OVERLAP
    chunks = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n## ", "\n### ", "\n\n", "\n", ". ", " ", ""],
    ).split_text(text)
    return [c.strip() for c in chunks if c and c.strip()]
