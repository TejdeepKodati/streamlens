# StreamLens

**StreamLens** is a real-time telemetry anomaly detection, root-cause triage, and read-only SQL analytics workbench built with a lightweight pure-Python FastAPI backend and a React 18 + TypeScript workbench frontend.

## Architecture Overview

```text
+-----------------------------------------------------------------------------+
| React 18 + TypeScript Workbench (frontend/dist)                             |
|  - Live Stream (SVG dual-series + shaded control bands + SSE live feed)     |
|  - Anomaly Inspector (incident clusters, heuristic RCA, feature weights)    |
|  - SQL Explorer (read-only SELECT/WITH console + execution latency)         |
|  - Model Evaluation (Confusion Matrix, Precision/Recall curve, ROC-AUC)     |
+--------------------------------------+--------------------------------------+
                                       | /api/* (Vite proxy or Vercel rewrite)
                                       v
+-----------------------------------------------------------------------------+
| FastAPI API Layer (backend/app.py -> api/index.py for Vercel serverless)    |
|  GET  /api/health          GET  /api/scenarios                              |
|  GET  /api/stream/{id}     GET  /api/stream/sse                             |
|  POST /api/ingest          POST /api/reset                                  |
|  GET  /api/evaluate        GET  /api/sql/presets      POST /api/sql         |
+--------------------------------------+--------------------------------------+
                                       |
          +----------------------------+----------------------------+
          v                                                         v
+-----------------------------------+     +-----------------------------------+
| Pure-Python Detection Engine      |     | SQL Rollup & Incident Store       |
| (backend/ml/detectors.py)         |     | (backend/storage/sql_store.py)    |
|  1. Isolation Forest (iForest)    |     |  - telemetry_events               |
|  2. EWMA + Robust Z-Score (MAD)   |     |  - minute_rollups                 |
|  3. Two-Sided Tabular CUSUM       |     |  - anomaly_incidents              |
|  + Incident Clustering & RCA      |     |  - Read-Only SQL Safety Validator |
+-----------------------------------+     +-----------------------------------+
```

All statistical and ML algorithms are implemented cleanly in pure Python using the standard library (`math`, `statistics`, `random`), keeping `requirements.txt` lightweight and well below serverless deployment size limits.

---

## SQL Schema & Indexing Strategy

The schema in [backend/storage/schema.sql](backend/storage/schema.sql) uses standard ANSI SQL types (`TEXT`, `DOUBLE PRECISION`, `INTEGER`) compatible with both **SQLite 3** (used automatically in local dev and `/tmp/streamlens.db` in serverless environments) and **PostgreSQL 16** (configured in [docker-compose.yml](docker-compose.yml)):

- **`telemetry_events`**: Stores multivariate per-tick observations (`latency_ms`, `error_rate`, `throughput_rps`, `cpu_pct`, `db_lock_wait_ms`, `cache_miss_pct`) alongside detector score and anomaly flag.
  - `idx_telemetry_scenario_epoch (scenario, epoch_sec)` accelerates chronological window scans and scenario filtering.
  - `idx_telemetry_service_anomaly (service, is_anomaly)` speeds up per-service error/anomaly rate aggregations.
  - `idx_telemetry_host (host)` supports noisy-host diagnostics.
- **`minute_rollups`**: Pre-aggregated 60-second per-service rollups (`event_count`, `anomaly_count`, `avg_latency_ms`, `p95_latency_ms`, `max_latency_ms`, `avg_error_rate`, `avg_throughput_rps`).
  - `idx_rollups_scenario_bucket (scenario, bucket_epoch)` enables fast 5-minute bucket rollups without scanning raw rows.
- **`anomaly_incidents`**: Clustered contiguous fault bursts with severity score, affected service, and heuristic root-cause diagnosis.
  - `idx_incidents_scenario_severity (scenario, severity_score)` supports severity-ranked incident queries.

### Read-Only SQL Explorer Safety

