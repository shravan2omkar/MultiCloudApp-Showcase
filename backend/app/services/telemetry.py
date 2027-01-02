"""Application telemetry persistence, product analytics and system sampling.

All data comes from real measurements made by this process or by the
application database. Nothing here fabricates external uptime, billing or
alerting data. Sensitive request bodies, headers, credentials, cookies and
tokens are never recorded in telemetry.

Historical request metrics are stored as per-minute aggregate buckets with a
fixed latency histogram. Percentiles over persisted history are therefore
explicitly approximate and labelled as such; the live process registry still
computes exact current-process percentiles from bounded raw samples.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

try:  # POSIX only; optional on Windows workstations.
    import resource
except ImportError:  # pragma: no cover - Windows
    resource = None  # type: ignore[assignment]

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ..models import (
    ExceptionEvent,
    ProductEvent,
    RequestMetricBucket,
    SystemMetricBucket,
    UserSession,
    utcnow,
)

logger = logging.getLogger(__name__)

_MAX_BUFFERED_BUCKETS = 5000
_MAX_BUFFERED_EVENTS = 5000


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _minute_floor(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(second=0, microsecond=0)


def record_product_event(
    db: Session,
    event: str,
    *,
    category: str = "usage",
    path: str | None = None,
) -> ProductEvent:
    """Record one privacy-conscious product event in the caller's transaction.

    The event contains only a fixed event name, category and route path - never
    an email address, IP, user id, question text or credential.
    """

    row = ProductEvent(
        event=str(event)[:64],
        category=str(category)[:32],
        path=str(path)[:120] if path else None,
    )
    db.add(row)
    return row


def record_exception_event(
    session_factory,
    *,
    request_id: str | None,
    error_type: str,
    method: str | None,
    route: str | None,
    status_code: int = 500,
) -> bool:
    """Persist exception metadata (never the message or body). Best-effort."""

    db = session_factory()
    try:
        db.add(
            ExceptionEvent(
                request_id=(request_id or "")[:64] or None,
                error_type=(error_type or "Exception")[:120],
                method=(method or "")[:8] or None,
                route=(route or "")[:160] or None,
                status_code=int(status_code),
            )
        )
        db.commit()
        return True
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("Could not persist exception metadata (%s)", type(exc).__name__)
        return False
    finally:
        db.close()


def _read_rss_mb() -> float | None:
    try:
        statm = open("/proc/self/statm", encoding="ascii").read().split()
        if len(statm) >= 2:
            page_size = os.sysconf("SC_PAGE_SIZE")
            return round(int(statm[1]) * page_size / (1024 * 1024), 2)
    except Exception:  # noqa: BLE001
        pass
    try:
        if resource is None:
            return None
        rss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # Linux reports KiB, macOS reports bytes.
        if hasattr(os, "uname") and os.uname().sysname == "Darwin":
            return round(rss / (1024 * 1024), 2)
        return round(rss / 1024, 2)
    except Exception:  # noqa: BLE001
        return None


class TelemetryService:
    """Buffers request aggregates and persists them without touching request flow."""

    def __init__(self, *, session_factory, settings: Any, registry: Any) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.registry = registry
        self.enabled = bool(getattr(settings, "metrics_persistence_enabled", True))
        self._lock = threading.RLock()
        self._flush_lock = threading.Lock()
        self._request_buffer: dict[tuple[datetime, str, str], dict[str, Any]] = {}
        self._event_buffer: list[dict[str, Any]] = []
        self._last_flush_at: datetime | None = None
        self._last_flush_monotonic: float | None = None
        self._last_prune_monotonic = 0.0
        self._last_error: str | None = None
        self._last_system: dict[str, Any] | None = None
        self._cpu_prev: tuple[float, float] | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if not self.enabled or getattr(self.settings, "testing", False):
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name="telemetry-flusher", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        interval = max(5, int(getattr(self.settings, "metrics_flush_interval_seconds", 15)))
        while not self._stop_event.wait(interval):
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Telemetry background tick failed (%s)", type(exc).__name__)

    def tick(self) -> None:
        self.flush()
        self.capture_system_sample()
        try:
            from .monitoring import evaluate_and_persist_incidents

            db = self.session_factory()
            try:
                evaluate_and_persist_incidents(db, settings=self.settings, telemetry=self)
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Incident evaluation failed (%s)", type(exc).__name__)

    # ------------------------------------------------------------ recording
    def record_request(
        self,
        *,
        method: str,
        route: str,
        status: int,
        duration_ms: float,
        now: datetime | None = None,
    ) -> None:
        if not self.enabled:
            return
        stamp = _minute_floor(now or utcnow())
        route_key = (route or "unmatched")[:160]
        method_key = (method or "GET").upper()[:8]
        duration = max(0.0, float(duration_ms))
        key = (stamp, route_key, method_key)
        with self._lock:
            bucket = self._request_buffer.get(key)
            if bucket is None:
                if len(self._request_buffer) >= _MAX_BUFFERED_BUCKETS:
                    # Never let a prolonged database outage grow memory unbounded.
                    return
                bucket = {
                    "requests": 0,
                    "s2xx": 0,
                    "s3xx": 0,
                    "s4xx": 0,
                    "s5xx": 0,
                    "duration_sum_ms": 0.0,
                    "duration_max_ms": 0.0,
                    "lat_le_100": 0,
                    "lat_le_250": 0,
                    "lat_le_500": 0,
                    "lat_le_1000": 0,
                    "lat_le_2500": 0,
                    "lat_gt_2500": 0,
                }
                self._request_buffer[key] = bucket
            bucket["requests"] += 1
            if 200 <= status < 300:
                bucket["s2xx"] += 1
            elif 300 <= status < 400:
                bucket["s3xx"] += 1
            elif 400 <= status < 500:
                bucket["s4xx"] += 1
            elif status >= 500:
                bucket["s5xx"] += 1
            bucket["duration_sum_ms"] += duration
            bucket["duration_max_ms"] = max(bucket["duration_max_ms"], duration)
            if duration <= 100:
                bucket["lat_le_100"] += 1
            if duration <= 250:
                bucket["lat_le_250"] += 1
            if duration <= 500:
                bucket["lat_le_500"] += 1
            if duration <= 1000:
                bucket["lat_le_1000"] += 1
            if duration <= 2500:
                bucket["lat_le_2500"] += 1
            if duration > 2500:
                bucket["lat_gt_2500"] += 1

    def record_event(self, event: str, *, category: str = "usage", path: str | None = None) -> None:
        if not self.enabled:
            return
        with self._lock:
            if len(self._event_buffer) >= _MAX_BUFFERED_EVENTS:
                return
            self._event_buffer.append(
                {
                    "event": str(event)[:64],
                    "category": str(category)[:32],
                    "path": str(path)[:120] if path else None,
                }
            )

    def pending_counts(self) -> dict[str, int]:
        with self._lock:
            return {
                "request_buckets": len(self._request_buffer),
                "product_events": len(self._event_buffer),
            }

    # ------------------------------------------------------------ persistence
    def flush(self) -> dict[str, Any]:
        if not self.enabled:
            return {"flushed": False, "reason": "disabled"}
        with self._flush_lock:
            with self._lock:
                requests = dict(self._request_buffer)
                events = list(self._event_buffer)
                self._request_buffer.clear()
                self._event_buffer.clear()
            if not requests and not events:
                self._last_flush_at = utcnow()
                self._last_flush_monotonic = time.monotonic()
                return {"flushed": True, "request_buckets": 0, "product_events": 0}
            db = self.session_factory()
            try:
                for (bucket_start, route, method), data in requests.items():
                    row = db.scalar(
                        select(RequestMetricBucket).where(
                            RequestMetricBucket.bucket_start == bucket_start,
                            RequestMetricBucket.route == route,
                            RequestMetricBucket.method == method,
                        )
                    )
                    if row is None:
                        row = RequestMetricBucket(
                            bucket_start=bucket_start,
                            route=route,
                            method=method,
                        )
                        db.add(row)
                    for field, value in data.items():
                        setattr(row, field, value)
                for item in events:
                    db.add(ProductEvent(**item))
                self._prune_if_due(db)
                db.commit()
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                with self._lock:
                    # Merge snapshots back so measurements survive a transient DB outage.
                    for key, data in requests.items():
                        current = self._request_buffer.get(key)
                        if current is None:
                            if len(self._request_buffer) < _MAX_BUFFERED_BUCKETS:
                                self._request_buffer[key] = dict(data)
                        else:
                            for field, value in data.items():
                                current[field] = current.get(field, 0) + value
                    remaining = _MAX_BUFFERED_EVENTS - len(self._event_buffer)
                    if remaining > 0:
                        self._event_buffer.extend(events[:remaining])
                self._last_error = type(exc).__name__
                logger.warning("Telemetry flush failed (%s); buffered data retained", type(exc).__name__)
                return {"flushed": False, "reason": "database_error"}
            finally:
                db.close()
            self._last_flush_at = utcnow()
            self._last_flush_monotonic = time.monotonic()
            self._last_error = None
            return {
                "flushed": True,
                "request_buckets": len(requests),
                "product_events": len(events),
            }

    def _prune_if_due(self, db: Session) -> None:
        now_mono = time.monotonic()
        if self._last_prune_monotonic and now_mono - self._last_prune_monotonic < 3600:
            return
        now = utcnow()
        metric_cutoff = now - timedelta(days=max(1, int(getattr(self.settings, "metrics_retention_days", 8))))
        analytics_cutoff = now - timedelta(days=max(1, int(getattr(self.settings, "analytics_retention_days", 365))))
        db.execute(delete(RequestMetricBucket).where(RequestMetricBucket.bucket_start < metric_cutoff))
        db.execute(delete(SystemMetricBucket).where(SystemMetricBucket.bucket_start < metric_cutoff))
        db.execute(delete(ExceptionEvent).where(ExceptionEvent.created_at < metric_cutoff))
        db.execute(delete(ProductEvent).where(ProductEvent.created_at < analytics_cutoff))
        self._last_prune_monotonic = now_mono

    def capture_system_sample(self) -> dict[str, Any]:
        """Measure process resources and DB responsiveness; persist when DB is up."""

        now = utcnow()
        bucket_start = _minute_floor(now)
        uptime = float(self.registry.uptime_seconds()) if self.registry is not None else 0.0
        cpu_now = time.process_time()
        mono_now = time.monotonic()
        cpu_percent: float | None = None
        if self._cpu_prev is not None:
            cpu_delta = cpu_now - self._cpu_prev[1]
            wall_delta = mono_now - self._cpu_prev[0]
            if wall_delta > 0:
                cpu_percent = round(max(0.0, min(100.0 * max(1, os.cpu_count() or 1), (cpu_delta / wall_delta) * 100.0)), 2)
        self._cpu_prev = (mono_now, cpu_now)
        if cpu_percent is None:
            cpu_percent = 0.0
        rss_mb = _read_rss_mb()
        try:
            load_avg: float | None = round(float(os.getloadavg()[0]), 3)
        except Exception:  # noqa: BLE001
            load_avg = None

        database_ok = False
        database_latency_ms: float | None = None
        active_sessions: int | None = None
        database_error: str | None = None
        db = self.session_factory()
        try:
            started = time.perf_counter()
            db.execute(text("SELECT 1"))
            database_latency_ms = round((time.perf_counter() - started) * 1000, 2)
            active_sessions = int(
                db.scalar(
                    select(func.count())
                    .select_from(UserSession)
                    .where(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
                )
                or 0
            )
            database_ok = True
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            database_error = type(exc).__name__
        finally:
            db.close()

        sample: dict[str, Any] = {
            "sampled_at": now.isoformat(),
            "bucket_start": bucket_start.isoformat(),
            "process_cpu_percent": cpu_percent,
            "process_rss_mb": rss_mb,
            "load_avg_1m": load_avg,
            "database_ok": database_ok,
            "database_latency_ms": database_latency_ms,
            "database_error": database_error,
            "active_sessions": active_sessions,
            "uptime_seconds": uptime,
            "persisted": False,
        }
        self._last_system = dict(sample)
        if not database_ok or not self.enabled:
            return sample

        # Persist minute-level sample in its own short transaction.
        write_db = self.session_factory()
        try:
            row = write_db.scalar(
                select(SystemMetricBucket).where(SystemMetricBucket.bucket_start == bucket_start)
            )
            if row is None:
                row = SystemMetricBucket(bucket_start=bucket_start)
                write_db.add(row)
            row.process_cpu_percent = cpu_percent
            row.process_rss_mb = rss_mb
            row.load_avg_1m = load_avg
            row.database_latency_ms = database_latency_ms
            row.active_sessions = active_sessions
            row.uptime_seconds = uptime
            write_db.commit()
            sample["persisted"] = True
            self._last_system["persisted"] = True
        except Exception as exc:  # noqa: BLE001
            write_db.rollback()
            logger.warning("Could not persist system metric sample (%s)", type(exc).__name__)
        finally:
            write_db.close()
        return sample

    def ensure_fresh_system_sample(self, max_age_seconds: int = 15) -> dict[str, Any] | None:
        last = self._last_system
        if last is not None:
            try:
                age = (utcnow() - datetime.fromisoformat(last["sampled_at"])).total_seconds()
                if age <= max_age_seconds:
                    return last
            except ValueError:
                pass
        return self.capture_system_sample()

    def last_system(self) -> dict[str, Any] | None:
        return dict(self._last_system) if self._last_system else None

    def state(self) -> dict[str, Any]:
        with self._lock:
            pending = {
                "request_buckets": len(self._request_buffer),
                "product_events": len(self._event_buffer),
            }
        return {
            "enabled": self.enabled,
            "persistence_basis": "live" if self.enabled else "unavailable",
            "pending": pending,
            "last_flush_at": self._last_flush_at.isoformat() if self._last_flush_at else None,
            "last_error": self._last_error,
            "background_worker": bool(self._thread and self._thread.is_alive()),
            "last_system": self.last_system(),
        }


# ------------------------------------------------------------------ queries
def latency_summary(rows: list[RequestMetricBucket]) -> dict[str, Any]:
    """Approximate p50/p95/p99 from persisted histogram buckets.

    Returns ``None`` percentiles when there is no data. The method is labelled
    so dashboards never present histogram interpolation as exact measurement.
    """

    total = sum(int(row.requests or 0) for row in rows)
    if total <= 0:
        return {
            "count": 0,
            "avg": None,
            "p50": None,
            "p95": None,
            "p99": None,
            "max": None,
            "approximate": True,
            "method": "histogram_interpolation",
        }
    duration_sum = sum(float(row.duration_sum_ms or 0.0) for row in rows)
    max_ms = max(float(row.duration_max_ms or 0.0) for row in rows)
    le_100 = sum(int(row.lat_le_100 or 0) for row in rows)
    le_250 = sum(int(row.lat_le_250 or 0) for row in rows)
    le_500 = sum(int(row.lat_le_500 or 0) for row in rows)
    le_1000 = sum(int(row.lat_le_1000 or 0) for row in rows)
    le_2500 = sum(int(row.lat_le_2500 or 0) for row in rows)
    bin_counts = [
        max(0, min(total, le_100)),
        max(0, le_250 - le_100),
        max(0, le_500 - le_250),
        max(0, le_1000 - le_500),
        max(0, le_2500 - le_1000),
        max(0, total - le_2500),
    ]
    lower_bounds = [0.0, 100.0, 250.0, 500.0, 1000.0, 2500.0]
    upper_bounds: list[float | None] = [100.0, 250.0, 500.0, 1000.0, 2500.0, None]

    def percentile(fraction: float) -> float:
        target = fraction * total
        cumulative = 0.0
        for index, count in enumerate(bin_counts):
            if count <= 0:
                continue
            if target <= cumulative + count:
                within = max(0.0, min(1.0, (target - cumulative) / count))
                low = lower_bounds[index]
                high = upper_bounds[index]
                if high is None:
                    # Last bucket: interpolate between 2500 ms and the observed max.
                    span = max(0.0, max_ms - low)
                    return round(low + span * within, 2)
                return round(low + (high - low) * within, 2)
            cumulative += count
        return round(max_ms, 2)

    return {
        "count": total,
        "avg": round(duration_sum / total, 2),
        "p50": percentile(0.50),
        "p95": percentile(0.95),
        "p99": percentile(0.99),
        "max": round(max_ms, 2),
        "approximate": True,
        "method": "histogram_interpolation",
    }


def clamped_percentile(sorted_values: list[float], fraction: float) -> float | None:
    if not sorted_values:
        return None
    rank = fraction * (len(sorted_values) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return round(sorted_values[lower], 2)
    weight = rank - lower
    return round(sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight, 2)
