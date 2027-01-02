"""Telemetry persistence, monitoring intelligence and privacy analytics tests."""

from __future__ import annotations

from datetime import timedelta

from conftest import login_user, make_settings
from sqlalchemy import func, select

from app import create_app
from app.db import session_scope
from app.models import (
    DeploymentEvent,
    ExceptionEvent,
    Incident,
    ProductEvent,
    RequestMetricBucket,
    SystemMetricBucket,
    utcnow,
)
from app.services.monitoring import build_monitoring_overview, evaluate_and_persist_incidents
from app.services.telemetry import record_exception_event
from app.version import APP_VERSION


def test_monitoring_endpoints_require_auth_and_are_readable_in_showcase(settings):
    app = create_app(settings)
    anonymous = app.test_client()
    for path in (
        "/api/monitoring/overview",
        "/api/monitoring/history",
        "/api/monitoring/incidents",
        "/api/monitoring/coverage",
    ):
        assert anonymous.get(path).status_code == 401, path

    showcase = app.test_client()
    assert showcase.post("/api/auth/showcase-login").status_code == 200
    overview = showcase.get("/api/monitoring/overview?window=1h")
    assert overview.status_code == 200
    assert overview.headers.get("Cache-Control") == "no-store"
    body = overview.get_json()
    assert body["labels"]["live"].startswith("Measured")
    assert "coverage" in body and "incidents" in body
    assert showcase.get("/api/monitoring/history?window=24h").status_code == 200
    assert showcase.get("/api/monitoring/incidents").status_code == 200
    assert showcase.get("/api/monitoring/coverage").status_code == 200
    bad = showcase.get("/api/monitoring/overview?window=forever")
    assert bad.status_code == 400
    assert bad.get_json()["error"]["code"] == "invalid_filter"


def test_measured_requests_persist_and_aggregate_consistently(settings):
    app = create_app(settings)
    client = app.test_client()
    login_user(client)  # 1 non-probe request: POST /api/auth/dev-login
    assert client.get("/api/instances").status_code == 200  # 2nd
    assert client.get("/api/dashboard").status_code == 200  # 3rd
    assert client.get("/api/instances").status_code == 200  # 4th

    telemetry = app.extensions["telemetry"]
    flushed = telemetry.flush()
    assert flushed["flushed"] is True

    overview = client.get("/api/monitoring/overview?window=1h")
    assert overview.status_code == 200
    body = overview.get_json()
    summary = body["summary"]
    assert summary["requests"] == 4
    assert summary["status_classes"]["2xx"] == 4
    assert summary["server_error_rate_percent"] == 0.0
    assert body["history"]["source"] == "request_metric_buckets"
    points = body["history"]["points"]
    assert len(points) == 1
    assert points[0]["requests"] == 4
    assert sum(point["requests"] for point in points) == summary["requests"]
    route_requests = sum(route["requests"] for route in body["errors"]["routes"])
    assert route_requests == summary["requests"]
    # Persisted histogram percentiles are explicitly approximate; live are exact.
    assert body["latency"]["historical"]["count"] == 4
    assert body["latency"]["historical"]["approximate"] is True
    assert body["latency"]["live_process"]["approximate"] is False
    assert body["live_process"]["requests_total"] >= 4
    assert body["live_process"]["scope"] == "current_process"
    # The overview request itself is recorded after its response and flushed next call.
    second = client.get("/api/monitoring/overview?window=1h").get_json()
    assert second["summary"]["requests"] == 5


def test_telemetry_flush_failure_retains_buffered_measurements(monkeypatch):
    app = create_app(make_settings())
    telemetry = app.extensions["telemetry"]
    client = app.test_client()
    login_user(client)
    # Simulate a transient database failure on the flush transaction.
    original_factory = telemetry.session_factory

    class BrokenSession:
        def __init__(self):
            self.rolled_back = False

        def scalar(self, *args, **kwargs):
            raise RuntimeError("database offline")

        def rollback(self):
            self.rolled_back = True

        def close(self):
            pass

    broken = BrokenSession()
    telemetry.session_factory = lambda: broken
    result = telemetry.flush()
    assert result == {"flushed": False, "reason": "database_error"}
    assert broken.rolled_back is True
    assert telemetry.pending_counts()["request_buckets"] >= 1

    # Restoring the real database lets the retained measurements persist.
    telemetry.session_factory = original_factory
    assert telemetry.flush()["flushed"] is True
    with session_scope(original_factory) as db:
        total = db.scalar(select(func.sum(RequestMetricBucket.requests)))
        assert int(total or 0) == 1


