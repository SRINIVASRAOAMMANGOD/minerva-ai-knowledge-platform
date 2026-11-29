"""
evaluation/p10_live_verify.py
Phase 10 live development integration, isolation, cleanup, and performance verification
against Supabase PostgreSQL, Supabase Storage (RAG bucket), Qdrant Cloud, and OpenRouter.
Creates only uniquely named temporary test records and cleans them all up at the end.
"""
import json
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.services.cleanup_service import cleanup_expired_guest_sessions
from app.services.storage_service import get_storage_backend
from database.engine import SessionLocal
from database.models import Document, GuestSession, User
from rag.qdrant_store import get_qdrant_store


def _timed(fn):
    t0 = time.perf_counter()
    res = fn()
    return res, round((time.perf_counter() - t0) * 1000.0, 2)


def main() -> None:
    run_id = uuid.uuid4().hex[:8]
    results: dict = {"run_id": run_id, "checks": {}, "latency_ms": {}}
    db = SessionLocal()
    qdrant = get_qdrant_store()
    storage = get_storage_backend()

    user_a_id = None
    user_b_id = None
    doc_a_id = None

    try:
        with TestClient(app) as client_a, TestClient(app) as client_b, TestClient(app) as guest_a, TestClient(app) as guest_b, TestClient(app) as anon:
            # 1. Health & concurrency latency
            health_resp, h_ms = _timed(lambda: client_a.get("/health"))
            assert health_resp.status_code == 200, health_resp.text
            h_data = health_resp.json()
            assert h_data["database"] == "ok"
            assert h_data["qdrant"].startswith("ok")
            results["checks"]["health"] = h_data
            results["latency_ms"]["health"] = h_ms

            with ThreadPoolExecutor(max_workers=5) as pool:
                t0 = time.perf_counter()
                futs = [pool.submit(client_a.get, "/health") for _ in range(5)]
                statuses = [f.result().status_code for f in futs]
                results["latency_ms"]["concurrent_5_health_total"] = round((time.perf_counter() - t0) * 1000.0, 2)
                assert all(s == 200 for s in statuses)

            # 2. Anonymous rejection
            assert anon.post("/upload", files={"file": ("x.txt", b"hi", "text/plain")}).status_code == 401
            assert anon.post("/ask", json={"question": "hi"}).status_code == 401
            results["checks"]["anonymous_rejected"] = True

            # 3. Auth: register, duplicate, invalid login, login, refresh rotation, logout
            email_a = f"p10_a_{run_id}@example.com"
            email_b = f"p10_b_{run_id}@example.com"
            reg_a, reg_ms = _timed(lambda: client_a.post("/auth/register", json={"email": email_a, "password": "StrongPassword123!", "full_name": "P10 A"}))
            assert reg_a.status_code == 201, reg_a.text
            user_a_id = reg_a.json()["user"]["id"]
            results["latency_ms"]["register"] = reg_ms

            dup_a = client_a.post("/auth/register", json={"email": email_a, "password": "StrongPassword123!"})
            assert dup_a.status_code == 409

            bad_login = client_a.post("/auth/login", json={"email": email_a, "password": "WrongPassword!"})
            assert bad_login.status_code == 401

            login_a, login_ms = _timed(lambda: client_a.post("/auth/login", json={"email": email_a, "password": "StrongPassword123!"}))
            assert login_a.status_code == 200
            results["latency_ms"]["login"] = login_ms
            h_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
            ref_tok_1 = login_a.json()["refresh_token"]

            # Refresh rotation
            ref_res = client_a.post("/auth/refresh", json={"refresh_token": ref_tok_1})
            assert ref_res.status_code == 200
            h_a = {"Authorization": f"Bearer {ref_res.json()['access_token']}"}
            # Reuse of old refresh token fails
            assert client_a.post("/auth/refresh", json={"refresh_token": ref_tok_1}).status_code == 401

            # Register User B
            reg_b = client_b.post("/auth/register", json={"email": email_b, "password": "StrongPassword123!"})
            assert reg_b.status_code == 201
            user_b_id = reg_b.json()["user"]["id"]
            h_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
            results["checks"]["auth_and_rotation"] = True

            # 4. Document Lifecycle (Supabase Storage RAG + OpenRouter Embeddings + Qdrant Cloud)
            bad_up = client_a.post("/upload", files={"file": ("bad.exe", b"MZ", "application/octet-stream")}, headers=h_a)
            assert bad_up.status_code == 400

            doc_content = (
                f"# Phase 10 Verification Doc {run_id}\n\n"
                f"The secret verification code for run {run_id} is ALPHA-PINEAPPLE-942.\n"
            ).encode("utf-8")
            up_a, up_ms = _timed(lambda: client_a.post("/upload", files={"file": (f"p10_a_{run_id}.md", doc_content, "text/markdown")}, headers=h_a))
            assert up_a.status_code == 200, up_a.text
            doc_a_id = up_a.json()["document_id"]
            results["latency_ms"]["upload_embed_index"] = up_ms

            db_doc_a = db.get(Document, doc_a_id)
            assert db_doc_a is not None and db_doc_a.status == "processed"
            assert storage.exists(db_doc_a.storage_key)

            dl_a = client_a.get(f"/documents/{doc_a_id}/download", headers=h_a)
            assert dl_a.status_code == 200 and dl_a.content == doc_content

            # Retry test
            retry_a = client_a.post(f"/documents/{doc_a_id}/retry", headers=h_a)
            assert retry_a.status_code == 200
            results["checks"]["document_lifecycle_live"] = True

            # 5. Conversation & Retrieval Isolation (Live Qdrant + OpenRouter LLM)
            conv_a = client_a.post("/conversations", json={"title": f"P10 Conv A {run_id}"}, headers=h_a).json()["id"]
            conv_empty = client_a.post("/conversations", json={"title": f"P10 Empty {run_id}"}, headers=h_a).json()["id"]
            assert client_a.post(f"/conversations/{conv_a}/documents/{doc_a_id}", headers=h_a).status_code == 201

            # Qdrant search latency
            _, q_ms = _timed(lambda: qdrant.search(f"verification code {run_id}", owner_id=user_a_id, document_ids=[doc_a_id]))
            results["latency_ms"]["qdrant_search"] = q_ms

            # End-to-end RAG ask
            ask_a, rag_ms = _timed(lambda: client_a.post(
                "/ask",
                json={"question": f"What is the verification code for run {run_id}?", "conversation_id": conv_a},
                headers=h_a,
            ))
            assert ask_a.status_code == 200, ask_a.text
            assert "ALPHA-PINEAPPLE-942" in ask_a.json()["answer"]
            assert len(ask_a.json()["sources"]) == 1
            results["latency_ms"]["e2e_rag_ask"] = rag_ms

            # Empty conversation returns no unrelated docs
            ask_empty = client_a.post(
                "/ask",
                json={"question": f"What is the verification code for run {run_id}?", "conversation_id": conv_empty},
                headers=h_a,
            )
            assert ask_empty.status_code == 200
            assert ask_empty.json()["sources"] == []

            # Cross-user denial
            assert client_b.get(f"/documents/{doc_a_id}/download", headers=h_b).status_code == 403
            assert client_b.get(f"/conversations/{conv_a}", headers=h_b).status_code == 403
            assert client_b.post("/ask", json={"question": "code?", "conversation_id": conv_a}, headers=h_b).status_code == 403

            # 6. Guest sessions & isolation
            gs_a = guest_a.post("/guest/session").json()["id"]
            gs_b = guest_b.post("/guest/session").json()["id"]
            g_up = guest_a.post(
                "/upload",
                files={"file": (f"p10_ga_{run_id}.txt", f"Guest secret {run_id} is ZEBRA-777.".encode(), "text/plain")},
            )
            assert g_up.status_code == 200
            g_doc_id = g_up.json()["document_id"]
            g_conv = guest_a.post("/conversations", json={"title": "Guest A"}).json()["id"]
            assert guest_a.post(f"/conversations/{g_conv}/documents/{g_doc_id}").status_code == 201

            # Cross-guest & guest-vs-user isolation
            assert guest_b.get(f"/documents/{g_doc_id}").status_code == 403
            assert guest_b.get(f"/conversations/{g_conv}").status_code == 403
            assert guest_a.get(f"/documents/{doc_a_id}").status_code == 403
            assert client_a.get(f"/documents/{g_doc_id}", headers=h_a).status_code == 403
            results["checks"]["isolation_live"] = True

            # 7. Guest cleanup
            for gid in (gs_a, gs_b):
                gs_obj = db.get(GuestSession, gid)
                gs_obj.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
            c1 = cleanup_expired_guest_sessions(db)
            c2 = cleanup_expired_guest_sessions(db)
            assert c1["sessions_cleaned"] >= 2 and c1["documents_cleaned"] >= 1
            assert c2 == {"sessions_cleaned": 0, "documents_cleaned": 0}
            results["checks"]["guest_cleanup_idempotent"] = True

            # 8. Delete User A doc via API & verify cleanup
            del_a = client_a.delete(f"/documents/{doc_a_id}", headers=h_a)
            assert del_a.status_code == 204
            assert not storage.exists(db_doc_a.storage_key)
            doc_a_id = None

            # Logout revocation
            assert client_a.post("/auth/logout", headers=h_a).status_code == 200
            assert client_a.get("/auth/me", headers=h_a).status_code == 401
            results["checks"]["logout_revocation"] = True

    finally:
        # Clean up any temporary test users from PostgreSQL
        for uid in (user_a_id, user_b_id):
            if uid:
                u = db.get(User, uid)
                if u:
                    db.delete(u)
        db.commit()
        db.close()

    results["qdrant_points_after_cleanup"] = qdrant.count()
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
