"""Instance inventory, policy-gated provisioning, lifecycle actions and demo data."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from flask import Blueprint, current_app, g, request
from sqlalchemy import delete, select

from ..auth.service import json_no_store, require_auth, user_rate_limit
from ..config import Settings
from ..db import session_scope
from ..errors import (
    AppError,
    ForbiddenError,
    PolicyBlockedError,
    ProviderError,
    ValidationError,
)
from ..models import CreatePlan, InstanceCache, Operation, ProviderCredential, User, utcnow
from ..policies import (
    catalog,
    spec_hash,
)
from ..providers.base import Instance
from ..schemas import (
    ConfirmCreateRequest,
    DemoSeedRequest,
    InstanceActionRequest,
    PlanRequest,
    parse_model,
)
from ..security.ratelimit import client_ip
from ..security.tokens import generate_token, hash_token
from ..services.audit import create_operation, operation_to_dict, record_audit
from ..services.credentials import (
    decrypt_credential,
    provider_or_404,
    require_credential,
)
from ..services.provisioning import build_create_spec, evaluate_create_for_user

logger = logging.getLogger(__name__)

instances_bp = Blueprint("instances", __name__, url_prefix="/api/instances")

PLAN_TTL = timedelta(minutes=10)
DEMO_PROVIDERS = ("aws", "gcp", "oci")
DEMO_DEFAULTS: dict[str, dict[str, Any]] = {
    "aws": {
        "region": "ap-south-1",
        "zone": "ap-south-1a",
        "machine_type": "t3.micro",
        "disk_type": "gp3",
        "disk_gb": 8,
        "architecture": "x86_64",
        "private_ip": "10.0.0.10",
    },
    "gcp": {
        "region": "us-central1",
        "zone": "us-central1-a",
        "machine_type": "e2-micro",
        "disk_type": "pd-standard",
        "disk_gb": 10,
        "architecture": "x86_64",
        "private_ip": "10.128.0.2",
    },
    "oci": {
        "region": "ap-mumbai-1",
        "zone": "AD-1",
        "machine_type": "VM.Standard.E2.1.Micro",
        "disk_type": "boot",
        "disk_gb": 50,
        "architecture": "x86_64",
        "private_ip": "10.0.0.20",
    },
}


def serialize_instance_row(row: InstanceCache) -> dict[str, Any]:
    return {
        "id": row.id,
        "external_id": row.external_id,
        "provider": row.provider,
        "name": row.name,
        "state": row.state,
        "region": row.region,
        "zone": row.zone,
        "machine_type": row.machine_type,
        "architecture": row.architecture,
        "private_ip": row.private_ip,
        "public_ip": row.public_ip,
        "disk_type": row.disk_type,
        "disk_gb": row.disk_gb,
        "is_demo": bool(row.is_demo),
        "demo_label": "DEMO DATA - not a real cloud resource" if row.is_demo else None,
        "provider_metadata": row.provider_metadata or {},
        "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
    }


def _apply_instance_to_row(row: InstanceCache, inst: Instance) -> InstanceCache:
    row.name = inst.name[:255]
    row.state = (inst.state or "UNKNOWN")[:32]
    row.region = inst.region[:64]
    row.zone = inst.zone[:128]
    row.machine_type = inst.machine_type[:120]
    row.architecture = (inst.architecture or "")[:32]
    row.private_ip = inst.private_ip[:64] if inst.private_ip else None
    row.public_ip = inst.public_ip[:64] if inst.public_ip else None
    row.disk_type = (inst.disk_type or "")[:64]
    row.disk_gb = int(inst.disk_gb or 0)
    row.provider_metadata = inst.provider_metadata or {}
    row.last_synced_at = utcnow()
    return row


def upsert_cache_instance(
    db, user_id: str, provider_id: str, inst: Instance, *, is_demo: bool = False
) -> InstanceCache:
    row = db.scalar(
        select(InstanceCache).where(
            InstanceCache.user_id == user_id,
            InstanceCache.provider == provider_id,
            InstanceCache.external_id == inst.id,
            InstanceCache.is_demo.is_(is_demo),
        )
    )
    if row is None:
        row = InstanceCache(
            user_id=user_id,
            provider=provider_id,
            external_id=inst.id[:255],
            is_demo=is_demo,
        )
        db.add(row)
    row.is_demo = is_demo
    return _apply_instance_to_row(row, inst)


def _replace_real_cache(db, user_id: str, provider_id: str, instances: list[Instance]) -> None:
    existing = {
        row.external_id: row
        for row in db.scalars(
            select(InstanceCache).where(
                InstanceCache.user_id == user_id,
                InstanceCache.provider == provider_id,
                InstanceCache.is_demo.is_(False),
            )
        ).all()
    }
    seen: set[str] = set()
    for inst in instances:
        upsert_cache_instance(db, user_id, provider_id, inst, is_demo=False)
        seen.add(inst.id)
    for external_id, row in existing.items():
        if external_id not in seen:
            db.delete(row)


def _audit_failure(action: str, *, provider: str | None, message: str, details: dict | None = None, resource_id: str | None = None) -> None:
    current_app.extensions["audit_logger"].log(
        action=action,
        outcome="failure",
        user=g.user,
        provider=provider,
        resource_type="instance",
        resource_id=resource_id,
        message=message,
        details=details or {},
        ip_address=client_ip(request),
    )


# --------------------------------------------------------------------- inventory
@instances_bp.get("")
@require_auth
def list_instances():
    providers = current_app.extensions["providers"]
    cipher = current_app.extensions["cipher"]
    refresh = (request.args.get("refresh") or "1").strip().lower() not in {"0", "false", "no"}
    provider_errors: dict[str, dict[str, str]] = {}

    if refresh:
        credential_rows = g.db.scalars(
            select(ProviderCredential)
            .where(ProviderCredential.user_id == g.user.id)
            .order_by(ProviderCredential.provider)
        ).all()
        for credential_row in credential_rows:
            provider = providers.get(credential_row.provider)
            if provider is None:
                continue
            try:
                credentials = decrypt_credential(cipher, credential_row)
                instances = provider.list_instances(credentials)
            except AppError as exc:
                provider_errors[credential_row.provider] = {"code": exc.code, "message": exc.message}
                continue
            except Exception:  # noqa: BLE001
                logger.exception("Unexpected provider failure listing %s instances", credential_row.provider)
                provider_errors[credential_row.provider] = {
                    "code": "provider_error",
                    "message": "Provider request failed unexpectedly. Cached data is shown.",
                }
                continue
            _replace_real_cache(g.db, g.user.id, credential_row.provider, instances)
        g.db.flush()

    rows = g.db.scalars(select(InstanceCache).where(InstanceCache.user_id == g.user.id)).all()
    items = [serialize_instance_row(row) for row in rows]
    items.sort(key=lambda item: (not item["is_demo"], item["provider"], item["name"]))
    return json_no_store(
        {
            "instances": items,
            "provider_errors": provider_errors,
            "synced_at": utcnow().isoformat(),
            "refreshed": refresh,
        }
    )


@instances_bp.get("/<provider_id>")
@require_auth
def get_instance(provider_id: str):
    external_id = (request.args.get("external_id") or "").strip()
    if not external_id:
        raise ValidationError("The 'external_id' query parameter is required.")
    demo_row = g.db.scalar(
        select(InstanceCache).where(
            InstanceCache.user_id == g.user.id,
            InstanceCache.provider == provider_id,
            InstanceCache.external_id == external_id,
            InstanceCache.is_demo.is_(True),
        )
    )
    if demo_row is not None:
        return json_no_store({"instance": serialize_instance_row(demo_row), "source": "demo"})

    providers = current_app.extensions["providers"]
    provider = provider_or_404(providers, provider_id)
    credential = require_credential(g.db, g.user.id, provider_id)
    credentials = decrypt_credential(current_app.extensions["cipher"], credential)
    try:
        inst = provider.get_instance(credentials, external_id)
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected provider failure reading %s instance", provider_id)
        raise ProviderError("Provider request failed unexpectedly.", code="provider_error", provider=provider_id) from exc
    row = upsert_cache_instance(g.db, g.user.id, provider_id, inst, is_demo=False)
    return json_no_store({"instance": serialize_instance_row(row), "source": "provider"})


# -------------------------------------------------------------------- provisioning
@instances_bp.post("/plan")
@require_auth
def plan_instance():
    user_rate_limit("instance_plan", limit=30, window_seconds=300)
    settings: Settings = current_app.extensions["settings"]
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: PlanRequest = parse_model(PlanRequest, body)
    evaluation = evaluate_create_for_user(
        db=g.db,
        settings=settings,
        providers=current_app.extensions["providers"],
        cipher=current_app.extensions["cipher"],
        user=g.user,
        provider_id=model.provider,
        raw_spec=model.spec,
    )
    decision = evaluation.decision
    normalized = decision.normalized_spec
    digest = spec_hash(normalized)
    token: str | None = None
    plan_id: str | None = None
    expires_at: str | None = None

    if decision.allowed:
        token = generate_token(32)
        now = utcnow()
        expires = now + PLAN_TTL
        plan = CreatePlan(
            user_id=g.user.id,
            provider=model.provider,
            spec_hash=digest,
            normalized_spec=normalized,
            policy_decision=decision.to_dict(),
            confirmation_token_hash=hash_token(token),
            expires_at=expires,
        )
        g.db.add(plan)
        g.db.flush()
        plan_id = plan.id
        expires_at = expires.isoformat()

    record_audit(
        g.db,
        action="instance.create.plan",
        outcome="success" if decision.allowed else "failure",
        user=g.user,
        provider=model.provider,
        resource_type="instance",
        resource_id=str(normalized.get("name") or ""),
        message=(
            "Free-tier policy allowed this configuration; explicit confirmation is required before provisioning."
            if decision.allowed
            else f"Provisioning blocked by free-tier policy ({decision.status})."
        ),
        details={
            "decision": decision.to_dict(),
            "spec_hash": digest,
            "catalog_version": decision.catalog_version,
        },
        ip_address=client_ip(request),
    )
    return json_no_store(
        {
            "allowed": decision.allowed,
            "status": decision.status,
            "decision": decision.to_dict(),
            "catalog_version": decision.catalog_version,
            "confirmation_token": token,
            "plan_id": plan_id,
            "expires_at": expires_at,
            "requires_confirmation": True,
        }
    )


def _record_create_failure(
    *,
    user_id: str,
    provider_id: str,
    credential_id: str,
    spec_dict: dict[str, Any],
    error: AppError,
    ip_address: str,
    idempotency_key: str | None = None,
) -> None:
    factory = current_app.extensions["session_factory"]
    try:
        with session_scope(factory) as db:
            user = db.get(User, user_id)
            if user is None:
                return
            create_operation(
                db,
                user=user,
                provider=provider_id,
                credential_id=credential_id,
                instance_external_id=str(spec_dict.get("name") or ""),
                action="create",
                status="failed",
                idempotency_key=idempotency_key,
                error_code=error.code,
                message=error.message,
                request_spec=spec_dict,
                result={"error": {"code": error.code, "message": error.message}},
                completed=True,
            )
            record_audit(
                db,
                action="instance.create.confirm",
                outcome="failure",
                user=user,
                provider=provider_id,
                resource_type="instance",
                resource_id=str(spec_dict.get("name") or ""),
                message=f"Provisioning failed: {error.message}",
                details={"error_code": error.code},
                ip_address=ip_address,
            )
    except Exception:  # noqa: BLE001
        logger.exception("Failed to record create failure")


@instances_bp.post("/confirm")
@require_auth
def confirm_instance():
    user_rate_limit("instance_confirm", limit=20, window_seconds=300)
    settings: Settings = current_app.extensions["settings"]
    providers = current_app.extensions["providers"]
    cipher = current_app.extensions["cipher"]
    ip_address = client_ip(request)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: ConfirmCreateRequest = parse_model(ConfirmCreateRequest, body)
    idem_key = model.validated_idempotency_key()

    if idem_key:
        existing_op = g.db.scalar(
            select(Operation).where(Operation.user_id == g.user.id, Operation.idempotency_key == idem_key)
        )
        if existing_op is not None:
            instance_payload = (existing_op.result or {}).get("instance")
            return json_no_store(
                {
                    "operation": operation_to_dict(existing_op),
                    "instance": instance_payload,
                    "replayed": True,
                }
            )

    token_hash = hash_token(model.confirmation_token)
    plan = g.db.scalar(
        select(CreatePlan)
        .where(CreatePlan.user_id == g.user.id, CreatePlan.confirmation_token_hash == token_hash)
        .with_for_update()
    )
    if plan is None:
        raise AppError(
            "Confirmation token is invalid. Re-run the policy check and confirm the reviewed configuration.",
            code="invalid_confirmation",
            status_code=400,
        )
    now = utcnow()
    plan_expires = plan.expires_at if plan.expires_at.tzinfo else plan.expires_at.replace(tzinfo=now.tzinfo)
    if plan.consumed_at is not None:
        raise AppError(
            "This confirmation token has already been used. Re-run the policy check to provision again.",
            code="confirmation_used",
            status_code=409,
        )
    if plan_expires <= now:
        raise AppError(
            "This confirmation token has expired. Re-run the policy check to review the configuration again.",
            code="confirmation_expired",
            status_code=400,
        )

    provider = provider_or_404(providers, plan.provider)
    evaluation = evaluate_create_for_user(
        db=g.db,
        settings=settings,
        providers=providers,
        cipher=cipher,
        user=g.user,
        provider_id=plan.provider,
        raw_spec=plan.normalized_spec,
    )
    decision = evaluation.decision
    if not decision.allowed or spec_hash(decision.normalized_spec) != plan.spec_hash:
        reason = decision.status if not decision.allowed else "spec_changed"
        plan.consumed_at = now
        record_audit(
            g.db,
            action="instance.create.confirm",
            outcome="failure",
            user=g.user,
            provider=plan.provider,
            resource_type="instance",
            resource_id=str(plan.normalized_spec.get("name") or ""),
            message=f"Provisioning blocked when re-checked before confirmation ({reason}).",
            details={"decision": decision.to_dict()},
            ip_address=ip_address,
        )
        g.db.commit()
        raise PolicyBlockedError(
            "Provisioning was blocked because the free-tier policy re-check did not pass.",
            details={"decision": decision.to_dict()},
        )

    create_spec = build_create_spec(decision)
    spec_dict = decision.normalized_spec

    # Consume the one-time token before calling the provider so concurrent or repeated
    # submissions cannot provision twice.
    plan.consumed_at = now
    g.db.commit()

    try:
        result = provider.create_instance(
            evaluation.credentials, create_spec, decision.to_dict()
        )
    except AppError as exc:
        _record_create_failure(
            user_id=g.user.id,
            provider_id=plan.provider,
            credential_id=evaluation.credential.id,
            spec_dict=spec_dict,
            error=exc,
            ip_address=ip_address,
            idempotency_key=idem_key,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected provisioning failure for %s", plan.provider)
        wrapped = ProviderError(
            "Provisioning failed unexpectedly at the provider.",
            code="provider_error",
            provider=plan.provider,
        )
        _record_create_failure(
            user_id=g.user.id,
            provider_id=plan.provider,
            credential_id=evaluation.credential.id,
            spec_dict=spec_dict,
            error=wrapped,
            ip_address=ip_address,
            idempotency_key=idem_key,
        )
        raise wrapped from exc

    instance = result.instance
    if instance is None:
        instance = Instance(
            id=result.instance_id,
            name=create_spec.name,
            provider=plan.provider,
            region=create_spec.region,
            zone=create_spec.zone or "",
            machine_type=create_spec.machine_type,
            state=result.state,
            architecture="",
            disk_type=create_spec.disk_type,
            disk_gb=create_spec.disk_gb,
            provider_metadata={"note": result.message},
        )
    cache_row = upsert_cache_instance(g.db, g.user.id, plan.provider, instance, is_demo=False)
    instance_payload = serialize_instance_row(cache_row)

    operation = create_operation(
        g.db,
        user=g.user,
        provider=plan.provider,
        credential_id=evaluation.credential.id,
        instance_external_id=result.instance_id,
        action="create",
        status="accepted" if result.accepted else "failed",
        idempotency_key=idem_key,
        provider_request_id=result.provider_request_id,
        message=result.message,
        request_spec=spec_dict,
        result={
            "accepted": bool(result.accepted),
            "state": result.state,
            "message": result.message,
            "provider_request_id": result.provider_request_id,
            "instance": instance_payload,
        },
        completed=True,
    )
    g.db.flush()
    record_audit(
        g.db,
        action="instance.create.confirm",
        outcome="success" if result.accepted else "failure",
        user=g.user,
        provider=plan.provider,
        resource_type="instance",
        resource_id=result.instance_id,
        message=result.message,
        details={
            "operation_id": operation.id,
            "provider_request_id": result.provider_request_id,
            "state": result.state,
            "spec_hash": plan.spec_hash,
        },
        ip_address=ip_address,
    )
    return json_no_store(
        {
            "operation": operation_to_dict(operation),
            "instance": instance_payload,
            "replayed": False,
        },
        201 if result.accepted else 502,
    )


# ----------------------------------------------------------------------- actions
def _free_tier_eligible_for_power(provider_id: str, inst: Instance, settings: Settings) -> tuple[bool, str]:
    if provider_id == "aws":
        if inst.machine_type not in catalog.AWS_MACHINE_TYPES:
            return False, f"Machine type '{inst.machine_type}' is not in the verified AWS free-tier catalog."
        if inst.region not in settings.aws_allowed_regions:
            return False, f"Region '{inst.region}' is not in the configured AWS allowlist."
        return True, ""
    if provider_id == "gcp":
        if inst.machine_type not in catalog.GCP_MACHINE_TYPES:
            return False, f"Machine type '{inst.machine_type}' is not in the verified GCP free-tier catalog."
        if inst.region not in catalog.GCP_REGIONS:
            return False, f"Region '{inst.region}' is not an eligible GCP Always Free region."
        return True, ""
    if provider_id == "oci":
        if inst.machine_type not in catalog.OCI_MACHINE_TYPES:
            return False, f"Shape configuration '{inst.machine_type}' is not in the verified OCI Always Free catalog."
        return True, ""
    return False, "Unsupported provider."


def _handle_demo_action(model: InstanceActionRequest, row: InstanceCache, idem_key: str | None) -> Any:
    action = model.action
    if action == "terminate":
        if not model.confirm:
            raise ValidationError(
                "Terminating a demo instance requires explicit confirmation.", code="confirmation_required"
            )
        instance_payload = serialize_instance_row(row)
        g.db.delete(row)
        state = "TERMINATED"
    else:
        new_state = {"start": "RUNNING", "stop": "STOPPED", "reboot": "RUNNING"}[action]
        row.state = new_state
        row.last_synced_at = utcnow()
        instance_payload = serialize_instance_row(row)
        state = new_state
    message = f"DEMO ONLY: {action} recorded for demo instance '{row.name}' (no cloud API was called)."
    operation = create_operation(
        g.db,
        user=g.user,
        provider=model.provider,
        credential_id=None,
        instance_external_id=model.external_id,
        action=action,
        status="accepted",
        idempotency_key=idem_key,
        message=message,
        request_spec=model.model_dump(),
        result={"demo": True, "accepted": True, "state": state, "message": message, "instance": instance_payload},
        completed=True,
    )
    g.db.flush()
    record_audit(
        g.db,
        action=f"demo.instance.{action}",
        outcome="success",
        user=g.user,
        provider=model.provider,
        resource_type="demo_instance",
        resource_id=model.external_id,
        message=message,
        details={"demo": True, "operation_id": operation.id},
        ip_address=client_ip(request),
    )
    return json_no_store(
        {
            "operation": operation_to_dict(operation),
            "instance": None if action == "terminate" else instance_payload,
            "demo": True,
            "replayed": False,
        }
    )


@instances_bp.post("/action")
@require_auth
def instance_action():
    user_rate_limit("instance_action", limit=30, window_seconds=300)
    settings: Settings = current_app.extensions["settings"]
    providers = current_app.extensions["providers"]
    cipher = current_app.extensions["cipher"]
    ip_address = client_ip(request)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: InstanceActionRequest = parse_model(InstanceActionRequest, body)
    idem_key = model.validated_idempotency_key()

    if idem_key:
        existing_op = g.db.scalar(
            select(Operation).where(Operation.user_id == g.user.id, Operation.idempotency_key == idem_key)
        )
        if existing_op is not None:
            instance_payload = (existing_op.result or {}).get("instance")
            return json_no_store(
                {"operation": operation_to_dict(existing_op), "instance": instance_payload, "replayed": True}
            )

    demo_row = g.db.scalar(
        select(InstanceCache).where(
            InstanceCache.user_id == g.user.id,
            InstanceCache.provider == model.provider,
            InstanceCache.external_id == model.external_id,
            InstanceCache.is_demo.is_(True),
        )
    )
    if demo_row is not None:
        return _handle_demo_action(model, demo_row, idem_key)

    provider = provider_or_404(providers, model.provider)
    credential = require_credential(g.db, g.user.id, model.provider)
    credentials = decrypt_credential(cipher, credential)

    try:
        inst = provider.get_instance(credentials, model.external_id)
    except AppError as exc:
        _audit_failure(
            f"instance.{model.action}",
            provider=model.provider,
            message=exc.message,
            details={"error_code": exc.code, "stage": "lookup"},
            resource_id=model.external_id,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected failure reading instance before %s", model.action)
        raise ProviderError("Provider request failed unexpectedly.", code="provider_error", provider=model.provider) from exc

    if model.action == "terminate" and not model.confirm:
        raise ValidationError(
            "Terminating an instance requires explicit confirmation (confirm=true).", code="confirmation_required"
        )

    if model.action in {"start", "reboot"}:
        eligible, reason = _free_tier_eligible_for_power(model.provider, inst, settings)
        if not eligible:
            record_audit(
                g.db,
                action=f"instance.{model.action}",
                outcome="blocked",
                user=g.user,
                provider=model.provider,
                resource_type="instance",
                resource_id=model.external_id,
                message=f"{model.action} blocked by free-tier policy: {reason}",
                details={"machine_type": inst.machine_type, "region": inst.region, "state": inst.state},
                ip_address=ip_address,
            )
            g.db.commit()
            raise PolicyBlockedError(
                f"{reason} Starting or rebooting non-catalog resources is blocked; stopping or terminating them is still allowed.",
                details={"machine_type": inst.machine_type, "region": inst.region},
            )

    action_method = {
        "start": provider.start_instance,
        "stop": provider.stop_instance,
        "reboot": provider.reboot_instance,
        "terminate": provider.terminate_instance,
    }[model.action]
    try:
        result = action_method(credentials, model.external_id)
    except AppError as exc:
        _audit_failure(
            f"instance.{model.action}",
            provider=model.provider,
            message=exc.message,
            details={"error_code": exc.code},
            resource_id=model.external_id,
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected failure during %s action", model.action)
        wrapped = ProviderError(
            "Provider request failed unexpectedly.", code="provider_error", provider=model.provider
        )
        _audit_failure(
            f"instance.{model.action}",
            provider=model.provider,
            message=wrapped.message,
            details={"error_code": wrapped.code},
            resource_id=model.external_id,
        )
        raise wrapped from exc

    cache_row = g.db.scalar(
        select(InstanceCache).where(
            InstanceCache.user_id == g.user.id,
            InstanceCache.provider == model.provider,
            InstanceCache.external_id == model.external_id,
            InstanceCache.is_demo.is_(False),
        )
    )
    instance_payload: dict[str, Any] | None = None
    if model.action == "terminate":
        if cache_row is not None:
            instance_payload = serialize_instance_row(cache_row)
            g.db.delete(cache_row)
    elif cache_row is not None:
        cache_row.state = result.state
        cache_row.last_synced_at = utcnow()
        instance_payload = serialize_instance_row(cache_row)

    operation = create_operation(
        g.db,
        user=g.user,
        provider=model.provider,
        credential_id=credential.id,
        instance_external_id=model.external_id,
        action=model.action,
        status="accepted" if result.accepted else "failed",
        idempotency_key=idem_key,
        provider_request_id=result.provider_request_id,
        message=result.message,
        request_spec={"external_id": model.external_id, "action": model.action},
        result={
            "accepted": bool(result.accepted),
            "state": result.state,
            "message": result.message,
            "provider_request_id": result.provider_request_id,
            "instance": instance_payload,
        },
        completed=True,
    )
    g.db.flush()
    record_audit(
        g.db,
        action=f"instance.{model.action}",
        outcome="success" if result.accepted else "failure",
        user=g.user,
        provider=model.provider,
        resource_type="instance",
        resource_id=model.external_id,
        message=result.message,
        details={"operation_id": operation.id, "state": result.state, "provider_request_id": result.provider_request_id},
        ip_address=ip_address,
    )
    return json_no_store(
        {
            "operation": operation_to_dict(operation),
            "instance": None if model.action == "terminate" else instance_payload,
            "demo": False,
            "replayed": False,
        }
    )


# -------------------------------------------------------------------------- demo
@instances_bp.post("/demo")
@require_auth
def seed_demo():
    settings: Settings = current_app.extensions["settings"]
    if not settings.demo_mode_enabled:
        raise ForbiddenError("Demo mode is disabled on this server.", code="demo_disabled")
    user_rate_limit("demo_seed", limit=20, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: DemoSeedRequest = parse_model(DemoSeedRequest, body)
    requested = [model.provider] if model.provider else list(DEMO_PROVIDERS)

    current_demo_count = len(
        g.db.scalars(
            select(InstanceCache).where(InstanceCache.user_id == g.user.id, InstanceCache.is_demo.is_(True))
        ).all()
    )
    created: list[InstanceCache] = []
    for provider_id in requested:
        existing = g.db.scalar(
            select(InstanceCache).where(
                InstanceCache.user_id == g.user.id,
                InstanceCache.provider == provider_id,
                InstanceCache.is_demo.is_(True),
            )
        )
        if existing is not None or current_demo_count >= 9:
            continue
        defaults = DEMO_DEFAULTS[provider_id]
        suffix = generate_token(6).lower().replace("_", "").replace("-", "")[:8]
        name = f"demo-{provider_id}-{suffix}"
        external_id = f"demo-{provider_id}-{suffix}"
        inst = Instance(
            id=external_id,
            name=name,
            provider=provider_id,
            region=defaults["region"],
            zone=defaults["zone"],
            machine_type=defaults["machine_type"],
            state="RUNNING",
            architecture=defaults["architecture"],
            private_ip=defaults["private_ip"],
            public_ip=None,
            disk_type=defaults["disk_type"],
            disk_gb=defaults["disk_gb"],
            provider_metadata={
                "demo": True,
                "note": "Demo data only - not a real cloud resource. No cloud API was called.",
            },
        )
        row = upsert_cache_instance(g.db, g.user.id, provider_id, inst, is_demo=True)
        row.provider_metadata = {
            "demo": True,
            "note": "Demo data only - not a real cloud resource. No cloud API was called.",
        }
        created.append(row)
        current_demo_count += 1

    record_audit(
        g.db,
        action="demo.seed",
        outcome="success",
        user=g.user,
        message="Seeded clearly labelled demo instances (not real cloud resources).",
        details={"demo": True, "providers": [row.provider for row in created]},
        ip_address=client_ip(request),
    )
    return json_no_store(
        {
            "instances": [serialize_instance_row(row) for row in created],
            "demo": True,
            "notice": "Demo data only - not real cloud resources. No cloud provider was contacted.",
        },
        201,
    )


@instances_bp.delete("/demo")
@require_auth
def clear_demo():
    user_rate_limit("demo_clear", limit=20, window_seconds=300)
    rows = g.db.scalars(
        select(InstanceCache).where(InstanceCache.user_id == g.user.id, InstanceCache.is_demo.is_(True))
    ).all()
    removed = len(rows)
    g.db.execute(
        delete(InstanceCache).where(InstanceCache.user_id == g.user.id, InstanceCache.is_demo.is_(True))
    )
    record_audit(
        g.db,
        action="demo.clear",
        outcome="success",
        user=g.user,
        message=f"Removed {removed} demo instance record(s).",
        details={"demo": True, "removed": removed},
        ip_address=client_ip(request),
    )
    return json_no_store({"ok": True, "removed": removed})
