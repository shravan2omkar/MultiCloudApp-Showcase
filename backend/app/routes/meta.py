"""Health, metadata, dashboard, audit log and operation history routes."""

from __future__ import annotations

import logging
from typing import Any

from flask import Blueprint, current_app, g, request
from sqlalchemy import func, select

from ..auth.service import json_no_store, require_auth
from ..models import AuditLog, InstanceCache, Operation, ProviderCredential
from ..policies import CATALOG_VERSION, catalog_snapshot
from ..services.audit import audit_to_dict, operation_to_dict
from ..services.credentials import credential_public_dict
from ..version import APP_VERSION

logger = logging.getLogger(__name__)

meta_bp = Blueprint("meta", __name__, url_prefix="/api")


@meta_bp.get("/roadmap")
def roadmap():
    """Public, non-secret roadmap derived from the capability registry and test snapshot."""
    from ..agent.registry import roadmap_summary

    settings = current_app.extensions["settings"]
    payload = roadmap_summary(settings)
    return json_no_store(payload)


@meta_bp.get("/meta")
def meta():
    settings = current_app.extensions["settings"]
    payload = {
        "app_version": APP_VERSION,
        "catalog": catalog_snapshot(),
        "demo_mode_enabled": bool(settings.demo_mode_enabled),
        "policy": {
            "catalog_version": CATALOG_VERSION,
            "requires_confirmation": True,
            "auto_upgrade_blocked": True,
            "unknown_configuration_policy": "blocked",
        },
    }
    return json_no_store(payload)


def _int_arg(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


@meta_bp.get("/dashboard")
@require_auth
def dashboard():
    db = g.db
    user_id = g.user.id
    credentials = db.scalars(
        select(ProviderCredential).where(ProviderCredential.user_id == user_id).order_by(ProviderCredential.provider)
    ).all()
    cached = db.scalars(select(InstanceCache).where(InstanceCache.user_id == user_id)).all()
    real_rows = [row for row in cached if not row.is_demo]
    demo_rows = [row for row in cached if row.is_demo]

    by_provider: dict[str, dict[str, int]] = {}
    by_region: dict[str, dict[str, int]] = {}
    by_state: dict[str, int] = {}
    running_real = 0
    stopped_real = 0
    for row in real_rows:
        bucket = by_provider.setdefault(row.provider, {"total": 0, "running": 0, "stopped": 0})
        bucket["total"] += 1
        region_key = row.region or "unknown"
        region_bucket = by_region.setdefault(region_key, {"total": 0, "running": 0, "stopped": 0})
        region_bucket["total"] += 1
        if row.state == "RUNNING":
            bucket["running"] += 1
            region_bucket["running"] += 1
            running_real += 1
        elif row.state in {"STOPPED", "TERMINATED"}:
            bucket["stopped"] += 1
            region_bucket["stopped"] += 1
            stopped_real += 1
        by_state[row.state] = by_state.get(row.state, 0) + 1

    last_synced_at = None
    if cached:
        latest = max((row.last_synced_at for row in cached), default=None)
        last_synced_at = latest.isoformat() if latest is not None else None

    recent_ops = db.scalars(
        select(Operation).where(Operation.user_id == user_id).order_by(Operation.created_at.desc()).limit(5)
    ).all()
    recent_audit = db.scalars(
        select(AuditLog).where(AuditLog.user_id == user_id).order_by(AuditLog.created_at.desc()).limit(5)
    ).all()

    payload: dict[str, Any] = {
        "connected_providers": [credential_public_dict(row) for row in credentials],
        "instances": {
            "real_total": len(real_rows),
            "demo_total": len(demo_rows),
            "running_real": running_real,
            "stopped_real": stopped_real,
            "by_provider": by_provider,
            "by_region": by_region,
            "by_state": by_state,
            "last_synced_at": last_synced_at,
        },
        "recent_operations": [operation_to_dict(op) for op in recent_ops],
        "recent_audit_logs": [audit_to_dict(entry) for entry in recent_audit],
        "catalog_version": CATALOG_VERSION,
        "demo_mode_enabled": bool(current_app.extensions["settings"].demo_mode_enabled),
    }
    return json_no_store(payload)


@meta_bp.get("/audit-logs")
@require_auth
def audit_logs():
    limit = _int_arg("limit", 50, 1, 200)
    offset = _int_arg("offset", 0, 0, 1_000_000)
    outcome = (request.args.get("outcome") or "").strip().lower()
    provider = (request.args.get("provider") or "").strip().lower()

    conditions = [AuditLog.user_id == g.user.id]
    if outcome in {"success", "failure"}:
        conditions.append(AuditLog.outcome == outcome)
    if provider in {"aws", "gcp", "oci", "google", "github", "dev"}:
        conditions.append(AuditLog.provider == provider)

    total = g.db.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = g.db.scalars(
        select(AuditLog).where(*conditions).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return json_no_store(
        {
            "items": [audit_to_dict(row) for row in rows],
            "total": int(total),
            "limit": limit,
            "offset": offset,
        }
    )


@meta_bp.get("/operations")
@require_auth
def operations():
    limit = _int_arg("limit", 50, 1, 100)
    rows = g.db.scalars(
        select(Operation).where(Operation.user_id == g.user.id).order_by(Operation.created_at.desc()).limit(limit)
    ).all()
    return json_no_store({"items": [operation_to_dict(row) for row in rows]})
