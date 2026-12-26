"""Observability primitives: in-process request metrics and optional Sentry.

The metrics registry is intentionally small and dependency-free. It reports
measurements for the current process only (Render's free tier runs a single
Gunicorn worker by default), and never exposes request bodies, headers or
user identifiers. Optional external integrations are no-ops when unset.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)

_MAX_LATENCY_SAMPLES = 2000
_MAX_ROUTES = 100


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MetricsRegistry:
    """Thread-safe, bounded, in-memory request metrics for the current process."""

    def __init__(self, max_samples: int = _MAX_LATENCY_SAMPLES) -> None:
        self._lock = threading.Lock()
        self._started_at = datetime.now(timezone.utc)
        self._started_perf = time.perf_counter()
        self._requests_total = 0
        self._status_classes: Counter[str] = Counter()
        self._samples: deque[float] = deque(maxlen=max_samples)
        self._routes: dict[str, dict[str, Any]] = {}

    def record_request(self, *, method: str, route: str, status: int, duration_ms: float) -> None:
        status_class = f"{status // 100}xx" if 100 <= status < 600 else "other"
        route_key = (route or "unmatched")[:120]
        duration = max(0.0, float(duration_ms))
        with self._lock:
            self._requests_total += 1
            self._status_classes[status_class] += 1
            self._samples.append(duration)
            bucket = self._routes.get(route_key)
            if bucket is None:
                if len(self._routes) >= _MAX_ROUTES:
                    return
                bucket = {
                    "route": route_key,
                    "requests": 0,
                    "errors": 0,
                    "total_ms": 0.0,
                    "max_ms": 0.0,
                }
                self._routes[route_key] = bucket
            bucket["requests"] += 1
            if status >= 500:
                bucket["errors"] += 1
            bucket["total_ms"] += duration
            bucket["max_ms"] = max(bucket["max_ms"], duration)

    def uptime_seconds(self) -> float:
        return round(max(0.0, time.perf_counter() - self._started_perf), 3)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total = self._requests_total
            status_classes = dict(self._status_classes)
            samples = sorted(self._samples)
            routes = [dict(value) for value in self._routes.values()]
            started_at = self._started_at.isoformat()
        buckets = _percentile_buckets(samples)
        server_errors = status_classes.get("5xx", 0)
        client_errors = status_classes.get("4xx", 0)
        route_rows = []
        for row in sorted(routes, key=lambda r: (-r["requests"], r["route"])):
            count = row["requests"]
            route_rows.append(
                {
                    "route": row["route"],
                    "requests": count,
                    "server_errors": row["errors"],
                    "avg_ms": round(row["total_ms"] / count, 2) if count else 0.0,
                    "max_ms": round(row["max_ms"], 2),
                }
            )
        return {
            "scope": "current_process",
            "process_started_at": started_at,
            "uptime_seconds": self.uptime_seconds(),
            "requests_total": total,
            "status_classes": {
                "2xx": status_classes.get("2xx", 0),
                "3xx": status_classes.get("3xx", 0),
                "4xx": client_errors,
                "5xx": server_errors,
            },
            "server_error_rate_percent": round((server_errors / total) * 100, 2) if total else None,
            "client_error_rate_percent": round((client_errors / total) * 100, 2) if total else None,
            "latency_ms": buckets,
            "routes": route_rows[:50],
            "excluded_probe_routes": ["/health", "/ready", "/api/health", "/api/ready"],
        }


def _percentile(sorted_values: list[float], fraction: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = fraction * (len(sorted_values) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        value = sorted_values[lower]
    else:
        weight = rank - lower
        value = sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight
    return round(value, 2)


def _percentile_buckets(samples: list[float]) -> dict[str, Any]:
    if not samples:
        return {"count": 0, "avg": None, "p50": None, "p95": None, "p99": None, "max": None}
    return {
        "count": len(samples),
        "avg": round(sum(samples) / len(samples), 2),
        "p50": _percentile(samples, 0.50),
        "p95": _percentile(samples, 0.95),
        "p99": _percentile(samples, 0.99),
        "max": round(samples[-1], 2),
    }


# --------------------------------------------------------------------- Sentry
_SENTRY_SENSITIVE_KEYS = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "credential",
    "private_key",
    "passphrase",
    "service_account",
    "confirmation_token",
)


def _scrub_sentry_value(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "<truncated>"
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if any(marker in lowered for marker in _SENTRY_SENSITIVE_KEYS):
                cleaned[key] = "<redacted>"
            else:
                cleaned[key] = _scrub_sentry_value(item, depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [_scrub_sentry_value(item, depth + 1) for item in list(value)[:50]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def scrub_sentry_event(event: dict[str, Any], _hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Remove credentials, cookies and bodies before an event leaves the process."""
    scrubbed = _scrub_sentry_value(event)
    if not isinstance(scrubbed, dict):
        return {"message": "unexpected event"}
    request_data = scrubbed.get("request")
    if isinstance(request_data, dict):
        request_data.pop("data", None)
        request_data.pop("cookies", None)
        headers = request_data.get("headers")
        if isinstance(headers, dict):
            request_data["headers"] = {
                key: value
                for key, value in headers.items()
                if str(key).lower()
                not in {"authorization", "cookie", "set-cookie", "x-csrf-token", "x-request-id"}
            }
        query = request_data.get("query_string")
        if isinstance(query, str):
            request_data.pop("query_string", None)
    return scrubbed


