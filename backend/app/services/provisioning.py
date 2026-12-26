"""Shared creation evaluation flow used by both plan and confirmation endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from ..config import Settings
from ..errors import AppError, ValidationError
from ..models import ProviderCredential, User
from ..policies import (
    STATUS_BLOCKED,
    STATUS_REQUIRES_VERIFICATION,
    PolicyCheck,
    PolicyDecision,
    evaluate_create,
    spec_hash,
)
from ..providers.base import AccountEligibility, AccountUsage, CloudProvider
from ..security.crypto import CredentialCipher
from .credentials import decrypt_credential, provider_or_404, require_credential


@dataclass
class CreateEvaluation:
    decision: PolicyDecision
    credential: ProviderCredential
    credentials: dict[str, Any]
    image: dict[str, Any] | None


def evaluate_create_for_user(
    *,
    db: Session,
    settings: Settings,
    providers: dict[str, CloudProvider],
    cipher: CredentialCipher,
    user: User,
    provider_id: str,
    raw_spec: dict[str, Any],
) -> CreateEvaluation:
    provider = provider_or_404(providers, provider_id)
    credential = require_credential(db, user.id, provider_id)
    credentials = decrypt_credential(cipher, credential)

    context_errors: list[str] = []
    usage: AccountUsage | None
    try:
        usage = provider.get_account_usage(credentials)
    except AppError as exc:
        usage = None
        context_errors.append(f"account usage could not be read ({exc.message})")
    except Exception:  # noqa: BLE001
        usage = None
        context_errors.append("account usage could not be read")

    eligibility: AccountEligibility | None
    try:
        eligibility = provider.get_account_eligibility(credentials, credential.credential_metadata or {})
    except AppError as exc:
        eligibility = None
        context_errors.append(f"account eligibility could not be verified ({exc.message})")
    except Exception:  # noqa: BLE001
        eligibility = None
        context_errors.append("account eligibility could not be verified")

    image: dict[str, Any] | None = None
    region = str(raw_spec.get("region", "") or "").strip()
    image_ref = str(raw_spec.get("image_id", "") or "").strip()
    if region and image_ref:
        try:
            for option in provider.list_images(credentials, region):
                if option.id == image_ref or option.name == image_ref:
                    image = option.to_dict()
                    break
        except AppError as exc:
            context_errors.append(f"image could not be verified ({exc.message})")
        except Exception:  # noqa: BLE001
            context_errors.append("image could not be verified")

    decision = evaluate_create(
        provider=provider_id,
        raw_spec=raw_spec,
        account_eligibility=eligibility,
        usage=usage if usage is not None else AccountUsage(),
        settings=settings,
        image=image,
    )

    if context_errors:
        for message in context_errors:
            decision.checks.append(
                PolicyCheck(
                    "provider_context",
                    STATUS_REQUIRES_VERIFICATION,
                    f"Blocked because {message}. Provisioning fails closed when provider state cannot be verified.",
                    True,
                )
            )
        decision.allowed = False
        decision.status = STATUS_REQUIRES_VERIFICATION
    elif not decision.allowed:
        # Keep the highest-priority blocking status from the engine.
        pass
    return CreateEvaluation(decision=decision, credential=credential, credentials=credentials, image=image)


def build_create_spec(decision: PolicyDecision):
    from ..providers.base import InstanceCreateSpec

    spec = decision.normalized_spec
    if not decision.allowed or spec_hash(spec) == "":
        raise ValidationError("Cannot build a create spec from a blocked policy decision.")
    return InstanceCreateSpec(
        name=spec["name"],
        region=spec["region"],
        zone=spec.get("zone"),
        machine_type=spec["machine_type"],
        image_id=spec["image_id"],
        disk_type=spec["disk_type"],
        disk_gb=int(spec["disk_gb"]),
        assign_public_ip=bool(spec.get("assign_public_ip", False)),
        subnet_id=spec.get("subnet_id"),
        security_group_ids=list(spec.get("security_group_ids") or []),
    )


__all__ = [
    "CreateEvaluation",
    "STATUS_BLOCKED",
    "build_create_spec",
    "evaluate_create_for_user",
]
