"""Database-backed fixed-window rate limiting.

Each call runs in its own short transaction so rejected attempts are still counted,
even if the surrounding request later fails and rolls back.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import timedelta

from flask import current_app
from sqlalchemy import delete, func, select

from ..errors import RateLimitError
from ..models import RateLimitEvent, utcnow

logger = logging.getLogger(__name__)

_PRUNE_OLDER_THAN = timedelta(days=1)


def client_ip(request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        # Render / reverse proxies append the real client first in the chain.
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:64]
    return (request.remote_addr or "unknown")[:64]


def _bucket_key(kind: str, identifier: str) -> str:
    digest = hashlib.sha256(f"{kind}:{identifier}".encode()).hexdigest()
    return f"{kind}:{digest}"[:255]


def enforce_rate_limit(kind: str, identifier: str, *, limit: int, window_seconds: int) -> None:
    settings = current_app.extensions["settings"]
    if not getattr(settings, "rate_limit_enabled", True) or limit <= 0:
        return
    factory = current_app.extensions["session_factory"]
    bucket = _bucket_key(kind, identifier)
    now = utcnow()
    cutoff = now - timedelta(seconds=window_seconds)
    db = factory()
    try:
        count = db.scalar(
            select(func.count())
            .select_from(RateLimitEvent)
            .where(RateLimitEvent.bucket == bucket, RateLimitEvent.created_at >= cutoff)
        )
        if (count or 0) >= limit:
            oldest = db.scalar(
                select(func.min(RateLimitEvent.created_at)).where(
                    RateLimitEvent.bucket == bucket, RateLimitEvent.created_at >= cutoff
                )
            )
            retry_after = window_seconds
            if oldest is not None:
                oldest_aware = oldest if oldest.tzinfo else oldest.replace(tzinfo=now.tzinfo)
                retry_after = max(1, int((oldest_aware + timedelta(seconds=window_seconds) - now).total_seconds()))
            raise RateLimitError(
                "Too many requests. Please wait and try again.",
                details={"retry_after_seconds": retry_after},
            )
        db.add(RateLimitEvent(bucket=bucket, created_at=now))
        if count is not None and count == 0:
            # Occasional opportunistic pruning of old rows for this bucket only.
            db.execute(delete(RateLimitEvent).where(RateLimitEvent.bucket == bucket, RateLimitEvent.created_at < now - _PRUNE_OLDER_THAN))
        db.commit()
    except RateLimitError:
        db.rollback()
        raise
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Rate limit bookkeeping failed; allowing request")
    finally:
        db.close()
