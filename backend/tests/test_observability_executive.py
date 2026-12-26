"""Observability, health/readiness and Executive Command Center API tests."""

from __future__ import annotations

import base64
import json
import logging
import sys
import types

import pytest
import requests
from conftest import aws_credentials, login_user, make_settings
from fakes import FakeProvider

from app import create_app
from app.logging_config import BufferedLogDrainHandler, JsonFormatter
from app.observability import (
    MetricsRegistry,
    capture_exception,
    init_sentry,
    scrub_sentry_event,
    sentry_status,
)
from app.policies import CATALOG_VERSION

EXPECTED_SECTIONS = [
    "business_overview",
    "reliability",
    "multi_cloud_operations",
    "security_governance",
    "cost_governance",
    "automation_productivity",
    "deployment_incidents",
]


class _BrokenEngine:
    def connect(self):
        raise RuntimeError("database down")


def test_liveness_does_not_depend_on_database_and_readiness_reports_failure(client, app):
    app.extensions["engine"] = _BrokenEngine()
    live = client.get("/health")
    assert live.status_code == 200
    live_body = live.get_json()
    assert live_body["status"] == "ok"
    assert live_body["alive"] is True
    assert live_body["checks"]["process"]["status"] == "ok"
    assert "database" not in live_body

    ready = client.get("/ready")
    assert ready.status_code == 503
    ready_body = ready.get_json()
    assert ready_body["ready"] is False
    assert ready_body["status"] == "degraded"
    assert ready_body["checks"]["database"]["status"] == "error"
    assert ready_body["database"] == "unavailable"

    compat = client.get("/api/health")
    assert compat.status_code == 503
    assert compat.get_json()["status"] == "degraded"
    assert compat.get_json()["catalog_version"] == CATALOG_VERSION
    assert client.get("/api/ready").status_code == 503
    # No secrets from settings are exposed by probes.
    assert "test-secret-key" not in ready.get_data(as_text=True)


def test_readiness_succeeds_with_schema_and_checks_optional_monitoring_flags(client):
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.get_json()
    assert body["ready"] is True
    assert body["database"] == "ok"
    assert body["checks"]["schema"]["status"] == "ok"
    assert body["checks"]["schema"]["missing_tables"] == []
    assert body["monitoring"]["sentry"]["configured"] is False
    assert body["monitoring"]["log_drain"]["configured"] is False
    assert body["version"]
    assert body["release"] == "unknown"


def test_readiness_reports_missing_schema_without_crashing(tmp_path):
    settings = make_settings(
        auto_create_schema=False,
        database_url=f"sqlite+pysqlite:///{tmp_path / 'empty.db'}",
    )
    app = create_app(settings)
    client = app.test_client()
    assert client.get("/health").status_code == 200
    ready = client.get("/ready")
    assert ready.status_code == 503
    body = ready.get_json()
    assert body["ready"] is False
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["schema"]["status"] == "error"
    assert "users" in body["checks"]["schema"]["missing_tables"]


def test_request_correlation_ids_and_metrics_exclude_probes(app, client):
    response = client.get("/api/auth/providers", headers={"X-Request-Id": "req-abc123"})
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "req-abc123"
    assert response.headers["X-Correlation-Id"] == "req-abc123"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]

    generated = client.get("/api/auth/providers", headers={"X-Correlation-Id": "corr-77"})
    assert generated.headers["X-Request-Id"] == "corr-77"
    invalid = client.get("/api/auth/providers", headers={"X-Request-Id": "bad value!"})
    generated_id = invalid.headers["X-Request-Id"]
    assert generated_id and generated_id != "bad value!"
    assert all(character.isalnum() or character in "-_" for character in generated_id)

    registry = app.extensions["metrics"]
    before = registry.snapshot()
    assert before["requests_total"] >= 3
    client.get("/health")
    client.get("/ready")
    client.get("/api/health")
    assert registry.snapshot()["requests_total"] == before["requests_total"]

    snapshot = registry.snapshot()
    assert snapshot["status_classes"]["2xx"] >= 3
    routes = {row["route"] for row in snapshot["routes"]}
    assert "/api/auth/providers" in routes
    assert snapshot["latency_ms"]["count"] >= 3
    assert snapshot["latency_ms"]["p95"] is not None


def test_dashboard_includes_running_stopped_region_and_sync_metadata(settings):
    app = create_app(settings)
    app.extensions["providers"] = {p: FakeProvider(p) for p in ("aws", "gcp", "oci")}
    client = app.test_client()
    auth = login_user(client)
    assert client.post("/api/instances/demo", json={}, headers=auth["headers"]).status_code == 201
    dashboard = client.get("/api/dashboard").get_json()
    instances = dashboard["instances"]
    assert instances["demo_total"] == 3
    assert instances["running_real"] == 0
    assert instances["stopped_real"] == 0
    assert instances["by_region"] == {}
    assert instances["last_synced_at"]


