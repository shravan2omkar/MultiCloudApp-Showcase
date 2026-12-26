"""Policy-gated provisioning API tests: plan -> explicit confirm -> create."""

from __future__ import annotations

from datetime import timedelta

import pytest
from conftest import aws_credentials, login_user
from fakes import FakeProvider
from sqlalchemy import select

from app import create_app
from app.db import session_scope
from app.errors import ProviderError
from app.models import AuditLog, CreatePlan, InstanceCache, Operation
from app.providers.base import AccountEligibility, ImageOption


@pytest.fixture
def fake_ctx(settings):
    app = create_app(settings)
    fakes = {provider_id: FakeProvider(provider_id) for provider_id in ("aws", "gcp", "oci")}
    fakes["aws"].eligibility = AccountEligibility("verified", "Verified for tests", "test", {"account_id": "123456789012"})
    app.extensions["providers"] = fakes
    return app, fakes


@pytest.fixture
def authed(fake_ctx):
    app, fakes = fake_ctx
    client = app.test_client()
    auth = login_user(client)
    response = client.post(
        "/api/credentials",
        json={"provider": "aws", "label": "Test AWS", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    assert response.status_code == 201
    return app, fakes, client, auth


def aws_spec(**overrides):
    spec = {
        "name": "web-01",
        "region": "us-east-1",
        "machine_type": "t3.micro",
        "image_id": "ami-12345678",
        "disk_type": "gp3",
        "disk_gb": 8,
        "assign_public_ip": False,
    }
    spec.update(overrides)
    return spec


def make_plan(client, auth, **spec_overrides):
    return client.post(
        "/api/instances/plan",
        json={"provider": "aws", "spec": aws_spec(**spec_overrides)},
        headers=auth["headers"],
    )


def test_plan_requires_connected_credential(settings):
    app = create_app(settings)
    app.extensions["providers"] = {p: FakeProvider(p) for p in ("aws", "gcp", "oci")}
    client = app.test_client()
    auth = login_user(client)
    response = client.post("/api/instances/plan", json={"provider": "aws", "spec": aws_spec()}, headers=auth["headers"])
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "credential_not_connected"


def test_plan_allowed_returns_confirmation_token_and_audits(authed):
    app, _fakes, client, auth = authed
    response = make_plan(client, auth)
    assert response.status_code == 200
    body = response.get_json()
    assert body["allowed"] is True
    assert body["status"] == "eligible"
    assert body["requires_confirmation"] is True
    assert body["confirmation_token"] and len(body["confirmation_token"]) >= 32
    assert body["plan_id"]
    assert body["expires_at"]
    decision = body["decision"]
    assert decision["allowed"] is True
    assert all(key in decision for key in ("checks", "warnings", "normalized_spec", "catalog_version"))
    with session_scope(app.extensions["session_factory"]) as db:
        plans = db.scalars(select(CreatePlan)).all()
        assert len(plans) == 1
        assert plans[0].consumed_at is None
        assert plans[0].confirmation_token_hash != body["confirmation_token"]
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "instance.create.plan"))
        assert audit is not None and audit.outcome == "success"
        assert body["confirmation_token"] not in str(audit.details)


def test_plan_blocked_config_returns_no_token_and_no_plan(authed):
    app, _fakes, client, auth = authed
    response = make_plan(client, auth, machine_type="m5.large")
    assert response.status_code == 200
    body = response.get_json()
    assert body["allowed"] is False
    assert body["confirmation_token"] is None
    assert body["plan_id"] is None
    assert body["status"] == "blocked_by_policy"
    assert any(c["code"] == "machine_type" and c["blocking"] for c in body["decision"]["checks"])
    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(CreatePlan)) is None
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "instance.create.plan"))
        assert audit.outcome == "failure"


def test_plan_unverified_account_blocked(authed):
    _app, fakes, client, auth = authed
    fakes["aws"].eligibility = AccountEligibility("requires_verification", "Plan cannot be verified")
    body = make_plan(client, auth).get_json()
    assert body["allowed"] is False
    assert body["confirmation_token"] is None
    assert body["status"] == "requires_verification"


