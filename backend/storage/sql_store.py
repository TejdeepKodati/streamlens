"""SQL storage manager with environment-aware SQLite/Postgres support and read-only SQL explorer."""

from __future__ import annotations

import math
import os
import re
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.models import (
    DetectionPoint,
    IncidentCluster,
    SqlPreset,
    SqlQueryResponse,
    TelemetryEvent,
)

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

ALLOWED_TABLES = frozenset({"telemetry_events", "minute_rollups", "anomaly_incidents"})

FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "REPLACE",
        "TRUNCATE",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "VACUUM",
        "REINDEX",
        "ANALYZE",
        "EXEC",
        "EXECUTE",
        "CALL",
        "GRANT",
        "REVOKE",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "RELEASE",
        "BEGIN",
        "TRANSACTION",
        "LOAD_EXTENSION",
        "COPY",
        "OUTFILE",
        "DUMPFILE",
        "EXPLAIN",
        "MERGE",
        "UPSERT",
        "SET",
        "SHOW",
    }
)

FORBIDDEN_IDENTIFIERS = frozenset(
    {
        "SQLITE_MASTER",
        "SQLITE_SCHEMA",
        "SQLITE_TEMP_MASTER",
        "SQLITE_TEMP_SCHEMA",
        "SQLITE_STAT1",
        "SQLITE_STAT4",
        "PG_CATALOG",
        "PG_SHADOW",
        "PG_ROLES",
        "INFORMATION_SCHEMA",
        "LOAD_EXTENSION",
        "FTS3_TOKENIZER",
        "RANDOMBLOB",
        "ZEROBLOB",
        "WRITEFILE",
        "READFILE",
        "EDIT",
    }
)

PRESET_QUERIES: list[SqlPreset] = [
    SqlPreset(
        id="p95-by-service",
        title="P95 Latency & Anomaly Rate by Service",
        description="Aggregates latency, error rate, and anomaly ratio across monitored microservices.",
        query=(
            "SELECT scenario, service,\n"
            "       COUNT(*) AS total_events,\n"
            "       SUM(is_anomaly) AS anomaly_events,\n"
            "       ROUND(100.0 * SUM(is_anomaly) / COUNT(*), 2) AS anomaly_rate_pct,\n"
            "       ROUND(AVG(latency_ms), 2) AS avg_latency_ms,\n"
            "       ROUND(MAX(latency_ms), 2) AS peak_latency_ms,\n"
            "       ROUND(AVG(error_rate), 3) AS avg_error_pct\n"
            "FROM telemetry_events\n"
            "GROUP BY scenario, service\n"
            "ORDER BY anomaly_events DESC, peak_latency_ms DESC;"
        ),
    ),
    SqlPreset(
        id="bucket-anomaly-rollup",
        title="5-Min Bucket Anomaly Rollup",
        description="Time-bucketed 5-minute rollup showing latency surges and incident density.",
        query=(
            "SELECT scenario,\n"
            "       (bucket_epoch / 300) * 300 AS window_epoch,\n"
            "       MIN(bucket_ts) AS window_start,\n"
            "       SUM(event_count) AS events,\n"
            "       SUM(anomaly_count) AS anomalies,\n"
            "       ROUND(100.0 * SUM(anomaly_count) / MAX(1, SUM(event_count)), 2) AS anomaly_pct,\n"
            "       ROUND(MAX(p95_latency_ms), 2) AS max_p95_ms,\n"
            "       ROUND(AVG(avg_error_rate), 3) AS mean_error_pct\n"
            "FROM minute_rollups\n"
            "GROUP BY scenario, (bucket_epoch / 300)\n"
            "ORDER BY anomalies DESC, window_epoch ASC\n"
            "LIMIT 25;"
        ),
    ),
    SqlPreset(
        id="noisy-hosts",
        title="Top Noisy Hosts & Error Spikes",
        description="Identifies hosts contributing the highest anomaly volume and peak error bursts.",
        query=(
            "SELECT host, service, scenario,\n"
            "       COUNT(*) AS observations,\n"
            "       SUM(is_anomaly) AS anomalies,\n"
            "       ROUND(AVG(anomaly_score), 4) AS mean_score,\n"
            "       ROUND(MAX(latency_ms), 2) AS peak_latency_ms,\n"
            "       ROUND(MAX(error_rate), 2) AS peak_error_pct,\n"
            "       ROUND(MAX(db_lock_wait_ms), 2) AS peak_lock_wait_ms\n"
            "FROM telemetry_events\n"
            "GROUP BY host, service, scenario\n"
            "HAVING SUM(is_anomaly) > 0\n"
            "ORDER BY anomalies DESC, mean_score DESC\n"
            "LIMIT 20;"
        ),
    ),
    SqlPreset(
        id="incident-clusters",
        title="Detected Incident Clusters",
        description="Summarizes clustered root-cause anomaly windows stored by the detection pipeline.",
        query=(
            "SELECT incident_id, scenario, detector, primary_service,\n"
            "       start_ts, end_ts, event_count,\n"
            "       severity_score, severity_label, diagnosis\n"
            "FROM anomaly_incidents\n"
            "ORDER BY severity_score DESC, start_ts ASC;"
        ),
    ),
]