Queries sent to `POST /api/sql` pass through a two-layer safety boundary:
1. **Lexical & Token Validation (`validate_readonly_sql`)**: Masks quoted literals, strips `--` comments, rejects block comments (`/* ... */`), prohibits stacked statements (`;`), mandates a leading `SELECT` or `WITH`, and rejects DDL/DML/control keywords (`DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `CREATE`, `PRAGMA`, `ATTACH`, `DETACH`, etc.) plus internal system catalog tables.
2. **SQLite Authorizer Defense-in-Depth**: Executes user queries over a `?mode=ro` URI connection guarded by `conn.set_authorizer(...)` allowing only `SQLITE_SELECT`, `SQLITE_READ` on the three telemetry tables, and safe scalar/aggregate functions.

---

## Statistical & ML Anomaly Detectors

Every observation is represented as a 6-dimensional telemetry vector:

$$x_t = [\text{latency\_ms},\ \text{error\_rate},\ \text{throughput\_rps},\ \text{cpu\_pct},\ \text{db\_lock\_wait\_ms},\ \text{cache\_miss\_pct}]$$

### 1. Isolation Forest (`IsolationForestDetector`)
Implements Liu, Ting & Zhou (2008) with an ensemble of `80` randomized binary space-partitioning trees subsampled at $\psi = 36$ and depth limit $\lceil \log_2(\psi) \rceil$. Given the harmonic number $H(n) = \sum_{i=1}^n \frac{1}{i}$ (approximated as $\ln(n) + \gamma$ for large $n$) and average unsuccessful BST path length:

$$c(\psi) = 2 H(\psi - 1) - \frac{2(\psi - 1)}{\psi}$$

the normalized anomaly score is:

$$s(x, \psi) = 2^{-\frac{E(h(x))}{c(\psi)}} \in [0, 1]$$

Anomalies reside far from dense baseline clusters and isolate at shallow tree depths ($s \to 1$). Per-feature attributions accumulate inverse-depth minority-branch splits blended with normalized feature deviations.

### 2. EWMA + Robust Z-Score (`EWMAMADDetector`)
Maintains a sliding reference window (winsorized at $\pm 2.5\sigma$ so sustained outages do not immediately poison the baseline) alongside an exponentially weighted moving state $z_{t,j} = \alpha x_{t,j} + (1 - \alpha) z_{t-1,j}$ ($\alpha = 0.28$). Using consistency-scaled Median Absolute Deviation $\sigma_j = \max(1.4826 \cdot \text{MAD}_j, \epsilon_j)$, instantaneous and smoothed robust Z-scores are combined across features and calibrated to $[0, 1]$ via a logistic transform.

### 3. Two-Sided Tabular CUSUM (`CUSUMDetector`)
Tracks sustained positive and negative mean shifts relative to baseline center $\mu_j$ and robust scale $\sigma_j$ using standardized residuals $u_{t,j} = (x_{t,j} - \mu_j)/\sigma_j$ and reference slack $k = 1.05$:

$$S^+_{t,j} = \min\big(S_{\max},\ \max(0,\ S^+_{t-1,j} + u_{t,j} - k)\big), \qquad S^-_{t,j} = \min\big(S_{\max},\ \max(0,\ S^-_{t-1,j} - u_{t,j} - k)\big)$$

When observations return inside the baseline envelope ($|u_{t,j}| < 1.65$), accumulators apply fast recovery decay so post-incident timelines clear cleanly without lingering latched alarms.

---

## Benchmark Evaluation Results

Evaluated across the three labeled benchmark telemetry streams (`480` total events, `76` labeled anomalies) at decision threshold $\tau = 0.60$:

| Scope | Detector | Precision | Recall | F1-Score | FPR | ROC-AUC |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Combined (480 pts)** | Isolation Forest | 0.9870 | 1.0000 | **0.9935** | 0.0025 | **1.0000** |
| **Combined (480 pts)** | EWMA + MAD | 0.8085 | 1.0000 | 0.8941 | 0.0446 | 0.9988 |
| **Combined (480 pts)** | CUSUM Change-Point | 0.7917 | 1.0000 | 0.8837 | 0.0495 | 1.0000 |
| **Payment DB Lock (160 pts)** | CUSUM Change-Point | 0.8485 | 1.0000 | 0.9180 | 0.0379 | 1.0000 |
| **Edge Gateway Spike (160 pts)** | EWMA + MAD | 0.8462 | 1.0000 | 0.9167 | 0.0290 | 1.0000 |
| **CDN Cache Stampede (160 pts)** | Isolation Forest | 1.0000 | 1.0000 | 1.0000 | 0.0000 | 1.0000 |

---

## Local Development & Verification

### Backend Setup & Tests
```bash
python -m pip install -r requirements.txt
pytest -v
uvicorn backend.app:app --reload --port 8002
```

### Frontend Workbench
```bash
cd frontend
npm install
npm run dev       # Vite dev server on http://localhost:5173 (proxies /api -> :8002)
npm run build     # Production build -> frontend/dist
```

### Docker Compose (FastAPI + PostgreSQL 16)
```bash
docker compose up --build
```

### Vercel Deployment
[vercel.json](vercel.json) routes `/api/(.*)` to the Python serverless entrypoint [api/index.py](api/index.py) (which automatically uses `/tmp/streamlens.db` in serverless environments) and serves the Vite static build from `frontend/dist`.