def test_incident_detection_latency_exceptions_and_recovery(settings):
    app = create_app(settings)
    factory = app.extensions["session_factory"]
    now = utcnow()
    recent = now - timedelta(minutes=2)
    with session_scope(factory) as db:
        db.add(
            RequestMetricBucket(
                bucket_start=recent,
                route="/api/instances",
                method="GET",
                requests=10,
                s2xx=4,
                s5xx=6,
                duration_sum_ms=20000.0,
                duration_max_ms=3000.0,
                lat_le_100=1,
                lat_le_250=2,
                lat_le_500=3,
                lat_le_1000=4,
                lat_le_2500=5,
                lat_gt_2500=5,
            )
        )
        db.add(
            ExceptionEvent(
                request_id="req-123",
                error_type="RuntimeError",
                method="GET",
                route="/api/instances",
                status_code=500,
                created_at=recent,
            )
        )

    with session_scope(factory) as db:
        evaluate_and_persist_incidents(db, settings=settings, telemetry=None, now=now)
    with session_scope(factory) as db:
        incidents = {row.kind: row for row in db.scalars(select(Incident)).all()}
        assert set(incidents) >= {"http_5xx", "latency_degradation", "unhandled_exceptions"}
        http = incidents["http_5xx"]
        assert http.status == "open"
        assert http.severity == "critical"
        assert http.detected_by == "in_app_monitoring"
        assert http.evidence["evidence_type"] == "measured_telemetry"
        assert http.evidence["ai_hypothesis"] is False if "ai_hypothesis" in http.evidence else True
        assert http.evidence["s5xx"] == 6
        assert http.evidence["server_error_rate_percent"] == 60.0
        assert http.evidence["recommendation"]
        latency = incidents["latency_degradation"]
        assert latency.evidence["percentiles_approximate"] is True
        assert latency.evidence["latency_ms"]["p95"] >= 2500.0
        exc = incidents["unhandled_exceptions"]
        assert exc.evidence["request_ids"] == ["req-123"]
        assert exc.evidence["error_types"] == ["RuntimeError"]
        # Exception metadata stores no message/body fields.
        row = db.scalar(select(ExceptionEvent))
        assert not hasattr(row, "message")

    # A later evaluation with no signal in the detection window resolves and verifies recovery.
    later = now + timedelta(minutes=40)
    with session_scope(factory) as db:
        evaluate_and_persist_incidents(db, settings=settings, telemetry=None, now=later)
    with session_scope(factory) as db:
        resolved = {row.kind: row for row in db.scalars(select(Incident)).all()}
        for kind in ("http_5xx", "latency_degradation", "unhandled_exceptions"):
            assert resolved[kind].status == "resolved"
            assert resolved[kind].resolved_at is not None
            assert resolved[kind].recovery_verified is True
            assert resolved[kind].evidence["recovery"]["verified_at"]

    # Old signals outside the 15-minute window must not re-open the incidents.
    with session_scope(factory) as db:
        evaluate_and_persist_incidents(db, settings=settings, telemetry=None, now=later + timedelta(minutes=1))
    with session_scope(factory) as db:
        again = {row.kind: row for row in db.scalars(select(Incident)).all()}
        assert all(again[kind].status == "resolved" for kind in ("http_5xx", "latency_degradation", "unhandled_exceptions"))


def test_incident_detection_handles_database_unavailable_without_raising(settings):
    class BrokenDB:
        def __init__(self):
            self.rolled_back = False

        def execute(self, *args, **kwargs):
            raise RuntimeError("database offline")

        def rollback(self):
            self.rolled_back = True

    broken = BrokenDB()
    result = evaluate_and_persist_incidents(broken, settings=settings, telemetry=None)
    assert result == []
    assert broken.rolled_back is True


def test_database_probe_failure_signal_is_reported_as_incident(settings):
    app = create_app(settings)
    factory = app.extensions["session_factory"]
    now = utcnow()

    class FailingTelemetry:
        def last_system(self):
            return {
                "database_ok": False,
                "database_error": "OperationalError",
                "sampled_at": now.isoformat(),
            }

    with session_scope(factory) as db:
        evaluate_and_persist_incidents(
            db, settings=settings, telemetry=FailingTelemetry(), now=now
        )
    with session_scope(factory) as db:
        incident = db.scalar(select(Incident).where(Incident.kind == "database_unavailable"))
        assert incident is not None
        assert incident.status == "open"
        assert incident.evidence["database_error"] == "OperationalError"


