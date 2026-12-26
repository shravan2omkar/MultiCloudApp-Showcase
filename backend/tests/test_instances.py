"""Instance inventory, lifecycle actions, policy guards and clearly labelled demo data."""

from __future__ import annotations

import pytest
from conftest import aws_credentials, login_user
from fakes import FakeProvider
from sqlalchemy import select

from app import create_app
from app.db import session_scope
from app.errors import ProviderError
from app.models import AuditLog, InstanceCache, Operation
from app.providers.base import Instance


def make_aws_instance(
    external_id: str = "i-0123456789abcdef0",
    name: str = "web-01",
    machine_type: str = "t3.micro",
    state: str = "RUNNING",
    region: str = "us-east-1",
) -> Instance:
    return Instance(
        id=external_id,
        name=name,
        provider="aws",
        region=region,
        zone=f"{region}a",
        machine_type=machine_type,
        state=state,
        architecture="x86_64" if not machine_type.startswith("t4g") else "arm64",
        private_ip="10.0.0.5",
        public_ip=None,
        disk_type="gp3",
        disk_gb=8,
        provider_metadata={"image_id": "ami-12345678", "vpc_id": "vpc-1"},
    )


@pytest.fixture
def ctx(settings):
    app = create_app(settings)
    fakes = {provider_id: FakeProvider(provider_id) for provider_id in ("aws", "gcp", "oci")}
    app.extensions["providers"] = fakes
    client = app.test_client()
    auth = login_user(client)
    response = client.post(
        "/api/credentials",
        json={"provider": "aws", "label": "AWS Test", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    assert response.status_code == 201
    fakes["aws"].calls.clear()
    return app, fakes, client, auth


def test_list_syncs_cache_and_marks_real_instances(ctx):
    app, fakes, client, _auth = ctx
    fakes["aws"].instances = [make_aws_instance()]
    response = client.get("/api/instances")
    assert response.status_code == 200
    body = response.get_json()
    assert body["provider_errors"] == {}
    assert len(body["instances"]) == 1
    item = body["instances"][0]
    assert item["external_id"] == "i-0123456789abcdef0"
    assert item["provider"] == "aws"
    assert item["state"] == "RUNNING"
    assert item["is_demo"] is False
    assert item["demo_label"] is None
    assert item["disk_gb"] == 8
    with session_scope(app.extensions["session_factory"]) as db:
        rows = db.scalars(select(InstanceCache)).all()
        assert len(rows) == 1 and rows[0].is_demo is False


def test_list_removes_stale_real_instances_and_keeps_provider_errors(ctx):
    _app, fakes, client, _auth = ctx
    fakes["aws"].instances = [make_aws_instance()]
    assert len(client.get("/api/instances").get_json()["instances"]) == 1

    # Provider fails on the next refresh: cached data stays and the error is reported.
    fakes["aws"].list_error = ProviderError("AWS throttled", code="aws_throttling", status_code=503, provider="aws")
    body = client.get("/api/instances").get_json()
    assert len(body["instances"]) == 1
    assert body["provider_errors"]["aws"]["code"] == "aws_throttling"

    # Once the provider responds again with an empty account, the stale cache row is removed.
    fakes["aws"].list_error = None
    fakes["aws"].instances = []
    body = client.get("/api/instances").get_json()
    assert body["instances"] == []
    assert body["provider_errors"] == {}

    # Cached read without refresh does not call the provider.
    fakes["aws"].calls.clear()
    client.get("/api/instances?refresh=0")
    assert fakes["aws"].calls == []


def test_detail_requires_external_id_and_handles_missing_instance(ctx):
    _app, fakes, client, _auth = ctx
    assert client.get("/api/instances/aws").status_code == 422
    fakes["aws"].instances = []
    response = client.get("/api/instances/aws?external_id=i-doesnotexist")
    assert response.status_code == 404


def test_detail_returns_instance_and_caches_it(ctx):
    app, fakes, client, _auth = ctx
    fakes["aws"].instances = [make_aws_instance()]
    response = client.get("/api/instances/aws?external_id=i-0123456789abcdef0")
    assert response.status_code == 200
    body = response.get_json()
    assert body["source"] == "provider"
    assert body["instance"]["name"] == "web-01"
    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(InstanceCache)) is not None


def test_lifecycle_actions_for_eligible_instance(ctx):
    app, fakes, client, auth = ctx
    fakes["aws"].instances = [make_aws_instance()]
    client.get("/api/instances")  # populate cache

    for action, expected_state in (("stop", "STOPPING"), ("start", "STARTING"), ("reboot", "RUNNING")):
        response = client.post(
            "/api/instances/action",
            json={"provider": "aws", "external_id": "i-0123456789abcdef0", "action": action},
            headers=auth["headers"],
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        body = response.get_json()
        assert body["demo"] is False
        assert body["operation"]["status"] == "accepted"
        assert body["operation"]["action"] == action
        assert body["operation"]["id"]
        assert body["instance"]["state"] == expected_state
    assert fakes["aws"].action_calls == [
        ("stop", "i-0123456789abcdef0"),
        ("start", "i-0123456789abcdef0"),
        ("reboot", "i-0123456789abcdef0"),
    ]
    with session_scope(app.extensions["session_factory"]) as db:
        assert len(db.scalars(select(Operation)).all()) == 3
        assert len(db.scalars(select(AuditLog).where(AuditLog.action.like("instance.%"))).all()) >= 3


def test_terminate_requires_explicit_confirmation(ctx):
    _app, fakes, client, auth = ctx
    fakes["aws"].instances = [make_aws_instance()]
    client.get("/api/instances")
    failed = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-0123456789abcdef0", "action": "terminate", "confirm": False},
        headers=auth["headers"],
    )
    assert failed.status_code == 422
    assert failed.get_json()["error"]["code"] == "confirmation_required"
    assert fakes["aws"].action_calls == []

    confirmed = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-0123456789abcdef0", "action": "terminate", "confirm": True},
        headers=auth["headers"],
    )
    assert confirmed.status_code == 200
    assert fakes["aws"].action_calls == [("terminate", "i-0123456789abcdef0")]
    with session_scope(_app.extensions["session_factory"]) as db:
        assert db.scalars(select(InstanceCache)).all() == []


