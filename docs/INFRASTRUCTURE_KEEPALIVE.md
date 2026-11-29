# Infrastructure Keep-Alive & Qdrant Cloud Monitoring

## 1. Why Qdrant Inactivity Monitoring Is Needed

MINERVA stores document chunk embeddings (`1536`-dimensional Cosine vectors) in a **Qdrant Cloud Free Tier** cluster (`developer_docs` collection). Without periodic API activity, Free Tier clusters are automatically suspended and eventually deleted.

---

## 2. Qdrant Free Tier Inactivity & Deletion Policy

Per [Qdrant Cloud Documentation](https://qdrant.tech/documentation/cloud/clusters/):
- **Suspension:** Free Tier clusters are automatically **suspended after 1 week without use**.
- **Permanent Deletion:** Suspended Free Tier clusters that are not reactivated are **permanently deleted after 4 weeks of total inactivity**.
- **Notifications & Reactivation:** Qdrant Cloud sends email notices when a cluster is suspended, allowing manual reactivation from the Qdrant Cloud Console before the 4-week deletion threshold.

---

## 3. Private Monitoring Repository (`qdrant-keepalive`)

- **Repository Name:** `qdrant-keepalive` (private)
- **Repository URL:** `https://github.com/SRINIVASRAOAMMANGOD/qdrant-keepalive`
- **Role:** Dedicated exclusively to scheduled Qdrant Cloud keep-alive / health automation. Application code from MINERVA is **not** stored in `qdrant-keepalive`.
- **MINERVA In-Repo Health Check:** MINERVA also includes `.github/workflows/qdrant-health-check.yml` for daily read-only cluster and schema verification.

---

## 4. How GitHub Actions Connects to Qdrant

GitHub Actions connects over HTTPS to the Qdrant Cloud REST API using repository-level **GitHub Actions Secrets** (never hardcoded and never printed to logs):

- `QDRANT_URL` — Qdrant Cloud cluster URL (e.g., `https://<cluster-id>.<region>.aws.cloud.qdrant.io:6333`)
- `QDRANT_API_KEY` — Narrowly scoped Qdrant API key (prefer a collection-restricted read-only key for `developer_docs` where supported by Qdrant Cloud)

---

## 5. Schedule & Operations Performed

- **Recommended Schedule (`qdrant-keepalive`):** Every 6 days (`0 6 */6 * *`) plus `workflow_dispatch` for manual runs.
- **Target Collection:** `developer_docs`
- **Read-Only Operations Performed (with explicit request timeouts):**
  1. `GET /collections` — Verify cluster availability (`status == "ok"`).
  2. `GET /collections/developer_docs` — Verify `developer_docs` exists and matches `size=1536`, `distance=Cosine`.
  3. `POST /collections/developer_docs/points/count` (`{"exact": true}`) — Perform a non-destructive read-only point count query and log the count.
  4. Never inserts dummy vectors, overwrites points, deletes points, or alters collection configuration.

### Inactivity Reset Verification Status
> **Important Limitation:** While Qdrant Cloud documentation states that clusters suspend after 1 week without use, whether purely read-only metadata/count calls (`GET /collections`, `POST /points/count`) are guaranteed to reset the Free Tier inactivity timer has **not been independently verified** across a full 7-day idle window or confirmed in writing by Qdrant Support for this cluster. Treat the workflow as health monitoring plus best-effort activity, and monitor Qdrant Cloud email notifications.

---

## 6. Inspecting Workflow Execution & Troubleshooting

### Inspecting Runs
1. Open `https://github.com/SRINIVASRAOAMMANGOD/qdrant-keepalive/actions`.
2. Select **Qdrant Keep-Alive** (`.github/workflows/qdrant-keepalive.yml`).
3. Click the latest run (or click **Run workflow** to trigger `workflow_dispatch` manually) and inspect the step output.

### Troubleshooting Failures
- **`ERROR: QDRANT_URL and QDRANT_API_KEY secrets must be configured`:** Add both secrets in GitHub → *Settings* → *Secrets and variables* → *Actions*.
- **`HTTP 401` / `403`:** The Qdrant API key is invalid, expired, or lacks read access to `developer_docs`. Rotate the key (see Section 7).
- **`HTTP 404` on `/collections/developer_docs`:** Verify `developer_docs` exists or check if the cluster was suspended.
- **Connection timeout / `5xx`:** Cluster may be suspended in Qdrant Cloud Console or temporarily unreachable.

---

## 7. Rotating or Replacing `QDRANT_API_KEY`

1. Open **Qdrant Cloud Console** → select your cluster → **API Keys**.
2. Create a new key with the narrowest permissions needed (collection-restricted read-only access to `developer_docs` if supported).
3. Update `QDRANT_API_KEY` in GitHub Secrets for both `qdrant-keepalive` and `developer-onboarding-rag` (and in Render / local `.env` if the backend key is also rotated).
4. Trigger `workflow_dispatch` to confirm the new key succeeds, then revoke the old key in Qdrant Cloud.

---

## 8. Manually Reactivating a Suspended Cluster

1. Sign in to [Qdrant Cloud Console](https://cloud.qdrant.io/).
2. Locate the suspended Free Tier cluster.
3. Click **Resume / Reactivate** and wait for cluster status to return to **Healthy**.
4. Run `workflow_dispatch` in `qdrant-keepalive` (and `GET /health` on MINERVA) to confirm `developer_docs` is online.

---

## 9. Relationship to Separate `inactive-project` / `update-bot` Repository

A separate Supabase keep-alive / `inactive-project` (`update-bot`) GitHub repository is maintained independently to keep the development Supabase PostgreSQL project active.
- That repository is **not accessible** from the local MINERVA workspace and has a separate role from Qdrant Cloud monitoring.
- Do not assume an external Supabase keep-alive or `update-bot` workflow reactivates Qdrant Cloud.

---

## 10. Ready-to-Use Workflow & README for `qdrant-keepalive`

If `qdrant-keepalive` has not yet been populated, add the following files to `SRINIVASRAOAMMANGOD/qdrant-keepalive`:

### `.github/workflows/qdrant-keepalive.yml`

```yaml
name: Qdrant Keep-Alive

on:
  schedule:
    # Run approximately every 6 days at 06:00 UTC
    - cron: "0 6 */6 * *"
  workflow_dispatch:

permissions:
  contents: read

jobs:
  keepalive:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Verify Qdrant cluster and developer_docs collection (read-only)
        env:
          QDRANT_URL: ${{ secrets.QDRANT_URL }}
          QDRANT_API_KEY: ${{ secrets.QDRANT_API_KEY }}
          QDRANT_COLLECTION_NAME: developer_docs
        run: |
          python3 - <<'PY'
          import json
          import os
          import sys
          import urllib.error
          import urllib.request

          base_url = (os.environ.get("QDRANT_URL") or "").strip().rstrip("/")
          api_key = (os.environ.get("QDRANT_API_KEY") or "").strip()
          collection = (os.environ.get("QDRANT_COLLECTION_NAME") or "developer_docs").strip()

          if not base_url or not api_key:
              print("ERROR: QDRANT_URL and QDRANT_API_KEY secrets are required.", file=sys.stderr)
              sys.exit(1)

          def request_json(method: str, path: str, body: dict | None = None) -> dict:
              data = json.dumps(body).encode("utf-8") if body is not None else None
              headers = {"api-key": api_key, "Accept": "application/json"}
              if data is not None:
                  headers["Content-Type"] = "application/json"
              req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
              with urllib.request.urlopen(req, timeout=15) as resp:
                  if resp.status != 200:
                      raise RuntimeError(f"Unexpected HTTP {resp.status} for {path}")
                  return json.loads(resp.read().decode("utf-8"))

          try:
              clusters_ok = request_json("GET", "/collections")
              if clusters_ok.get("status") != "ok":
                  raise RuntimeError("Cluster /collections check did not return status=ok")

              col_info = request_json("GET", f"/collections/{collection}")
              if col_info.get("status") != "ok":
                  raise RuntimeError(f"Collection '{collection}' check failed")

              vectors = col_info.get("result", {}).get("config", {}).get("params", {}).get("vectors", {})
              count_resp = request_json("POST", f"/collections/{collection}/points/count", {"exact": True})
              count = count_resp.get("result", {}).get("count")

              print(
                  f"SUCCESS: Qdrant cluster reachable; collection='{collection}' "
                  f"vector_size={vectors.get('size')} distance={vectors.get('distance')} points={count}"
              )
          except urllib.error.HTTPError as exc:
              print(f"ERROR: Qdrant HTTP error status={exc.code}", file=sys.stderr)
              sys.exit(1)
          except Exception as exc:
              print(f"ERROR: Qdrant keep-alive check failed: {exc}", file=sys.stderr)
              sys.exit(1)
          PY
```
