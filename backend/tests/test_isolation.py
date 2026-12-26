"""Tenant isolation tests: users can only see and act on their own resources."""

from __future__ import annotations

import pytest
from conftest import aws_credentials, login_user
from fakes import FakeProvider

from app import create_app
from app.providers.base import Instance


@pytest.fixture
def two_users(settings):
    app = create_app(settings)
    fakes = {provider_id: FakeProvider(provider_id) for provider_id in ("aws", "gcp", "oci")}
    fakes["aws"].instances = [
        Instance(
            id="i-0123456789abcdef0",
            name="shared-account-instance",
            provider="aws",
            region="us-east-1",
            zone="us-east-1a",
            machine_type="t3.micro",
            state="RUNNING",
            architecture="x86_64",
            disk_type="gp3",
            disk_gb=8,
            provider_metadata={},
        )
    ]
    app.extensions["providers"] = fakes
    return app, fakes


def test_credentials_instances_audit_and_operations_are_tenant_scoped(two_users):
    app, _fakes = two_users
    client_a = app.test_client()
    auth_a = login_user(client_a, email="alice@example.com", name="Alice")
    client_b = app.test_client()
    auth_b = login_user(client_b, email="bob@example.com", name="Bob")

    # Alice connects AWS and syncs an instance + seeds demo data.
    response = client_a.post(
        "/api/credentials",
        json={"provider": "aws", "label": "Alice AWS", "credentials": aws_credentials()},
        headers=auth_a["headers"],
    )
    assert response.status_code == 201
    assert len(client_a.get("/api/instances").get_json()["instances"]) == 1
    seeded = client_a.post("/api/instances/demo", json={"provider": "aws"}, headers=auth_a["headers"])
    assert seeded.status_code == 201
    demo_external_id = seeded.get_json()["instances"][0]["external_id"]
    plan = client_a.post(
        "/api/instances/plan",
        json={
            "provider": "aws",
            "spec": {
                "name": "alice-web",
                "region": "us-east-1",
                "machine_type": "t3.micro",
                "image_id": "ami-12345678",
                "disk_type": "gp3",
                "disk_gb": 8,
            },
        },
        headers=auth_a["headers"],
    ).get_json()
    assert plan["allowed"] is True

    # Bob starts with no credentials and sees none of Alice's data.
    assert client_b.get("/api/credentials").get_json()["credentials"] == []
    assert client_b.get("/api/instances?refresh=0").get_json()["instances"] == []
    dashboard_b = client_b.get("/api/dashboard").get_json()
    assert dashboard_b["connected_providers"] == []
    assert dashboard_b["instances"]["real_total"] == 0
    assert dashboard_b["instances"]["demo_total"] == 0
    bob_logs = client_b.get("/api/audit-logs").get_json()
    assert [log["action"] for log in bob_logs["items"]] == ["auth.login"]
    assert all(log["actor_email"] == "bob@example.com" for log in bob_logs["items"])
    assert client_b.get("/api/operations").get_json()["items"] == []

    # Bob cannot confirm Alice's plan with Alice's confirmation token.
    steal = client_b.post(
        "/api/instances/confirm",
        json={"confirmation_token": plan["confirmation_token"]},
        headers=auth_b["headers"],
    )
    assert steal.status_code == 400
    assert steal.get_json()["error"]["code"] == "invalid_confirmation"

    # Bob cannot act on Alice's demo instance (no credential of his own).
    act = client_b.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": demo_external_id, "action": "stop"},
        headers=auth_b["headers"],
    )
    assert act.status_code == 400
    assert act.get_json()["error"]["code"] == "credential_not_connected"

    # Bob cannot read Alice's demo instance detail through a provider path.
    detail = client_b.get(f"/api/instances/aws?external_id={demo_external_id}")
    assert detail.status_code == 400

    # Bob connecting the same provider gets his own credential row and cache; Alice's demo row stays hidden.
    bob_connect = client_b.post(
        "/api/credentials",
        json={"provider": "aws", "label": "Bob AWS", "credentials": aws_credentials()},
        headers=auth_b["headers"],
    )
    assert bob_connect.status_code == 201
    bob_instances = client_b.get("/api/instances").get_json()["instances"]
    assert all(not item["is_demo"] for item in bob_instances)
    assert len(bob_instances) == 1
    bob_audit = client_b.get("/api/audit-logs").get_json()["items"]
    assert all(log["action"] != "demo.seed" for log in bob_audit)
    assert all(log["actor_email"] == "bob@example.com" for log in bob_audit)

    # Bob's idempotency key namespace is separate from Alice's.
    alice_action = client_a.post(
        "/api/instances/action",
        json={
            "provider": "aws",
            "external_id": "i-0123456789abcdef0",
            "action": "stop",
            "idempotency_key": "shared-key-0001",
        },
        headers=auth_a["headers"],
    )
    assert alice_action.status_code == 200
    bob_action = client_b.post(
        "/api/instances/action",
        json={
            "provider": "aws",
            "external_id": "i-0123456789abcdef0",
            "action": "reboot",
            "idempotency_key": "shared-key-0001",
        },
        headers=auth_b["headers"],
    )
    assert bob_action.status_code == 200
    assert bob_action.get_json()["replayed"] is False
    assert bob_action.get_json()["operation"]["action"] == "reboot"
    assert bob_action.get_json()["operation"]["id"] != alice_action.get_json()["operation"]["id"]

    # Alice disconnecting removes only her credential.
    assert client_a.delete("/api/credentials/aws", headers=auth_a["headers"]).status_code == 200
    assert client_a.get("/api/credentials").get_json()["credentials"] == []
    assert len(client_b.get("/api/credentials").get_json()["credentials"]) == 1