class _SentryState:
    def __init__(self) -> None:
        self.enabled = False
        self.reason = "not_configured"
        self._sdk: Any = None
        self._lock = threading.Lock()


_sentry_state = _SentryState()


def init_sentry(settings: Any) -> bool:
    """Initialise optional Sentry error reporting. No-op unless SENTRY_DSN is set."""
    if not getattr(settings, "sentry_dsn", ""):
        _sentry_state.enabled = False
        _sentry_state.reason = "not_configured"
        return False
    with _sentry_state._lock:
        try:
            import sentry_sdk
            from sentry_sdk.integrations.flask import FlaskIntegration
        except Exception:  # noqa: BLE001
            _sentry_state.enabled = False
            _sentry_state.reason = "sdk_not_installed"
            logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; error reporting is disabled.")
            return False
        try:
            sample_rate = float(getattr(settings, "sentry_traces_sample_rate", 0.0) or 0.0)
            sample_rate = max(0.0, min(1.0, sample_rate))
            sentry_sdk.init(
                dsn=settings.sentry_dsn,
                environment=settings.environment,
                release=settings.release,
                send_default_pii=False,
                traces_sample_rate=sample_rate,
                before_send=scrub_sentry_event,
                integrations=[FlaskIntegration()],
                max_breadcrumbs=50,
                attach_stacktrace=False,
            )
        except Exception:  # noqa: BLE001
            _sentry_state.enabled = False
            _sentry_state.reason = "init_failed"
            logger.exception("Failed to initialise optional Sentry integration; continuing without it.")
            return False
        _sentry_state.enabled = True
        _sentry_state.reason = "configured"
        _sentry_state._sdk = sentry_sdk
        return True


def sentry_status() -> dict[str, Any]:
    return {"configured": bool(_sentry_state.enabled), "reason": _sentry_state.reason}


def capture_exception(error: BaseException, *, request_id: str | None = None) -> None:
    """Report an unexpected exception to Sentry when configured; otherwise no-op."""
    if not _sentry_state.enabled or _sentry_state._sdk is None:
        return
    try:
        sdk = _sentry_state._sdk
        with sdk.push_scope() as scope:
            if request_id:
                scope.set_tag("request_id", request_id)
            sdk.capture_exception(error)
    except Exception:  # noqa: BLE001
        logger.debug("Optional Sentry capture failed", exc_info=True)