def _executive_seed(client, auth):
    """Seed a credential, demo records, policy evaluation and a demo lifecycle operation."""
    credential = client.post(
        "/api/credentials",
        json={"provider": "aws", "label": "Exec AWS", "credentials": aws_credentials()},
        headers=auth["headers"],
    )
    assert credential.status_code in {201, 409}, credential.get_data(as_text=True)
    seeded = client.post("/api/instances/demo", json={}, headers=auth["headers"])
    assert seeded.status_code == 201
    demo = seeded.get_json()["instances"]
    aws_demo = next(item for item in demo if item["provider"] == "aws")
    action = client.post(
        "/api/instances/action",
        json={"provider": "aws", "external_id": aws_demo["external_id"], "action": "stop"},
        headers=auth["headers"],
    )
    assert action.status_code == 200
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
    return demo


def test_executive_overview_requires_auth(client):
    response = client.get("/api/executive/overview")
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "not_authenticated"


def test_executive_overview_contract_and_honest_unavailable_metrics(settings):
    app = create_app(settings)
    app.extensions["providers"] = {p: FakeProvider(p) for p in ("aws", "gcp", "oci")}
    client = app.test_client()
    auth = login_user(client)
    _executive_seed(client, auth)

    response = client.get("/api/executive/overview?window=7d&provider=all")
    assert response.status_code == 200
    body = response.get_json()
    assert body["window"] == "7d"
    assert body["provider"] == "all"
    assert body["catalog_version"] == CATALOG_VERSION
    assert body["app_version"]
    assert body["generated_at"]
    assert body["filters"]["windows"] == ["24h", "7d", "30d", "all"]
    assert body["connected_provider_ids"] == ["aws"]
    assert set(body["metric_contract"].keys()) == {"live", "demo", "unavailable", "as_of"}

    section_ids = [section["id"] for section in body["sections"]]
    assert section_ids == EXPECTED_SECTIONS
    metrics_by_id = {}
    for section in body["sections"]:
        assert section["title"]
        assert section["description"]
        assert isinstance(section["metrics"], list) and section["metrics"]
        assert isinstance(section["charts"], list)
        for metric in section["metrics"]:
            for field in ("id", "label", "value", "unit", "definition", "source", "as_of", "data_basis"):
                assert field in metric, f"metric missing {field}: {metric}"
            assert metric["data_basis"] in {"live", "demo", "unavailable"}
            assert metric["definition"].strip()
            assert metric["source"].strip()
            assert metric["as_of"]
            metrics_by_id[metric["id"]] = metric
        for chart in section["charts"]:
            assert chart["id"] and chart["title"] and chart["description"]
            assert isinstance(chart["items"], list)
            for item in chart["items"]:
                assert "label" in item and "value" in item

    assert metrics_by_id["connected_providers"]["value"] == 1
    assert metrics_by_id["demo_records"]["value"] == 3
    assert metrics_by_id["demo_records"]["data_basis"] == "demo"
    assert metrics_by_id["real_instances_total"]["value"] == 0
    assert metrics_by_id["operations_total"]["value"] >= 1
    assert metrics_by_id["operations_accepted"]["value"] >= 1
    assert metrics_by_id["policy_evaluations"]["value"] >= 1
    assert metrics_by_id["policy_blocks"]["value"] >= 1
    assert metrics_by_id["credentials_validated"]["value"] >= 0
    assert metrics_by_id["readiness_status"]["value"] == "ready"
    assert metrics_by_id["database_connectivity"]["value"] == "ok"
    assert metrics_by_id["schema_status"]["value"] == "ok"
    assert metrics_by_id["process_uptime_seconds"]["value"] is not None
    assert metrics_by_id["requests_total"]["value"] >= 1
    assert metrics_by_id["active_sessions"]["value"] >= 1
    assert metrics_by_id["policy_catalog_version"]["value"] == CATALOG_VERSION
    assert metrics_by_id["auto_upgrade_protection"]["value"] == "blocked"
    assert metrics_by_id["confirmation_model"]["value"] == "two-phase"
    assert metrics_by_id["failed_operations_signal"]["value"] == 0

    # Metrics requiring external billing/incident integrations are explicitly unavailable,
    # never estimated or fabricated.
    for unavailable_id in (
        "cloud_spend_month_to_date",
        "estimated_savings",
        "manual_effort_saved_hours",
        "deployment_timestamp",
        "incident_tracker",
    ):
        assert metrics_by_id[unavailable_id]["value"] is None
        assert metrics_by_id[unavailable_id]["data_basis"] == "unavailable"
        assert "not" in metrics_by_id[unavailable_id]["source"].lower()

    text = response.get_data(as_text=True)
    assert "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY" not in text
    assert "csrf-token" not in text


