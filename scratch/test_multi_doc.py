"""
Multi-document store tests.
Run from project root: python scratch/test_multi_doc.py
"""
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent.parent))

import chromadb
from rag.config import CHROMA_DIR, COLLECTION_NAME
from rag.store import add_documents, search, collection, client

PASS = "PASS"
FAIL = "FAIL"


def reset():
    """Wipe collection for a clean test run."""
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    # Reload module-level collection reference
    import rag.store as s
    s.collection = client.get_or_create_collection(COLLECTION_NAME)


def sources_in(results):
    return {r["source"] for r in results}


def run():
    reset()
    import rag.store as s

    errors = []

    # --- T1: Upload Document A ---
    docs_a = [{"text": "Python is a high-level programming language. " * 20, "source": "docA.txt"}]
    count_a = add_documents(docs_a)
    t1 = PASS if count_a > 0 and s.collection.count() > 0 else FAIL
    if t1 == FAIL: errors.append("T1")
    print(f"[{t1}] T1: Upload A → {count_a} chunks indexed")

    # --- T2: Upload Document B — A must still exist ---
    docs_b = [{"text": "Machine learning is a subset of artificial intelligence. " * 20, "source": "docB.txt"}]
    count_b = add_documents(docs_b)
    total = s.collection.count()
    t2 = PASS if count_b > 0 and total >= count_a + count_b else FAIL
    if t2 == FAIL: errors.append("T2")
    print(f"[{t2}] T2: Upload B → {count_b} chunks, total={total} (A+B both indexed)")

    # --- T3: Search for A's content retrieves A ---
    res_a = search("high-level programming language", limit=5)
    srcs_a = sources_in(res_a)
    t3 = PASS if "docA.txt" in srcs_a else FAIL
    if t3 == FAIL: errors.append("T3")
    print(f"[{t3}] T3: Search A content → sources={srcs_a}")

    # --- T4: Search for B's content retrieves B ---
    res_b = search("machine learning artificial intelligence", limit=5)
    srcs_b = sources_in(res_b)
    t4 = PASS if "docB.txt" in srcs_b else FAIL
    if t4 == FAIL: errors.append("T4")
    print(f"[{t4}] T4: Search B content → sources={srcs_b}")

    # --- T5: Re-upload A — no duplicate chunks ---
    before = s.collection.count()
    add_documents(docs_a)
    after = s.collection.count()
    t5 = PASS if after == before else FAIL
    if t5 == FAIL: errors.append("T5")
    print(f"[{t5}] T5: Re-upload A → before={before}, after={after} (no duplicates)")

    # --- T6: B still intact after re-uploading A ---
    res_b2 = search("machine learning artificial intelligence", limit=5)
    srcs_b2 = sources_in(res_b2)
    t6 = PASS if "docB.txt" in srcs_b2 else FAIL
    if t6 == FAIL: errors.append("T6")
    print(f"[{t6}] T6: B intact after A re-upload → sources={srcs_b2}")

    # --- T7: Empty collection search returns [] safely ---
    reset()
    s.collection = client.get_or_create_collection(COLLECTION_NAME)
    try:
        res_empty = search("anything")
        t7 = PASS if res_empty == [] else FAIL
    except Exception as e:
        t7 = FAIL
        errors.append("T7")
        print(f"[{t7}] T7: Empty search raised: {e}")
    else:
        if t7 == FAIL: errors.append("T7")
        print(f"[{t7}] T7: Empty collection search → {res_empty}")

    print()
    if errors:
        print(f"FAILED tests: {errors}")
    else:
        print("All tests passed.")


if __name__ == "__main__":
    run()