def test_power_actions_blocked_for_non_catalog_instance_but_stop_allowed(ctx):
    app, fakes, client, auth = ctx
    fakes["aws"].instances = [make_aws_instance(external_id="i-paid", name="paid", machine_type="m5.large")]
    client.get("/api/instances")

    start = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-paid", "action": "start"},
        headers=auth["headers"],
    )
    assert start.status_code == 403
    error = start.get_json()["error"]
    assert error["code"] == "policy_blocked"
    assert "m5.large" in error["message"]
    reboot = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-paid", "action": "reboot"},
        headers=auth["headers"],
    )
    assert reboot.status_code == 403
    assert fakes["aws"].action_calls == []

    stop = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-paid", "action": "stop"},
        headers=auth["headers"],
    )
    assert stop.status_code == 200
    assert fakes["aws"].action_calls == [("stop", "i-paid")]
    with session_scope(app.extensions["session_factory"]) as db:
        blocked = db.scalars(select(AuditLog).where(AuditLog.outcome == "blocked")).all()
        assert len(blocked) == 2


def test_power_action_blocked_for_region_outside_aws_allowlist(ctx):
    _app, fakes, client, auth = ctx
    fakes["aws"].instances = [make_aws_instance(external_id="i-other-region", region="eu-west-1")]
    response = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-other-region", "action": "start"},
        headers=auth["headers"],
    )
    assert response.status_code == 403
    assert "eu-west-1" in response.get_json()["error"]["message"]


def test_action_idempotency_replay_and_provider_failure_audit(ctx):
    app, fakes, client, auth = ctx
    fakes["aws"].instances = [make_aws_instance()]
    client.get("/api/instances")
    payload = {
        "provider": "aws",
        "external_id": "i-0123456789abcdef0",
        "action": "stop",
        "idempotency_key": "stop-key-0001",
    }
    first = client.post("/api/instances/action", json=payload, headers=auth["headers"])
    second = client.post("/api/instances/action", json=payload, headers=auth["headers"])
    assert first.status_code == 200 and second.status_code == 200
    assert second.get_json()["replayed"] is True
    assert second.get_json()["operation"]["id"] == first.get_json()["operation"]["id"]
    assert len(fakes["aws"].action_calls) == 1

    fakes["aws"].action_error = ProviderError(
        "AWS denied the request", code="aws_accessdenied", status_code=403, provider="aws"
    )
    failed = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-0123456789abcdef0", "action": "stop"},
        headers=auth["headers"],
    )
    assert failed.status_code == 403
    assert failed.get_json()["error"]["code"] == "aws_accessdenied"
    with session_scope(app.extensions["session_factory"]) as db:
        failures = db.scalars(
            select(AuditLog).where(AuditLog.action == "instance.stop", AuditLog.outcome == "failure")
        ).all()
        assert len(failures) == 1


