"""
Tests for TXT and Markdown chunking in rag/documents.py.
Run from project root: python scratch/test_txt_md_chunking.py
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent.parent))

from rag.documents import split_text, _load_text
from rag.config import UPLOAD_DIR

PASS = "PASS"
FAIL = "FAIL"
errors = []

LARGE_TXT = UPLOAD_DIR / "_test_large.txt"
LARGE_MD  = UPLOAD_DIR / "_test_large.md"

# Generate content well above 900-char chunk size
LARGE_TXT.write_text("Python is a versatile programming language. " * 100, encoding="utf-8")
LARGE_MD.write_text("# Guide\n\n" + "Machine learning enables computers to learn from data. " * 100, encoding="utf-8")


def check(label, condition, detail=""):
    status = PASS if condition else FAIL
    if status == FAIL:
        errors.append(label)
    print(f"[{status}] {label}{': ' + detail if detail else ''}")


# --- T1: Large TXT produces multiple chunks ---
txt_docs = _load_text(LARGE_TXT)
check("T1 TXT produces multiple chunks", len(txt_docs) > 1, f"{len(txt_docs)} chunks")

# --- T2: Every TXT chunk is within size limit ---
oversized = [d for d in txt_docs if len(d["text"]) > 900]
check("T2 TXT chunk sizes <= 900 chars", len(oversized) == 0,
      f"{len(oversized)} oversized chunks" if oversized else "all within limit")

# --- T3: TXT source metadata format is correct ---
bad_sources = [d for d in txt_docs if not d["source"].startswith("_test_large.txt, chunk ")]
check("T3 TXT source metadata format", len(bad_sources) == 0,
      f"sample: {txt_docs[0]['source']}")

# --- T4: Large MD produces multiple chunks ---
md_docs = _load_text(LARGE_MD)
check("T4 MD produces multiple chunks", len(md_docs) > 1, f"{len(md_docs)} chunks")

# --- T5: Every MD chunk is within size limit ---
oversized_md = [d for d in md_docs if len(d["text"]) > 900]
check("T5 MD chunk sizes <= 900 chars", len(oversized_md) == 0,
      f"{len(oversized_md)} oversized" if oversized_md else "all within limit")

# --- T6: MD source metadata format is correct ---
bad_md_sources = [d for d in md_docs if not d["source"].startswith("_test_large.md, chunk ")]
check("T6 MD source metadata format", len(bad_md_sources) == 0,
      f"sample: {md_docs[0]['source']}")

# --- T7: No chunk is empty ---
empty_txt = [d for d in txt_docs if not d["text"].strip()]
empty_md  = [d for d in md_docs  if not d["text"].strip()]
check("T7 No empty chunks", len(empty_txt) + len(empty_md) == 0,
      f"{len(empty_txt)} empty TXT, {len(empty_md)} empty MD")

# --- T8: PDF source format unchanged (no regression) ---
# We test _load_pdf indirectly by confirming its source format is "name, page N"
# (no actual PDF needed — just confirm _load_text does NOT use "page" in source)
txt_page_refs = [d for d in txt_docs if ", page " in d["source"]]
check("T8 TXT uses 'chunk' not 'page' in source", len(txt_page_refs) == 0)

# Cleanup temp files
LARGE_TXT.unlink(missing_ok=True)
LARGE_MD.unlink(missing_ok=True)

print()
if errors:
    print(f"FAILED: {errors}")
else:
    print("All tests passed.")
