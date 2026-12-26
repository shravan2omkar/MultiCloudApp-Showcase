"""Credential connection/storage API tests with a fake provider (no cloud calls)."""

from __future__ import annotations

import json

import pytest
from conftest import aws_credentials, login_user
from fakes import FakeProvider
from sqlalchemy import select

from app import create_app
from app.db import session_scope
from app.errors import CredentialError
from app.models import AuditLog, InstanceCache, ProviderCredential
from app.providers.base import CredentialValidationResult


@pytest.fixture
def fake_app(settings):
    app = create_app(settings)
    fakes = {provider_id: FakeProvider(provider_id) for provider_id in ("aws", "gcp", "oci")}
    app.extensions["providers"] = fakes
    return app, fakes


def gcp_credentials() -> dict:
    return {
        "service_account_json": json.dumps(
            {
                "type": "service_account",
                "project_id": "demo-project",
                "private_key_id": "abc",
                "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n",
                "client_email": "deployer@demo-project.iam.gserviceaccount.com",
            }
        ),
        "project_id": "demo-project",
    }


def oci_credentials() -> dict:
    return {
        "tenancy_ocid": "ocid1.tenancy.oc1..example",
        "user_ocid": "ocid1.user.oc1..example",
        "fingerprint": "aa:bb:cc:dd",
        "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n",
        "region": "ap-mumbai-1",
        "compartment_ocid": "ocid1.compartment.oc1..example",
    }


def test_connect_aws_encrypts_and_never_returns_secret(fake_app):
    app, fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    creds = aws_credentials()
    response = client.post(
        "/api/credentials",
        json={"provider": "aws", "label": "Production", "credentials": creds},
        headers=auth["headers"],
    )
    assert response.status_code == 201, response.get_data(as_text=True)
    body = response.get_json()
    credential = body["credential"]
    assert credential["provider"] == "aws"
    assert credential["label"] == "Production"
    assert credential["status"] == "validated"
    assert credential["metadata"] == {"account_id": "123456789012"}
    serialized = response.get_data(as_text=True)
    assert creds["aws_secret_access_key"] not in serialized
    assert creds["aws_access_key_id"] not in serialized
    assert "ciphertext" not in serialized

    with session_scope(app.extensions["session_factory"]) as db:
        row = db.scalar(select(ProviderCredential))
        assert row is not None
        assert creds["aws_secret_access_key"].encode() not in row.ciphertext
        assert creds["aws_access_key_id"].encode() not in row.ciphertext
        assert len(row.nonce) == 12
        stored = app.extensions["cipher"].decrypt(
            row.ciphertext, row.nonce, aad=app.extensions["cipher"].associated_data(row.user_id, "aws")
        )
        assert stored == creds
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "credential.connect"))
        assert audit is not None and audit.outcome == "success"
        assert creds["aws_secret_access_key"] not in json.dumps(audit.details)

    listing = client.get("/api/credentials")
    assert listing.status_code == 200
    text = listing.get_data(as_text=True)
    assert creds["aws_secret_access_key"] not in text
    assert len(listing.get_json()["credentials"]) == 1
    assert fakes["aws"].calls[0][0] == "validate_credentials"


def test_connect_gcp_and_oci_payload_normalization(fake_app):
    app, fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    gcp = client.post(
        "/api/credentials",
        json={"provider": "gcp", "label": "GCP", "credentials": gcp_credentials()},
        headers=auth["headers"],
    )
    assert gcp.status_code == 201, gcp.get_data(as_text=True)
    oci = client.post(
        "/api/credentials",
        json={"provider": "oci", "credentials": oci_credentials(), "label": "OCI"},
        headers=auth["headers"],
    )
    assert oci.status_code == 201, oci.get_data(as_text=True)
    with session_scope(app.extensions["session_factory"]) as db:
        rows = db.scalars(select(ProviderCredential).order_by(ProviderCredential.provider)).all()
        assert [row.provider for row in rows] == ["gcp", "oci"]
        stored_gcp = app.extensions["cipher"].decrypt(
            rows[0].ciphertext, rows[0].nonce, aad=app.extensions["cipher"].associated_data(rows[0].user_id, "gcp")
        )
        parsed = json.loads(stored_gcp["service_account_json"])
        assert parsed["type"] == "service_account"
        assert "FAKE" in stored_gcp["service_account_json"]