def test_overview_renders_and_resolves_detected_incident(settings):
    app = create_app(settings)
    client = app.test_client()
    login_user(client)
    factory = app.extensions["session_factory"]
    now = utcnow()

    with session_scope(factory) as db:
        db.add(
            RequestMetricBucket(
                bucket_start=now - timedelta(minutes=1),
                route="/api/instances",
                method="GET",
                requests=12,
                s2xx=7,
                s5xx=5,
                duration_sum_ms=1200.0,
                duration_max_ms=300.0,
                lat_le_100=4,
                lat_le_250=8,
                lat_le_500=12,
                lat_le_1000=12,
                lat_le_2500=12,
                lat_gt_2500=0,
            )
        )

    overview = client.get("/api/monitoring/overview?window=1h").get_json()
    assert overview["incidents"]["open"]
    open_http = [row for row in overview["incidents"]["open"] if row["kind"] == "http_5xx"]
    assert len(open_http) == 1
    assert open_http[0]["ai_hypothesis"] is False
    assert open_http[0]["evidence_type"] == "measured_telemetry"
    assert open_http[0]["recommended_remediation"]
    assert overview["incidents"]["detection"]["engine"] == "deterministic_thresholds"
    assert overview["incidents"]["alerts"]["configured"] is False
    assert overview["summary"]["status_classes"]["5xx"] == 5

    # Age the failing bucket outside the 15-minute detection window but still inside 1h.
    with session_scope(factory) as db:
        row = db.scalar(select(RequestMetricBucket).where(RequestMetricBucket.route == "/api/instances"))
        row.bucket_start = now - timedelta(minutes=50)
    recovered = client.get("/api/monitoring/overview?window=1h").get_json()
    assert not any(row["kind"] == "http_5xx" for row in recovered["incidents"]["open"])
    resolved = [row for row in recovered["incidents"]["resolved"] if row["kind"] == "http_5xx"]
    assert len(resolved) == 1
    assert resolved[0]["recovery_verified"] is True


def test_exception_handler_persists_safe_metadata_only(settings):
    app = create_app(settings)
    client = app.test_client()

    @app.get("/api/_test_boom")
    def _boom():
        raise RuntimeError("secret-value-should-not-be-persisted")

    response = client.get("/api/_test_boom", headers={"X-Request-Id": "req-boom-1"})
    assert response.status_code == 500
    body = response.get_json()
    assert body["error"]["code"] == "internal_error"
    assert "secret-value-should-not-be-persisted" not in response.get_data(as_text=True)
    assert "Traceback" not in response.get_data(as_text=True)

    with session_scope(app.extensions["session_factory"]) as db:
        row = db.scalar(select(ExceptionEvent).where(ExceptionEvent.request_id == "req-boom-1"))
        assert row is not None
        assert row.error_type == "RuntimeError"
        assert row.route == "/api/_test_boom"
        assert row.status_code == 500
        stored = " ".join(
            str(getattr(row, column)) for column in ("request_id", "error_type", "method", "route")
        )
        assert "secret-value-should-not-be-persisted" not in stored


def test_record_exception_event_returns_false_when_store_unavailable():
    class BrokenSession:
        def add(self, *args, **kwargs):
            pass

        def commit(self):
            raise RuntimeError("disk full")

        def rollback(self):
            pass

        def close(self):
            pass

    assert (
        record_exception_event(
            lambda: BrokenSession(),
            request_id="req-x",
            error_type="RuntimeError",
            method="GET",
            route="/api/x",
        )
        is False
    )