def test_executive_filters_validation_and_tenant_isolation(settings):
    app = create_app(settings)
    app.extensions["providers"] = {p: FakeProvider(p) for p in ("aws", "gcp", "oci")}
    owner = app.test_client()
    auth = login_user(owner)
    _executive_seed(owner, auth)

    filtered = owner.get("/api/executive/overview?window=24h&provider=aws")
    assert filtered.status_code == 200
    body = filtered.get_json()
    metrics = {
        metric["id"]: metric for section in body["sections"] for metric in section["metrics"]
    }
    assert body["provider"] == "aws"
    assert metrics["demo_records"]["value"] == 1
    assert metrics["aws_instances"]["value"] == 0
    # Provider filter restricts the catalog cards to the selected provider.
    multi_cloud = next(section for section in body["sections"] if section["id"] == "multi_cloud_operations")
    inventory_chart = next(chart for chart in multi_cloud["charts"] if chart["id"] == "inventory_by_provider")
    assert [item["label"] for item in inventory_chart["items"]] == ["AWS"]

    assert owner.get("/api/executive/overview?window=1y").status_code == 400
    assert owner.get("/api/executive/overview?window=1y").get_json()["error"]["code"] == "invalid_filter"
    assert owner.get("/api/executive/overview?provider=azure").status_code == 400

    other = app.test_client()
    other_auth = login_user(other, email="other@example.com", name="Other Tenant")
    other_body = other.get("/api/executive/overview").get_json()
    other_metrics = {
        metric["id"]: metric for section in other_body["sections"] for metric in section["metrics"]
    }
    assert other_metrics["demo_records"]["value"] == 0
    assert other_metrics["operations_total"]["value"] == 0
    assert other_metrics["connected_providers"]["value"] == 0
    assert other_metrics["audit_events"]["value"] >= 1  # own sign-in audit only
    assert other_auth["user"]["email"] == "other@example.com"


def test_metrics_registry_percentiles_and_bounds():
    registry = MetricsRegistry(max_samples=4)
    for index, duration in enumerate([10.0, 20.0, 30.0, 40.0, 100.0]):
        registry.record_request(
            method="GET",
            route="/api/demo",
            status=500 if index == 4 else 200,
            duration_ms=duration,
        )
    snapshot = registry.snapshot()
    assert snapshot["scope"] == "current_process"
    assert snapshot["requests_total"] == 5
    assert snapshot["status_classes"] == {"2xx": 4, "3xx": 0, "4xx": 0, "5xx": 1}
    assert snapshot["server_error_rate_percent"] == 20.0
    # Only the last four samples are retained in the bounded buffer.
    assert snapshot["latency_ms"]["count"] == 4
    assert snapshot["latency_ms"]["max"] == 100.0
    assert snapshot["latency_ms"]["p50"] is not None
    assert snapshot["routes"][0]["route"] == "/api/demo"
    assert snapshot["routes"][0]["server_errors"] == 1

    empty = MetricsRegistry().snapshot()
    assert empty["latency_ms"]["p95"] is None
    assert empty["server_error_rate_percent"] is None


def test_json_formatter_redacts_sensitive_fields():
    formatter = JsonFormatter()
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "hello", (), None)
    record.extra_fields = {
        "authorization": "Bearer top-secret",
        "nested": {"aws_secret_access_key": "supersecret", "ok": "visible"},
        "request_id": "req-1",
    }
    payload = json.loads(formatter.format(record))
    assert payload["authorization"] == "<redacted>"
    assert payload["nested"]["aws_secret_access_key"] == "<redacted>"
    assert payload["nested"]["ok"] == "visible"
    assert payload["request_id"] == "req-1"
    assert "supersecret" not in json.dumps(payload)
    assert "top-secret" not in json.dumps(payload)


def test_buffered_log_drain_redacts_and_handles_failures(monkeypatch):
    calls = []

    class FakeResponse:
        status_code = 204

    def fake_post(url, data=None, headers=None, timeout=None):
        calls.append({"url": url, "data": data, "headers": headers, "timeout": timeout})
        return FakeResponse()

    monkeypatch.setattr(requests, "post", fake_post)
    handler = BufferedLogDrainHandler("https://logs.example.invalid/ingest", "drain-token", flush_interval=0.2)
    handler.setFormatter(JsonFormatter())
    record = logging.LogRecord("test", logging.INFO, __file__, 42, "event", (), None)
    record.extra_fields = {"secret_access_key": "hidden-value", "status": 200}
    handler.emit(record)
    assert handler.flush_once() == 1
    handler.close()
    assert len(calls) == 1
    assert calls[0]["url"] == "https://logs.example.invalid/ingest"
    assert calls[0]["headers"]["Authorization"] == "Bearer drain-token"
    assert "hidden-value" not in calls[0]["data"]
    assert "<redacted>" in calls[0]["data"]

    def failing_post(*_args, **_kwargs):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(requests, "post", failing_post)
    failing = BufferedLogDrainHandler("https://logs.example.invalid/ingest", "token")
    failing.setFormatter(JsonFormatter())
    failing.emit(record)
    assert failing.flush_once() == 0
    assert failing.dropped == 1
    failing.close()


