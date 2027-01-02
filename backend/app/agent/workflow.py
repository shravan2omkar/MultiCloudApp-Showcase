"""Approval-gated workflow for AI-proposed engineering changes.

Workflow stages: DISCOVER -> ANALYZE -> RESEARCH -> ESTIMATE COST -> PROPOSE ->
APPROVE -> IMPLEMENT -> TEST -> REVIEW -> DEPLOY WITH APPROVAL.

Nothing is implemented without an approved request, execution requires
confirm=true, the isolated runner is local-only and disabled in production, and
the agent never merges, pushes or deploys. Every request, decision and
execution attempt is recorded in the audit log.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import ConflictError, NotFoundError, ValidationError
from ..models import AgentApproval, AgentConversation, User, utcnow
from ..services.audit import record_audit
from .costs import analyze_cost
from .registry import CAPABILITIES_BY_ID, capability_matrix, code_execution_status
from .security import sanitize_text
from .tools import allowlisted_recipe_ids, run_isolated_implementation

WORKFLOW_STAGES: tuple[dict[str, str], ...] = (
    {"id": "DISCOVER", "label": "Discover", "description": "Identify the request, current implementation and affected files."},
    {"id": "ANALYZE", "label": "Analyze", "description": "Compare what exists against what is requested, with evidence."},
    {"id": "RESEARCH", "label": "Research", "description": "Check dependencies, alternatives and official documentation/sources."},
    {"id": "ESTIMATE COST", "label": "Estimate cost", "description": "Classify pricing and put the cheapest viable free option first."},
    {"id": "PROPOSE", "label": "Propose", "description": "Write a plan with steps, files, tests, risks and rollback. No changes yet."},
    {"id": "APPROVE", "label": "Approve", "description": "A human explicitly approves or rejects the pending request."},
    {"id": "IMPLEMENT", "label": "Implement", "description": "Only after approval: apply allowlisted changes in an isolated workspace."},
    {"id": "TEST", "label": "Test", "description": "Run the fixed isolated test command and record actual results."},
    {"id": "REVIEW", "label": "Review", "description": "A human reviews the isolated prototype/diff and test evidence."},
    {"id": "DEPLOY WITH APPROVAL", "label": "Deploy with approval", "description": "Separate explicit operator approval; the agent never deploys, pushes or merges."},
)

_TRACING_PLAN: dict[str, Any] = {
    "capability_id": "distributed-tracing",
    "title": "Add privacy-safe distributed tracing with OpenTelemetry",
    "complexity": "medium",
    "estimated_effort": "Rough estimate: 1-2 focused engineering sessions (not measured)",
    "status": "proposed_not_implemented",
    "summary": (
        "Instrument the Flask request lifecycle, SQLAlchemy database calls and provider adapter calls "
        "with OpenTelemetry spans, export via OTLP to an operator-configured backend or local Collector, "
        "and enforce an allowlist of non-sensitive span attributes. The application does not currently "
        "have distributed tracing; this plan is a proposal only."
    ),
    "steps": [
        {
            "stage": "DISCOVER",
            "title": "Confirm current observability baseline",
            "detail": (
                "Verified: in-process metrics registry, optional Sentry error capture, optional log drain, "
                "health/readiness probes. Missing: OpenTelemetry packages, instrumentation, span attribute "
                "policy and exporter configuration."
            ),
            "files": ["backend/app/observability.py", "backend/app/__init__.py", "backend/requirements.txt"],
        },
        {
            "stage": "ANALYZE",
            "title": "Map instrumentation points and privacy boundaries",
            "detail": (
                "Instrument request start/end in the app factory hooks, SQLAlchemy engine events and "
                "provider adapter entry points. Do not capture request bodies, headers, cookies, prompts, "
                "credentials or user identifiers; only allowlisted attributes (method, route template, "
                "status code, cloud provider, region, db system/operation)."
            ),
            "files": ["backend/app/__init__.py", "backend/app/db.py", "backend/app/providers/base.py"],
        },
        {
            "stage": "RESEARCH",
            "title": "Use open-standard OpenTelemetry with a switchable exporter",
            "detail": (
                "OpenTelemetry Python SDK/instrumentation and the Collector are open source. Choose the "
                "exporter at deploy time (console for local, OTLP to an operator-managed Collector or a "
                "free-tier backend); no vendor SDK lock-in and no tracing call may fail a request."
            ),
            "files": ["docs/MONITORING_GUIDE.md"],
        },
        {
            "stage": "ESTIMATE COST",
            "title": "Keep tracing at INR 0 unless free limits are exceeded",
            "detail": (
                "OpenTelemetry SDK/Collector: GENUINELY FREE (open source). Optional free backends: Sentry "
                "Developer (single user), Grafana Cloud Free (14-day retention), Better Stack personal. "
                "Paid only for more users, longer retention or higher volumes; pricing checked 2026-12-27."
            ),
            "files": ["backend/app/agent/data/cost_research.json"],
        },
        {
            "stage": "PROPOSE",
            "title": "Feature-flagged implementation with fail-open exporters",
            "detail": (
                "Add a dedicated tracing module; keep tracing disabled by default behind OTEL_TRACES_ENABLED; "
                "configure an OTLP endpoint only through environment variables; wrap exporter setup so any "
                "failure logs a warning and the app continues without tracing."
            ),
            "files": [
                "backend/app/observability_tracing.py",
                "backend/app/config.py",
                "backend/app/__init__.py",
            ],
        },
        {
            "stage": "APPROVE",
            "title": "Human approval required before any code change",
            "detail": (
                "Create a pending approval request for this capability. An engineer must approve it "
                "explicitly; pending or rejected requests cannot be executed."
            ),
            "files": ["backend/app/models.py", "backend/app/agent/workflow.py"],
        },
        {
            "stage": "IMPLEMENT",
            "title": "Implement in an isolated workspace or feature branch",
            "detail": (
                "The approved isolated runner can generate and test the privacy-safe span attribute "
                "prototype first. Full application wiring is a reviewed code change in a separate feature "
                "branch - never applied automatically to production."
            ),
            "files": ["backend/app/agent/tools.py"],
        },
        {
            "stage": "TEST",
            "title": "Test attribute filtering, fail-open behaviour and request flow",
            "detail": (
                "Unit tests: allowlisted attributes kept; secrets/prompts/unknown keys dropped; exporter "
                "errors do not fail requests; no PII in span attributes. Run the isolated prototype test "
                "command and record actual output. Existing backend/frontend suites must stay green."
            ),
            "files": ["backend/tests/", "frontend/src/test/"],
        },
        {
            "stage": "REVIEW",
            "title": "Review the diff, privacy impact and test evidence",
            "detail": (
                "Reviewer checks no secret/PII attribute can be attached, sampling/retention settings and "
                "cost impact. If anything fails, the isolated workspace is discarded and nothing is deployed."
            ),
            "files": ["docs/SECURITY.md"],
        },
        {
            "stage": "DEPLOY WITH APPROVAL",
            "title": "Separate explicit approval to deploy",
            "detail": (
                "Deployment is never performed by the agent. An operator upgrades the migration/schema if "
                "needed, sets exporter environment variables, pushes an approved branch, deploys via the "
                "normal Render flow and verifies /ready and trace export."
            ),
            "files": ["docs/RENDER_DEPLOYMENT.md", "render.yaml"],
        },
    ],
    "files_to_add": [
        "backend/app/observability_tracing.py",
        "backend/tests/test_tracing.py",
        "docs/AGENT_INTELLIGENCE.md",
    ],
    "files_to_modify": [
        "backend/requirements.txt",
        "backend/app/config.py",
        "backend/app/__init__.py",
        "backend/app/db.py",
        "backend/app/providers/base.py",
        "docs/MONITORING_GUIDE.md",
        "docs/ARCHITECTURE.md",
        "README.md",
    ],
    "config_to_add": [
        "OTEL_TRACES_ENABLED=false (default)",
        "OTEL_SERVICE_NAME=multicloud-control-center",
        "OTEL_EXPORTER_OTLP_ENDPOINT (operator-supplied; empty disables export)",
        "OTEL_TRACES_SAMPLER_RATIO=0.05 (bounded 0..1)",
    ],
    "dependencies": [
        "opentelemetry-api",
        "opentelemetry-sdk",
        "opentelemetry-instrumentation-flask",
        "opentelemetry-instrumentation-sqlalchemy",
        "opentelemetry-exporter-otlp-proto-http",
    ],
    "tests_to_add": [
        "backend/tests/test_tracing.py (attribute allowlist, secret/PII exclusion, fail-open exporter, disabled-by-default)",
        "Extend frontend tests only if a status indicator is added",
    ],
    "risks": [
        "Accidentally capturing credentials, cookies, prompts or request bodies in span attributes - mitigated by allowlist filter and tests.",
        "Exporter/backend outage slowing requests - mitigated by async/batched export, short timeouts and fail-open setup.",
        "Unexpected free-tier overage if trace volume exceeds limits - mitigated by sampling and a free-tier-first backend.",
        "Dependency supply-chain risk - pin versions and run pip-audit in CI.",
    ],
    "rollback": (
        "Disable with OTEL_TRACES_ENABLED=false (or remove the exporter endpoint), revert the feature "
        "branch and redeploy the previous release. Traces are observability data only; no database "
        "migration is required by this plan."
    ),
    "approval_required": True,
    "deploy_requires_separate_approval": True,
    "isolated_recipe_capability_id": "distributed-tracing",
    "cost_analysis": analyze_cost("distributed tracing"),
}


def _generic_plan(capability_id: str) -> dict[str, Any]:
    entry = CAPABILITIES_BY_ID[capability_id]
    implemented = entry.status == "implemented"
    return {
        "capability_id": capability_id,
        "title": (
            f"Verify and document {entry.name}"
            if implemented
            else f"Implement {entry.name}"
        ),
        "complexity": "low" if implemented else "medium",
        "estimated_effort": "Rough estimate only; not measured",
        "status": "already_implemented_verification_plan" if implemented else "proposed_not_implemented",
        "summary": f"{entry.name}: {entry.description}",
        "steps": [
            {
                "stage": "DISCOVER",
                "title": "Discover current state",
                "detail": entry.description,
                "files": list(entry.source_files),
            },
            {
                "stage": "ANALYZE",
                "title": "Analyze evidence and gaps",
                "detail": f"Current implementation status: {entry.status}. Limitations: {entry.limitations}",
                "files": list(entry.source_files),
            },
            {
                "stage": "RESEARCH",
                "title": "Research options and dependencies",
                "detail": f"Dependencies: {', '.join(entry.dependencies) or 'none recorded'}",
                "files": [],
            },
            {
                "stage": "ESTIMATE COST",
                "title": "Estimate cost",
                "detail": entry.cost_implications,
                "files": [],
            },
            {
                "stage": "PROPOSE",
                "title": "Write the implementation plan",
                "detail": (
                    "No allowlisted isolated recipe exists for this capability; an engineer must review "
                    "and implement the change in a feature branch."
                ),
                "files": list(entry.source_files),
            },
            {
                "stage": "APPROVE",
                "title": "Human approval required",
                "detail": "Create a pending approval; nothing executes until it is approved.",
                "files": [],
            },
            {
                "stage": "IMPLEMENT",
                "title": "Implement in a feature branch (human engineer)",
                "detail": "The isolated runner only has an allowlisted recipe for distributed-tracing.",
                "files": list(entry.source_files),
            },
            {
                "stage": "TEST",
                "title": "Run the existing test suites",
                "detail": "pytest, ruff, Vitest, typecheck, Vite build, Playwright E2E and Docker build in CI.",
                "files": list(entry.test_files),
            },
            {
                "stage": "REVIEW",
                "title": "Review security, privacy and cost impact",
                "detail": entry.security_implications,
                "files": ["docs/SECURITY.md"],
            },
            {
                "stage": "DEPLOY WITH APPROVAL",
                "title": "Deploy only with separate explicit operator approval",
                "detail": "The agent never merges, pushes or deploys.",
                "files": ["docs/RENDER_DEPLOYMENT.md"],
            },
        ],
        "files_to_add": [],
        "files_to_modify": list(entry.source_files),
        "config_to_add": list(entry.config_keys),
        "dependencies": list(entry.dependencies),
        "tests_to_add": list(entry.test_files),
        "risks": [entry.limitations],
        "rollback": "Revert the feature branch and redeploy the previous release; no automatic changes were made.",
        "approval_required": not implemented,
        "deploy_requires_separate_approval": True,
        "isolated_recipe_capability_id": capability_id if capability_id in allowlisted_recipe_ids() else None,
        "cost_analysis": analyze_cost(f"{entry.name} {entry.description}"),
    }


def build_implementation_plan(capability_id: str) -> dict[str, Any] | None:
    if capability_id not in CAPABILITIES_BY_ID:
        return None
    if capability_id == "distributed-tracing":
        plan = dict(_TRACING_PLAN)
        plan["cost_analysis"] = analyze_cost("distributed tracing")
        return plan
    return _generic_plan(capability_id)


def workflow_snapshot() -> list[dict[str, Any]]:
    return [dict(stage) for stage in WORKFLOW_STAGES]


def approval_runtime_context(settings: Any) -> dict[str, Any]:
    return {
        "code_execution": code_execution_status(settings),
        "workflow": [stage["id"] for stage in WORKFLOW_STAGES],
        "allowlisted_isolated_recipes": allowlisted_recipe_ids(),
        "note": "The agent never merges, pushes, deploys or purchases. Approval and deployment are human actions.",
    }


def approval_to_dict(row: AgentApproval) -> dict[str, Any]:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "capability_id": row.capability_id,
        "title": row.title,
        "proposal": row.proposal or {},
        "status": row.status,
        "decision_note": row.decision_note,
        "execution": row.execution or {},
        "verification": row.verification or {},
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "executed_at": row.executed_at.isoformat() if row.executed_at else None,
        "deployed": False,
    }


def create_approval(
    db: Session,
    *,
    user: User,
    settings: Any,
    capability_id: str,
    title: str | None = None,
    conversation_id: str | None = None,
    ip_address: str | None = None,
) -> AgentApproval:
    capability_id = (capability_id or "").strip()
    if capability_id not in CAPABILITIES_BY_ID:
        raise ValidationError("Unknown capability_id for an approval request.", code="unknown_capability")
    if conversation_id:
        conversation = db.scalar(
            select(AgentConversation).where(
                AgentConversation.id == conversation_id, AgentConversation.user_id == user.id
            )
        )
        if conversation is None:
            raise NotFoundError("Conversation not found.")
    else:
        conversation = None
    plan = build_implementation_plan(capability_id)
    if plan is None:
        raise ValidationError("No implementation plan is available for this capability.")
    runtime = approval_runtime_context(settings)
    now = utcnow()
    row = AgentApproval(
        user_id=user.id,
        conversation_id=conversation.id if conversation is not None else None,
        capability_id=capability_id,
        title=sanitize_text(title or str(plan.get("title") or capability_id), limit=200),
        proposal={
            "plan": plan,
            "workflow": runtime["workflow"],
            "allowed_actions": [
                "Approve or reject this request.",
                "If approved, run the allowlisted isolated prototype + tests (local only).",
                "Deployment is never performed by the agent.",
            ],
            "not_allowed": [
                "Production changes without separate approval",
                "Push, merge or deploy",
                "Paid purchases or cloud provisioning",
            ],
        },
        status="pending",
        decision_note=None,
        execution={},
        verification={},
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    record_audit(
        db,
        action="agent.approval.requested",
        outcome="success",
        user=user,
        resource_type="agent_approval",
        resource_id=row.id,
        message="Approval request created for a proposed agent implementation (no code changed).",
        details={"capability_id": capability_id, "status": "pending", "conversation_id": row.conversation_id},
        ip_address=ip_address,
    )
    return row


def get_approval(db: Session, *, user: User, approval_id: str) -> AgentApproval:
    row = db.scalar(select(AgentApproval).where(AgentApproval.id == approval_id, AgentApproval.user_id == user.id))
    if row is None:
        raise NotFoundError("Approval request not found.")
    return row


def list_approvals(db: Session, *, user: User, limit: int = 50) -> list[AgentApproval]:
    return list(
        db.scalars(
            select(AgentApproval)
            .where(AgentApproval.user_id == user.id)
            .order_by(AgentApproval.created_at.desc())
            .limit(max(1, min(limit, 100)))
        ).all()
    )


def decide_approval(
    db: Session,
    *,
    user: User,
    approval_id: str,
    decision: str,
    note: str | None = None,
    ip_address: str | None = None,
) -> AgentApproval:
    row = get_approval(db, user=user, approval_id=approval_id)
    if row.status != "pending":
        raise ConflictError(
            "This approval request has already been decided.",
            code="approval_already_decided",
            details={"status": row.status},
        )
    if decision not in {"approve", "reject"}:
        raise ValidationError("decision must be 'approve' or 'reject'.", code="invalid_decision")
    now = utcnow()
    row.status = "approved" if decision == "approve" else "rejected"
    row.decided_at = now
    row.updated_at = now
    row.decision_note = sanitize_text(note or "", limit=500) or None
    record_audit(
        db,
        action="agent.approval.approved" if decision == "approve" else "agent.approval.rejected",
        outcome="success",
        user=user,
        resource_type="agent_approval",
        resource_id=row.id,
        message=(
            "Approval request approved for isolated allowlisted execution."
            if decision == "approve"
            else "Approval request rejected; no execution is permitted."
        ),
        details={"capability_id": row.capability_id, "status": row.status, "note_present": bool(row.decision_note)},
        ip_address=ip_address,
    )
    return row


def execute_approval(
    db: Session,
    *,
    user: User,
    approval_id: str,
    confirm: bool,
    settings: Any,
    ip_address: str | None = None,
) -> tuple[AgentApproval, dict[str, Any]]:
    row = get_approval(db, user=user, approval_id=approval_id)
    if not confirm:
        raise ValidationError("Execution requires explicit confirm=true.", code="confirmation_required")
    if row.status == "pending":
        raise ConflictError(
            "Approval is required before execution.",
            code="approval_required",
            details={"status": "pending"},
        )
    if row.status == "rejected":
        raise ConflictError(
            "This request was rejected and cannot be executed.",
            code="approval_rejected",
            details={"status": "rejected"},
        )
    if row.status != "approved":
        raise ConflictError(
            "This approval request is not executable in its current state.",
            code="approval_not_executable",
            details={"status": row.status},
        )

    code_exec = code_execution_status(settings)
    if not code_exec["available"]:
        result: dict[str, Any] = {
            "status": "blocked",
            "ran": False,
            "executed": False,
            "tests_passed": False,
            "reason": code_exec["reason"],
            "detail": code_exec["detail"],
            "deployment": {"performed": False, "note": "Nothing was changed or deployed."},
        }
    else:
        result = run_isolated_implementation(
            approval_id=row.id,
            capability_id=row.capability_id,
            settings=settings,
        )

    now = utcnow()
    row.execution = dict(result)
    row.verification = {
        "method": "fixed isolated pytest command" if result.get("ran") else "not run",
        "tests_passed": bool(result.get("tests_passed")),
        "summary_line": result.get("summary_line"),
        "returncode": result.get("returncode"),
        "wired_into_app": False,
        "deployed": False,
    }
    row.updated_at = now
    if result.get("status") == "passed":
        row.status = "executed"
        row.executed_at = now
        outcome = "success"
        message = "Approved isolated implementation ran and its tests passed. Nothing was merged, pushed or deployed."
    elif result.get("status") == "failed":
        row.status = "failed"
        outcome = "failure"
        message = "Approved isolated implementation ran but its tests failed. The repository was not modified; nothing was deployed."
    elif result.get("status") == "blocked":
        row.status = "blocked"
        outcome = "failure"
        message = f"Approved request could not be executed in this environment ({result.get('reason')}). Nothing was changed or deployed."
    else:
        row.status = "failed"
        outcome = "failure"
        message = "Approved isolated implementation errored before tests could pass. Nothing was changed or deployed."

    record_audit(
        db,
        action="agent.approval.executed",
        outcome=outcome,
        user=user,
        resource_type="agent_approval",
        resource_id=row.id,
        message=message,
        details={
            "capability_id": row.capability_id,
            "status": row.status,
            "execution_status": result.get("status"),
            "reason": result.get("reason"),
            "tests_passed": bool(result.get("tests_passed")),
            "deployed": False,
        },
        ip_address=ip_address,
    )
    return row, result


def capability_rows_with_runtime(settings: Any, *, runtime: dict[str, Any] | None = None, test_counts: dict[str, int] | None = None) -> list[dict[str, Any]]:
    return capability_matrix(settings, runtime=runtime, test_counts=test_counts)
