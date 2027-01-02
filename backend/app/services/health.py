"""Liveness and readiness probes.

Liveness only proves the process can serve HTTP and never touches the database
or optional monitoring providers. Readiness checks essential dependencies: the
database connection and the presence of the application's core tables.
"""

from __future__ import annotations

import logging
from typing import Any

from flask import current_app
from sqlalchemy import inspect, text

from ..models import utcnow
from ..observability import sentry_status
from ..policies import CATALOG_VERSION
from ..version import APP_VERSION

logger = logging.getLogger(__name__)

REQUIRED_TABLES = (
    "users",
    "user_sessions",
    "provider_credentials",
    "instances",
    "operations",
    "audit_logs",
    "agent_conversations",
    "agent_messages",
    "agent_approvals",
    "auth_action_tokens",
    "request_metric_buckets",
    "system_metric_buckets",
    "product_events",
    "exception_events",
    "incidents",
    "deployment_events",
)


def _database_checks(engine: Any, db: Any = None) -> dict[str, dict[str, Any]]:
    database: dict[str, Any] = {"status": "ok"}
    schema: dict[str, Any] = {"status": "ok", "required_tables": list(REQUIRED_TABLES), "missing_tables": []}
    try:
        if db is not None:
            db.execute(text("SELECT 1"))
        else:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        logger.exception("Readiness database probe failed")
        database = {"status": "error", "message": "Database connection failed."}
        schema = {"status": "skipped", "required_tables": list(REQUIRED_TABLES), "missing_tables": []}
        return {"database": database, "schema": schema}
    try:
        inspector = inspect(db.connection()) if db is not None else inspect(engine)
        missing = [table for table in REQUIRED_TABLES if not inspector.has_table(table)]
        if missing:
            schema = {
                "status": "error",
                "required_tables": list(REQUIRED_TABLES),
                "missing_tables": missing,
                "message": "Database schema is missing required tables; run database migrations.",
            }
    except Exception:  # noqa: BLE001
        logger.exception("Readiness schema probe failed")
        schema = {
            "status": "error",
            "required_tables": list(REQUIRED_TABLES),
            "missing_tables": [],
            "message": "Database schema could not be inspected.",
        }
    return {"database": database, "schema": schema}


def _monitoring_flags(settings: Any) -> dict[str, Any]:
    return {
        "sentry": sentry_status(),
        "log_drain": {
            "configured": bool(getattr(settings, "log_drain_url", "") and getattr(settings, "log_drain_token", "")),
        },
    }


def evaluate_readiness(engine: Any, db: Any = None) -> dict[str, Any]:
    """Return dependency check results without raising on failures."""
    checks = _database_checks(engine, db=db)
    database_ok = checks["database"]["status"] == "ok"
    schema_ok = checks["schema"]["status"] == "ok"
    return {"ready": database_ok and schema_ok, "checks": checks}


def liveness_payload() -> tuple[dict[str, Any], int]:
    settings = current_app.extensions["settings"]
    metrics = current_app.extensions["metrics"]
    payload = {
        "status": "ok",
        "alive": True,
        "version": APP_VERSION,
        "release": getattr(settings, "release", "unknown"),
        "environment": settings.environment,
        "catalog_version": CATALOG_VERSION,
        "checks": {"process": {"status": "ok"}},
        "time": utcnow().isoformat(),
        "uptime_seconds": metrics.uptime_seconds(),
    }
    return payload, 200


def readiness_payload() -> tuple[dict[str, Any], int]:
    settings = current_app.extensions["settings"]
    engine = current_app.extensions["engine"]
    metrics = current_app.extensions["metrics"]
    evaluation = evaluate_readiness(engine)
    checks = evaluation["checks"]
    database_ok = checks["database"]["status"] == "ok"
    ready = evaluation["ready"]
    payload = {
        "status": "ok" if ready else "degraded",
        "ready": ready,
        "version": APP_VERSION,
        "release": getattr(settings, "release", "unknown"),
        "environment": settings.environment,
        "catalog_version": CATALOG_VERSION,
        "database": "ok" if database_ok else "unavailable",
        "checks": checks,
        "monitoring": _monitoring_flags(settings),
        "time": utcnow().isoformat(),
        "uptime_seconds": metrics.uptime_seconds(),
    }
    return payload, 200 if ready else 503
