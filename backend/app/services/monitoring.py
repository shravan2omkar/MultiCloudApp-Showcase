"""In-app monitoring intelligence, historical aggregation and incident detection.

Every number is computed from measured application telemetry stored in the
application database or from the in-process metrics registry. External systems
that are not connected (synthetic uptime, platform logs, alert routing) are
reported explicitly as NOT CONFIGURED or UNAVAILABLE instead of guessed.

Incident detection uses deterministic, reviewable thresholds. Detected
incidents are evidence-backed measurements, not AI hypotheses, and no alert
messages are sent because no alert transport is wired to this monitoring.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..models import (
    AuditLog,
    DeploymentEvent,
    ExceptionEvent,
    Incident,
    ProductEvent,
    RequestMetricBucket,
    SystemMetricBucket,
    UserSession,
    utcnow,
)
from ..observability import sentry_status
from .email import email_status
from .telemetry import latency_summary

WINDOW_OPTIONS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "6h": timedelta(hours=6),
    "24h": timedelta(days=1),
    "7d": timedelta(days=7),
}

DETECTION_WINDOW_MINUTES = 15
BASELINE_WINDOW_MINUTES = 45
LATENCY_WARN_MS = 1000.0
LATENCY_CRIT_MS = 2500.0
MIN_REQUESTS_FOR_LATENCY = 5


def _as_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _as_utc(value).isoformat()


def _age_seconds(value: datetime | None, now: datetime) -> int | None:
    stamp = _as_utc(value)
    if stamp is None:
        return None
    return max(0, int((now - stamp).total_seconds()))


def _freshness(last_collected: datetime | None, now: datetime, *, stale_after_seconds: int = 120) -> dict[str, Any]:
    age = _age_seconds(last_collected, now)
    return {
        "as_of": _iso(now),
        "last_collected_at": _iso(last_collected),
        "age_seconds": age,
        "stale": bool(age is None or age > stale_after_seconds),
    }


def _coverage_item(
    *,
    item_id: str,
    label: str,
    status: str,
    detail: str,
    source: str,
    last_collected: datetime | None,
    now: datetime,
    stale_after_seconds: int = 300,
) -> dict[str, Any]:
    return {
        "id": item_id,
        "label": label,
        "status": status,
        "data_basis": status.lower(),
        "detail": detail,
        "source": source,
        "freshness": _freshness(last_collected, now, stale_after_seconds=stale_after_seconds),
    }


def _buckets_in_range(db: Session, start: datetime, end: datetime) -> list[RequestMetricBucket]:
    return list(
        db.scalars(
            select(RequestMetricBucket)
            .where(RequestMetricBucket.bucket_start >= start, RequestMetricBucket.bucket_start <= end)
            .order_by(RequestMetricBucket.bucket_start.asc())
        ).all()
    )


def _sum_buckets(rows: list[RequestMetricBucket]) -> dict[str, Any]:
    requests = sum(int(row.requests or 0) for row in rows)
    s2xx = sum(int(row.s2xx or 0) for row in rows)
    s3xx = sum(int(row.s3xx or 0) for row in rows)
    s4xx = sum(int(row.s4xx or 0) for row in rows)
    s5xx = sum(int(row.s5xx or 0) for row in rows)
    return {
        "requests": requests,
        "2xx": s2xx,
        "3xx": s3xx,
        "4xx": s4xx,
        "5xx": s5xx,
        "server_error_rate_percent": round((s5xx / requests) * 100, 2) if requests else None,
        "client_error_rate_percent": round((s4xx / requests) * 100, 2) if requests else None,
        "latency": latency_summary(rows),
    }


def _route_rollup(rows: list[RequestMetricBucket]) -> list[dict[str, Any]]:
    by_route: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row.route, row.method)
        bucket = by_route.setdefault(
            key,
            {
                "route": row.route,
                "method": row.method,
                "requests": 0,
                "s2xx": 0,
                "s3xx": 0,
                "s4xx": 0,
                "s5xx": 0,
                "actual_duration_sum_ms": 0.0,
                "actual_duration_max_ms": 0.0,
                "sample_latency": [],
            },
        )
        bucket["requests"] += int(row.requests or 0)
        bucket["s2xx"] += int(row.s2xx or 0)
        bucket["s3xx"] += int(row.s3xx or 0)
        bucket["s4xx"] += int(row.s4xx or 0)
        bucket["s5xx"] += int(row.s5xx or 0)
    # Compute avg/max directly from bucket duration fields.
    result: list[dict[str, Any]] = []
    for (route, method), bucket in by_route.items():
        matching = [row for row in rows if row.route == route and row.method == method]
        duration_sum = sum(float(row.duration_sum_ms or 0.0) for row in matching)
        duration_max = max((float(row.duration_max_ms or 0.0) for row in matching), default=0.0)
        requests = bucket["requests"]
        result.append(
            {
                "route": route,
                "method": method,
                "requests": requests,
                "s2xx": bucket["s2xx"],
                "s3xx": bucket["s3xx"],
                "s4xx": bucket["s4xx"],
                "s5xx": bucket["s5xx"],
                "error_rate_percent": round((bucket["s5xx"] / requests) * 100, 2) if requests else 0.0,
                "avg_ms": round(duration_sum / requests, 2) if requests else 0.0,
                "max_ms": round(duration_max, 2),
            }
        )
    result.sort(key=lambda item: (-item["s5xx"], -item["requests"], item["route"]))
    return result


def _history_points(rows: list[RequestMetricBucket]) -> list[dict[str, Any]]:
    by_minute: dict[datetime, dict[str, Any]] = {}
    for row in rows:
        minute = _as_utc(row.bucket_start)
        if minute is None:
            continue
        bucket = by_minute.setdefault(
            minute,
            {"bucket_start": minute, "requests": 0, "s4xx": 0, "s5xx": 0, "duration_sum_ms": 0.0, "max_ms": 0.0},
        )
        bucket["requests"] += int(row.requests or 0)
        bucket["s4xx"] += int(row.s4xx or 0)
        bucket["s5xx"] += int(row.s5xx or 0)
        bucket["duration_sum_ms"] += float(row.duration_sum_ms or 0.0)
        bucket["max_ms"] = max(bucket["max_ms"], float(row.duration_max_ms or 0.0))
    points = []
    for minute in sorted(by_minute):
        bucket = by_minute[minute]
        count = bucket["requests"]
        points.append(
            {
                "bucket_start": minute.isoformat(),
                "requests": count,
                "s4xx": bucket["s4xx"],
                "s5xx": bucket["s5xx"],
                "server_error_rate_percent": round((bucket["s5xx"] / count) * 100, 2) if count else 0.0,
                "avg_ms": round(bucket["duration_sum_ms"] / count, 2) if count else 0.0,
                "max_ms": round(bucket["max_ms"], 2),
            }
        )
    return points


def _incident_dict(row: Incident) -> dict[str, Any]:
    evidence = row.evidence or {}
    return {
        "id": row.id,
        "kind": row.kind,
        "severity": row.severity,
        "status": row.status,
        "title": row.title,
        "summary": row.summary,
        "route": row.route,
        "detected_by": row.detected_by,
        "evidence": evidence,
        "evidence_type": evidence.get("evidence_type", "measured_telemetry"),
        "ai_hypothesis": False,
        "recommended_remediation": evidence.get("recommendation"),
        "opened_at": _iso(row.opened_at),
        "last_seen_at": _iso(row.last_seen_at),
        "resolved_at": _iso(row.resolved_at),
        "recovery_verified": bool(row.recovery_verified),
    }


def evaluate_and_persist_incidents(
    db: Session,
    *,
    settings: Any,
    telemetry: Any,
    now: datetime | None = None,
) -> list[Incident]:
    """Detect incidents from recent measurements and update incident history."""

    current = _as_utc(now or utcnow()) or utcnow()
    recent_start = current - timedelta(minutes=DETECTION_WINDOW_MINUTES)
    baseline_start = recent_start - timedelta(minutes=BASELINE_WINDOW_MINUTES)

    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db.rollback()
        db_ok = False

    if not db_ok:
        # The database is unavailable, so writes would fail too. Readiness
        # reporting already exposes this; do not attempt to persist here.
        return []

    rows = list(
        db.scalars(
            select(RequestMetricBucket)
            .where(RequestMetricBucket.bucket_start >= baseline_start, RequestMetricBucket.bucket_start <= current)
            .order_by(RequestMetricBucket.bucket_start.asc())
        ).all()
    )
    recent_rows = [row for row in rows if _as_utc(row.bucket_start) >= recent_start]
    baseline_rows = [row for row in rows if _as_utc(row.bucket_start) < recent_start]

    recent = _sum_buckets(recent_rows)
    baseline = _sum_buckets(baseline_rows)
    exceptions = int(
        db.scalar(
            select(func.count())
            .select_from(ExceptionEvent)
            .where(ExceptionEvent.created_at >= recent_start, ExceptionEvent.created_at <= current)
        )
        or 0
    )
    exception_rows = list(
        db.scalars(
            select(ExceptionEvent)
            .where(ExceptionEvent.created_at >= recent_start, ExceptionEvent.created_at <= current)
            .order_by(ExceptionEvent.created_at.desc())
            .limit(20)
        ).all()
    )

    signals: dict[str, dict[str, Any]] = {}

    # 1. HTTP 5xx failures / error-rate increase
    requests = recent["requests"]
    s5xx = recent["5xx"]
    error_rate = recent["server_error_rate_percent"] or 0.0
    baseline_rate = baseline["server_error_rate_percent"]
    if s5xx >= 3 or (requests >= 10 and error_rate >= 5.0) or (s5xx >= 1 and requests < 10 and s5xx >= 2):
        routes_with_errors = [
            {"route": row["route"], "method": row["method"], "s5xx": row["s5xx"], "requests": row["requests"]}
            for row in _route_rollup(recent_rows)
            if row["s5xx"] > 0
        ]
        severity = "critical" if (error_rate >= 25.0 or s5xx >= 20) else "warning"
        trend = ""
        if baseline_rate is not None:
            trend = f" Previous {BASELINE_WINDOW_MINUTES}m baseline error rate: {baseline_rate}%."
        signals["http_5xx"] = {
            "severity": severity,
            "title": f"HTTP 5xx failures detected ({s5xx} in {DETECTION_WINDOW_MINUTES}m)",
            "summary": (
                f"{s5xx} of {requests} measured HTTP requests returned 5xx in the last "
                f"{DETECTION_WINDOW_MINUTES} minutes ({error_rate}%).{trend}"
            ),
            "route": routes_with_errors[0]["route"] if routes_with_errors else None,
            "evidence": {
                "evidence_type": "measured_telemetry",
                "window_minutes": DETECTION_WINDOW_MINUTES,
                "requests": requests,
                "s5xx": s5xx,
                "server_error_rate_percent": error_rate,
                "baseline_error_rate_percent": baseline_rate,
                "affected_routes": routes_with_errors[:10],
                "recommendation": (
                    "Inspect structured request logs for the affected routes using their request_id values, "
                    "reproduce the failing API call, and check /api/ready for database/schema health. If the "
                    "onset matches a recent deployment listed in deployment history, roll back that release."
                ),
            },
        }

    # 2. Latency degradation
    latency = recent["latency"]
    p95 = latency.get("p95")
    if isinstance(p95, (int, float)) and requests >= 1:
        degraded = (requests >= MIN_REQUESTS_FOR_LATENCY and p95 >= LATENCY_WARN_MS) or p95 >= LATENCY_CRIT_MS
        if degraded:
            baseline_p95 = baseline["latency"].get("p95")
            severity = "critical" if p95 >= LATENCY_CRIT_MS else "warning"
            signals["latency_degradation"] = {
                "severity": severity,
                "title": f"API latency degradation (p95 {p95} ms)",
                "summary": (
                    f"Measured p95 latency was {p95} ms over {requests} requests in the last "
                    f"{DETECTION_WINDOW_MINUTES} minutes (p50 {latency.get('p50')} ms, max {latency.get('max')} ms)."
                    + (f" Previous baseline p95 was {baseline_p95} ms." if baseline_p95 is not None else "")
                ),
                "route": None,
                "evidence": {
                    "evidence_type": "measured_telemetry",
                    "window_minutes": DETECTION_WINDOW_MINUTES,
                    "requests": requests,
                    "latency_ms": latency,
                    "baseline_latency_ms": baseline["latency"],
                    "percentiles_approximate": True,
                    "recommendation": (
                        "Compare the latency rise with database probe latency, recent deployments and external "
                        "provider call durations. Check slow routes in the route table, then re-measure p95 over "
                        "a fresh window before marking recovery."
                    ),
                },
            }

    # 3. Unhandled exceptions
    if exceptions >= 1:
        error_types = sorted({row.error_type for row in exception_rows})[:10]
        routes = sorted({row.route for row in exception_rows if row.route})[:10]
        signals["unhandled_exceptions"] = {
            "severity": "critical" if exceptions >= 10 else "warning",
            "title": f"Unhandled exceptions recorded ({exceptions})",
            "summary": (
                f"{exceptions} unhandled application exception(s) were recorded in the last "
                f"{DETECTION_WINDOW_MINUTES} minutes. Error types: {', '.join(error_types) or 'unknown'}."
            ),
            "route": routes[0] if routes else None,
            "evidence": {
                "evidence_type": "measured_telemetry",
                "window_minutes": DETECTION_WINDOW_MINUTES,
                "exception_count": exceptions,
                "error_types": error_types,
                "routes": routes,
                "request_ids": [row.request_id for row in exception_rows if row.request_id][:10],
                "recommendation": (
                    "Use the request_id values to find the matching structured server log entries (or Sentry "
                    "events if configured), reproduce the failing route, add a regression test and re-check "
                    "that no new exception metadata appears after the fix."
                ),
            },
        }

    # 4. Database availability from latest system probe
    last_system = None
    if telemetry is not None and hasattr(telemetry, "last_system"):
        last_system = telemetry.last_system()
    if isinstance(last_system, dict) and last_system.get("database_ok") is False:
        sampled_at = last_system.get("sampled_at")
        try:
            sample_age = (current - datetime.fromisoformat(sampled_at)).total_seconds()
        except Exception:  # noqa: BLE001
            sample_age = None
        if sample_age is None or sample_age <= 300:
            signals["database_unavailable"] = {
                "severity": "critical",
                "title": "Database connectivity probe failed",
                "summary": "The latest in-app database probe could not execute SELECT 1.",
                "route": None,
                "evidence": {
                    "evidence_type": "measured_telemetry",
                    "database_error": last_system.get("database_error"),
                    "sampled_at": sampled_at,
                    "recommendation": (
                        "Check DATABASE_URL, database service status and connection pool limits, then verify "
                        "/api/ready returns ready:true and database:ok before resolving."
                    ),
                },
            }

    open_rows = list(db.scalars(select(Incident).where(Incident.status == "open")).all())
    by_kind = {row.kind: row for row in open_rows}
    for kind, signal in signals.items():
        existing = by_kind.get(kind)
        if existing is not None:
            existing.severity = signal["severity"]
            existing.title = signal["title"][:200]
            existing.summary = signal["summary"][:1000]
            existing.route = signal.get("route")
            existing.last_seen_at = current
            existing.evidence = signal["evidence"]
            existing.updated_at = current
        else:
            db.add(
                Incident(
                    kind=kind,
                    severity=signal["severity"],
                    status="open",
                    title=signal["title"][:200],
                    summary=signal["summary"][:1000],
                    route=signal.get("route"),
                    detected_by="in_app_monitoring",
                    evidence=signal["evidence"],
                    opened_at=current,
                    last_seen_at=current,
                )
            )
    for row in open_rows:
        if row.kind not in signals:
            evidence = dict(row.evidence or {})
            evidence["recovery"] = {
                "verified_at": current.isoformat(),
                "basis": (
                    f"No matching signal in the recent {DETECTION_WINDOW_MINUTES} minute measurement window "
                    "and the live database probe succeeded during this evaluation."
                ),
                "window_minutes": DETECTION_WINDOW_MINUTES,
            }
            row.status = "resolved"
            row.resolved_at = current
            row.recovery_verified = True
            row.evidence = evidence
            row.updated_at = current
    db.flush()
    return list(
        db.scalars(select(Incident).order_by(Incident.opened_at.desc()).limit(50)).all()
    )


def build_monitoring_overview(
    db: Session,
    *,
    settings: Any,
    registry: Any,
    telemetry: Any,
    window: str = "1h",
    now: datetime | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    current = _as_utc(now or utcnow()) or utcnow()
    if window not in WINDOW_OPTIONS:
        window = "1h"
    window_start = current - WINDOW_OPTIONS[window]

    # Persist buffered measurements and take a fresh system sample before reading.
    # ``persist=False`` keeps the read-only agent tool free of database writes.
    if telemetry is not None:
        if persist:
            telemetry.flush()
            sample = telemetry.ensure_fresh_system_sample(max_age_seconds=15)
            evaluate_and_persist_incidents(db, settings=settings, telemetry=telemetry, now=current)
        else:
            sample = telemetry.last_system()
    else:
        sample = None

    # Live readiness check is separate from the system sample.
    readiness_ok = True
    readiness_error: str | None = None
    readiness_latency_ms: float | None = None
    try:
        probe_started = time.perf_counter()
        db.execute(text("SELECT 1"))
        readiness_latency_ms = round((time.perf_counter() - probe_started) * 1000, 2)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        readiness_ok = False
        readiness_error = type(exc).__name__
    if not readiness_ok:
        sample = sample or {}
        sample = {**sample, "database_ok": False}

    try:
        window_rows = _buckets_in_range(db, window_start, current)
    except Exception:  # noqa: BLE001
        db.rollback()
        window_rows = []
    summary_counts = _sum_buckets(window_rows)
    routes = _route_rollup(window_rows)
    points = _history_points(window_rows)

    # Newest persisted bucket and overall retained count (freshness evidence).
    persisted_count = 0
    last_system_row = None
    last_metric_bucket = None
    try:
        persisted_count = int(
            db.scalar(select(func.count()).select_from(RequestMetricBucket)) or 0
        )
        last_system_row = db.scalar(
            select(SystemMetricBucket).order_by(SystemMetricBucket.bucket_start.desc()).limit(1)
        )
        last_metric_bucket = db.scalar(
            select(RequestMetricBucket).order_by(RequestMetricBucket.bucket_start.desc()).limit(1)
        )
    except Exception:  # noqa: BLE001
        # Database unavailable: monitoring must still render with UNAVAILABLE labels.
        db.rollback()
        persisted_count = 0
        last_system_row = None
        last_metric_bucket = None
    last_collected_request = _as_utc(last_metric_bucket.bucket_start) if last_metric_bucket else None
    last_sampled_at = (
        datetime.fromisoformat(sample["sampled_at"])
        if isinstance(sample, dict) and sample.get("sampled_at")
        else (_as_utc(last_system_row.created_at) if last_system_row else None)
    )
    sample_dict = dict(sample) if isinstance(sample, dict) else {}
    database_ok = (
        (bool(sample_dict.get("database_ok")) and readiness_ok)
        if "database_ok" in sample_dict
        else readiness_ok
    )
    database_latency = sample_dict.get("database_latency_ms") if database_ok else None
    if database_ok and database_latency is None:
        database_latency = readiness_latency_ms
    active_sessions = sample_dict.get("active_sessions")
    if active_sessions is None:
        try:
            active_sessions = int(
                db.scalar(
                    select(func.count())
                    .select_from(UserSession)
                    .where(
                        UserSession.revoked_at.is_(None),
                        UserSession.expires_at > current,
                    )
                )
                or 0
            )
        except Exception:  # noqa: BLE001
            db.rollback()
            active_sessions = None

    process_snapshot = registry.snapshot() if registry is not None else {}
    live_latency = process_snapshot.get("latency_ms") or {}
    live_requests = int(process_snapshot.get("requests_total") or 0)
    historical_latency = summary_counts["latency"]

    # ------------------------------------------------------------ errors
    try:
        exception_rows = list(
            db.scalars(
                select(ExceptionEvent)
                .where(ExceptionEvent.created_at >= window_start, ExceptionEvent.created_at <= current)
                .order_by(ExceptionEvent.created_at.desc())
                .limit(25)
            ).all()
        )
    except Exception:  # noqa: BLE001
        db.rollback()
        exception_rows = []

    # ------------------------------------------------------------ auth activity
    def _audit_count(action: str, outcome: str) -> int:
        try:
            return int(
                db.scalar(
                    select(func.count())
                    .select_from(AuditLog)
                    .where(
                        AuditLog.action == action,
                        AuditLog.outcome == outcome,
                        AuditLog.created_at >= window_start,
                        AuditLog.created_at <= current,
                    )
                )
                or 0
            )
        except Exception:  # noqa: BLE001
            db.rollback()
            return 0

    auth_counts = {
        "login_success": _audit_count("auth.login", "success"),
        "login_failure": _audit_count("auth.login", "failure"),
        "registrations": _audit_count("auth.register", "success"),
        "registration_rejections": _audit_count("auth.register", "failure"),
        "password_resets": _audit_count("auth.password_reset", "success"),
        "password_reset_requests": _audit_count("auth.password_reset_requested", "success"),
        "email_verified": _audit_count("auth.email_verified", "success"),
        "logout": _audit_count("auth.logout", "success"),
    }

    # ------------------------------------------------------------ product analytics
    try:
        event_rows = list(
            db.execute(
                select(ProductEvent.event, ProductEvent.category, func.count())
                .where(ProductEvent.created_at >= window_start, ProductEvent.created_at <= current)
                .group_by(ProductEvent.event, ProductEvent.category)
                .order_by(func.count().desc())
            ).all()
        )
        total_events_window = int(
            db.scalar(
                select(func.count())
                .select_from(ProductEvent)
                .where(ProductEvent.created_at >= window_start, ProductEvent.created_at <= current)
            )
            or 0
        )
        total_events_all = int(db.scalar(select(func.count()).select_from(ProductEvent)) or 0)
    except Exception:  # noqa: BLE001
        db.rollback()
        event_rows = []
        total_events_window = 0
        total_events_all = 0

    # ------------------------------------------------------------ deployments
    try:
        deployment_rows = list(
            db.scalars(select(DeploymentEvent).order_by(DeploymentEvent.started_at.desc()).limit(20)).all()
        )
    except Exception:  # noqa: BLE001
        db.rollback()
        deployment_rows = []

    # ------------------------------------------------------------ incidents
    try:
        incident_rows = list(db.scalars(select(Incident).order_by(Incident.opened_at.desc()).limit(50)).all())
    except Exception:  # noqa: BLE001
        db.rollback()
        incident_rows = []
    open_incidents = [_incident_dict(row) for row in incident_rows if row.status == "open"]
    resolved_incidents = [_incident_dict(row) for row in incident_rows if row.status != "open"][:20]

    # ------------------------------------------------------------ coverage
    sentry = sentry_status()
    delivery = email_status(settings)
    pending = telemetry.state() if telemetry is not None and hasattr(telemetry, "state") else {}
    worker_running = bool(pending.get("background_worker"))
    metrics_persistence_enabled = bool(getattr(settings, "metrics_persistence_enabled", True))

    coverage: list[dict[str, Any]] = [
        _coverage_item(
            item_id="http_request_metrics",
            label="HTTP request counts and status classes",
            status="LIVE" if (persisted_count > 0 or live_requests > 0) else "UNVERIFIED",
            detail=(
                f"{summary_counts['requests']} persisted request(s) in window; {live_requests} in current process. "
                "Probe routes are excluded."
            ),
            source="In-process registry + persisted request_metric_buckets",
            last_collected=last_collected_request or (current if live_requests else None),
            now=current,
            stale_after_seconds=300,
        ),
        _coverage_item(
            item_id="api_latency",
            label="API latency p50/p95/p99",
            status="LIVE" if (summary_counts["latency"]["count"] > 0 or live_latency.get("count")) else "UNVERIFIED",
            detail=(
                "Current process percentiles are exact over bounded raw samples; persisted historical percentiles "
                "are approximate histogram interpolation and are labelled accordingly."
            ),
            source="In-process registry + persisted histogram buckets",
            last_collected=last_collected_request,
            now=current,
            stale_after_seconds=300,
        ),
        _coverage_item(
            item_id="error_rates",
            label="4xx/5xx error rates",
            status="LIVE" if persisted_count > 0 or live_requests > 0 else "UNVERIFIED",
            detail=(
                f"{summary_counts['5xx']} server error(s) in window; persisted 5xx rate "
                f"{summary_counts['server_error_rate_percent']}%."
            ),
            source="Persisted status-class counters",
            last_collected=last_collected_request,
            now=current,
        ),
        _coverage_item(
            item_id="unhandled_exceptions",
            label="Unhandled exception metadata",
            status="LIVE" if metrics_persistence_enabled else "UNAVAILABLE",
            detail=(
                f"{len(exception_rows)} exception metadata row(s) in window. Only exception type, route, "
                "method, status and request_id are stored - never messages or bodies."
            ),
            source="Application exception handler + exception_events table",
            last_collected=_as_utc(exception_rows[0].created_at) if exception_rows else last_sampled_at,
            now=current,
        ),
        _coverage_item(
            item_id="database_connectivity_latency",
            label="Database connectivity and probe latency",
            status="LIVE" if database_ok else "UNAVAILABLE",
            detail=(
                f"SELECT 1 succeeded; probe latency {database_latency} ms."
                if database_ok and database_latency is not None
                else "SELECT 1 succeeded; latency unavailable in this sample."
                if database_ok
                else f"Database probe failed ({readiness_error or sample_dict.get('database_error') or 'unknown'})."
            ),
            source="Application database probe (SELECT 1)",
            last_collected=last_sampled_at,
            now=current,
            stale_after_seconds=120,
        ),
        _coverage_item(
            item_id="process_resources",
            label="Process CPU / memory / load",
            status=(
                "LIVE"
                if (sample_dict.get("process_cpu_percent") is not None or sample_dict.get("process_rss_mb") is not None)
                else "UNAVAILABLE"
            ),
            detail=(
                "CPU is measured from process time deltas; memory is resident set size where the OS exposes it. "
                "Host-level metrics are not visible inside the container."
            ),
            source="Process sampling in telemetry background worker",
            last_collected=last_sampled_at,
            now=current,
            stale_after_seconds=120,
        ),
        _coverage_item(
            item_id="auth_activity",
            label="Authentication activity counts",
            status="LIVE",
            detail=(
                f"{auth_counts['login_success']} successful and {auth_counts['login_failure']} failed sign-in(s) in "
                f"window; {auth_counts['registrations']} registration(s). Aggregate counts only."
            ),
            source="Tenant audit logs aggregated without identifiers",
            last_collected=current,
            now=current,
        ),
        _coverage_item(
            item_id="active_sessions",
            label="Active sessions",
            status="LIVE" if active_sessions is not None else "UNAVAILABLE",
            detail=(
                f"{active_sessions} non-revoked, unexpired session(s) at last sample."
                if active_sessions is not None
                else "Could not read the session table."
            ),
            source="user_sessions aggregate count",
            last_collected=last_sampled_at,
            now=current,
        ),
        _coverage_item(
            item_id="historical_metrics_persistence",
            label="Historical metrics persistence",
            status=(
                "LIVE"
                if (metrics_persistence_enabled and (persisted_count > 0 or sample_dict.get("persisted")))
                else "UNVERIFIED"
                if metrics_persistence_enabled
                else "UNAVAILABLE"
            ),
            detail=(
                f"{persisted_count} persisted request bucket(s); retention "
                f"{getattr(settings, 'metrics_retention_days', 8)} day(s). Archived history is bounded by retention."
                if metrics_persistence_enabled
                else "METRICS_PERSISTENCE_ENABLED=false; only current-process metrics are available."
            ),
            source="request_metric_buckets + system_metric_buckets",
            last_collected=last_sampled_at,
            now=current,
        ),
        _coverage_item(
            item_id="background_jobs",
            label="Background telemetry / detection worker",
            status="LIVE" if worker_running else "UNVERIFIED",
            detail=(
                "In-process daemon thread flushes metrics, samples system health and evaluates incidents."
                if worker_running
                else "Background worker is not running in this process (disabled or test mode); flush and detection run on demand."
            ),
            source="TelemetryService scheduler",
            last_collected=_as_utc(pending.get("last_flush_at")) if pending.get("last_flush_at") else None,
            now=current,
        ),
        _coverage_item(
            item_id="deployments",
            label="Deployment / process-start history",
            status="LIVE" if deployment_rows else "UNVERIFIED",
            detail=(
                f"{len(deployment_rows)} observed process-start event(s). Release metadata comes from APP_RELEASE or "
                "RENDER_GIT_COMMIT; a process start is not proof of a successful deployment."
            ),
            source="deployment_events table",
            last_collected=_as_utc(deployment_rows[0].started_at) if deployment_rows else None,
            now=current,
        ),
        _coverage_item(
            item_id="incident_detection",
            label="Incident detection and recovery verification",
            status="LIVE",
            detail=(
                f"{len(open_incidents)} open and {len(resolved_incidents)} resolved incident(s) stored. Deterministic "
                "thresholds evaluate 15 minute windows; recovery is verified only after a clean window."
            ),
            source="App in-app monitoring (not AI hypothesis, not external alerting)",
            last_collected=current,
            now=current,
        ),
        _coverage_item(
            item_id="product_analytics",
            label="Privacy-conscious product analytics",
            status="LIVE" if metrics_persistence_enabled else "UNAVAILABLE",
            detail=(
                f"{total_events_window} event(s) in window, {total_events_all} retained. No emails, IP addresses, "
                "user IDs, fingerprints or advertising identifiers are stored in product events."
            ),
            source="product_events aggregate table",
            last_collected=current,
            now=current,
        ),
        _coverage_item(
            item_id="sentry_error_reporting",
            label="Sentry error reporting",
            status="LIVE" if sentry.get("configured") else "NOT CONFIGURED",
            detail=(
                "Optional external error aggregation is configured."
                if sentry.get("configured")
                else f"Not configured ({sentry.get('reason', 'not_configured')}). Errors are stored in-app only."
            ),
            source="SENTRY_DSN configuration flag",
            last_collected=current if sentry.get("configured") else None,
            now=current,
        ),
        _coverage_item(
            item_id="log_drain",
            label="External log drain",
            status=(
                "LIVE"
                if getattr(settings, "log_drain_url", "") and getattr(settings, "log_drain_token", "")
                else "NOT CONFIGURED"
            ),
            detail=(
                "Structured JSON logs are forwarded to the configured drain."
                if getattr(settings, "log_drain_url", "") and getattr(settings, "log_drain_token", "")
                else "No external log drain configured. Logs remain in the hosting platform's log viewer."
            ),
            source="LOG_DRAIN_URL / LOG_DRAIN_TOKEN presence",
            last_collected=current,
            now=current,
        ),
        _coverage_item(
            item_id="email_delivery",
            label="Email delivery (verification / password reset)",
            status="LIVE" if delivery["configured"] else "NOT CONFIGURED",
            detail=delivery["note"],
            source="RESEND_API_KEY or SMTP_HOST configuration presence",
            last_collected=current if delivery["configured"] else None,
            now=current,
        ),
        _coverage_item(
            item_id="alert_notifications",
            label="Alert notifications (email/SMS/pager)",
            status="NOT CONFIGURED",
            detail=(
                "Incidents are recorded and shown in-app only. No alert transport or on-call paging is implemented, "
                "so no alert messages are sent."
            ),
            source="No alert routing integration in this application",
            last_collected=None,
            now=current,
        ),
        _coverage_item(
            item_id="external_uptime_checks",
            label="External uptime / synthetic monitoring",
            status="NOT CONFIGURED",
            detail=(
                "No external checker is configured. Render free web services sleep when idle, and this app cannot "
                "observe or alert while its own process is asleep; do not treat this dashboard as 24/7 monitoring."
            ),
            source="No external uptime provider connected",
            last_collected=None,
            now=current,
        ),
        _coverage_item(
            item_id="platform_infrastructure_metrics",
            label="Render platform logs / host metrics",
            status="UNAVAILABLE",
            detail=(
                "No Render API integration is connected, so platform logs, restarts, instance health and host CPU/memory "
                "are not visible in this application."
            ),
            source="No Render API credentials configured",
            last_collected=None,
            now=current,
        ),
        _coverage_item(
            item_id="cloud_provider_health",
            label="Cloud provider health monitoring",
            status="NOT CONFIGURED",
            detail=(
                "No background cloud provider polling exists. Provider inventory is synced only when a signed-in user "
                "triggers a refresh; cloud-side incidents are not monitored."
            ),
            source="No cloud health polling integration",
            last_collected=None,
            now=current,
        ),
    ]

    coverage_counts: dict[str, int] = {}
    for item in coverage:
        key = item["status"].lower().replace(" ", "_")
        coverage_counts[key] = coverage_counts.get(key, 0) + 1

    return {
        "generated_at": _iso(current),
        "window": window,
        "window_start": _iso(window_start),
        "window_seconds": int(WINDOW_OPTIONS[window].total_seconds()),
        "available_windows": list(WINDOW_OPTIONS.keys()),
        "labels": {
            "live": "Measured from this process or persisted application telemetry.",
            "demo": "Simulated demo records only.",
            "unavailable": "Measurement could not be obtained or no integration exists.",
            "not_configured": "Code path exists or is intentionally absent, but not configured/connected.",
            "unverified": "Pipeline exists but has not yet produced enough evidence to verify it.",
        },
        "summary": {
            "requests": summary_counts["requests"],
            "status_classes": {
                "2xx": summary_counts["2xx"],
                "3xx": summary_counts["3xx"],
                "4xx": summary_counts["4xx"],
                "5xx": summary_counts["5xx"],
            },
            "server_error_rate_percent": summary_counts["server_error_rate_percent"],
            "client_error_rate_percent": summary_counts["client_error_rate_percent"],
            "open_incidents": len(open_incidents),
            "resolved_incidents": len(resolved_incidents),
            "coverage_counts": coverage_counts,
            "data_scope": "Persisted aggregate history from the application database plus current-process live metrics",
        },
        "latency": {
            "historical": historical_latency,
            "historical_note": (
                "Approximate percentiles derived from fixed histogram buckets (<=100, <=250, <=500, <=1000, <=2500 ms); "
                "not exact order statistics."
            ),
            "live_process": {
                **live_latency,
                "approximate": False,
                "note": "Exact percentiles over up to 2000 raw samples in the current worker process.",
            },
        },
        "history": {
            "source": "request_metric_buckets",
            "granularity": "minute",
            "points": points,
            "retention_days": int(getattr(settings, "metrics_retention_days", 8)),
            "persisted_bucket_count": persisted_count,
            "note": (
                "Only real HTTP requests handled by this deployment are counted. Probe routes (/health, /ready, "
                "/api/health, /api/ready) are excluded."
            ),
        },
        "live_process": {
            **process_snapshot,
            "freshness": _freshness(current, current, stale_after_seconds=30),
            "note": "Current worker process only; restarts reset these counters.",
        },
        "errors": {
            "recent_exceptions": [
                {
                    "id": row.id,
                    "request_id": row.request_id,
                    "error_type": row.error_type,
                    "method": row.method,
                    "route": row.route,
                    "status_code": row.status_code,
                    "created_at": _iso(row.created_at),
                }
                for row in exception_rows
            ],
            "routes": routes[:25],
        },
        "database": {
            "status": "ok" if database_ok else "unavailable",
            "ready": bool(readiness_ok),
            "latency_ms": database_latency if database_ok else None,
            "active_sessions": active_sessions,
            "checked_at": _iso(last_sampled_at or current),
            "error_type": None if database_ok else (readiness_error or sample_dict.get("database_error")),
            "note": "Measured with SELECT 1 and session aggregate counts; credentials and SQL text are never exposed.",
        },
        "resources": {
            "process_cpu_percent": sample_dict.get("process_cpu_percent"),
            "process_rss_mb": sample_dict.get("process_rss_mb"),
            "load_avg_1m": sample_dict.get("load_avg_1m"),
            "uptime_seconds": sample_dict.get("uptime_seconds"),
            "sampled_at": sample_dict.get("sampled_at") or _iso(last_sampled_at),
            "host_metrics_available": False,
            "note": "Process-level metrics only where the OS allows; host/container metrics require an external platform integration.",
        },
        "auth": {
            **auth_counts,
            "active_sessions": active_sessions,
            "note": (
                "Aggregate authentication activity only. No emails, IP addresses, passwords, tokens or session "
                "identifiers are exposed by monitoring endpoints."
            ),
        },
        "analytics": {
            "total_events_window": total_events_window,
            "total_events_retained": total_events_all,
            "events": [
                {"event": row[0], "category": row[1], "count": int(row[2])} for row in event_rows
            ],
            "retention_days": int(getattr(settings, "analytics_retention_days", 365)),
            "privacy": (
                "Anonymous aggregate events without PII, IP addresses, device fingerprints, user identifiers or "
                "advertising trackers. Authentication events are recorded as fixed event names only."
            ),
        },
        "deployments": [
            {
                "id": row.id,
                "release": row.release,
                "environment": row.environment,
                "app_version": row.app_version,
                "started_at": _iso(row.started_at),
                "note": row.note,
            }
            for row in deployment_rows
        ],
        "incidents": {
            "open": open_incidents,
            "resolved": resolved_incidents,
            "detection": {
                "engine": "deterministic_thresholds",
                "evidence_type": "measured_telemetry",
                "ai_hypotheses_included": False,
                "window_minutes": DETECTION_WINDOW_MINUTES,
                "baseline_window_minutes": BASELINE_WINDOW_MINUTES,
                "thresholds": {
                    "http_5xx": ">=3 in window, or >=5% rate with >=10 requests, or >=2 in a small sample",
                    "latency_degradation": f"p95 >= {LATENCY_WARN_MS} ms with >= {MIN_REQUESTS_FOR_LATENCY} requests, or p95 >= {LATENCY_CRIT_MS} ms",
                    "unhandled_exceptions": ">=1 recorded unhandled exception",
                    "database_unavailable": "latest SELECT 1 probe failed",
                },
                "note": (
                    "Detected incidents are backed by stored measurements. The AI agent may offer additional "
                    "hypotheses, but those are labelled separately and never inserted as detected incidents."
                ),
            },
            "alerts": {
                "configured": False,
                "status": "NOT CONFIGURED",
                "note": "No email, SMS, webhook or pager alerts are sent. Monitoring updates only appear when this page or API is requested.",
            },
            "recovery_verification": (
                "An open incident is resolved only after a later evaluation finds no matching signal in the "
                f"{DETECTION_WINDOW_MINUTES} minute window and the live database probe succeeds; the resolution evidence is stored."
            ),
        },
        "coverage": coverage,
        "coverage_counts": coverage_counts,
        "evidence_boundaries": [
            "Not a 24/7 monitoring service: Render free services can sleep and no external synthetic checker is configured.",
            "No alert messages are delivered to humans because no alert transport is implemented.",
            "Historical percentiles are approximate histogram interpolation; live process percentiles are exact but reset on restart.",
            "No fabricated cloud cost, external incident, host metric, Render platform log or uptime data is produced.",
            "All measurements are real in-app telemetry; DEMO inventory records are never mixed into operational HTTP metrics.",
        ],
    }
