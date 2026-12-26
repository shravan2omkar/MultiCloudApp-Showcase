"""Tenant-scoped credential storage and validation workflows."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import CredentialError, NotFoundError, ProviderError, ValidationError
from ..models import ProviderCredential, utcnow
from ..providers import get_provider
from ..providers.base import CloudProvider, CredentialValidationResult
from ..security.crypto import CredentialCipher

MAX_FIELD_LEN = 20000
ALLOWED_CREDENTIAL_FIELDS: dict[str, set[str]] = {
    "aws": {"aws_access_key_id", "aws_secret_access_key", "aws_session_token"},
    "gcp": {"service_account_json", "project_id"},
    "oci": {"tenancy_ocid", "user_ocid", "fingerprint", "private_key", "region", "compartment_ocid", "passphrase"},
}
REQUIRED_CREDENTIAL_FIELDS: dict[str, set[str]] = {
    "aws": {"aws_access_key_id", "aws_secret_access_key"},
    "gcp": {"service_account_json"},
    "oci": {"tenancy_ocid", "user_ocid", "fingerprint", "private_key", "region"},
}
# Metadata keys that are safe to persist and show back to the owning user.
_SAFE_METADATA_KEYS = {
    "account_id",
    "arn",
    "project_id",
    "project_number",
    "client_email",
    "tenancy_ocid",
    "user_ocid",
    "user_name",
    "home_region",
    "regions",
    "compartment_ocid",
    "billing_enabled",
}


def sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(metadata, dict):
        return {}
    clean: dict[str, Any] = {}
    for key, value in metadata.items():
        if key not in _SAFE_METADATA_KEYS:
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[key] = value if not isinstance(value, str) else value[:300]
        elif isinstance(value, list):
            clean[key] = [str(item)[:120] for item in value[:40]]
    return clean


def normalize_credentials(provider: str, raw: Any) -> dict[str, Any]:
    """Validate shape and strip unknown fields. Never log the input."""
    if provider not in ALLOWED_CREDENTIAL_FIELDS:
        raise ValidationError("Unsupported provider.")
    if not isinstance(raw, dict):
        raise ValidationError("credentials must be an object.")
    allowed = ALLOWED_CREDENTIAL_FIELDS[provider]
    unknown = set(raw.keys()) - allowed
    if unknown:
        raise ValidationError(
            f"Unexpected credential field(s) for {provider}: {', '.join(sorted(unknown))[:200]}"
        )
    normalized: dict[str, Any] = {}
    for key in allowed:
        value = raw.get(key)
        if value is None:
            continue
        if key == "service_account_json":
            if isinstance(value, str):
                try:
                    parsed = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise ValidationError("service_account_json must be valid JSON.") from exc
            elif isinstance(value, dict):
                parsed = value
            else:
                raise ValidationError("service_account_json must be a JSON object or string.")
            if not isinstance(parsed, dict):
                raise ValidationError("service_account_json must be a JSON object.")
            if parsed.get("type") != "service_account":
                raise ValidationError("service_account_json must be a service account key (type=service_account).")
            for required in ("client_email", "private_key", "project_id"):
                if not str(parsed.get(required, "") or "").strip():
                    raise ValidationError(f"service_account_json is missing '{required}'.")
            text = json.dumps(parsed, separators=(",", ":"))
            if len(text) > MAX_FIELD_LEN:
                raise ValidationError("service_account_json is too large.")
            normalized[key] = text
            continue
        text = str(value).strip()
        if not text:
            continue
        if len(text) > MAX_FIELD_LEN:
            raise ValidationError(f"{key} is too large.")
        normalized[key] = text
    missing = REQUIRED_CREDENTIAL_FIELDS[provider] - set(normalized.keys())
    if missing:
        raise ValidationError(f"Missing required credential field(s) for {provider}: {', '.join(sorted(missing))}")
    return normalized


def get_credential(db: Session, user_id: str, provider: str) -> ProviderCredential | None:
    return db.scalar(
        select(ProviderCredential).where(
            ProviderCredential.user_id == user_id, ProviderCredential.provider == provider
        )
    )


def require_credential(db: Session, user_id: str, provider: str) -> ProviderCredential:
    credential = get_credential(db, user_id, provider)
    if credential is None:
        raise CredentialError(
            f"No {provider.upper()} credential is connected. Connect and validate credentials first.",
            code="credential_not_connected",
        )
    return credential


def decrypt_credential(cipher: CredentialCipher, credential: ProviderCredential) -> dict[str, Any]:
    try:
        return cipher.decrypt(
            credential.ciphertext,
            credential.nonce,
            aad=CredentialCipher.associated_data(credential.user_id, credential.provider),
        )
    except Exception as exc:  # noqa: BLE001
        raise CredentialError(
            "Stored credential could not be decrypted. It may have been encrypted with a different master key; "
            "reconnect the provider.",
            code="credential_decrypt_failed",
        ) from exc


def credential_public_dict(credential: ProviderCredential) -> dict[str, Any]:
    return {
        "provider": credential.provider,
        "label": credential.label,
        "status": credential.validation_status,
        "message": credential.validation_message,
        "last_validated_at": credential.last_validated_at.isoformat() if credential.last_validated_at else None,
        "created_at": credential.created_at.isoformat() if credential.created_at else None,
        "updated_at": credential.updated_at.isoformat() if credential.updated_at else None,
        "metadata": sanitize_metadata(credential.credential_metadata),
    }


def validate_with_provider(provider: CloudProvider, credentials: dict[str, Any]) -> CredentialValidationResult:
    try:
        result = provider.validate_credentials(credentials)
    except CredentialError as exc:
        return CredentialValidationResult(False, exc.message)
    except ProviderError as exc:
        return CredentialValidationResult(False, f"Credential validation could not complete: {exc.message}")
    except ValidationError as exc:
        return CredentialValidationResult(False, exc.message)
    except Exception:  # noqa: BLE001
        return CredentialValidationResult(False, "Credential validation failed due to an unexpected provider error.")
    if not isinstance(result, CredentialValidationResult):
        return CredentialValidationResult(False, "Provider returned an unexpected validation result.")
    message = str(result.message or "")[:500]
    return CredentialValidationResult(bool(result.valid), message, sanitize_metadata(result.metadata))


def save_credential(
    db: Session,
    cipher: CredentialCipher,
    *,
    user_id: str,
    provider: str,
    label: str,
    credentials: dict[str, Any],
    validation: CredentialValidationResult,
) -> ProviderCredential:
    if not validation.valid:
        raise ValidationError(validation.message or "Credential validation failed.", code="credential_invalid")
    ciphertext, nonce = cipher.encrypt(
        credentials, aad=CredentialCipher.associated_data(user_id, provider)
    )
    now = utcnow()
    existing = get_credential(db, user_id, provider)
    if existing is None:
        existing = ProviderCredential(user_id=user_id, provider=provider)
        db.add(existing)
    existing.label = (label or "").strip()[:80]
    existing.ciphertext = ciphertext
    existing.nonce = nonce
    existing.key_version = CredentialCipher.KEY_VERSION
    existing.credential_metadata = sanitize_metadata(validation.metadata)
    existing.validation_status = "validated"
    existing.validation_message = validation.message[:500]
    existing.last_validated_at = now
    existing.updated_at = now
    return existing


def delete_credential(db: Session, user_id: str, provider: str) -> None:
    credential = get_credential(db, user_id, provider)
    if credential is None:
        raise NotFoundError(f"No {provider.upper()} credential is connected.")
    db.delete(credential)


def provider_or_404(providers: dict[str, CloudProvider], provider_id: str) -> CloudProvider:
    provider = get_provider(providers, provider_id)
    if provider is None:
        raise NotFoundError(f"Unsupported provider '{provider_id}'.", code="provider_not_found")
    return provider