class SqlSafetyError(ValueError):
    """Raised when a user-submitted SQL query violates read-only safety constraints."""


def resolve_db_path() -> Path:
    """Resolve writable SQLite database path across local dev and serverless environments."""
    override = os.environ.get("STREAMLENS_DB_PATH")
    if override:
        target = Path(override)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        tmp_dir = Path("/tmp") if Path("/tmp").exists() else Path(tempfile.gettempdir())
        return tmp_dir / "streamlens.db"

    local_dir = PROJECT_ROOT / "data"
    try:
        local_dir.mkdir(parents=True, exist_ok=True)
        probe = local_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return local_dir / "streamlens.db"
    except OSError:
        tmp_dir = Path("/tmp") if Path("/tmp").exists() else Path(tempfile.gettempdir())
        return tmp_dir / "streamlens.db"


def _strip_comments_and_scan(sql: str) -> str:
    """Strip standard SQL comments while rejecting unclosed literals/comments and mid-query semicolons."""
    out: list[str] = []
    i = 0
    n = len(sql)
    in_single = False
    in_double = False

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        if in_single:
            if ch == "'" and nxt == "'":
                out.append("''")
                i += 2
                continue
            if ch == "'":
                in_single = False
            out.append(" ")  # Mask literal text during keyword scanning
            i += 1
            continue

        if in_double:
            if ch == '"' and nxt == '"':
                i += 2
                continue
            if ch == '"':
                in_double = False
            out.append(ch)
            i += 1
            continue

        if ch == "'":
            in_single = True
            out.append(" ")
            i += 1
            continue

        if ch == '"':
            in_double = True
            out.append(ch)
            i += 1
            continue

        if ch == "-" and nxt == "-":
            while i < n and sql[i] != "\n":
                i += 1
            out.append(" ")
            continue

        if ch == "/" and nxt == "*":
            # Block conditional/block comments entirely to prevent comment-splitting bypasses
            raise SqlSafetyError("Block comments (/* ... */) are not permitted in read-only SQL Explorer.")

        out.append(ch)
        i += 1

    if in_single or in_double:
        raise SqlSafetyError("Unterminated string literal or identifier in SQL query.")

    return "".join(out)


