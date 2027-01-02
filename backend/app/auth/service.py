"""Session lifecycle, auth decorators and tenant-scoped request helpers."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any
from urllib.parse import urlparse

from flask import current_app, g, jsonify, request
from sqlalchemy import select

from ..config import Settings
from ..errors import CredentialError, ForbiddenError, UnauthorizedError
from ..models import OAuthState, User, UserSession, utcnow
from ..security.ratelimit import client_ip, enforce_rate_limit
from ..security.tokens import generate_token, hash_token, tokens_equal
from ..services.showcase import is_showcase_user

logger = logging.getLogger(__name__)

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Exact mutation paths still allowed for the shared read-only showcase tenant.
# /api/agent/ask is stateless (no database writes, no audit rows, no approvals)
# so showcase visitors can try the grounded agent without gaining any write path.
SHOWCASE_ALLOWED_MUTATIONS = frozenset({"/api/auth/logout", "/api/agent/ask"})


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def user_public_dict(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "avatar_url": user.avatar_url,
        "is_admin": bool(user.is_admin),
        "email_verified": bool(getattr(user, "email_verified", False)),
        "has_password": bool(getattr(user, "password_hash", None)),
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def create_session(
    db,
    user: User,
    *,
    settings: Settings,
    request_obj,
) -> tuple[str, UserSession]:
    raw_token = generate_token(32)
    csrf_token = generate_token(32)
    now = utcnow()
    row = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        csrf_token=csrf_token,
        created_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
        ip_address=client_ip(request_obj),
        user_agent=(request_obj.headers.get("User-Agent") or "")[:400] or None,
    )
    db.add(row)
    user.last_login_at = now
    return raw_token, row


def set_session_cookie(response, settings: Settings, raw_token: str):
    response.set_cookie(
        settings.session_cookie_name,
        raw_token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=bool(settings.cookie_secure),
        samesite=settings.cookie_samesite if settings.cookie_samesite in {"Lax", "Strict", "None"} else "Lax",
        path="/",
    )
    return response


def clear_session_cookie(response, settings: Settings):
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=bool(settings.cookie_secure),
        httponly=True,
        samesite=settings.cookie_samesite if settings.cookie_samesite in {"Lax", "Strict", "None"} else "Lax",
    )
    return response


def load_session(db, settings: Settings, request_obj) -> tuple[User, UserSession] | None:
    raw_token = request_obj.cookies.get(settings.session_cookie_name)
    if not raw_token or len(raw_token) > 256:
        return None
    row = db.scalar(
        select(UserSession).where(UserSession.token_hash == hash_token(raw_token))
    )
    if row is None or row.revoked_at is not None:
        return None
    expires = as_utc(row.expires_at)
    if expires is None or expires <= utcnow():
        return None
    user = db.get(User, row.user_id)
    if user is None:
        return None
    return user, row


def origin_allowed(settings: Settings, request_obj) -> bool:
    origin = request_obj.headers.get("Origin")
    if not origin:
        return True
    allowed = {o.rstrip("/") for o in settings.cors_origins}
    allowed.update({settings.frontend_url.rstrip("/"), settings.backend_url.rstrip("/")})
    if origin.rstrip("/") in allowed:
        return True
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme in {"http", "https"} and parsed.netloc == request_obj.host:
        return True
    return False


def _verify_csrf(row: UserSession, request_obj) -> None:
    supplied = request_obj.headers.get("X-CSRF-Token", "")
    if not supplied or not tokens_equal(supplied, row.csrf_token):
        raise ForbiddenError("CSRF token is missing or invalid. Refresh the page and try again.", code="csrf_failed")


def require_auth(fn: Callable) -> Callable:
    """Authenticate the session, enforce CSRF/origin on mutations, manage the DB session."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        settings: Settings = current_app.extensions["settings"]
        factory = current_app.extensions["session_factory"]
        db = factory()
        try:
            loaded = load_session(db, settings, request)
            if loaded is None:
                raise UnauthorizedError("Sign in is required.", code="not_authenticated")
            user, session_row = loaded
            if request.method in MUTATING_METHODS:
                if is_showcase_user(user) and request.path.rstrip("/") not in SHOWCASE_ALLOWED_MUTATIONS:
                    raise ForbiddenError(
                        "The public showcase workspace is read-only. Sign in with your own account to make changes.",
                        code="showcase_read_only",
                    )
                if not origin_allowed(settings, request):
                    raise ForbiddenError("Request origin is not allowed.", code="origin_not_allowed")
                _verify_csrf(session_row, request)
            g.db = db
            g.user = user
            g.session_row = session_row
            result = fn(*args, **kwargs)
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    return wrapper