def test_plan_unknown_image_blocked(authed):
    _app, fakes, client, auth = authed
    fakes["aws"].images = [ImageOption(id="ami-other", name="Other", project="amazon", architecture="x86_64")]
    body = make_plan(client, auth).get_json()
    assert body["allowed"] is False
    assert any(c["code"] == "image" and c["blocking"] for c in body["decision"]["checks"])


def test_plan_fails_closed_when_usage_lookup_fails(authed):
    _app, fakes, client, auth = authed
    fakes["aws"].usage_error = ProviderError("usage API down", provider="aws")
    body = make_plan(client, auth).get_json()
    assert body["allowed"] is False
    assert body["confirmation_token"] is None
    assert body["status"] == "requires_verification"
    assert any(c["code"] == "provider_context" and c["blocking"] for c in body["decision"]["checks"])


def test_plan_public_ip_blocked(authed):
    _app, _fakes, client, auth = authed
    body = make_plan(client, auth, assign_public_ip=True).get_json()
    assert body["allowed"] is False
    assert body["status"] == "potentially_chargeable"
    assert any(c["code"] == "public_ip" and c["blocking"] for c in body["decision"]["checks"])


def test_confirm_provisions_once_with_sanitized_decision(authed):
    app, fakes, client, auth = authed
    plan = make_plan(client, auth).get_json()
    response = client.post(
        "/api/instances/confirm",
        json={"confirmation_token": plan["confirmation_token"], "idempotency_key": "create-key-0001"},
        headers=auth["headers"],
    )
    assert response.status_code == 201, response.get_data(as_text=True)
    body = response.get_json()
    assert body["replayed"] is False
    assert body["operation"]["status"] == "accepted"
    assert body["operation"]["action"] == "create"
    assert body["operation"]["provider_request_id"] == "req-fake-1"
    assert body["instance"]["state"] == "PENDING"
    assert body["instance"]["external_id"].startswith("i-")
    assert body["instance"]["is_demo"] is False

    fake = fakes["aws"]
    assert len(fake.create_specs) == 1
    spec = fake.create_specs[0]
    assert spec.name == "web-01"
    assert spec.region == "us-east-1"
    assert spec.machine_type == "t3.micro"
    assert spec.image_id == "ami-12345678"
    assert spec.disk_type == "gp3" and spec.disk_gb == 8
    assert spec.assign_public_ip is False
    assert fake.create_decisions[0]["allowed"] is True

    with session_scope(app.extensions["session_factory"]) as db:
        db_plan = db.scalar(select(CreatePlan))
        assert db_plan.consumed_at is not None
        ops = db.scalars(select(Operation)).all()
        assert len(ops) == 1 and ops[0].idempotency_key == "create-key-0001"
        cache = db.scalars(select(InstanceCache)).all()
        assert len(cache) == 1 and cache[0].is_demo is False
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "instance.create.confirm"))
        assert audit is not None and audit.outcome == "success"
        assert aws_credentials()["aws_secret_access_key"] not in str(audit.details)


def test_confirm_idempotent_replay_returns_same_operation(authed):
    _app, fakes, client, auth = authed
    plan = make_plan(client, auth).get_json()
    payload = {"confirmation_token": plan["confirmation_token"], "idempotency_key": "create-key-replay"}
    first = client.post("/api/instances/confirm", json=payload, headers=auth["headers"])
    second = client.post("/api/instances/confirm", json=payload, headers=auth["headers"])
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.get_json()["replayed"] is True
    assert second.get_json()["operation"]["id"] == first.get_json()["operation"]["id"]
    assert len(fakes["aws"].create_specs) == 1


def test_confirm_token_is_single_use_without_idempotency_key(authed):
    _app, fakes, client, auth = authed
    plan = make_plan(client, auth).get_json()
    payload = {"confirmation_token": plan["confirmation_token"]}
    assert client.post("/api/instances/confirm", json=payload, headers=auth["headers"]).status_code == 201
    reused = client.post("/api/instances/confirm", json=payload, headers=auth["headers"])
    assert reused.status_code == 409
    assert reused.get_json()["error"]["code"] == "confirmation_used"
    assert len(fakes["aws"].create_specs) == 1


