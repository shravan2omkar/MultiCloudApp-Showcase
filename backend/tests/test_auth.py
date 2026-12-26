"""Auth/session/CSRF/OAuth API tests using fake providers and mocked OAuth exchanges."""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from conftest import login_user, make_settings
from sqlalchemy import select

from app import create_app
from app.db import session_scope
from app.models import AuditLog, OAuthState, User, UserSession, utcnow


def test_unauthenticated_endpoints_require_login(client):
    for path in ("/api/instances", "/api/credentials", "/api/dashboard", "/api/audit-logs", "/api/operations"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.get_json()["error"]["code"] == "not_authenticated"


def test_dev_login_disabled_returns_404(settings):
    app = create_app(make_settings(dev_auth_enabled=False))
    response = app.test_client().post("/api/auth/dev-login", json={"email": "a@example.com"})
    assert response.status_code == 404


def test_dev_login_sets_secure_session_cookie_and_me_works(client):
    response = client.post("/api/auth/dev-login", json={"email": "Owner@Example.com", "name": "Owner"})
    assert response.status_code == 200
    cookie_header = response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie_header
    assert "SameSite=Lax" in cookie_header
    assert "Path=/" in cookie_header
    payload = response.get_json()
    assert payload["authenticated"] is True
    assert payload["user"]["email"] == "owner@example.com"
    assert payload["csrf_token"]

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.get_json()
    assert body["authenticated"] is True
    assert body["user"]["email"] == "owner@example.com"
    assert body["csrf_token"] == payload["csrf_token"]
    assert me.headers.get("Cache-Control") == "no-store"


def test_csrf_required_for_mutations_and_origin_checked(client):
    auth = login_user(client)
    # Missing CSRF token
    response = client.patch("/api/auth/profile", json={"name": "New Name"})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"
    # Wrong CSRF token
    response = client.patch(
        "/api/auth/profile", json={"name": "New Name"}, headers={"X-CSRF-Token": "wrong"}
    )
    assert response.status_code == 403
    # Valid CSRF token but disallowed Origin
    response = client.patch(
        "/api/auth/profile",
        json={"name": "New Name"},
        headers={"X-CSRF-Token": auth["csrf"], "Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "origin_not_allowed"
    # Valid CSRF + allowed origin
    response = client.patch(
        "/api/auth/profile",
        json={"name": "New Name"},
        headers={**auth["headers"], "Origin": "http://localhost:5173"},
    )
    assert response.status_code == 200
    assert response.get_json()["user"]["name"] == "New Name"
    # Same-origin request (Origin host equals request host) is accepted too.
    response = client.patch(
        "/api/auth/profile",
        json={"name": "Second Name"},
        headers={**auth["headers"], "Origin": "http://localhost"},
    )
    assert response.status_code == 200


def test_logout_revokes_session_even_if_cookie_is_replayed(client):
    auth = login_user(client)
    cookie_value = client.get_cookie("mc_session").value
    response = client.post("/api/auth/logout", headers=auth["headers"])
    assert response.status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False

    replay_client = client.application.test_client()
    replay_client.set_cookie("mc_session", cookie_value)
    replay = replay_client.get("/api/auth/me")
    assert replay.status_code == 200
    assert replay.get_json()["authenticated"] is False
    assert replay_client.get("/api/instances").status_code == 401


def test_expired_session_is_rejected(app, client):
    login_user(client)
    with session_scope(app.extensions["session_factory"]) as db:
        row = db.scalar(select(UserSession))
        row.expires_at = utcnow() - timedelta(minutes=1)
    assert client.get("/api/auth/me").get_json()["authenticated"] is False
    assert client.get("/api/instances").status_code == 401


def test_oauth_login_not_configured(client):
    assert client.get("/api/auth/google/login").status_code == 503
    assert client.get("/api/auth/github/login").status_code == 503
    providers = client.get("/api/auth/providers").get_json()["providers"]
    assert providers == {"google": False, "github": False, "dev": True}


def test_oauth_callback_with_invalid_state_redirects_with_error():
    app = create_app(make_settings(google_client_id="cid", google_client_secret="csecret"))
    client = app.test_client()
    response = client.get("/api/auth/google/callback?code=abc&state=not-a-real-state")
    assert response.status_code == 302
    assert "error=state_invalid" in response.headers["Location"]
    assert "mc_session" not in response.headers.get("Set-Cookie", "")


def test_google_oauth_happy_path_with_mocked_exchange(monkeypatch):
    # Re-create the app with Google credentials configured, replacing provider methods.
    from fakes import FakeProvider

    configured = create_app(make_settings(google_client_id="cid", google_client_secret="csecret"))
    configured.extensions["providers"] = {k: FakeProvider(k) for k in ("aws", "gcp", "oci")}
    client = configured.test_client()

    login = client.get("/api/auth/google/login?next=/app/instances")
    assert login.status_code == 302
    location = login.headers["Location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    query = parse_qs(urlparse(location).query)
    state = query["state"][0]
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://localhost:5000/api/auth/google/callback"]
    assert query["client_id"] == ["cid"]

    captured = {}

    def fake_exchange(settings, code, verifier):
        captured["verifier"] = verifier
        assert code == "code-123"
        return {"access_token": "google-access-token"}

    def fake_userinfo(settings, access_token):
        assert access_token == "google-access-token"
        return {
            "sub": "google-sub-1",
            "email": "User@Gmail.com",
            "email_verified": True,
            "name": "Gmail User",
            "picture": "https://lh3.googleusercontent.com/a/avatar",
        }

    monkeypatch.setattr("app.auth.oauth.exchange_google_code", fake_exchange)
    monkeypatch.setattr("app.auth.oauth.fetch_google_userinfo", fake_userinfo)

    callback = client.get(f"/api/auth/google/callback?code=code-123&state={state}")
    assert callback.status_code == 302
    assert callback.headers["Location"] == "http://localhost:5000/app/instances"
    assert "mc_session" in callback.headers.get("Set-Cookie", "")

    with session_scope(configured.extensions["session_factory"]) as db:
        state_row = db.get(OAuthState, state)
        assert state_row.used_at is not None
        assert state_row.code_verifier == captured["verifier"]
        user = db.scalar(select(User).where(User.email == "user@gmail.com"))
        assert user is not None and user.google_sub == "google-sub-1"
        logs = db.scalars(select(AuditLog).where(AuditLog.action == "auth.login")).all()
        assert any(log.outcome == "success" and log.provider == "google" for log in logs)

    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["user"]["email"] == "user@gmail.com"
    assert me["user"]["name"] == "Gmail User"

    # OAuth state is one-time use.
    replay = client.get(f"/api/auth/google/callback?code=code-123&state={state}")
    assert replay.status_code == 302
    assert "error=state_invalid" in replay.headers["Location"]


def test_google_oauth_unverified_email_rejected(monkeypatch):
    configured = create_app(make_settings(google_client_id="cid", google_client_secret="csecret"))
    client = configured.test_client()
    login = client.get("/api/auth/google/login")
    state = parse_qs(urlparse(login.headers["Location"]).query)["state"][0]
    monkeypatch.setattr("app.auth.oauth.exchange_google_code", lambda s, c, v: {"access_token": "t"})
    monkeypatch.setattr(
        "app.auth.oauth.fetch_google_userinfo",
        lambda s, t: {"sub": "s", "email": "x@example.com", "email_verified": False},
    )
    callback = client.get(f"/api/auth/google/callback?code=c&state={state}")
    assert callback.status_code == 302
    assert "error=email_unverified" in callback.headers["Location"]
    with session_scope(configured.extensions["session_factory"]) as db:
        assert db.scalar(select(User)) is None


def test_github_oauth_happy_path(monkeypatch):
    configured = create_app(make_settings(github_client_id="gh-id", github_client_secret="gh-secret"))
    client = configured.test_client()
    login = client.get("/api/auth/github/login")
    assert login.status_code == 302
    assert login.headers["Location"].startswith("https://github.com/login/oauth/authorize?")
    state = parse_qs(urlparse(login.headers["Location"]).query)["state"][0]
    monkeypatch.setattr("app.auth.oauth.exchange_github_code", lambda s, c: {"access_token": "gh-token"})
    monkeypatch.setattr(
        "app.auth.oauth.fetch_github_identity",
        lambda s, t: {"sub": "42", "email": "dev@github.example", "name": "Octo", "avatar_url": None},
    )
    callback = client.get(f"/api/auth/github/callback?code=xyz&state={state}")
    assert callback.status_code == 302
    assert callback.headers["Location"] == "http://localhost:5000/app"
    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["user"]["email"] == "dev@github.example"


def test_rate_limit_returns_429_after_limit(settings):
    app = create_app(make_settings(dev_auth_enabled=True, rate_limit_enabled=True))
    client = app.test_client()
    for _ in range(30):
        response = client.post("/api/auth/dev-login", json={"email": "limit@example.com"})
        assert response.status_code == 200
    blocked = client.post("/api/auth/dev-login", json={"email": "limit@example.com"})
    assert blocked.status_code == 429
    assert blocked.get_json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers.get("Retry-After", "0")) >= 1


def test_security_headers_and_request_id(client):
    response = client.get("/api/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-Id"]
