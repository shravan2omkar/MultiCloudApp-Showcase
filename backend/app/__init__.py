"""MultiCloud Control Center Flask application factory."""

from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Any

from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Settings
from .db import build_engine, build_session_factory, session_scope
from .errors import AppError
from .logging_config import configure_logging, log_event
from .models import Base, DeploymentEvent, utcnow
from .observability import MetricsRegistry, capture_exception, init_sentry
from .policies import CATALOG_VERSION
from .providers import build_providers
from .security.crypto import CredentialCipher
from .services.audit import AuditLogger
from .services.telemetry import TelemetryService, record_exception_event
from .version import APP_VERSION

logger = logging.getLogger(__name__)

API_VERSION = APP_VERSION


def _json_error(payload: dict[str, Any], status_code: int):
    response = jsonify(payload)
    response.status_code = status_code
    response.headers["Cache-Control"] = "no-store"
    return response


def _register_blueprints(app: Flask) -> None:
    from .agent.routes import agent_bp
    from .auth.routes import auth_bp
    from .routes.credentials import credentials_bp
    from .routes.executive import executive_bp
    from .routes.health import health_bp
    from .routes.instances import instances_bp
    from .routes.meta import meta_bp
    from .routes.monitoring import monitoring_bp
    from .routes.providers import providers_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(credentials_bp)
    app.register_blueprint(providers_bp)
    app.register_blueprint(instances_bp)
    app.register_blueprint(meta_bp)
    app.register_blueprint(executive_bp)
    app.register_blueprint(agent_bp)
    app.register_blueprint(monitoring_bp)
    app.register_blueprint(health_bp)


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(AppError)
    def handle_app_error(error: AppError):
        payload = error.to_dict()
        response = _json_error(payload, error.status_code)
        if error.code == "rate_limited" and isinstance(error.details, dict):
            retry_after = error.details.get("retry_after_seconds")
            if isinstance(retry_after, int) and retry_after > 0:
                response.headers["Retry-After"] = str(min(retry_after, 3600))
        return response

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        if request.path.startswith("/api/") or request.path == "/api":
            code = "not_found" if error.code == 404 else "method_not_allowed" if error.code == 405 else "http_error"
            message = {
                404: "Resource not found.",
                405: "HTTP method is not allowed for this endpoint.",
            }.get(error.code or 500, "Request could not be processed.")
            return _json_error({"error": {"code": code, "message": message}}, error.code or 500)
        return error

    @app.errorhandler(Exception)
    def handle_unexpected(error: Exception):
        request_id = getattr(g, "request_id", "")
        logger.exception(
            "Unhandled error",
            extra={"extra_fields": {"request_id": request_id, "path": request.path, "error_type": type(error).__name__}},
        )
        capture_exception(error, request_id=request_id)
        try:
            record_exception_event(
                app.extensions["session_factory"],
                request_id=request_id,
                error_type=type(error).__name__,
                method=request.method,
                route=request.url_rule.rule if request.url_rule is not None else "unmatched",
                status_code=500,
            )
        except Exception:  # noqa: BLE001
            pass
        if request.path.startswith("/api/") or request.path == "/api":
            return _json_error(
                {"error": {"code": "internal_error", "message": "An unexpected server error occurred.", "request_id": request_id}},
                500,
            )
        return (
            "<!doctype html><html><body><h1>Something went wrong</h1><p>Please try again later.</p></body></html>",
            500,
            {"Content-Type": "text/html; charset=utf-8"},
        )


_PROBE_PATHS = {"/health", "/ready", "/api/health", "/api/ready"}