def test_coverage_labels_and_honest_boundaries(settings):
    app = create_app(settings)
    client = app.test_client()
    login_user(client)
    coverage = client.get("/api/monitoring/coverage?window=1h").get_json()
    items = {item["id"]: item for item in coverage["coverage"]}
    assert items["alert_notifications"]["status"] == "NOT CONFIGURED"
    assert items["external_uptime_checks"]["status"] == "NOT CONFIGURED"
    assert items["platform_infrastructure_metrics"]["status"] == "UNAVAILABLE"
    assert items["email_delivery"]["status"] == "NOT CONFIGURED"
    assert items["cloud_provider_health"]["status"] == "NOT CONFIGURED"
    assert items["database_connectivity_latency"]["status"] == "LIVE"
    assert items["incident_detection"]["status"] == "LIVE"
    assert items["http_request_metrics"]["status"] in {"LIVE", "UNVERIFIED"}
    for item in coverage["coverage"]:
        assert {"status", "detail", "source", "freshness", "data_basis"} <= set(item)
        assert item["status"] in {
            "LIVE",
            "DEMO",
            "UNAVAILABLE",
            "NOT CONFIGURED",
            "UNVERIFIED",
        }
        assert item["freshness"]["as_of"]
    assert coverage["labels"]["not_configured"]
    boundaries = " ".join(coverage["evidence_boundaries"]).lower()
    assert "not a 24/7 monitoring service" in boundaries
    assert "no alert messages" in boundaries
    assert "approximate" in boundaries


def test_product_analytics_contain_no_pii_and_measurable_activity(settings):
    app = create_app(settings)
    client = app.test_client()
    response = client.post(
        "/api/auth/register",
        json={"email": "private.person@example.com", "password": "correct-horse-battery-staple-42"},
    )
    assert response.status_code == 201
    csrf = response.get_json()["csrf_token"]
    client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    client.post(
        "/api/auth/login",
        json={"email": "private.person@example.com", "password": "wrong-password-12345"},
    )
    client.post("/api/auth/showcase-login")

    with session_scope(app.extensions["session_factory"]) as db:
        rows = list(db.scalars(select(ProductEvent)).all())
        events = {row.event for row in rows}
        assert {"register_success", "logout", "login_failed", "showcase_session_started"} <= events
        for row in rows:
            serialized = f"{row.event} {row.category} {row.path or ''}"
            assert "private.person@example.com" not in serialized
            assert "@" not in serialized
            assert "password" not in serialized
            assert row.event in {
                "register_success",
                "register_failed",
                "login_success",
                "login_failed",
                "logout",
                "showcase_session_started",
                "demo_usage",
                "email_verified",
                "email_verify_failed",
                "email_verify_unavailable",
                "email_verification_requested",
                "password_reset_requested",
                "password_reset_completed",
                "password_reset_failed",
                "password_reset_unavailable",
                "password_reset_delivery_failed",
                "landing_visit",
            }

    # Analytics reads are aggregate only.
    authed = app.test_client()
    login_user(authed, email="observer@example.com")
    overview = authed.get("/api/monitoring/overview?window=1h").get_json()
    analytics = overview["analytics"]
    assert analytics["total_events_window"] >= 4
    assert "No emails" not in str(analytics)
    assert "private.person@example.com" not in str(overview)
    for event in analytics["events"]:
        assert set(event) == {"event", "category", "count"}


def test_deployment_start_events_are_recorded_honestly(settings):
    app = create_app(settings)
    with session_scope(app.extensions["session_factory"]) as db:
        rows = list(db.scalars(select(DeploymentEvent)).all())
        assert len(rows) == 1
        assert rows[0].app_version == APP_VERSION
        assert "not proof of a successful Render deployment" in rows[0].note
    overview = build_monitoring_overview(
        app.extensions["session_factory"](),
        settings=settings,
        registry=app.extensions["metrics"],
        telemetry=app.extensions["telemetry"],
        window="1h",
    )
    assert overview["deployments"][0]["app_version"] == APP_VERSION
    assert "not proof" in overview["deployments"][0]["note"]


def test_system_metric_sample_persists_and_handles_db_failure(settings):
    app = create_app(settings)
    telemetry = app.extensions["telemetry"]
    sample = telemetry.capture_system_sample()
    assert sample["database_ok"] is True
    assert sample["database_latency_ms"] is not None
    assert sample["persisted"] is True
    with session_scope(app.extensions["session_factory"]) as db:
        assert db.scalar(select(func.count()).select_from(SystemMetricBucket)) == 1

    original_factory = telemetry.session_factory

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("offline")

        def rollback(self):
            pass

        def close(self):
            pass

    telemetry.session_factory = lambda: BrokenSession()
    failed = telemetry.capture_system_sample()
    assert failed["database_ok"] is False
    assert failed["database_error"] == "RuntimeError"
    assert failed["persisted"] is False
    telemetry.session_factory = original_factory
