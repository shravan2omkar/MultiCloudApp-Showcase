"""Authentication routes: OAuth (Google/GitHub), dev login, session and profile."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from flask import Blueprint, current_app, g, jsonify, redirect, request

from ..config import Settings
from ..db import session_scope
from ..errors import AppError, NotFoundError
from ..models import OAuthState, utcnow
from ..schemas import DevLoginRequest, ProfileUpdateRequest, parse_model
from ..security.ratelimit import client_ip
from ..security.tokens import generate_token
from ..services.audit import record_audit
from . import oauth
from .service import (
    as_utc,
    auth_context,
    clear_session_cookie,
    create_session,
    ip_rate_limit,
    json_no_store,
    require_auth,
    set_session_cookie,
    upsert_dev_user,
    upsert_oauth_user,
    user_public_dict,
)

logger = logging.getLogger(__name__)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _settings() -> Settings:
    return current_app.extensions["settings"]


def _providers_status(settings: Settings) -> dict[str, bool]:
    return {
        "google": oauth.google_configured(settings),
        "github": oauth.github_configured(settings),
        "dev": bool(settings.dev_auth_enabled and not settings.is_production),
    }


def _safe_next(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return "/app"
    if len(raw) > 300 or not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return "/app"
    return raw


def _frontend_url(settings: Settings, path: str) -> str:
    return f"{settings.frontend_url.rstrip('/')}{path}"


def _new_state(provider: str, code_verifier: str | None = None) -> str:
    state = generate_token(24)
    target = _safe_next(request.args.get("next"))
    with session_scope(current_app.extensions["session_factory"]) as db:
        db.add(
            OAuthState(
                state=state,
                provider=provider,
                code_verifier=code_verifier,
                redirect_to=target,
                expires_at=utcnow() + timedelta(minutes=10),
            )
        )
    return state


def _consume_state(provider: str, state: str) -> tuple[str, str | None]:
    """Validate and consume a one-time OAuth state value."""
    if not state or len(state) > 200:
        raise oauth.OAuthError("Sign-in session is invalid or expired.", code="state_invalid")
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        row = db.get(OAuthState, state)
        if row is None or row.provider != provider or row.used_at is not None:
            raise oauth.OAuthError("Sign-in session is invalid or expired.", code="state_invalid")
        expires = as_utc(row.expires_at)
        if expires is None or expires <= utcnow():
            raise oauth.OAuthError("Sign-in session expired. Please try again.", code="state_invalid")
        row.used_at = utcnow()
        return _safe_next(row.redirect_to), row.code_verifier


@auth_bp.get("/providers")
def auth_providers():
    return jsonify({"providers": _providers_status(_settings())})


@auth_bp.get("/google/login")
def google_login():
    settings = _settings()
    ip_rate_limit("oauth_login", limit=60, window_seconds=300)
    if not oauth.google_configured(settings):
        return (
            jsonify(
                {
                    "error": {
                        "code": "oauth_not_configured",
                        "message": "Google sign-in is not configured on this server.",
                    }
                }
            ),
            503,
        )
    verifier, challenge = oauth.make_pkce_pair()
    state = _new_state("google", verifier)
    return redirect(oauth.google_authorize_url(settings, state, challenge))


@auth_bp.get("/github/login")
def github_login():
    settings = _settings()
    ip_rate_limit("oauth_login", limit=60, window_seconds=300)
    if not oauth.github_configured(settings):
        return (
            jsonify(
                {
                    "error": {
                        "code": "oauth_not_configured",
                        "message": "GitHub sign-in is not configured on this server.",
                    }
                }
            ),
            503,
        )
    state = _new_state("github")
    return redirect(oauth.github_authorize_url(settings, state))


def _complete_login(
    provider: str,
    *,
    sub: str,
    email: str,
    name: str,
    avatar_url: str | None,
    next_path: str,
) -> Any:
    settings = _settings()
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        user = upsert_oauth_user(
            db,
            provider=provider,
            sub=sub,
            email=email,
            name=name,
            avatar_url=avatar_url,
            settings=settings,
        )
        raw_token, _session_row = create_session(db, user, settings=settings, request_obj=request)
        record_audit(
            db,
            action="auth.login",
            outcome="success",
            user=user,
            provider=provider,
            message=f"Signed in with {provider}.",
            details={"method": provider},
            ip_address=client_ip(request),
        )
        response = redirect(_frontend_url(settings, next_path))
        set_session_cookie(response, settings, raw_token)
        return response


def _oauth_failure_redirect(provider: str, error: AppError) -> Any:
    settings = _settings()
    factory = current_app.extensions["session_factory"]
    try:
        with session_scope(factory) as db:
            record_audit(
                db,
                action="auth.login",
                outcome="failure",
                provider=provider,
                message=error.message,
                details={"method": provider, "code": getattr(error, "code", "oauth_failed")},
                ip_address=client_ip(request),
            )
    except Exception:  # noqa: BLE001
        logger.exception("Could not record OAuth failure audit")
    return redirect(_frontend_url(settings, f"/login?error={getattr(error, 'code', 'oauth_failed')}"))


@auth_bp.get("/google/callback")
def google_callback():
    provider = "google"
    settings = _settings()
    if not oauth.google_configured(settings):
        return redirect(_frontend_url(settings, "/login?error=oauth_not_configured"))
    if request.args.get("error"):
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("Google sign-in was cancelled or denied.", code="oauth_denied")
        )
    try:
        next_path, verifier = _consume_state(provider, request.args.get("state", ""))
        code = request.args.get("code", "")
        if not code:
            raise oauth.OAuthError("Google did not return an authorization code.", code="oauth_failed")
        if not verifier:
            raise oauth.OAuthError("Sign-in session is invalid or expired.", code="state_invalid")
        tokens = oauth.exchange_google_code(settings, code, verifier)
        info = oauth.fetch_google_userinfo(settings, str(tokens.get("access_token", "")))
        if info.get("email_verified") is not True:
            raise oauth.OAuthError("Google account email is not verified.", code="email_unverified")
        return _complete_login(
            provider,
            sub=str(info.get("sub", "")),
            email=str(info.get("email", "")).lower(),
            name=str(info.get("name") or ""),
            avatar_url=str(info.get("picture") or "") or None,
            next_path=next_path,
        )
    except AppError as exc:
        return _oauth_failure_redirect(provider, exc)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected Google OAuth failure")
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("Google sign-in failed unexpectedly.", code="oauth_failed")
        )


@auth_bp.get("/github/callback")
def github_callback():
    provider = "github"
    settings = _settings()
    if not oauth.github_configured(settings):
        return redirect(_frontend_url(settings, "/login?error=oauth_not_configured"))
    if request.args.get("error"):
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("GitHub sign-in was cancelled or denied.", code="oauth_denied")
        )
    try:
        next_path, _verifier = _consume_state(provider, request.args.get("state", ""))
        code = request.args.get("code", "")
        if not code:
            raise oauth.OAuthError("GitHub did not return an authorization code.", code="oauth_failed")
        tokens = oauth.exchange_github_code(settings, code)
        identity = oauth.fetch_github_identity(settings, str(tokens.get("access_token", "")))
        return _complete_login(
            provider,
            sub=str(identity.get("sub", "")),
            email=str(identity.get("email", "")).lower(),
            name=str(identity.get("name") or ""),
            avatar_url=str(identity.get("avatar_url") or "") or None,
            next_path=next_path,
        )
    except AppError as exc:
        return _oauth_failure_redirect(provider, exc)
    except Exception:  # noqa: BLE001
        logger.exception("Unexpected GitHub OAuth failure")
        return _oauth_failure_redirect(
            provider, oauth.OAuthError("GitHub sign-in failed unexpectedly.", code="oauth_failed")
        )


@auth_bp.post("/dev-login")
def dev_login():
    settings = _settings()
    if not (settings.dev_auth_enabled and not settings.is_production):
        raise NotFoundError("Development sign-in is disabled.")
    ip_rate_limit("dev_login", limit=30, window_seconds=300)
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: DevLoginRequest = parse_model(DevLoginRequest, body)
    email = model.validated_email()
    factory = current_app.extensions["session_factory"]
    with session_scope(factory) as db:
        user = upsert_dev_user(db, email=email, name=model.name, settings=settings)
        raw_token, row = create_session(db, user, settings=settings, request_obj=request)
        record_audit(
            db,
            action="auth.login",
            outcome="success",
            user=user,
            message="Signed in with development login.",
            details={"method": "dev"},
            ip_address=client_ip(request),
        )
        payload = {
            "authenticated": True,
            "user": user_public_dict(user),
            "csrf_token": row.csrf_token,
        }
    response = json_no_store(payload)
    set_session_cookie(response, settings, raw_token)
    return response


@auth_bp.get("/me")
def me():
    settings = _settings()
    factory = current_app.extensions["session_factory"]
    db = factory()
    try:
        loaded = auth_context(db, settings, request)
        if loaded is None:
            return json_no_store(
                {
                    "authenticated": False,
                    "user": None,
                    "csrf_token": None,
                    "providers": _providers_status(settings),
                    "demo_mode_enabled": bool(settings.demo_mode_enabled),
                }
            )
        user, session_row = loaded
        return json_no_store(
            {
                "authenticated": True,
                "user": user_public_dict(user),
                "csrf_token": session_row.csrf_token,
                "providers": _providers_status(settings),
                "demo_mode_enabled": bool(settings.demo_mode_enabled),
            }
        )
    finally:
        db.close()


@auth_bp.post("/logout")
@require_auth
def logout():
    settings = _settings()
    g.session_row.revoked_at = utcnow()
    record_audit(
        g.db,
        action="auth.logout",
        outcome="success",
        user=g.user,
        message="Signed out.",
        ip_address=client_ip(request),
    )
    response = json_no_store({"ok": True})
    clear_session_cookie(response, settings)
    return response


@auth_bp.patch("/profile")
@require_auth
def update_profile():
    body = request.get_json(silent=True)
    if body is None:
        body = {}
    model: ProfileUpdateRequest = parse_model(ProfileUpdateRequest, body)
    g.user.name = model.name.strip()[:200]
    record_audit(
        g.db,
        action="profile.update",
        outcome="success",
        user=g.user,
        message="Profile updated.",
        ip_address=client_ip(request),
    )
    return json_no_store({"user": user_public_dict(g.user)})