def _register_request_hooks(app: Flask, settings: Settings) -> None:
    @app.before_request
    def start_timer():
        g.request_start = time.perf_counter()
        incoming = request.headers.get("X-Request-Id") or request.headers.get("X-Correlation-Id") or ""
        if incoming and len(incoming) <= 64 and all(c.isalnum() or c in "-_" for c in incoming):
            g.request_id = incoming
        else:
            g.request_id = uuid.uuid4().hex

    @app.after_request
    def finalize_response(response):
        elapsed_ms = round((time.perf_counter() - getattr(g, "request_start", time.perf_counter())) * 1000, 2)
        request_id = getattr(g, "request_id", "")
        response.headers["X-Request-Id"] = request_id
        response.headers["X-Correlation-Id"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; font-src 'self' data:; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if settings.cookie_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")

        origin = request.headers.get("Origin")
        if origin:
            allowed = {item.rstrip("/") for item in settings.cors_origins}
            if origin.rstrip("/") in allowed:
                response.headers["Access-Control-Allow-Origin"] = origin
                response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
                response.headers["Access-Control-Allow-Headers"] = (
                    "Content-Type, X-CSRF-Token, Idempotency-Key, X-Request-Id"
                )
                response.headers["Access-Control-Max-Age"] = "600"
                existing_vary = response.headers.get("Vary", "")
                if "Origin" not in existing_vary:
                    response.headers["Vary"] = f"{existing_vary}, Origin".strip(", ")

        if request.path not in _PROBE_PATHS:
            route_rule = request.url_rule.rule if request.url_rule is not None else "unmatched"
            metrics = app.extensions.get("metrics")
            if metrics is not None:
                metrics.record_request(
                    method=request.method,
                    route=route_rule,
                    status=response.status_code,
                    duration_ms=elapsed_ms,
                )
            telemetry = app.extensions.get("telemetry")
            if telemetry is not None:
                telemetry.record_request(
                    method=request.method,
                    route=route_rule,
                    status=response.status_code,
                    duration_ms=elapsed_ms,
                )
                if request.method == "GET" and request.path == "/" and response.status_code == 200:
                    telemetry.record_event("landing_visit", category="acquisition", path="/")
            log_event(
                logger,
                logging.INFO if response.status_code < 500 else logging.ERROR,
                "http_request",
                request_id=request_id,
                method=request.method,
                path=request.path,
                route=route_rule,
                status=response.status_code,
                duration_ms=elapsed_ms,
                ip=request.headers.get("X-Forwarded-For", request.remote_addr or "")[:64],
            )
        return response


def _register_spa_routes(app: Flask, settings: Settings) -> None:
    dist_dir = os.path.abspath(settings.frontend_dist_dir)

    def _send_index():
        index_path = os.path.join(dist_dir, "index.html")
        if os.path.isfile(index_path):
            response = send_from_directory(dist_dir, "index.html")
            response.headers["Cache-Control"] = "no-store"
            return response
        return (
            jsonify(
                {
                    "name": "MultiCloud Control Center API",
                    "version": API_VERSION,
                    "message": "Frontend build not found. API is available under /api.",
                }
            ),
            200,
        )

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def serve_spa(path: str):
        if path == "api" or path.startswith("api/"):
            return _json_error({"error": {"code": "not_found", "message": "Resource not found."}}, 404)
        if request.method != "GET":
            return _json_error({"error": {"code": "method_not_allowed", "message": "Method not allowed."}}, 405)
        if path:
            safe_candidate = os.path.abspath(os.path.join(dist_dir, path))
            if (
                (safe_candidate == dist_dir or safe_candidate.startswith(dist_dir + os.sep))
                and os.path.isfile(safe_candidate)
            ):
                response = send_from_directory(dist_dir, path)
                if path.startswith("assets/"):
                    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                else:
                    response.headers["Cache-Control"] = "no-cache"
                return response
            if path.startswith("assets/") or os.path.splitext(path)[1].lower() in {
                ".js",
                ".css",
                ".map",
                ".png",
                ".jpg",
                ".jpeg",
                ".svg",
                ".ico",
                ".json",
                ".woff",
                ".woff2",
                ".txt",
            }:
                # Missing static asset (e.g. a stale hashed JS file) should 404 rather than return HTML.
                return _json_error({"error": {"code": "not_found", "message": "Resource not found."}}, 404)
        return _send_index()


def _record_deployment_start(app: Flask, settings: Settings, session_factory) -> None:
    """Persist an observed process-start deployment event (best effort)."""

    try:
        with session_scope(session_factory) as db:
            db.add(
                DeploymentEvent(
                    release=(getattr(settings, "release", "") or "unknown")[:80],
                    environment=(getattr(settings, "environment", "") or "unknown")[:32],
                    app_version=APP_VERSION,
                    started_at=utcnow(),
                    note="Observed application process start; not proof of a successful Render deployment.",
                )
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not record deployment start event (%s)", type(exc).__name__)


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or Settings.from_env()
    if not settings.testing:
        configure_logging(
            settings.log_level,
            log_drain_url=settings.log_drain_url,
            log_drain_token=settings.log_drain_token,
        )
        init_sentry(settings)

    cipher = CredentialCipher(settings.validate_master_key())
    engine = build_engine(settings)
    session_factory = build_session_factory(engine)
    if settings.auto_create_schema:
        Base.metadata.create_all(engine)

    app = Flask(__name__)
    app.url_map.strict_slashes = False
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # 64 KB JSON bodies; credential payloads are small.
    app.config["JSON_SORT_KEYS"] = True
    if settings.trust_proxy:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    app.extensions["settings"] = settings
    app.extensions["engine"] = engine
    app.extensions["session_factory"] = session_factory
    app.extensions["cipher"] = cipher
    app.extensions["providers"] = build_providers(settings)
    app.extensions["audit_logger"] = AuditLogger(session_factory)
    app.extensions["metrics"] = MetricsRegistry()
    telemetry = TelemetryService(
        session_factory=session_factory,
        settings=settings,
        registry=app.extensions["metrics"],
    )
    app.extensions["telemetry"] = telemetry

    _register_request_hooks(app, settings)
    _register_error_handlers(app)
    _register_blueprints(app)
    _register_spa_routes(app, settings)
    _record_deployment_start(app, settings, session_factory)
    telemetry.start()
    if not settings.testing:
        import atexit

        atexit.register(telemetry.stop)

    logger.info(
        "MultiCloud Control Center API initialised",
        extra={
            "extra_fields": {
                "environment": settings.environment,
                "release": settings.release,
                "catalog_version": CATALOG_VERSION,
            }
        },
    )
    return app


def create_app_from_env() -> Flask:
    return create_app()
