"""Public read-only showcase workspace tests (no provider calls)."""

from __future__ import annotations

from conftest import login_user, make_settings
from sqlalchemy import func, select

from app import create_app
from app.db import session_scope
from app.models import AuditLog, InstanceCache, ProviderCredential, User, UserSession
from app.services.showcase import SHOWCASE_USER_EMAIL


def test_showcase_login_enabled_by_default_and_can_be_disabled():
    settings = make_settings()
    assert settings.showcase_mode_enabled is True
    app = create_app(settings)
    client = app.test_client()

    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is False
    assert me["showcase_mode_enabled"] is True
    assert me["read_only"] is False

    disabled = create_app(make_settings(showcase_mode_enabled=False))
    disabled_client = disabled.test_client()
    response = disabled_client.post("/api/auth/showcase-login")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"
    disabled_me = disabled_client.get("/api/auth/me").get_json()
    assert disabled_me["authenticated"] is False
    assert disabled_me["showcase_mode_enabled"] is False
    assert disabled_me["read_only"] is False


def test_showcase_login_creates_isolated_readonly_tenant_with_demo_records():
    app = create_app(make_settings(showcase_mode_enabled=True))
    client = app.test_client()

    response = client.post("/api/auth/showcase-login")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["authenticated"] is True
    assert payload["read_only"] is True
    assert payload["showcase_mode_enabled"] is True
    assert payload["user"]["email"] == SHOWCASE_USER_EMAIL
    assert payload["user"]["is_admin"] is False
    assert payload["csrf_token"]
    cookie_header = response.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie_header
    assert "SameSite=Lax" in cookie_header

    with session_scope(app.extensions["session_factory"]) as db:
        user = db.scalar(select(User).where(User.email == SHOWCASE_USER_EMAIL))
        assert user is not None
        assert user.is_admin is False
        assert user.google_sub is None and user.github_sub is None
        rows = db.scalars(select(InstanceCache).where(InstanceCache.user_id == user.id)).all()
        assert len(rows) == 3
        assert {row.provider for row in rows} == {"aws", "gcp", "oci"}
        assert all(row.is_demo for row in rows)
        assert all(row.provider_metadata.get("demo") is True for row in rows)
        assert db.scalar(select(func.count()).select_from(ProviderCredential)) == 0
        login_audit = db.scalar(
            select(AuditLog).where(AuditLog.user_id == user.id, AuditLog.action == "auth.login")
        )
        assert login_audit is not None
        assert login_audit.details.get("method") == "showcase"
        assert login_audit.details.get("read_only") is True

    me = client.get("/api/auth/me").get_json()
    assert me["authenticated"] is True
    assert me["read_only"] is True
    assert me["showcase_mode_enabled"] is True
    assert me["user"]["email"] == SHOWCASE_USER_EMAIL

    dashboard = client.get("/api/dashboard")
    assert dashboard.status_code == 200
    dash_body = dashboard.get_json()
    assert dash_body["instances"]["demo_total"] == 3
    assert dash_body["instances"]["real_total"] == 0
    assert dash_body["connected_providers"] == []

    instances = client.get("/api/instances")
    assert instances.status_code == 200
    items = instances.get_json()["instances"]
    assert len(items) == 3
    assert all(item["is_demo"] for item in items)
    assert all(item["demo_label"] == "DEMO DATA - not a real cloud resource" for item in items)

    overview = client.get("/api/executive/overview?window=7d&provider=all")
    assert overview.status_code == 200
    sections = {section["id"]: section for section in overview.get_json()["sections"]}
    business = {metric["id"]: metric for metric in sections["business_overview"]["metrics"]}
    assert business["demo_records"]["value"] == 3
    assert business["demo_records"]["data_basis"] == "demo"
    assert business["real_instances_total"]["value"] == 0
    assert business["real_instances_total"]["data_basis"] == "live"
    cost = {metric["id"]: metric for metric in sections["cost_governance"]["metrics"]}
    assert cost["cloud_spend_month_to_date"]["value"] is None
    assert cost["cloud_spend_month_to_date"]["data_basis"] == "unavailable"


def test_showcase_session_rejects_all_mutations_and_can_sign_out():
    app = create_app(make_settings(showcase_mode_enabled=True))
    client = app.test_client()
    payload = client.post("/api/auth/showcase-login").get_json()
    headers = {"X-CSRF-Token": payload["csrf_token"], "Origin": "http://localhost:5173"}

    attempts = [
        ("post", "/api/credentials", {"provider": "aws", "label": "x", "credentials": {}}),
        ("post", "/api/instances/plan", {"provider": "aws", "spec": {"name": "x"}}),
        ("post", "/api/instances/confirm", {"confirmation_token": "x"}),
        ("post", "/api/instances/action", {"provider": "aws", "external_id": "x", "action": "stop"}),
        ("post", "/api/instances/demo", {}),
        ("delete", "/api/instances/demo", None),
        ("patch", "/api/auth/profile", {"name": "Changed"}),
        ("delete", "/api/credentials/aws", None),
    ]
    for method, path, body in attempts:
        response = getattr(client, method)(path, json=body, headers=headers) if body is not None else getattr(client, method)(path, headers=headers)
        assert response.status_code == 403, (method, path, response.get_data(as_text=True))
        assert response.get_json()["error"]["code"] == "showcase_read_only", (method, path)

    # Session count stays at one and no extra rows were created by the blocked attempts.
    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(func.count()).select_from(UserSession)) == 1
        assert db.scalar(select(func.count()).select_from(ProviderCredential)) == 0
        assert db.scalar(select(func.count()).select_from(InstanceCache)) == 3

    logout = client.post("/api/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False
    assert client.get("/api/dashboard").status_code == 401


def test_showcase_login_rejects_disallowed_origin():
    app = create_app(make_settings(showcase_mode_enabled=True))
    client = app.test_client()

    response = client.post("/api/auth/showcase-login", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "origin_not_allowed"
    assert "Set-Cookie" not in response.headers

    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0
        assert db.scalar(select(func.count()).select_from(UserSession)) == 0


def test_showcase_tenant_is_isolated_from_real_user_data():
    app = create_app(make_settings(showcase_mode_enabled=True, rate_limit_enabled=False))
    real_client = app.test_client()
    real_auth = login_user(real_client, email="real@example.com", name="Real Owner")
    created = real_client.post("/api/instances/demo", json={}, headers=real_auth["headers"])
    assert created.status_code == 201

    other_client = app.test_client()
    login_user(other_client, email="other@example.com", name="Other Owner")
    # The other real tenant cannot see real@example.com's demo rows (it has none of its own).
    assert other_client.get("/api/instances").get_json()["instances"] == []

    showcase_client = app.test_client()
    showcase_payload = showcase_client.post("/api/auth/showcase-login").get_json()
    assert showcase_client.get("/api/instances").get_json()["instances"][0]["external_id"].startswith("demo-showcase-")
    assert (
        showcase_client.post(
            "/api/instances/demo", json={}, headers={"X-CSRF-Token": showcase_payload["csrf_token"]}
        ).status_code
        == 403
    )
    # The real tenant still has its own demo rows and no showcase rows.
    real_rows = real_client.get("/api/instances").get_json()["instances"]
    assert len(real_rows) == 3
    assert all(not row["external_id"].startswith("demo-showcase-") for row in real_rows)