def test_connect_validation_failure_is_rejected_and_audited(fake_app):
    app, fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    fakes["aws"].validation_error = CredentialError("AWS rejected the credentials.")
    response = client.post(
        "/api/credentials",
        json={"provider": "aws", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "credential_invalid"
    assert "AWS rejected the credentials." in response.get_json()["error"]["message"]
    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(ProviderCredential)) is None
        failures = db.scalars(select(AuditLog).where(AuditLog.action == "credential.connect")).all()
        assert failures and failures[0].outcome == "failure"


def test_connect_invalid_payloads_never_call_provider(fake_app):
    _app, fakes = fake_app
    client = _app.test_client()
    auth = login_user(client)
    cases = [
        {"provider": "aws", "credentials": {}},
        {"provider": "aws", "credentials": {"aws_access_key_id": "AKIA", "aws_secret_access_key": "sec", "extra": "x"}},
        {"provider": "gcp", "credentials": {"service_account_json": "not json"}},
        {"provider": "gcp", "credentials": {"service_account_json": {"type": "authorized_user"}}},
        {"provider": "oci", "credentials": {"tenancy_ocid": "x"}},
        {"provider": "azure", "credentials": {"x": "y"}},
    ]
    for payload in cases:
        response = client.post("/api/credentials", json=payload, headers=auth["headers"])
        assert response.status_code == 422, payload
    for fake in fakes.values():
        assert not any(call[0] == "validate_credentials" for call in fake.calls)


def test_connect_requires_csrf(fake_app):
    app, _fakes = fake_app
    client = app.test_client()
    login_user(client)
    response = client.post("/api/credentials", json={"provider": "aws", "credentials": aws_credentials()})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "csrf_failed"


def test_reconnect_replaces_credential_and_updates_metadata(fake_app):
    app, fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    first = client.post(
        "/api/credentials",
        json={"provider": "aws", "label": "first", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    assert first.status_code == 201
    fakes["aws"].validate_result = CredentialValidationResult(True, "revalidated", {"account_id": "999999999999"})
    second = client.post(
        "/api/credentials",
        json={"provider": "aws", "label": "second", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    assert second.status_code == 201
    assert second.get_json()["credential"]["label"] == "second"
    assert second.get_json()["credential"]["metadata"] == {"account_id": "999999999999"}
    with session_scope(app.extensions["session_factory"]) as db:
        assert len(db.scalars(select(ProviderCredential)).all()) == 1


def test_validate_stored_credential_flow(fake_app):
    app, fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    assert (
        client.post(
            "/api/credentials",
            json={"provider": "aws", "credentials": aws_credentials()},
            headers=auth["headers"],
        ).status_code
        == 201
    )
    fakes["aws"].validate_result = CredentialValidationResult(False, "STS token expired")
    response = client.post("/api/credentials/aws/validate", headers=auth["headers"])
    assert response.status_code == 200
    body = response.get_json()
    assert body["valid"] is False
    assert body["credential"]["status"] == "invalid"
    assert body["credential"]["message"] == "STS token expired"

    fakes["aws"].validate_result = CredentialValidationResult(True, "OK again", {"account_id": "123456789012"})
    response = client.post("/api/credentials/aws/validate", headers=auth["headers"])
    assert response.get_json()["valid"] is True
    assert response.get_json()["credential"]["status"] == "validated"


def test_validate_and_delete_unknown_or_missing_credentials(fake_app):
    app, _fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    missing = client.post("/api/credentials/aws/validate", headers=auth["headers"])
    assert missing.status_code == 400
    assert missing.get_json()["error"]["code"] == "credential_not_connected"
    unknown = client.post("/api/credentials/azure/validate", headers=auth["headers"])
    assert unknown.status_code == 404
    delete_missing = client.delete("/api/credentials/aws", headers=auth["headers"])
    assert delete_missing.status_code == 400


def test_delete_credential_removes_real_cache_but_keeps_demo_rows(fake_app):
    app, _fakes = fake_app
    client = app.test_client()
    auth = login_user(client)
    client.post(
        "/api/credentials",
        json={"provider": "aws", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    user_id = client.get("/api/auth/me").get_json()["user"]["id"]
    with session_scope(app.extensions["session_factory"]) as db:
        db.add(
            InstanceCache(
                user_id=user_id,
                provider="aws",
                external_id="i-cached",
                name="cached",
                state="RUNNING",
                is_demo=False,
                provider_metadata={},
            )
        )
        db.add(
            InstanceCache(
                user_id=user_id,
                provider="aws",
                external_id="demo-aws-1",
                name="demo",
                state="RUNNING",
                is_demo=True,
                provider_metadata={"demo": True},
            )
        )
    response = client.delete("/api/credentials/aws", headers=auth["headers"])
    assert response.status_code == 200
    assert response.get_json()["ok"] is True
    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(ProviderCredential)) is None
        rows = db.scalars(select(InstanceCache)).all()
        assert [row.external_id for row in rows] == ["demo-aws-1"]
        assert rows[0].is_demo is True
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "credential.disconnect"))
        assert audit is not None