def validate_readonly_sql(query: str) -> str:
    """Strictly validate that SQL is a single read-only SELECT or WITH statement."""
    if not query or not query.strip():
        raise SqlSafetyError("SQL query cannot be empty.")
    if len(query) > 4000:
        raise SqlSafetyError("SQL query exceeds 4000 character safety limit.")

    cleaned_for_scan = _strip_comments_and_scan(query).strip()
    if not cleaned_for_scan:
        raise SqlSafetyError("SQL query contains no executable tokens.")

    # Reject stacked statements: only optional single trailing semicolon is allowed
    stripped_trailing = query.strip()
    if stripped_trailing.endswith(";"):
        stripped_trailing = stripped_trailing[:-1].strip()

    scan_no_trailing = cleaned_for_scan.rstrip(";").strip()
    if ";" in scan_no_trailing:
        raise SqlSafetyError("Multiple or stacked SQL statements (;) are strictly forbidden.")

    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", scan_no_trailing)
    if not tokens:
        raise SqlSafetyError("SQL query must begin with SELECT or WITH.")

    first_kw = tokens[0].upper()
    if first_kw not in ("SELECT", "WITH"):
        raise SqlSafetyError(
            f"Only read-only SELECT or WITH queries are permitted (got '{tokens[0]}')."
        )

    upper_tokens = {tok.upper() for tok in tokens}
    bad_kw = sorted(upper_tokens & FORBIDDEN_KEYWORDS)
    if bad_kw:
        raise SqlSafetyError(
            f"Unsafe SQL operation rejected: {', '.join(bad_kw)} is not allowed."
        )

    bad_ident = sorted(upper_tokens & FORBIDDEN_IDENTIFIERS)
    if bad_ident:
        raise SqlSafetyError(
            f"Access to internal/restricted SQL symbols ({', '.join(bad_ident)}) is forbidden."
        )

    return stripped_trailing


