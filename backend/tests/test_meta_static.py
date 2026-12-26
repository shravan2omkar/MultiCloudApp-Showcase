"""Health, metadata, dashboard, audit log and SPA static serving tests."""

from __future__ import annotations

from conftest import aws_credentials, login_user, make_settings
from fakes import FakeProvider

from app import create_app
from app.policies import CATALOG_VERSION, catalog_snapshot


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["version"]
    assert body["catalog_version"] == CATALOG_VERSION


def test_meta_endpoint_exposes_policy_catalog_without_secrets(client):
    response = client.get("/api/meta")
    assert response.status_code == 200
    body = response.get_json()
    assert body["policy"]["requires_confirmation"] is True
    assert body["policy"]["auto_upgrade_blocked"] is True
    assert body["policy"]["unknown_configuration_policy"] == "blocked"
    catalog = body["catalog"]
    assert catalog["version"] == CATALOG_VERSION
    assert set(catalog["providers"].keys()) == {"aws", "gcp", "oci"}
    assert "t3.micro" in catalog["providers"]["aws"]["machine_types"]
    assert "e2-micro" in catalog["providers"]["gcp"]["machine_types"]
    assert "VM.Standard.E2.1.Micro" in catalog["providers"]["oci"]["machine_types"]
    assert catalog["providers"]["aws"]["max_disk_gb"] == 30
    assert catalog["providers"]["gcp"]["max_disk_gb"] == 30
    assert catalog["providers"]["oci"]["max_storage_gb"] == 200


def test_catalog_snapshot_contains_no_secret_or_credential_fields():
    snapshot = catalog_snapshot()
    text = str(snapshot).lower()
    for forbidden in ("secret_access_key", "private_key", "password", "token"):
        assert forbidden not in text


def test_dashboard_and_audit_logs_after_activity(settings):
    app = create_app(settings)
    fakes = {p: FakeProvider(p) for p in ("aws", "gcp", "oci")}
    app.extensions["providers"] = fakes
    client = app.test_client()
    auth = login_user(client)
    assert (
        client.post(
            "/api/credentials",
            json={"provider": "aws", "label": "Dashboard AWS", "credentials": aws_credentials()},
            headers=auth["headers"],
        ).status_code
        == 201
    )
    client.post("/api/instances/demo", json={}, headers=auth["headers"])
    # Blocked plan (public IP) and allowed plan
    blocked = client.post(
        "/api/instances/plan",
        json={
            "provider": "aws",
            "spec": {
                "name": "blocked-web",
                "region": "us-east-1",
                "machine_type": "t3.micro",
                "image_id": "ami-12345678",
                "disk_type": "gp3",
                "disk_gb": 8,
                "assign_public_ip": True,
            },
        },
        headers=auth["headers"],
    )
    assert blocked.get_json()["allowed"] is False
    allowed = client.post(
        "/api/instances/plan",
        json={
            "provider": "aws",
            "spec": {
                "name": "allowed-web",
                "region": "us-east-1",
                "machine_type": "t3.micro",
                "image_id": "ami-12345678",
                "disk_type": "gp3",
                "disk_gb": 8,
            },
        },
        headers=auth["headers"],
    )
    assert allowed.get_json()["allowed"] is True

    dashboard = client.get("/api/dashboard").get_json()
    assert dashboard["catalog_version"] == CATALOG_VERSION
    assert [c["provider"] for c in dashboard["connected_providers"]] == ["aws"]
    assert dashboard["connected_providers"][0]["label"] == "Dashboard AWS"
    assert dashboard["instances"]["demo_total"] == 3
    assert dashboard["instances"]["real_total"] == 0
    assert any(log["action"] == "instance.create.plan" for log in dashboard["recent_audit_logs"])

    failures = client.get("/api/audit-logs?outcome=failure").get_json()
    assert failures["total"] == 1
    assert failures["items"][0]["action"] == "instance.create.plan"
    assert failures["items"][0]["details"]["decision"]["status"] == "potentially_chargeable"

    limited = client.get("/api/audit-logs?limit=2&offset=1").get_json()
    assert limited["limit"] == 2 and limited["offset"] == 1
    assert len(limited["items"]) <= 2
    full = client.get("/api/audit-logs?limit=200").get_json()
    assert full["total"] >= 4
    assert full["items"][0]["created_at"] >= full["items"][-1]["created_at"]

    text = client.get("/api/audit-logs?limit=200").get_data(as_text=True)
    assert aws_credentials()["aws_secret_access_key"] not in text

    ops = client.get("/api/operations").get_json()
    assert ops["items"] == []


def test_unknown_api_routes_return_json_404_and_405(client):
    not_found = client.get("/api/does-not-exist")
    assert not_found.status_code == 404
    assert not_found.get_json()["error"]["code"] == "not_found"
    method = client.post("/api/health", json={})
    assert method.status_code == 405
    assert method.get_json()["error"]["code"] == "method_not_allowed"


def test_cors_headers_only_for_allowed_origins(client):
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
    assert allowed.headers.get("Access-Control-Allow-Credentials") == "true"
    disallowed = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in disallowed.headers


def test_spa_serving_with_built_frontend(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>MultiCloud Control Center</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app = create_app(make_settings(frontend_dist_dir=str(dist)))
    client = app.test_client()

    root = client.get("/")
    assert root.status_code == 200
    assert "MultiCloud Control Center" in root.get_data(as_text=True)
    assert root.headers["Cache-Control"] == "no-store"

    deep_link = client.get("/app/instances")
    assert deep_link.status_code == 200
    assert "MultiCloud Control Center" in deep_link.get_data(as_text=True)

    asset = client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "immutable" in asset.headers["Cache-Control"]
    missing_asset = client.get("/assets/missing.js")
    assert missing_asset.status_code == 404

    traversal = client.get("/../secret.txt")
    assert traversal.status_code in {200, 404}
    assert "MultiCloud Control Center" in traversal.get_data(as_text=True) or traversal.status_code == 404