def test_action_requires_valid_csrf(ctx):
    _app, _fakes, client, _auth = ctx
    response = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": "i-0123456789abcdef0", "action": "stop"},
    )
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"


def test_demo_seed_list_actions_and_clear(ctx):
    app, fakes, client, auth = ctx
    fakes["aws"].calls.clear()
    seeded = client.post("/api/instances/demo", json={}, headers=auth["headers"])
    assert seeded.status_code == 201
    body = seeded.get_json()
    assert body["demo"] is True
    assert "not real cloud resources" in body["notice"].lower()
    assert len(body["instances"]) == 3
    for item in body["instances"]:
        assert item["is_demo"] is True
        assert "DEMO DATA" in item["demo_label"]
        assert item["provider_metadata"]["demo"] is True
    assert fakes["aws"].calls == []
    assert fakes["aws"].action_calls == []

    listing = client.get("/api/instances?refresh=0").get_json()
    assert len(listing["instances"]) == 3
    assert all(item["is_demo"] for item in listing["instances"])

    demo_item = next(item for item in listing["instances"] if item["provider"] == "aws")
    detail = client.get(f"/api/instances/aws?external_id={demo_item['external_id']}")
    assert detail.get_json()["source"] == "demo"

    stopped = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": demo_item["external_id"], "action": "stop"},
        headers=auth["headers"],
    )
    assert stopped.status_code == 200
    assert stopped.get_json()["demo"] is True
    assert stopped.get_json()["instance"]["state"] == "STOPPED"
    assert stopped.get_json()["operation"]["result"]["demo"] is True
    assert fakes["aws"].action_calls == []

    terminate_no_confirm = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": demo_item["external_id"], "action": "terminate"},
        headers=auth["headers"],
    )
    assert terminate_no_confirm.status_code == 422
    terminate_confirm = client.post(
        "/api/instances/action",
        json={
            "provider": "aws",
            "external_id": demo_item["external_id"],
            "action": "terminate",
            "confirm": True,
        },
        headers=auth["headers"],
    )
    assert terminate_confirm.status_code == 200
    assert terminate_confirm.get_json()["instance"] is None

    cleared = client.delete("/api/instances/demo", headers=auth["headers"])
    assert cleared.status_code == 200
    assert cleared.get_json()["removed"] == 2
    assert client.get("/api/instances?refresh=0").get_json()["instances"] == []

    with session_scope(app.extensions["session_factory"]) as db:
        actions = db.scalars(select(AuditLog).where(AuditLog.action.like("demo.%"))).all()
        assert any(log.action == "demo.seed" for log in actions)
        assert any(log.action == "demo.instance.stop" for log in actions)
        assert any(log.action == "demo.clear" for log in actions)
        assert all("DEMO" in (log.message.upper()) for log in actions)


def test_demo_seed_is_single_per_provider(ctx):
    _app, _fakes, client, auth = ctx
    assert client.post("/api/instances/demo", json={}, headers=auth["headers"]).status_code == 201
    second = client.post("/api/instances/demo", json={}, headers=auth["headers"])
    assert second.status_code == 201
    assert second.get_json()["instances"] == []


def test_demo_mode_can_be_disabled(settings):
    app = create_app(
        type(settings)(
            **{
                **settings.__dict__,
                "demo_mode_enabled": False,
            }
        )
    )
    app.extensions["providers"] = {p: FakeProvider(p) for p in ("aws", "gcp", "oci")}
    client = app.test_client()
    auth = login_user(client)
    response = client.post("/api/instances/demo", json={}, headers=auth["headers"])
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "demo_disabled"
    meta = client.get("/api/meta").get_json()
    assert meta["demo_mode_enabled"] is False
