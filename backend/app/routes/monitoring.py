"""In-app monitoring, historical metrics and incident API routes.

All endpoints require an authenticated session (the read-only showcase tenant
may read them too). Responses contain only aggregate application telemetry
measured by this deployment - never tenant identifiers, emails, IP addresses,
credentials, tokens or request bodies.
"""

from __future__ import annotations

from flask import Blueprint, current_app, g, request

from ..auth.service import ip_rate_limit, json_no_store, require_auth
from ..errors import AppError
from ..services.monitoring import WINDOW_OPTIONS, build_monitoring_overview

monitoring_bp = Blueprint("monitoring", __name__, url_prefix="/api/monitoring")


def _window() -> str:
    window = (request.args.get("window") or "1h").strip().lower()
    if window not in WINDOW_OPTIONS:
        raise AppError(
            "Unsupported time window.",
            code="invalid_filter",
            status_code=400,
            details={"allowed_windows": list(WINDOW_OPTIONS.keys())},
        )
    return window


@monitoring_bp.get("/overview")
@require_auth
def monitoring_overview():
    ip_rate_limit("monitoring_read_ip", limit=120, window_seconds=60)
    window = _window()
    payload = build_monitoring_overview(
        g.db,
        settings=current_app.extensions["settings"],
        registry=current_app.extensions.get("metrics"),
        telemetry=current_app.extensions.get("telemetry"),
        window=window,
    )
    return json_no_store(payload)


@monitoring_bp.get("/history")
@require_auth
def monitoring_history():
    ip_rate_limit("monitoring_read_ip", limit=120, window_seconds=60)
    window = _window()
    payload = build_monitoring_overview(
        g.db,
        settings=current_app.extensions["settings"],
        registry=current_app.extensions.get("metrics"),
        telemetry=current_app.extensions.get("telemetry"),
        window=window,
    )
    return json_no_store(
        {
            "generated_at": payload["generated_at"],
            "window": payload["window"],
            "available_windows": payload["available_windows"],
            "history": payload["history"],
            "latency": payload["latency"],
            "summary": payload["summary"],
        }
    )


@monitoring_bp.get("/incidents")
@require_auth
def monitoring_incidents():
    ip_rate_limit("monitoring_read_ip", limit=120, window_seconds=60)
    window = _window()
    payload = build_monitoring_overview(
        g.db,
        settings=current_app.extensions["settings"],
        registry=current_app.extensions.get("metrics"),
        telemetry=current_app.extensions.get("telemetry"),
        window=window,
    )
    return json_no_store(
        {
            "generated_at": payload["generated_at"],
            "window": payload["window"],
            "incidents": payload["incidents"],
            "errors": payload["errors"],
            "deployments": payload["deployments"],
        }
    )


@monitoring_bp.get("/coverage")
@require_auth
def monitoring_coverage():
    ip_rate_limit("monitoring_read_ip", limit=120, window_seconds=60)
    window = _window()
    payload = build_monitoring_overview(
        g.db,
        settings=current_app.extensions["settings"],
        registry=current_app.extensions.get("metrics"),
        telemetry=current_app.extensions.get("telemetry"),
        window=window,
    )
    return json_no_store(
        {
            "generated_at": payload["generated_at"],
            "window": payload["window"],
            "labels": payload["labels"],
            "coverage": payload["coverage"],
            "coverage_counts": payload["coverage_counts"],
            "evidence_boundaries": payload["evidence_boundaries"],
            "deployments": payload["deployments"],
        }
    )
