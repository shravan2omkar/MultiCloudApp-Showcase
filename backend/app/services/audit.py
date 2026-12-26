"""Audit log and operation helpers. Never pass raw credentials in details."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog, Operation, User, utcnow

logger = logging.getLogger(__name__)

_FORBIDDEN_DETAIL_KEYS = {
    "password",
    "passphrase",
    "secret",
    "secret_access_key",
    "aws_secret_access_key",
    "aws_session_token",
    "session_token",
    "private_key",
    "service_account_json",
    "token",
    "confirmation_token",
    "access_token",
    "refresh_token",
    "authorization",
    "cookie",
}


def scrub(value: Any, depth: int = 0) -> Any:
    """Defensively remove secret-looking keys from audit detail structures."""
    if depth > 6:
        return "<truncated>"
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            lowered = key_text.lower()
            if lowered in _FORBIDDEN_DETAIL_KEYS or any(
                marker in lowered
                for marker in ("secret", "private_key", "passphrase", "session_token", "confirmation_token", "service_account_json")
            ):
                continue
            cleaned[key_text] = scrub(item, depth + 1)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [scrub(item, depth + 1) for item in list(value)[:50]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)[:500]


def record_audit(
    db: Session,
    *,
    action: str,
    outcome: str = "success",
    user: User | None = None,
    actor_email: str | None = None,
    provider: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    message: str = "",
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user.id if user is not None else None,
        actor_email=(user.email if user is not None else actor_email),
        action=action[:80],
        outcome=outcome[:24],
        provider=provider[:16] if provider else None,
        resource_type=resource_type[:40] if resource_type else None,
        resource_id=str(resource_id)[:255] if resource_id else None,
        message=(message or "")[:1000],
        details=scrub(details or {}),
        ip_address=ip_address[:64] if ip_address else None,
    )
    db.add(entry)
    return entry


def audit_to_dict(entry: AuditLog) -> dict[str, Any]:
    return {
        "id": entry.id,
        "action": entry.action,
        "outcome": entry.outcome,
        "provider": entry.provider,
        "resource_type": entry.resource_type,
        "resource_id": entry.resource_id,
        "message": entry.message,
        "details": entry.details or {},
        "ip_address": entry.ip_address,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "actor_email": entry.actor_email,
    }


def operation_to_dict(op: Operation) -> dict[str, Any]:
    return {
        "id": op.id,
        "provider": op.provider,
        "credential_id": op.credential_id,
        "instance_external_id": op.instance_external_id,
        "action": op.action,
        "status": op.status,
        "provider_request_id": op.provider_request_id,
        "error_code": op.error_code,
        "message": op.message,
        "idempotency_key": op.idempotency_key,
        "request_spec": op.request_spec or {},
        "result": op.result or {},
        "created_at": op.created_at.isoformat() if op.created_at else None,
        "completed_at": op.completed_at.isoformat() if op.completed_at else None,
    }


def create_operation(
    db: Session,
    *,
    user: User,
    provider: str,
    credential_id: str | None,
    instance_external_id: str,
    action: str,
    status: str,
    idempotency_key: str | None = None,
    provider_request_id: str | None = None,
    error_code: str | None = None,
    message: str | None = None,
    request_spec: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
    completed: bool = False,
) -> Operation:
    now = utcnow()
    op = Operation(
        user_id=user.id,
        provider=provider,
        credential_id=credential_id,
        instance_external_id=instance_external_id[:255],
        action=action[:32],
        status=status[:32],
        provider_request_id=provider_request_id[:255] if provider_request_id else None,
        error_code=error_code[:64] if error_code else None,
        message=(message or "")[:1000] or None,
        idempotency_key=idempotency_key,
        request_spec=scrub(request_spec or {}),
        result=scrub(result or {}),
        completed_at=now if completed else None,
    )
    db.add(op)
    return op


class AuditLogger:
    """Small app-level facade bound to the current app's session factory."""

    def __init__(self, session_factory):
        self.session_factory = session_factory

    def log(self, **kwargs: Any) -> None:
        db = self.session_factory()
        try:
            record_audit(db, **kwargs)
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("Failed to write audit log for action %s", kwargs.get("action"))
        finally:
            db.close()
