"""Credential connection, validation and removal routes (tenant scoped)."""

from __future__ import annotations

from flask import Blueprint, current_app, g, request
from sqlalchemy import delete, select

from ..auth.service import json_no_store, require_auth, user_rate_limit
from ..errors import ValidationError
from ..models import InstanceCache, ProviderCredential, utcnow
from ..schemas import CredentialsConnectRequest, parse_model
from ..security.ratelimit import client_ip
from ..services.audit import record_audit
from ..services.credentials import (
    credential_public_dict,
    decrypt_credential,
    delete_credential,
    normalize_credentials,
    provider_or_404,
    require_credential,
    save_credential,
    validate_with_provider,
)

credentials_bp = Blueprint("credentials", __name__, url_prefix="/api/credentials")


def _audit_failure(action: str, provider: str | None, message: str, details: dict | None = None) -> None:
    current_app.extensions["audit_logger"].log(
        action=action,
        outcome="failure",
        user=g.user,
        provider=provider,
        message=message,
        details=details or {},
        ip_address=client_ip(request),
    )


def _connect_flow(provider_id: str, label: str, raw_credentials: dict) -> dict:
    cipher = current_app.extensions["cipher"]
    providers = current_app.extensions["providers"]
    provider = provider_or_404(providers, provider_id)
    credentials = normalize_credentials(provider_id, raw_credentials)
    validation = validate_with_provider(provider, credentials)
    if not validation.valid:
        _audit_failure(
            "credential.connect",
            provider_id,
            "Credential validation failed.",
            {"reason": validation.message[:200]},
        )
        raise ValidationError(
            validation.message or "Credential validation failed.",
            code="credential_invalid",
        )
    credential = save_credential(
        g.db,
        cipher,
        user_id=g.user.id,
        provider=provider_id,
        label=label,
        credentials=credentials,
        validation=validation,
    )
    record_audit(
        g.db,
        action="credential.connect",
        outcome="success",
        user=g.user,
        provider=provider_id,
        resource_type="credential",
        resource_id=credential.id,
        message=f"{provider_id.upper()} credential connected and validated.",
        details={"metadata": validation.metadata},
        ip_address=client_ip(request),
    )
    return credential_public_dict(credential)


@credentials_bp.get("")
@require_auth
def list_credentials():
    rows = g.db.scalars(
        select(ProviderCredential)
        .where(ProviderCredential.user_id == g.user.id)
        .order_by(ProviderCredential.provider)
    ).all()
    return json_no_store({"credentials": [credential_public_dict(row) for row in rows]})


@credentials_bp.post("")
@require_auth
def connect_credential():
    user_rate_limit("credential_connect", limit=20, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: CredentialsConnectRequest = parse_model(CredentialsConnectRequest, body)
    public = _connect_flow(model.provider, model.label, model.credentials)
    return json_no_store({"credential": public}), 201


@credentials_bp.post("/<provider_id>/validate")
@require_auth
def validate_credential(provider_id: str):
    user_rate_limit("credential_validate", limit=30, window_seconds=300)
    providers = current_app.extensions["providers"]
    cipher = current_app.extensions["cipher"]
    provider = provider_or_404(providers, provider_id)
    credential = require_credential(g.db, g.user.id, provider_id)
    credentials = decrypt_credential(cipher, credential)
    validation = validate_with_provider(provider, credentials)
    credential.validation_status = "validated" if validation.valid else "invalid"
    credential.validation_message = validation.message[:500]
    credential.last_validated_at = utcnow()
    if validation.valid:
        credential.credential_metadata = validation.metadata
    record_audit(
        g.db,
        action="credential.validate",
        outcome="success" if validation.valid else "failure",
        user=g.user,
        provider=provider_id,
        resource_type="credential",
        resource_id=credential.id,
        message=validation.message,
        ip_address=client_ip(request),
    )
    return json_no_store({"valid": validation.valid, "credential": credential_public_dict(credential)})


@credentials_bp.delete("/<provider_id>")
@require_auth
def remove_credential(provider_id: str):
    user_rate_limit("credential_delete", limit=20, window_seconds=300)
    providers = current_app.extensions["providers"]
    provider_or_404(providers, provider_id)
    credential = require_credential(g.db, g.user.id, provider_id)
    credential_id = credential.id
    delete_credential(g.db, g.user.id, provider_id)
    # Remove cached real instances for this provider; demo rows are untouched.
    g.db.execute(
        delete(InstanceCache).where(
            InstanceCache.user_id == g.user.id,
            InstanceCache.provider == provider_id,
            InstanceCache.is_demo.is_(False),
        )
    )
    record_audit(
        g.db,
        action="credential.disconnect",
        outcome="success",
        user=g.user,
        provider=provider_id,
        resource_type="credential",
        resource_id=credential_id,
        message=f"{provider_id.upper()} credential disconnected.",
        ip_address=client_ip(request),
    )
    return json_no_store({"ok": True})
