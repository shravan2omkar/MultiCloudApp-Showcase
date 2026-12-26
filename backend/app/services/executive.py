"""Tenant-scoped Executive Command Center metrics.

Every metric is derived from the application database, server configuration or
in-process metrics registry. Metrics that would require an external billing,
incident-management or analytics integration are returned with
``data_basis="unavailable"`` and ``value=None`` rather than fabricated numbers.
Each metric carries its source, definition, evaluation timestamp and a
``live`` / ``demo`` / ``unavailable`` data-basis label.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AuditLog, InstanceCache, Operation, ProviderCredential, UserSession, utcnow
from ..observability import sentry_status
from ..policies import CATALOG_VERSION
from ..version import APP_VERSION
from .health import evaluate_readiness

WINDOW_OPTIONS: dict[str, timedelta | None] = {
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "all": None,
}
PROVIDERS = ("aws", "gcp", "oci")
PROVIDER_OPTIONS = ("all", *PROVIDERS)


def _metric(
    *,
    metric_id: str,
    label: str,
    value: Any,
    unit: str,
    definition: str,
    source: str,
    as_of: str,
    data_basis: str = "live",
    note: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": metric_id,
        "label": label,
        "value": value,
        "unit": unit,
        "definition": definition,
        "source": source,
        "as_of": as_of,
        "data_basis": data_basis,
    }
    if note:
        payload["note"] = note
    if status:
        payload["status"] = status
    return payload


def _bar_chart(
    *,
    chart_id: str,
    title: str,
    description: str,
    unit: str,
    items: list[tuple[str, int | float]],
) -> dict[str, Any]:
    return {
        "id": chart_id,
        "title": title,
        "description": description,
        "unit": unit,
        "items": [{"label": label, "value": value} for label, value in items],
    }


def _count(db: Session, model: Any, conditions: list[Any]) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0)


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100, 1)


def build_overview(
    db: Session,
    *,
    settings: Any,
    metrics: Any,
    engine: Any,
    user_id: str,
    window: str = "7d",
    provider: str = "all",
) -> dict[str, Any]:
    now = utcnow()
    as_of = now.isoformat()
    delta = WINDOW_OPTIONS.get(window)
    cutoff = now - delta if delta is not None else None
    provider_filter = provider if provider in PROVIDERS else None

    # ------------------------------------------------------------ base data
    credential_conditions = [ProviderCredential.user_id == user_id]
    if provider_filter:
        credential_conditions.append(ProviderCredential.provider == provider_filter)
    credentials = db.scalars(
        select(ProviderCredential).where(*credential_conditions).order_by(ProviderCredential.provider)
    ).all()

    cached = db.scalars(select(InstanceCache).where(InstanceCache.user_id == user_id)).all()
    if provider_filter:
        cached = [row for row in cached if row.provider == provider_filter]
    real_rows = [row for row in cached if not row.is_demo]
    demo_rows = [row for row in cached if row.is_demo]

    real_by_provider = {key: [row for row in real_rows if row.provider == key] for key in PROVIDERS}
    real_running = sum(1 for row in real_rows if row.state == "RUNNING")
    real_stopped = sum(1 for row in real_rows if row.state in {"STOPPED", "TERMINATED"})
    regions = sorted({row.region for row in real_rows if row.region})
    last_synced = max((row.last_synced_at for row in cached), default=None)

    operation_conditions: list[Any] = [Operation.user_id == user_id]
    if provider_filter:
        operation_conditions.append(Operation.provider == provider_filter)
    if cutoff is not None:
        operation_conditions.append(Operation.created_at >= cutoff)
    operations_total = _count(db, Operation, operation_conditions)
    operations_failed = _count(
        db, Operation, [*operation_conditions, Operation.status.in_(["failed", "error"])]
    )
    operations_accepted = max(0, operations_total - operations_failed)
    operations_idempotent = _count(
        db, Operation, [*operation_conditions, Operation.idempotency_key.is_not(None)]
    )
    ops_by_provider_rows = db.execute(
        select(Operation.provider, func.count()).where(*operation_conditions).group_by(Operation.provider)
    ).all()
    ops_by_action_rows = db.execute(
        select(Operation.action, func.count())
        .where(*operation_conditions)
        .group_by(Operation.action)
        .order_by(func.count().desc())
        .limit(8)
    ).all()

    audit_conditions: list[Any] = [AuditLog.user_id == user_id]
    if provider_filter:
        audit_conditions.append(AuditLog.provider == provider_filter)
    if cutoff is not None:
        audit_conditions.append(AuditLog.created_at >= cutoff)
    audit_total = _count(db, AuditLog, audit_conditions)
    audit_success = _count(db, AuditLog, [*audit_conditions, AuditLog.outcome == "success"])
    audit_failures = _count(db, AuditLog, [*audit_conditions, AuditLog.outcome == "failure"])
    audit_blocked = _count(db, AuditLog, [*audit_conditions, AuditLog.outcome == "blocked"])
    audit_other = max(0, audit_total - audit_success - audit_failures - audit_blocked)

    policy_conditions = [*audit_conditions, AuditLog.action == "instance.create.plan"]
    policy_evaluations = _count(db, AuditLog, policy_conditions)
    policy_failed_evaluations = _count(db, AuditLog, [*policy_conditions, AuditLog.outcome == "failure"])
    policy_confirm_conditions = [*audit_conditions, AuditLog.action == "instance.create.confirm"]
    policy_confirm_blocked = _count(
        db, AuditLog, [*policy_confirm_conditions, AuditLog.outcome.in_(["failure", "blocked"])]
    )

    auth_conditions = [*audit_conditions, AuditLog.action == "auth.login"]
    auth_sign_ins = _count(db, AuditLog, auth_conditions)
    auth_failures = _count(db, AuditLog, [*auth_conditions, AuditLog.outcome == "failure"])
    credential_events = _count(
        db, AuditLog, [*audit_conditions, AuditLog.action.like("credential.%")]
    )

    validated_credentials = len([c for c in credentials if c.validation_status == "validated"])
    active_sessions = _count(
        db,
        UserSession,
        [
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        ],
    )

    registry = metrics.snapshot() if metrics is not None else {}
    latency = registry.get("latency_ms") or {}
    status_classes = registry.get("status_classes") or {}
    readiness = evaluate_readiness(engine, db=db) if engine is not None else {"ready": False, "checks": {}}
    sentry = sentry_status()
    monitoring_sentry_configured = bool(sentry.get("configured"))
    log_drain_configured = bool(getattr(settings, "log_drain_url", "") and getattr(settings, "log_drain_token", ""))

    # --------------------------------------------------------------- sections
    business_metrics = [
        _metric(
            metric_id="connected_providers",
            label="Connected providers",
            value=len(credentials),
            unit="providers",
            definition="Cloud provider credentials stored for your tenant across the three supported providers.",
            source="provider_credentials table (tenant-scoped, provider filter applied)",
            as_of=as_of,
        ),
        _metric(
            metric_id="real_instances_total",
            label="Real instances",
            value=len(real_rows),
            unit="instances",
            definition="Non-demo instances in the tenant cache, populated by provider sync or confirmed create operations.",
            source="instances table where is_demo=false",
            as_of=as_of,
            note="Reflects the last successful provider sync, not real-time cloud state.",
        ),
        _metric(
            metric_id="real_instances_running",
            label="Running instances",
            value=real_running,
            unit="instances",
            definition="Cached real instances whose last known provider state is RUNNING.",
            source="instances table where is_demo=false",
            as_of=as_of,
        ),
        _metric(
            metric_id="real_instances_stopped",
            label="Stopped instances",
            value=real_stopped,
            unit="instances",
            definition="Cached real instances whose last known state is STOPPED or TERMINATED.",
            source="instances table where is_demo=false",
            as_of=as_of,
        ),
        _metric(
            metric_id="cloud_regions_in_use",
            label="Regions in use",
            value=len(regions),
            unit="regions",
            definition="Distinct regions represented by cached real instances.",
            source="instances table where is_demo=false",
            as_of=as_of,
        ),
        _metric(
            metric_id="demo_records",
            label="Demo records",
            value=len(demo_rows),
            unit="records",
            definition="Clearly labelled simulated records kept for product exploration; no cloud provider is contacted.",
            source="instances table where is_demo=true",
            as_of=as_of,
            data_basis="demo",
        ),
    ]

    latency_note = None
    if latency.get("p95") is None:
        latency_note = "No application requests have been recorded by this process since it started."
    readiness_checks = readiness.get("checks") or {}
    readiness_status = readiness_checks.get("database", {}).get("status") == "ok"
    schema_status = readiness_checks.get("schema", {}).get("status") == "ok"
    reliability_metrics = [
        _metric(
            metric_id="readiness_status",
            label="Readiness",
            value="ready" if readiness.get("ready") else "not_ready",
            unit="state",
            definition="Result of GET /ready: database connectivity and required schema tables.",
            source="readiness dependency probe",
            as_of=as_of,
            status="ok" if readiness.get("ready") else "error",
        ),
        _metric(
            metric_id="database_connectivity",
            label="Database connectivity",
            value="ok" if readiness_status else "unavailable",
            unit="state",
            definition="Result of a SQL SELECT 1 probe against the configured database.",
            source="readiness dependency probe",
            as_of=as_of,
            status="ok" if readiness_status else "error",
        ),
        _metric(
            metric_id="schema_status",
            label="Schema status",
            value="ok" if schema_status else "error",
            unit="state",
            definition="Checks that the core application tables exist in the configured database.",
            source="readiness schema probe",
            as_of=as_of,
            status="ok" if schema_status else "error",
        ),
        _metric(
            metric_id="process_uptime_seconds",
            label="Process uptime",
            value=registry.get("uptime_seconds"),
            unit="seconds",
            definition="Seconds since this application worker process started. Not a service-level availability SLA.",
            source="in-process metrics registry (current process)",
            as_of=as_of,
        ),
        _metric(
            metric_id="requests_total",
            label="Requests observed",
            value=registry.get("requests_total"),
            unit="requests",
            definition="HTTP requests handled by this worker since start; health and readiness probes are excluded.",
            source="in-process metrics registry (current process)",
            as_of=as_of,
            note="Resets on restart and is not aggregated across workers or instances.",
        ),
        _metric(
            metric_id="http_latency_p95_ms",
            label="Request latency p95",
            value=latency.get("p95"),
            unit="ms",
            definition="Interpolated 95th percentile of request duration in milliseconds over the bounded in-process sample buffer.",
            source="in-process metrics registry (current process)",
            as_of=as_of,
            note=latency_note,
        ),
        _metric(
            metric_id="http_server_error_rate_percent",
            label="HTTP 5xx rate",
            value=registry.get("server_error_rate_percent"),
            unit="%",
            definition="Share of observed application requests that returned HTTP 5xx since process start.",
            source="in-process metrics registry (current process)",
            as_of=as_of,
            note=None if registry.get("requests_total") else "No application requests have been recorded by this process yet.",
        ),
        _metric(
            metric_id="operation_failure_rate_percent",
            label="Operation failure rate",
            value=_rate(operations_failed, operations_total),
            unit="%",
            definition="Share of provider operations recorded as failed in the selected window and provider filter.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
            note=None
            if operations_total
            else "No operations were recorded in the selected window and provider filter.",
        ),
    ]
    reliability_charts = [
        _bar_chart(
            chart_id="http_status_classes",
            title="HTTP response classes",
            description="Requests observed by the current worker since start; probes excluded.",
            unit="requests",
            items=[(label, int(status_classes.get(label, 0))) for label in ("2xx", "3xx", "4xx", "5xx")],
        )
    ]

    multi_cloud_metrics = [
        *[
            _metric(
                metric_id=f"{provider_id}_instances",
                label=f"{provider_id.upper()} real instances",
                value=len(real_by_provider[provider_id]),
                unit="instances",
                definition=f"Cached non-demo instances for {provider_id.upper()} in the tenant inventory.",
                source="instances table where is_demo=false",
                as_of=as_of,
            )
            for provider_id in PROVIDERS
        ],
        _metric(
            metric_id="operations_total",
            label="Operations in window",
            value=operations_total,
            unit="operations",
            definition="Provider lifecycle and provisioning operations recorded for the tenant in the selected window and provider filter.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="operations_accepted",
            label="Accepted operations",
            value=operations_accepted,
            unit="operations",
            definition="Operations whose recorded status is not failed/error.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="operations_failed",
            label="Failed operations",
            value=operations_failed,
            unit="operations",
            definition="Operations whose recorded status is failed or error.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="credentials_validated",
            label="Validated credentials",
            value=validated_credentials,
            unit="credentials",
            definition="Stored provider credentials whose last validation status is validated.",
            source="provider_credentials table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="last_inventory_sync",
            label="Last inventory sync",
            value=last_synced.isoformat() if last_synced is not None else None,
            unit="timestamp",
            definition="Most recent last_synced_at value among cached inventory rows in the filter.",
            source="instances table (tenant-scoped)",
            as_of=as_of,
            note=None if last_synced is not None else "No inventory cache rows exist yet.",
        ),
    ]
    multi_cloud_charts = [
        _bar_chart(
            chart_id="inventory_by_provider",
            title="Real inventory by provider",
            description="Cached non-demo instances per provider. Demo rows are excluded.",
            unit="instances",
            items=[(key.upper(), len(real_by_provider[key])) for key in PROVIDERS if provider_filter in (None, key)],
        ),
        _bar_chart(
            chart_id="operations_by_provider",
            title="Operations by provider",
            description="Recorded operations in the selected window and provider filter.",
            unit="operations",
            items=[(str(row[0]).upper(), int(row[1])) for row in ops_by_provider_rows],
        ),
        _bar_chart(
            chart_id="operations_by_action",
            title="Operations by action",
            description="Recorded operations grouped by action in the selected window and provider filter.",
            unit="operations",
            items=[(str(row[0]), int(row[1])) for row in ops_by_action_rows],
        ),
    ]

    security_metrics = [
        _metric(
            metric_id="active_sessions",
            label="Active sessions",
            value=active_sessions,
            unit="sessions",
            definition="Non-revoked, unexpired sessions belonging to your user account at evaluation time.",
            source="user_sessions table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="encrypted_credentials",
            label="Encrypted credentials",
            value=len(credentials),
            unit="credentials",
            definition="Provider credentials stored using AES-256-GCM with per-user/provider additional authenticated data.",
            source="provider_credentials table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="audit_events",
            label="Audit events",
            value=audit_total,
            unit="events",
            definition="Audit log entries recorded for the tenant in the selected window and provider filter.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="audit_failures",
            label="Failed audit events",
            value=audit_failures,
            unit="events",
            definition="Audit entries with outcome=failure in the selected window and provider filter.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="audit_blocked_events",
            label="Blocked events",
            value=audit_blocked,
            unit="events",
            definition="Audit entries with outcome=blocked, such as lifecycle actions stopped by the free-tier policy.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="sign_ins",
            label="Sign-ins",
            value=auth_sign_ins,
            unit="events",
            definition="Successful auth.login audit events in the selected window.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="failed_sign_ins",
            label="Failed sign-ins",
            value=auth_failures,
            unit="events",
            definition="Failed auth.login audit events in the selected window (when included by the provider filter).",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="credential_events",
            label="Credential changes",
            value=credential_events,
            unit="events",
            definition="Credential connect, validate and disconnect audit events in the selected window.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="rate_limit_state",
            label="API rate limiting",
            value="enabled" if settings.rate_limit_enabled else "disabled",
            unit="state",
            definition="Server-side database-backed rate limiting configuration for sensitive endpoints.",
            source="server configuration (RATE_LIMIT_ENABLED)",
            as_of=as_of,
            status="ok" if settings.rate_limit_enabled else "warn",
        ),
        _metric(
            metric_id="secure_cookie_state",
            label="Secure cookies",
            value="enabled" if settings.cookie_secure else "disabled",
            unit="state",
            definition="Whether session cookies are marked Secure (required in HTTPS production deployments).",
            source="server configuration (COOKIE_SECURE)",
            as_of=as_of,
            status="ok" if settings.cookie_secure else "warn",
        ),
        _metric(
            metric_id="csrf_protection",
            label="CSRF protection",
            value="enforced",
            unit="state",
            definition="Mutating authenticated API requests require the per-session CSRF token and same-origin checks.",
            source="server middleware",
            as_of=as_of,
            status="ok",
        ),
    ]
    security_chart_items: list[tuple[str, int | float]] = [
        ("Success", audit_success),
        ("Failure", audit_failures),
        ("Blocked", audit_blocked),
    ]
    if audit_other:
        security_chart_items.append(("Other", audit_other))
    security_charts = [
        _bar_chart(
            chart_id="audit_outcomes",
            title="Audit outcomes",
            description="Audit log outcomes in the selected window and provider filter.",
            unit="events",
            items=security_chart_items,
        )
    ]

    cost_metrics = [
        _metric(
            metric_id="policy_catalog_version",
            label="Policy catalog",
            value=CATALOG_VERSION,
            unit="version",
            definition="Version of the server-side free-tier policy catalog currently enforced.",
            source="policies catalog",
            as_of=as_of,
        ),
        _metric(
            metric_id="policy_evaluations",
            label="Policy evaluations",
            value=policy_evaluations,
            unit="evaluations",
            definition="instance.create.plan audit events recorded in the selected window and provider filter.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="policy_blocks",
            label="Blocked / failed policy checks",
            value=policy_failed_evaluations + policy_confirm_blocked,
            unit="events",
            definition="Failed plan evaluations plus failed or blocked confirm re-checks recorded in the selected window.",
            source="audit_logs table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="auto_upgrade_protection",
            label="Automatic upgrades",
            value="blocked",
            unit="state",
            definition="The policy engine never auto-upgrades or falls back to paid machine types, disks or public IPs.",
            source="policy engine configuration",
            as_of=as_of,
            status="ok",
        ),
        _metric(
            metric_id="unknown_configuration_policy",
            label="Unknown configurations",
            value="blocked",
            unit="state",
            definition="Configurations outside the exact catalog allowlists are blocked by default (fail-closed).",
            source="policy engine configuration",
            as_of=as_of,
            status="ok",
        ),
        _metric(
            metric_id="cloud_spend_month_to_date",
            label="Cloud spend (month to date)",
            value=None,
            unit="currency",
            definition="Actual spend requires provider billing APIs for each connected account. No billing integration is connected, so no estimate is shown.",
            source="not connected",
            as_of=as_of,
            data_basis="unavailable",
            note="Connect provider billing exports outside this app if spend reporting is required.",
        ),
        _metric(
            metric_id="estimated_savings",
            label="Estimated savings",
            value=None,
            unit="currency",
            definition="Savings cannot be computed without verified billing baselines; the application intentionally does not estimate a figure.",
            source="not connected",
            as_of=as_of,
            data_basis="unavailable",
        ),
    ]
    cost_charts = [
        _bar_chart(
            chart_id="policy_decisions",
            title="Policy plan outcomes",
            description="Plan evaluations allowed versus blocked/failed in the selected window.",
            unit="evaluations",
            items=[
                ("Allowed plans", max(0, policy_evaluations - policy_failed_evaluations)),
                ("Blocked / failed plans", policy_failed_evaluations),
            ],
        )
    ]

    automation_metrics = [
        _metric(
            metric_id="automation_idempotent_operations",
            label="Operations with idempotency key",
            value=operations_idempotent,
            unit="operations",
            definition="Recorded operations that supplied an idempotency key in the selected window and provider filter.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="automation_accepted_rate",
            label="Accepted rate",
            value=_rate(operations_accepted, operations_total),
            unit="%",
            definition="Accepted operations divided by all recorded operations in the selected window.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
            note=None if operations_total else "No operations were recorded in the selected window and provider filter.",
        ),
        _metric(
            metric_id="confirmation_model",
            label="Provisioning confirmation",
            value="two-phase",
            unit="state",
            definition="Provisioning requires a one-time confirmation token that expires after 10 minutes and is revalidated before create.",
            source="provisioning route configuration",
            as_of=as_of,
            status="ok",
        ),
        _metric(
            metric_id="background_workers",
            label="Background workers",
            value=0,
            unit="workers",
            definition="No paid background worker services are configured; the app runs as a single free Render web service.",
            source="deployment configuration",
            as_of=as_of,
        ),
        _metric(
            metric_id="manual_effort_saved_hours",
            label="Manual effort saved",
            value=None,
            unit="hours",
            definition="No task-timing baseline is collected, so manual effort saved is not estimated.",
            source="not collected",
            as_of=as_of,
            data_basis="unavailable",
        ),
    ]
    automation_charts = [
        _bar_chart(
            chart_id="operation_outcomes",
            title="Operation outcomes",
            description="Accepted versus failed operations in the selected window and provider filter.",
            unit="operations",
            items=[("Accepted", operations_accepted), ("Failed", operations_failed)],
        )
    ]

    sentry_state = "configured" if monitoring_sentry_configured else "not configured"
    log_drain_state = "configured" if log_drain_configured else "not configured"
    deployment_metrics = [
        _metric(
            metric_id="app_version",
            label="Application version",
            value=APP_VERSION,
            unit="version",
            definition="Version string bundled with this backend build.",
            source="application version constant",
            as_of=as_of,
        ),
        _metric(
            metric_id="environment",
            label="Environment",
            value=settings.environment,
            unit="state",
            definition="APP_ENV/ENVIRONMENT value the server was started with.",
            source="server configuration",
            as_of=as_of,
        ),
        _metric(
            metric_id="release_commit",
            label="Release commit",
            value=getattr(settings, "release", "unknown"),
            unit="commit",
            definition="APP_RELEASE or RENDER_GIT_COMMIT environment value supplied to the running service.",
            source="server configuration",
            as_of=as_of,
        ),
        _metric(
            metric_id="deployment_timestamp",
            label="Deployment timestamp",
            value=None,
            unit="timestamp",
            definition="The application environment does not expose a deployment timestamp; check the Render events timeline.",
            source="not available",
            as_of=as_of,
            data_basis="unavailable",
        ),
        _metric(
            metric_id="sentry_monitoring",
            label="Sentry error reporting",
            value=sentry_state,
            unit="state",
            definition="Whether optional Sentry error reporting is initialised (SENTRY_DSN configured and SDK available).",
            source="observability configuration (no secret values exposed)",
            as_of=as_of,
            status="ok" if monitoring_sentry_configured else "warn",
            note=f"Status: {sentry.get('reason', 'unknown')}" if not monitoring_sentry_configured else None,
        ),
        _metric(
            metric_id="log_drain_monitoring",
            label="Log drain",
            value=log_drain_state,
            unit="state",
            definition="Whether optional HTTP log shipping (for example Better Stack Logs) is configured.",
            source="observability configuration (no secret values exposed)",
            as_of=as_of,
            status="ok" if log_drain_configured else "warn",
        ),
        _metric(
            metric_id="failed_operations_signal",
            label="Failed operations",
            value=operations_failed,
            unit="operations",
            definition="Failed operations in the selected window are the operational incident signal; this is not a formal incident count.",
            source="operations table (tenant-scoped)",
            as_of=as_of,
        ),
        _metric(
            metric_id="incident_tracker",
            label="Formal incident records",
            value=None,
            unit="incidents",
            definition="No incident-management integration is connected, so formal incident counts are not reported.",
            source="not connected",
            as_of=as_of,
            data_basis="unavailable",
            note="Optional Sentry and log drains surface errors, but no incident workflow is configured.",
        ),
    ]

    sections = [
        {
            "id": "business_overview",
            "title": "Business overview",
            "description": "Tenant inventory and connected-provider footprint from persisted data.",
            "metrics": business_metrics,
            "charts": [],
        },
        {
            "id": "reliability",
            "title": "Reliability",
            "description": "Readiness probes, operation failure rate and in-process request metrics.",
            "metrics": reliability_metrics,
            "charts": reliability_charts,
        },
        {
            "id": "multi_cloud_operations",
            "title": "Multi-cloud operations",
            "description": "Inventory and operation activity across AWS, Google Cloud and Oracle Cloud.",
            "metrics": multi_cloud_metrics,
            "charts": multi_cloud_charts,
        },
        {
            "id": "security_governance",
            "title": "Security & governance",
            "description": "Session, credential, audit and enforcement posture for your tenant.",
            "metrics": security_metrics,
            "charts": security_charts,
        },
        {
            "id": "cost_governance",
            "title": "Cost governance",
            "description": "Free-tier policy enforcement. External billing figures are shown as unavailable rather than estimated.",
            "metrics": cost_metrics,
            "charts": cost_charts,
        },
        {
            "id": "automation_productivity",
            "title": "Automation & productivity",
            "description": "Recorded provider operations and guardrails. Time-saved claims are not estimated.",
            "metrics": automation_metrics,
            "charts": automation_charts,
        },
        {
            "id": "deployment_incidents",
            "title": "Deployment & incidents",
            "description": "Runtime identity, optional monitoring integrations and operational failure signals.",
            "metrics": deployment_metrics,
            "charts": [],
        },
    ]

    return {
        "generated_at": as_of,
        "window": window,
        "window_start": cutoff.isoformat() if cutoff is not None else None,
        "provider": provider,
        "app_version": APP_VERSION,
        "catalog_version": CATALOG_VERSION,
        "release": getattr(settings, "release", "unknown"),
        "environment": settings.environment,
        "demo_mode_enabled": bool(settings.demo_mode_enabled),
        "filters": {
            "window": window,
            "provider": provider,
            "windows": list(WINDOW_OPTIONS.keys()),
            "providers": list(PROVIDER_OPTIONS),
        },
        "metric_contract": {
            "live": "Measured from persisted application data, server configuration or the current worker process.",
            "demo": "Derived from clearly labelled simulated demo records; not a real cloud resource.",
            "unavailable": "Requires an external integration that is not configured; no value is estimated.",
            "as_of": "Evaluation timestamp of this overview response.",
        },
        "sections": sections,
    }
