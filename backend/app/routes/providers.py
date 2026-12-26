"""Provider discovery and eligibility routes (tenant scoped)."""

from __future__ import annotations

import logging

from flask import Blueprint, current_app, g, request

from ..auth.service import json_no_store, require_auth, user_rate_limit
from ..errors import AppError, ProviderError, ValidationError
from ..services.credentials import decrypt_credential, provider_or_404, require_credential

logger = logging.getLogger(__name__)

providers_bp = Blueprint("providers", __name__, url_prefix="/api/providers")


def _provider_and_credentials(provider_id: str):
    provider = provider_or_404(current_app.extensions["providers"], provider_id)
    credential = require_credential(g.db, g.user.id, provider_id)
    credentials = decrypt_credential(current_app.extensions["cipher"], credential)
    return provider, credential, credentials


@providers_bp.get("/<provider>/eligibility")
@require_auth
def provider_eligibility(provider_id: str):
    provider, credential, credentials = _provider_and_credentials(provider_id)
    try:
        eligibility = provider.get_account_eligibility(credentials, credential.credential_metadata or {})
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Eligibility lookup failed for %s: %s", provider_id, exc.__class__.__name__)
        raise ProviderError(
            "Provider eligibility check failed.", code="eligibility_failed", provider=provider_id
        ) from exc
    return json_no_store({"provider": provider_id, "eligibility": eligibility.to_dict()})


@providers_bp.get("/<provider>/regions")
@require_auth
def provider_regions(provider_id: str):
    user_rate_limit("provider_discovery", limit=120, window_seconds=300)
    provider, _credential, credentials = _provider_and_credentials(provider_id)
    regions = provider.list_regions(credentials)
    return json_no_store({"provider": provider_id, "regions": [region.to_dict() for region in regions]})


@providers_bp.get("/<provider>/machine-types")
@require_auth
def provider_machine_types(provider_id: str):
    user_rate_limit("provider_discovery", limit=120, window_seconds=300)
    region = (request.args.get("region") or "").strip()
    if not region:
        raise ValidationError("The 'region' query parameter is required.")
    provider, _credential, credentials = _provider_and_credentials(provider_id)
    machine_types = provider.list_machine_types(credentials, region)
    return json_no_store(
        {"provider": provider_id, "region": region, "machine_types": [mt.to_dict() for mt in machine_types]}
    )


@providers_bp.get("/<provider>/images")
@require_auth
def provider_images(provider_id: str):
    user_rate_limit("provider_discovery", limit=120, window_seconds=300)
    region = (request.args.get("region") or "").strip()
    if not region:
        raise ValidationError("The 'region' query parameter is required.")
    provider, _credential, credentials = _provider_and_credentials(provider_id)
    images = provider.list_images(credentials, region)
    return json_no_store({"provider": provider_id, "region": region, "images": [image.to_dict() for image in images]})
