# Infrastructure Keep-Alive & Qdrant Cloud Monitoring

## 1. Why Qdrant Monitoring Is Needed

MINERVA stores document chunk embeddings (`1536`-dimensional Cosine vectors) in a **Qdrant Cloud Free Tier** cluster (`developer_docs` collection). Without periodic activity, Free Tier clusters can be suspended and eventually deleted.

---

## 2. Qdrant Free Tier Inactivity & Deletion Policy

Per [Qdrant Cloud Documentation](https://qdrant.tech/documentation/cloud/clusters/):
- **Suspension:** Free Tier clusters are automatically **suspended after 1 week without use**.
- **Permanent Deletion:** Suspended Free Tier clusters that are not reactivated are **permanently deleted after 4 weeks of total inactivity**.
- **Notifications & Reactivation:** Qdrant Cloud sends email notices when a cluster is suspended, allowing manual reactivation from the Qdrant Cloud Console before the 4-week deletion threshold.

---

## 3. Automated Qdrant Monitoring in the Main Repository

MINERVA already has an automated Qdrant Cloud health-check workflow in its main GitHub repository (`SRINIVASRAOAMMANGOD/minerva-ai-knowledge-platform`):

- **Workflow File:** [`.github/workflows/qdrant-health-check.yml`](../.github/workflows/qdrant-health-check.yml)
- **Workflow Name:** `Qdrant Cloud Health Check`
- **Schedule:** Approximately every 6 days at `06:00 UTC` (`cron: "0 6 */6 * *"`)
- **Manual Execution:** `workflow_dispatch` (can be triggered manually from the GitHub Actions tab)
- **Collection Monitored:** `developer_docs`
- **Separate Repository Not Required:** A separate `qdrant-keepalive` repository is **not required** for the current setup, and no duplicate workflow should be created.

---

## 4. How GitHub Actions Connects to Qdrant

GitHub Actions connects over HTTPS to the Qdrant Cloud REST API using repository-level **GitHub Actions Secrets** in `SRINIVASRAOAMMANGOD/minerva-ai-knowledge-platform` (credentials are never hardcoded in the workflow and never printed to logs):

- `QDRANT_URL` — Qdrant Cloud cluster URL (e.g., `https://<cluster-id>.<region>.aws.cloud.qdrant.io:6333`)
- `QDRANT_API_KEY` — Narrowly scoped Qdrant API key (prefer a collection-restricted read-only key for `developer_docs` where supported by Qdrant Cloud)

---

## 5. Checks Implemented by `.github/workflows/qdrant-health-check.yml`

The workflow runs a Python script (`timeout-minutes: 5`, HTTP request `timeout=15`) that performs only non-destructive, read-only `GET` requests:

1. **Cluster connectivity:** Calls `GET /collections` and verifies `status == "ok"`.
2. **Collection availability:** Calls `GET /collections/developer_docs` and verifies `status == "ok"`.
3. **Vector configuration validation:** Reads `result.config.params.vectors` from the collection response and verifies `1536` dimensions (`size == 1536`) and `Cosine` distance (`distance.lower() == "cosine"`).
4. **Collection point count:** Reads and logs `points_count` from `result.points_count` in the `GET /collections/developer_docs` response.

The workflow never inserts vectors, overwrites existing points, deletes points, or modifies collection configuration.

### Inactivity Reset Verification Status
> **Important Technical Clarification:**
> - **Verified:** `.github/workflows/qdrant-health-check.yml` runs scheduled (~every 6 days at `06:00 UTC`) and manual (`workflow_dispatch`) read-only health checks (`GET /collections` and `GET /collections/developer_docs`) against the Qdrant Cloud cluster and `developer_docs` collection.
> - **Not yet verified:** Whether these read-only API requests reset Qdrant Cloud's Free Tier inactivity timer and prevent cluster suspension or deletion has **not been confirmed** by official Qdrant documentation or Qdrant Support for this cluster.
>
> Do not assume that a passing health check guarantees prevention of Free Tier suspension or deletion. Confirm this behavior directly with Qdrant documentation/support, and continue monitoring Qdrant Cloud email notifications.

---

## 6. Inspecting Workflow Execution & Troubleshooting

### Inspecting Runs
1. Open `https://github.com/SRINIVASRAOAMMANGOD/minerva-ai-knowledge-platform/actions`.
2. Select **Qdrant Cloud Health Check** (`.github/workflows/qdrant-health-check.yml`).
3. Click the latest run (or click **Run workflow** to trigger `workflow_dispatch` manually) and inspect the step output.

### Troubleshooting Failures
- **`ERROR: QDRANT_URL and QDRANT_API_KEY secrets must be configured.`:** Add both secrets in GitHub → *Settings* → *Secrets and variables* → *Actions*.
- **`HTTP 401` / `403`:** The Qdrant API key is invalid, expired, or lacks read access to `developer_docs`. Rotate the key (see Section 7).
- **`HTTP 404` on `/collections/developer_docs`:** Verify `developer_docs` exists or check if the cluster was suspended.
- **`Unexpected collection config`:** Confirm `developer_docs` still uses `size=1536` and `distance=Cosine`.
- **Connection timeout / `5xx`:** Cluster may be suspended in Qdrant Cloud Console or temporarily unreachable.

---

## 7. Rotating or Replacing `QDRANT_API_KEY`

1. Open **Qdrant Cloud Console** → select your cluster → **API Keys**.
2. Create a new key with the narrowest permissions needed (collection-restricted read-only access to `developer_docs` if supported).
3. Update `QDRANT_API_KEY` in GitHub Actions Secrets for `SRINIVASRAOAMMANGOD/minerva-ai-knowledge-platform` (and in Render / local `.env` if the backend key is also rotated).
4. Trigger `workflow_dispatch` on **Qdrant Cloud Health Check** to confirm the new key succeeds, then revoke the old key in Qdrant Cloud.

---

## 8. Manually Reactivating a Suspended Cluster

1. Sign in to [Qdrant Cloud Console](https://cloud.qdrant.io/).
2. Locate the suspended Free Tier cluster.
3. Click **Resume / Reactivate** and wait for cluster status to return to **Healthy**.
4. Trigger `workflow_dispatch` on **Qdrant Cloud Health Check** (and `GET /health` on MINERVA) to confirm `developer_docs` is online.

---

## 9. Relationship to Separate `inactive-project` / `update-bot` Repository

A separate Supabase keep-alive / `inactive-project` (`update-bot`) GitHub repository is maintained independently to keep the development Supabase PostgreSQL project active.
- That repository is **not accessible** from the local MINERVA workspace and has a separate role from Qdrant Cloud monitoring.
- Do not assume an external Supabase keep-alive or `update-bot` workflow reactivates Qdrant Cloud.