def _sqlite_readonly_authorizer(
    action: int,
    arg1: Optional[str],
    arg2: Optional[str],
    db_name: Optional[str],
    trigger_name: Optional[str],
) -> int:
    """SQLite C-level authorizer defense-in-depth ensuring read-only SELECT access only."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        if arg1 and arg1.lower() in ALLOWED_TABLES:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION:
        if arg2 and arg2.upper() in FORBIDDEN_IDENTIFIERS:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[idx]


class StreamStore:
    """SQL persistence store supporting SQLite (default/serverless) and optional Postgres."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.database_url = os.environ.get("DATABASE_URL", "").strip()
        self._pg_module: Any = None
        if self.database_url.startswith(("postgres://", "postgresql://")) and db_path is None:
            try:
                import psycopg2  # type: ignore[import-not-found]

                self._pg_module = psycopg2
                self.dialect = "postgres"
            except ImportError:
                self.dialect = "sqlite"
        else:
            self.dialect = "sqlite"

        self.db_path = db_path or resolve_db_path()
        self._init_schema()

    def _connect_sqlite(self, readonly: bool = False) -> sqlite3.Connection:
        if readonly and self.db_path.exists():
            uri = f"file:{self.db_path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
            conn.set_authorizer(_sqlite_readonly_authorizer)
            return conn
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        return conn

    def _init_schema(self) -> None:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        if self.dialect == "postgres" and self._pg_module is not None:
            with self._pg_module.connect(self.database_url) as pg_conn:
                with pg_conn.cursor() as cur:
                    cur.execute(schema_sql)
                pg_conn.commit()
            return
        with self._connect_sqlite(readonly=False) as conn:
            conn.executescript(schema_sql)
            conn.commit()

    def has_scenario(self, scenario: str) -> bool:
        with self._connect_sqlite(readonly=False) as conn:
            row = conn.execute(
                "SELECT 1 FROM telemetry_events WHERE scenario = ? LIMIT 1",
                (scenario,),
            ).fetchone()
            return row is not None

    def replace_scenario_data(
        self,
        scenario: str,
        points: list[DetectionPoint],
        incidents: list[IncidentCluster],
        detector: str,
    ) -> None:
        """Persist scored telemetry points, 1-minute rollups, and incident clusters for a scenario."""
        with self._connect_sqlite(readonly=False) as conn:
            conn.execute("DELETE FROM telemetry_events WHERE scenario = ?", (scenario,))
            conn.execute("DELETE FROM minute_rollups WHERE scenario = ?", (scenario,))
            conn.execute("DELETE FROM anomaly_incidents WHERE scenario = ?", (scenario,))

            conn.executemany(
                """
                INSERT INTO telemetry_events (
                    event_id, scenario, ts, epoch_sec, service, host,
                    latency_ms, error_rate, throughput_rps, cpu_pct,
                    db_lock_wait_ms, cache_miss_pct, anomaly_score,
                    is_anomaly, ground_truth_anomaly, detector_used
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        p.event_id,
                        scenario,
                        p.timestamp,
                        p.epoch_sec,
                        p.service,
                        p.host,
                        p.latency_ms,
                        p.error_rate,
                        p.throughput_rps,
                        p.cpu_pct,
                        p.db_lock_wait_ms,
                        p.cache_miss_pct,
                        p.anomaly_score,
                        1 if p.is_anomaly else 0,
                        1 if p.ground_truth_anomaly else 0,
                        detector,
                    )
                    for p in points
                ],
            )

            # Build minute rollups grouped by (60s bucket, service)
            buckets: dict[tuple[int, str], list[DetectionPoint]] = {}
            for p in points:
                b_epoch = (p.epoch_sec // 60) * 60
                buckets.setdefault((b_epoch, p.service), []).append(p)

            rollup_rows = []
            for (b_epoch, service), grp in sorted(buckets.items()):
                b_ts = datetime.fromtimestamp(b_epoch, tz=timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
                latencies = [g.latency_ms for g in grp]
                rollup_rows.append(
                    (
                        f"{scenario}:{b_epoch}:{service}",
                        scenario,
                        b_ts,
                        b_epoch,
                        service,
                        len(grp),
                        sum(1 for g in grp if g.is_anomaly),
                        round(sum(latencies) / len(latencies), 2),
                        round(_p95(latencies), 2),
                        round(max(latencies), 2),
                        round(sum(g.error_rate for g in grp) / len(grp), 3),
                        round(sum(g.throughput_rps for g in grp) / len(grp), 1),
                    )
                )

            conn.executemany(
                """
                INSERT INTO minute_rollups (
                    rollup_id, scenario, bucket_ts, bucket_epoch, service,
                    event_count, anomaly_count, avg_latency_ms, p95_latency_ms,
                    max_latency_ms, avg_error_rate, avg_throughput_rps
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rollup_rows,
            )

            conn.executemany(
                """
                INSERT INTO anomaly_incidents (
                    incident_id, scenario, detector, start_ts, end_ts,
                    event_count, severity_score, severity_label,
                    primary_service, diagnosis
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        inc.cluster_id,
                        inc.scenario,
                        inc.detector,
                        inc.start_timestamp,
                        inc.end_timestamp,
                        inc.event_count,
                        inc.severity_score,
                        inc.severity_label,
                        inc.affected_services[0] if inc.affected_services else "unknown",
                        inc.diagnosis,
                    )
                    for inc in incidents
                ],
            )
            conn.commit()

    def load_scenario_events(self, scenario: str) -> list[TelemetryEvent]:
        with self._connect_sqlite(readonly=False) as conn:
            rows = conn.execute(
                """
                SELECT event_id, scenario, ts, epoch_sec, service, host,
                       latency_ms, error_rate, throughput_rps, cpu_pct,
                       db_lock_wait_ms, cache_miss_pct, ground_truth_anomaly
                FROM telemetry_events
                WHERE scenario = ?
                ORDER BY epoch_sec ASC, event_id ASC
                """,
                (scenario,),
            ).fetchall()

        return [
            TelemetryEvent(
                event_id=r[0],
                scenario=r[1],
                timestamp=r[2],
                epoch_sec=int(r[3]),
                service=r[4],
                host=r[5],
                latency_ms=float(r[6]),
                error_rate=float(r[7]),
                throughput_rps=float(r[8]),
                cpu_pct=float(r[9]),
                db_lock_wait_ms=float(r[10]),
                cache_miss_pct=float(r[11]),
                ground_truth_anomaly=bool(r[12]),
            )
            for r in rows
        ]

    def execute_readonly_sql(self, query: str, max_rows: int = 250) -> SqlQueryResponse:
        """Validate and execute a read-only SQL SELECT query with latency measurement."""
        safe_sql = validate_readonly_sql(query)
        t0 = time.perf_counter()

        conn = self._connect_sqlite(readonly=True)
        try:
            cursor = conn.execute(safe_sql)
            columns = [desc[0] for desc in (cursor.description or [])]
            fetched = cursor.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            rows = [list(r) for r in fetched[:max_rows]]
        except sqlite3.DatabaseError as exc:
            raise SqlSafetyError(f"SQL execution rejected: {exc}") from exc
        finally:
            conn.close()

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return SqlQueryResponse(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            execution_ms=round(elapsed_ms, 2),
            dialect=self.dialect,
            truncated=truncated,
        )