def test_sentry_is_noop_when_unset_and_scrubs_events_when_configured(monkeypatch):
    init_sentry(make_settings(sentry_dsn=""))
    assert sentry_status()["configured"] is False
    capture_exception(RuntimeError("no-op when disabled"))

    # Build a tiny fake sentry_sdk package so the test never needs the real SDK.
    init_calls = {}
    captured = {}
    tags = {}

    class FakeScope:
        def set_tag(self, key, value):
            tags[key] = value

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

    fake_sdk = types.ModuleType("sentry_sdk")
    fake_sdk.init = lambda **kwargs: init_calls.update(kwargs)
    fake_sdk.capture_exception = lambda error: captured.setdefault("error", error)
    fake_sdk.push_scope = lambda: FakeScope()
    fake_integrations = types.ModuleType("sentry_sdk.integrations")
    fake_flask = types.ModuleType("sentry_sdk.integrations.flask")

    class FakeFlaskIntegration:
        pass

    fake_flask.FlaskIntegration = FakeFlaskIntegration
    monkeypatch.setitem(sys.modules, "sentry_sdk", fake_sdk)
    monkeypatch.setitem(sys.modules, "sentry_sdk.integrations", fake_integrations)
    monkeypatch.setitem(sys.modules, "sentry_sdk.integrations.flask", fake_flask)

    settings = make_settings(
        sentry_dsn="https://public@example.invalid/1",
        release="commit-abc",
        sentry_traces_sample_rate=0.25,
    )
    try:
        assert init_sentry(settings) is True
        assert sentry_status() == {"configured": True, "reason": "configured"}
        assert init_calls["dsn"] == "https://public@example.invalid/1"
        assert init_calls["send_default_pii"] is False
        assert init_calls["release"] == "commit-abc"
        assert init_calls["traces_sample_rate"] == 0.25
        assert init_calls["environment"] == "testing"
        assert init_calls["before_send"] is scrub_sentry_event

        scrubbed = scrub_sentry_event(
            {
                "message": "boom",
                "extra": {"password": "p", "token": "t", "safe": "ok"},
                "request": {
                    "data": {"secret_access_key": "x"},
                    "cookies": {"mc_session": "cookie"},
                    "query_string": "token=abc",
                    "headers": {
                        "Authorization": "Bearer x",
                        "Cookie": "mc_session=x",
                        "Accept": "application/json",
                    },
                },
            }
        )
        assert scrubbed["extra"]["password"] == "<redacted>"
        assert scrubbed["extra"]["safe"] == "ok"
        assert "data" not in scrubbed["request"]
        assert "cookies" not in scrubbed["request"]
        assert "query_string" not in scrubbed["request"]
        assert "Authorization" not in scrubbed["request"]["headers"]
        assert scrubbed["request"]["headers"]["Accept"] == "application/json"

        error = RuntimeError("boom")
        capture_exception(error, request_id="req-9")
        assert captured["error"] is error
        assert tags["request_id"] == "req-9"
    finally:
        init_sentry(make_settings(sentry_dsn=""))
        assert sentry_status()["configured"] is False


def test_config_from_env_reads_optional_monitoring_settings(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("TESTING", "true")
    monkeypatch.setenv("FLASK_SECRET_KEY", "env-secret")
    monkeypatch.setenv("CREDENTIAL_MASTER_KEY", base64.b64encode(b"z" * 32).decode())
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "deadbeef")
    monkeypatch.setenv("SENTRY_DSN", "https://public@example.invalid/1")
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")
    monkeypatch.setenv("LOG_DRAIN_URL", "https://logs.example.invalid/ingest")
    monkeypatch.setenv("LOG_DRAIN_TOKEN", "token-value")
    settings = Settings.from_env()
    assert settings.release == "deadbeef"
    assert settings.sentry_dsn == "https://public@example.invalid/1"
    assert settings.sentry_traces_sample_rate == 0.1
    assert settings.log_drain_url == "https://logs.example.invalid/ingest"
    assert settings.log_drain_token == "token-value"

    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", "not-a-number")
    with pytest.raises(RuntimeError, match="SENTRY_TRACES_SAMPLE_RATE"):
        Settings.from_env()