def test_confirm_invalid_and_expired_tokens(authed):
    app, fakes, client, auth = authed
    invalid = client.post(
        "/api/instances/confirm",
        json={"confirmation_token": "x" * 40},
        headers=auth["headers"],
    )
    assert invalid.status_code == 400
    assert invalid.get_json()["error"]["code"] == "invalid_confirmation"

    plan = make_plan(client, auth).get_json()
    with session_scope(app.extensions["session_factory"]) as db:
        row = db.scalar(select(CreatePlan))
        row.expires_at = row.expires_at - timedelta(minutes=30)
    expired = client.post(
        "/api/instances/confirm",
        json={"confirmation_token": plan["confirmation_token"]},
        headers=auth["headers"],
    )
    assert expired.status_code == 400
    assert expired.get_json()["error"]["code"] == "confirmation_expired"
    assert fakes["aws"].create_specs == []


def test_confirm_requires_csrf(authed):
    _app, _fakes, client, auth = authed
    plan = make_plan(client, auth).get_json()
    response = client.post("/api/instances/confirm", json={"confirmation_token": plan["confirmation_token"]})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"


def test_confirm_recheck_blocks_when_eligibility_changes(authed):
    app, fakes, client, auth = authed
    plan = make_plan(client, auth).get_json()
    fakes["aws"].eligibility = AccountEligibility("ineligible", "Billing now disabled")
    response = client.post(
        "/api/instances/confirm",
        json={"confirmation_token": plan["confirmation_token"]},
        headers=auth["headers"],
    )
    assert response.status_code == 403
    error = response.get_json()["error"]
    assert error["code"] == "policy_blocked"
    assert error["details"]["decision"]["allowed"] is False
    assert fakes["aws"].create_specs == []
    with session_scope(app.extensions["session_factory"]) as db:
        row = db.scalar(select(CreatePlan))
        assert row.consumed_at is not None
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "instance.create.confirm"))
        assert audit.outcome == "failure"


def test_confirm_provider_failure_records_failed_operation_and_consumes_token(authed):
    app, fakes, client, auth = authed
    plan = make_plan(client, auth).get_json()
    fakes["aws"].create_error = ProviderError("Quota exceeded", code="aws_quota_exceeded", status_code=429, provider="aws")
    payload = {"confirmation_token": plan["confirmation_token"], "idempotency_key": "create-key-fail"}
    response = client.post("/api/instances/confirm", json=payload, headers=auth["headers"])
    assert response.status_code == 429
    assert response.get_json()["error"]["code"] == "aws_quota_exceeded"
    with session_scope(app.extensions["session_factory"]) as db:
        op = db.scalar(select(Operation))
        assert op is not None and op.status == "failed" and op.error_code == "aws_quota_exceeded"
        plan_row = db.scalar(select(CreatePlan))
        assert plan_row.consumed_at is not None
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "instance.create.confirm"))
        assert audit.outcome == "failure"
    # Retrying the failed idempotency key returns the recorded failure without a second provider call.
    replay = client.post("/api/instances/confirm", json=payload, headers=auth["headers"])
    assert replay.status_code == 200
    assert replay.get_json()["replayed"] is True
    assert replay.get_json()["operation"]["status"] == "failed"
    assert len(fakes["aws"].create_specs) == 1


def test_plan_rejects_unknown_provider_and_bad_schema(authed):
    _app, _fakes, client, auth = authed
    bad_provider = client.post("/api/instances/plan", json={"provider": "azure", "spec": aws_spec()}, headers=auth["headers"])
    assert bad_provider.status_code == 422
    missing_spec = client.post("/api/instances/plan", json={"provider": "aws"}, headers=auth["headers"])
    assert missing_spec.status_code == 422
    extra = client.post(
        "/api/instances/plan",
        json={"provider": "aws", "spec": aws_spec(), "unexpected": True},
        headers=auth["headers"],
    )
    assert extra.status_code == 422
