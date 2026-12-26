"""Public health and readiness endpoints.

Routes:
- ``GET /health``      liveness: process is serving HTTP; never checks dependencies
- ``GET /ready``       readiness: database connectivity + required schema tables
- ``GET /api/health``  backwards-compatible health/readiness payload
- ``GET /api/ready``   alias for readiness
"""

from __future__ import annotations

from flask import Blueprint, jsonify

from ..services.health import liveness_payload, readiness_payload

health_bp = Blueprint("health", __name__)


def _response(payload: dict, status_code: int):
    response = jsonify(payload)
    response.status_code = status_code
    response.headers["Cache-Control"] = "no-store"
    return response


@health_bp.get("/health")
def liveness():
    payload, status_code = liveness_payload()
    return _response(payload, status_code)


@health_bp.get("/ready")
@health_bp.get("/api/ready")
def readiness():
    payload, status_code = readiness_payload()
    return _response(payload, status_code)


@health_bp.get("/api/health")
def api_health():
    payload, status_code = readiness_payload()
    return _response(payload, status_code)
