"""Executive Command Center API routes."""

from __future__ import annotations

from flask import Blueprint, current_app, g, request
from sqlalchemy import select

from ..auth.service import json_no_store, require_auth
from ..errors import AppError
from ..models import ProviderCredential
from ..services.executive import PROVIDER_OPTIONS, WINDOW_OPTIONS, build_overview

executive_bp = Blueprint("executive", __name__, url_prefix="/api/executive")


@executive_bp.get("/overview")
@require_auth
def executive_overview():
    window = (request.args.get("window") or "7d").strip().lower()
    provider = (request.args.get("provider") or "all").strip().lower()
    if window not in WINDOW_OPTIONS:
        raise AppError(
            "Unsupported time window.",
            code="invalid_filter",
            status_code=400,
            details={"allowed_windows": list(WINDOW_OPTIONS.keys())},
        )
    if provider not in PROVIDER_OPTIONS:
        raise AppError(
            "Unsupported provider filter.",
            code="invalid_filter",
            status_code=400,
            details={"allowed_providers": list(PROVIDER_OPTIONS)},
        )
    payload = build_overview(
        g.db,
        settings=current_app.extensions["settings"],
        metrics=current_app.extensions.get("metrics"),
        engine=current_app.extensions.get("engine"),
        user_id=g.user.id,
        window=window,
        provider=provider,
    )
    # Keep the payload behaviour explicit: provider_options are static; expose discovered
    # providers separately for UI convenience without altering metric values.
    payload["connected_provider_ids"] = [
        row for row in g.db.scalars(
            select(ProviderCredential.provider)
            .where(ProviderCredential.user_id == g.user.id)
            .order_by(ProviderCredential.provider)
        ).all()
    ]
    return json_no_store(payload)