def auth_context(db, settings: Settings, request_obj) -> tuple[User, UserSession] | None:
    """Optional auth helper for endpoints that work signed-out too."""
    return load_session(db, settings, request_obj)


def rate_limit(kind: str, identifier: str, *, limit: int, window_seconds: int) -> None:
    enforce_rate_limit(kind, identifier, limit=limit, window_seconds=window_seconds)


def user_rate_limit(kind: str, *, limit: int, window_seconds: int) -> None:
    enforce_rate_limit(kind, g.user.id, limit=limit, window_seconds=window_seconds)


def ip_rate_limit(kind: str, *, limit: int, window_seconds: int) -> None:
    enforce_rate_limit(kind, client_ip(request), limit=limit, window_seconds=window_seconds)


def upsert_oauth_user(
    db,
    *,
    provider: str,
    sub: str,
    email: str,
    name: str,
    avatar_url: str | None,
    settings: Settings,
) -> User:
    email = email.strip().lower()
    if not email or "@" not in email:
        raise CredentialError("A verified email address is required to sign in.")
    sub_attr = "google_sub" if provider == "google" else "github_sub"
    sub_col = User.google_sub if provider == "google" else User.github_sub
    user = db.scalar(select(User).where(sub_col == sub))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            # Only link if this email is not already linked to a different identity.
            existing_sub = getattr(user, sub_attr)
            if existing_sub and existing_sub != sub:
                raise CredentialError("This email is already linked to a different sign-in identity.")
            setattr(user, sub_attr, sub)
            if not user.name and name:
                user.name = name[:200]
            if not user.avatar_url and avatar_url:
                user.avatar_url = avatar_url[:1000]
        else:
            user = User(
                email=email,
                name=(name or email.split("@")[0])[:200],
                avatar_url=(avatar_url or "")[:1000] or None,
                is_admin=email in settings.admin_emails,
                google_sub=sub if provider == "google" else None,
                github_sub=sub if provider == "github" else None,
                email_verified=True,
                email_verified_at=utcnow(),
            )
            db.add(user)
            db.flush()
    else:
        if not user.name and name:
            user.name = name[:200]
        if avatar_url:
            user.avatar_url = (avatar_url or "")[:1000] or None
        if email in settings.admin_emails:
            user.is_admin = True
    # OAuth providers in this flow only return verified emails.
    if not getattr(user, "email_verified", False):
        user.email_verified = True
        user.email_verified_at = utcnow()
    user.last_login_at = utcnow()
    return user


def upsert_dev_user(db, *, email: str, name: str, settings: Settings) -> User:
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(
            email=email,
            name=(name or email.split("@")[0])[:200],
            is_admin=email in settings.admin_emails,
            email_verified=True,
            email_verified_at=utcnow(),
        )
        db.add(user)
        db.flush()
    elif name:
        user.name = name[:200]
    user.last_login_at = utcnow()
    return user


def cleanup_expired_oauth_states(db) -> None:
    from sqlalchemy import delete

    cutoff = utcnow() - timedelta(days=1)
    db.execute(delete(OAuthState).where(OAuthState.expires_at < cutoff))


def json_no_store(payload: dict[str, Any], status: int = 200):
    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response
