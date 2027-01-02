"""Allowlisted, least-privilege tools for the AI Intelligence agent.

There is no generic shell, SQL or HTTP tool. Every tool has a fixed schema and
a deterministic handler. Read-only tools are safe to call while answering a
question. The only tool that writes files is the local isolated implementation
runner, which is disabled by default, forbidden in production, requires an
approved proposal, writes only under AGENT_WORKSPACE_REPO_ROOT and executes a
fixed pytest argument vector (never a shell) with a timeout and minimal env.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import ValidationError
from .costs import analyze_cost
from .knowledge import search_faq, search_knowledge
from .registry import code_execution_status
from .security import redact_secrets, sanitize_text

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_MAX_OUTPUT_CHARS = 1500


class ToolNotAllowedError(ValidationError):
    code = "tool_not_allowed"


# name -> {"description", "mutating", "args": {arg: (type, max_len)}}
TOOL_SPECS: dict[str, dict[str, Any]] = {
    "knowledge.search": {
        "description": "Search the bundled repository knowledge snapshot (docs, routes, schema, config).",
        "mutating": False,
        "args": {"query": ("str", 500), "limit": ("int", 8)},
    },
    "faq.search": {
        "description": "Search the verified FAQ knowledge centre.",
        "mutating": False,
        "args": {"query": ("str", 300), "category": ("str", 60)},
    },
    "costs.analyze": {
        "description": "Classify pricing for a service/capability from the dated research snapshot. Never purchases.",
        "mutating": False,
        "args": {"query": ("str", 300)},
    },
    "operations.readiness": {
        "description": "Run the same database/schema readiness evaluation used by /ready (read-only).",
        "mutating": False,
        "args": {},
    },
    "operations.metrics": {
        "description": "Read the bounded in-process request metrics snapshot.",
        "mutating": False,
        "args": {},
    },
    "operations.monitoring": {
        "description": (
            "Read the persisted monitoring overview: historical request metrics, detected incidents, "
            "error routes, deployment events and monitoring coverage gaps (read-only)."
        ),
        "mutating": False,
        "args": {},
    },
    "operations.connections": {
        "description": "Inspect the current user's stored provider connection metadata and demo/real row counts.",
        "mutating": False,
        "args": {},
    },
    "workspace.isolated_implementation": {
        "description": (
            "Write an allowlisted generated prototype and test into an isolated directory and run pytest. "
            "Local only; disabled in production; requires an approved proposal."
        ),
        "mutating": True,
        "args": {"approval_id": ("id", 80), "capability_id": ("id", 80)},
    },
}

ALLOWED_TOOL_NAMES: tuple[str, ...] = tuple(TOOL_SPECS.keys())


def validate_tool_arguments(name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    spec = TOOL_SPECS.get(name)
    if spec is None:
        raise ToolNotAllowedError(f"Tool '{name}' is not in the allowlist.", details={"allowed_tools": list(ALLOWED_TOOL_NAMES)})
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ValidationError("Tool arguments must be an object.")
    allowed = spec["args"]
    unknown = [key for key in arguments if key not in allowed]
    if unknown:
        raise ValidationError(f"Unexpected argument(s) for {name}: {', '.join(sorted(unknown))}.")
    cleaned: dict[str, Any] = {}
    for key, (kind, bound) in allowed.items():
        if key not in arguments or arguments[key] is None:
            continue
        value = arguments[key]
        if kind == "str":
            if not isinstance(value, str):
                raise ValidationError(f"Argument '{key}' must be a string.")
            cleaned[key] = value.strip()[:bound]
        elif kind == "id":
            if not isinstance(value, str) or not _SAFE_ID.match(value):
                raise ValidationError(f"Argument '{key}' must match [A-Za-z0-9_-]{{1,{bound}}}.")
            cleaned[key] = value
        elif kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError(f"Argument '{key}' must be an integer.")
            cleaned[key] = max(1, min(int(value), bound))
    return cleaned


class ToolRunner:
    """Executes allowlisted tools and returns an auditable invocation record."""

    def __init__(self, *, settings: Any, runtime: dict[str, Any]):
        self.settings = settings
        self.runtime = runtime
        self.invocations: list[dict[str, Any]] = []

    def run(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        cleaned = validate_tool_arguments(name, arguments)
        spec = TOOL_SPECS[name]
        started = datetime.now(timezone.utc)
        try:
            if name == "knowledge.search":
                output: Any = {
                    "results": search_knowledge(str(cleaned.get("query") or ""), limit=int(cleaned.get("limit") or 5))
                }
                summary = f"{len(output['results'])} knowledge result(s)"
            elif name == "faq.search":
                rows = search_faq(str(cleaned.get("query") or ""), cleaned.get("category"))
                output = {"results": rows[:8], "total": len(rows)}
                summary = f"{len(rows)} FAQ match(es)"
            elif name == "costs.analyze":
                query = str(cleaned.get("query") or "")
                output = analyze_cost(query)
                summary = f"classified as {output.get('classification')}"
            elif name == "operations.readiness":
                output = self._readiness()
                checks = output.get("checks") or {}
                summary = "ready" if output.get("ready") else f"not ready ({checks.get('schema', {}).get('missing_tables') or checks.get('database', {}).get('status')})"
            elif name == "operations.metrics":
                output = self._metrics()
                summary = f"requests_total={output.get('requests_total', 'unavailable')}"
            elif name == "operations.monitoring":
                output = self._monitoring()
                if output.get("available"):
                    incidents = (output.get("incidents") or {}).get("open") or []
                    requests = (output.get("summary") or {}).get("requests", "n/a")
                    summary = (
                        f"{len(incidents)} open incident(s), {requests} persisted request(s) in "
                        f"window {output.get('window', '1h')}"
                    )
                else:
                    summary = f"monitoring unavailable ({output.get('reason', 'unavailable')})"
            elif name == "operations.connections":
                output = self._connections()
                summary = f"{sum(1 for row in output.get('providers', []) if row.get('connected'))} provider credential(s) stored"
            elif name == "workspace.isolated_implementation":
                output = run_isolated_implementation(
                    approval_id=str(cleaned.get("approval_id") or ""),
                    capability_id=str(cleaned.get("capability_id") or ""),
                    settings=self.settings,
                )
                summary = f"isolated implementation status: {output.get('status')}"
            else:  # pragma: no cover - guarded by validate_tool_arguments
                raise ToolNotAllowedError(f"Tool '{name}' is not in the allowlist.")
            status = "ok"
            error = None
        except ValidationError:
            raise
        except Exception as exc:  # noqa: BLE001 - tool failures become honest evidence, not crashes
            output = {"error": type(exc).__name__, "message": "Tool execution failed."}
            status = "error"
            error = type(exc).__name__
            summary = "tool failed"
        finished = datetime.now(timezone.utc)
        invocation = {
            "tool": name,
            "mutating": bool(spec["mutating"]),
            "approval_required": bool(spec["mutating"]),
            "status": status,
            "summary": summary,
            "error": error,
            "started_at": started.isoformat(),
            "finished_at": finished.isoformat(),
            "duration_ms": round((finished - started).total_seconds() * 1000, 2),
            "executed": status == "ok" and name != "workspace.isolated_implementation",
            "output": output,
        }
        if name == "workspace.isolated_implementation":
            invocation["executed"] = bool(output.get("ran"))
        self.invocations.append({key: value for key, value in invocation.items() if key != "output"})
        return output, invocation

    # ------------------------------------------------------------ read-only probes
    def _readiness(self) -> dict[str, Any]:
        engine = self.runtime.get("engine")
        if engine is None:
            return {"ready": False, "checks": {"database": {"status": "unavailable"}, "schema": {"status": "unavailable"}}}
        try:
            from ..services.health import evaluate_readiness

            evaluation = evaluate_readiness(engine)
            checks = evaluation.get("checks") or {}
            return {"ready": bool(evaluation.get("ready")), "checks": checks}
        except Exception:  # noqa: BLE001
            return {"ready": False, "checks": {"database": {"status": "unavailable"}, "schema": {"status": "unavailable"}}}

    def _metrics(self) -> dict[str, Any]:
        metrics = self.runtime.get("metrics")
        if metrics is None:
            return {"available": False, "reason": "metrics_registry_unavailable"}
        try:
            snapshot = metrics.snapshot()
            snapshot["available"] = True
            return snapshot
        except Exception:  # noqa: BLE001
            return {"available": False, "reason": "metrics_unavailable"}

    def _monitoring(self) -> dict[str, Any]:
        """Read persisted monitoring evidence without writing to the database."""

        db = self.runtime.get("db")
        if db is None:
            return {"available": False, "reason": "no_session"}
        try:
            from ..services.monitoring import build_monitoring_overview

            overview = build_monitoring_overview(
                db,
                settings=self.settings,
                registry=self.runtime.get("metrics"),
                telemetry=self.runtime.get("telemetry"),
                window="1h",
                persist=False,
            )
        except Exception as exc:  # noqa: BLE001
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                pass
            return {
                "available": False,
                "reason": "monitoring_unavailable",
                "error_type": type(exc).__name__,
            }
        return {"available": True, **overview}

    def _connections(self) -> dict[str, Any]:
        db = self.runtime.get("db")
        user = self.runtime.get("user")
        if db is None or user is None:
            return {"available": False, "providers": [], "reason": "no_session"}
        from sqlalchemy import select

        from ..models import InstanceCache, ProviderCredential

        credentials = db.scalars(
            select(ProviderCredential).where(ProviderCredential.user_id == user.id).order_by(ProviderCredential.provider)
        ).all()
        by_provider = {row.provider: row for row in credentials}
        rows = []
        for provider in ("aws", "gcp", "oci"):
            credential = by_provider.get(provider)
            rows.append(
                {
                    "provider": provider,
                    "connected": credential is not None and credential.validation_status == "validated",
                    "credential_present": credential is not None,
                    "credential_status": credential.validation_status if credential is not None else None,
                    "label": credential.label if credential is not None else None,
                    "last_validated_at": (
                        credential.last_validated_at.isoformat()
                        if credential is not None and credential.last_validated_at
                        else None
                    ),
                }
            )
        cached = db.scalars(select(InstanceCache).where(InstanceCache.user_id == user.id)).all()
        counts = {
            provider: {
                "real": sum(1 for row in cached if row.provider == provider and not row.is_demo),
                "demo": sum(1 for row in cached if row.provider == provider and row.is_demo),
            }
            for provider in ("aws", "gcp", "oci")
        }
        return {
            "available": True,
            "providers": rows,
            "instance_counts": counts,
            "note": (
                "This checks stored configuration for the signed-in tenant only. It does not call the "
                "cloud provider API; a stored validated credential is not a live connectivity test."
            ),
        }


# ---------------------------------------------------------------- isolated implementation
_SPAN_ATTRIBUTES_MODULE = '''"""Isolated prototype generated by MultiCloudApp Intelligence.

NOT wired into the application and NOT deployed. It accompanies the
"distributed tracing" proposal and demonstrates the privacy-safe span
attribute filter required before OpenTelemetry instrumentation is added.
"""

from __future__ import annotations

ALLOWED_SPAN_ATTRIBUTES = frozenset(
    {
        "http.request.method",
        "http.route",
        "http.response.status_code",
        "url.path",
        "cloud.provider",
        "cloud.region",
        "db.system",
        "db.operation",
    }
)

SENSITIVE_MARKERS = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
    "credential",
    "private_key",
    "passphrase",
    "prompt",
    "body",
    "email",
)


def filter_span_attributes(attributes):
    """Return only allowlisted, non-sensitive, bounded scalar span attributes."""

    safe = {}
    for key, value in (attributes or {}).items():
        if not isinstance(key, str) or key not in ALLOWED_SPAN_ATTRIBUTES:
            continue
        lowered = key.lower()
        if any(marker in lowered for marker in SENSITIVE_MARKERS):
            continue
        if isinstance(value, bool) or isinstance(value, (int, float)):
            safe[key] = value
        elif isinstance(value, str) and len(value) <= 200:
            safe[key] = value
    return safe
'''

_SPAN_ATTRIBUTES_TEST = '''from span_attributes import ALLOWED_SPAN_ATTRIBUTES, filter_span_attributes


def test_allowlisted_attributes_are_kept():
    filtered = filter_span_attributes(
        {"http.request.method": "POST", "http.route": "/api/agent/chat", "http.response.status_code": 200}
    )
    assert filtered == {
        "http.request.method": "POST",
        "http.route": "/api/agent/chat",
        "http.response.status_code": 200,
    }


def test_secrets_prompts_and_unknown_keys_are_dropped():
    filtered = filter_span_attributes(
        {
            "http.route": "/api/instances/confirm",
            "authorization": "Bearer hidden",
            "confirmation_token": "hidden",
            "prompt": "hidden",
            "email": "user@example.com",
            "custom.internal": "not-allowlisted",
        }
    )
    assert filtered == {"http.route": "/api/instances/confirm"}


def test_complex_and_oversized_values_are_dropped():
    filtered = filter_span_attributes(
        {
            "db.system": "postgresql",
            "db.operation": ["SELECT"],
            "url.path": "x" * 201,
            "cloud.region": "ap-south-1",
        }
    )
    assert filtered == {"db.system": "postgresql", "cloud.region": "ap-south-1"}


def test_allowlist_is_small_and_fixed():
    assert "http.route" in ALLOWED_SPAN_ATTRIBUTES
    assert len(ALLOWED_SPAN_ATTRIBUTES) == 8
'''

_RECIPES: dict[str, dict[str, str]] = {
    "distributed-tracing": {
        "span_attributes.py": _SPAN_ATTRIBUTES_MODULE,
        "test_span_attributes.py": _SPAN_ATTRIBUTES_TEST,
    }
}


def allowlisted_recipe_ids() -> list[str]:
    return sorted(_RECIPES.keys())


def _safe_env() -> dict[str, str]:
    allowed = (
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "HOME",
        "USERPROFILE",
        "LANG",
        "LC_ALL",
        "PYTHONIOENCODING",
    )
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


def run_isolated_implementation(*, approval_id: str, capability_id: str, settings: Any) -> dict[str, Any]:
    """Run an allowlisted isolated prototype + pytest. Never edits the repository."""

    status = code_execution_status(settings)
    if not status["available"]:
        return {
            "status": "blocked",
            "ran": False,
            "executed": False,
            "tests_passed": False,
            "reason": status["reason"],
            "detail": status["detail"],
            "deployment": {"performed": False, "note": "Nothing was changed or deployed."},
        }
    if not _SAFE_ID.match(approval_id) or not _SAFE_ID.match(capability_id):
        raise ValidationError("Invalid approval or capability identifier.")
    recipe = _RECIPES.get(capability_id)
    if recipe is None:
        return {
            "status": "blocked",
            "ran": False,
            "executed": False,
            "tests_passed": False,
            "reason": "no_allowlisted_recipe",
            "detail": (
                f"No isolated implementation recipe is allowlisted for '{capability_id}'. "
                "A written plan and approval request can still be produced; implementation needs an engineer."
            ),
            "deployment": {"performed": False, "note": "Nothing was changed or deployed."},
        }

    workspace_root = Path(str(settings.agent_workspace_repo_root)).resolve()
    target_parent = workspace_root / "agent-workspaces"
    target = (target_parent / approval_id).resolve()
    if workspace_root not in target.parents:
        raise ValidationError("Isolated workspace path escapes the configured workspace root.")
    if target.exists():
        # An isolated workspace is never reused; add a deterministic suffix.
        suffix = 1
        while target.exists():
            target = (target_parent / f"{approval_id}-{suffix}").resolve()
            if workspace_root not in target.parents:
                raise ValidationError("Isolated workspace path escapes the configured workspace root.")
            suffix += 1
    target.mkdir(parents=True, exist_ok=False)
    for filename, content in recipe.items():
        (target / filename).write_text(content, encoding="utf-8")
    (target / "proposal.md").write_text(
        "\n".join(
            [
                "# Isolated implementation prototype",
                "",
                f"- Approval: {approval_id}",
                f"- Capability: {capability_id}",
                "- Status: generated prototype and tests only; NOT wired into the application.",
                "- Deployment: not performed and not authorized by this run.",
                "",
                "This directory is isolated under the configured workspace root. The repository",
                "working tree, Git history and production environment were not modified.",
                "",
                "Next step for a human reviewer: inspect the prototype/tests, then integrate the",
                "approved changes in a feature branch with review before any deploy.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (target / "manifest.json").write_text(
        json.dumps(
            {
                "approval_id": approval_id,
                "capability_id": capability_id,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "files": sorted([*recipe.keys(), "proposal.md"]),
                "wired_into_app": False,
                "deployed": False,
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )

    test_file = target / "test_span_attributes.py"
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "--disable-warnings",
        str(test_file.name),
    ]
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, shell=False, isolated cwd
            command,
            cwd=str(target),
            env=_safe_env(),
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "ran": True,
            "executed": False,
            "tests_passed": False,
            "reason": "timeout",
            "detail": "The isolated test command exceeded the 30 second timeout.",
            "isolated_workspace": f"agent-workspaces/{target.name}",
            "artifact_files": sorted([*recipe.keys(), "proposal.md", "manifest.json"]),
            "deployment": {"performed": False, "note": "Nothing was changed or deployed."},
        }
    except OSError as exc:
        return {
            "status": "error",
            "ran": False,
            "executed": False,
            "tests_passed": False,
            "reason": "runner_unavailable",
            "detail": f"Could not start the isolated test runner ({type(exc).__name__}).",
            "isolated_workspace": f"agent-workspaces/{target.name}",
            "artifact_files": sorted([*recipe.keys(), "proposal.md", "manifest.json"]),
            "deployment": {"performed": False, "note": "Nothing was changed or deployed."},
        }

    stdout = redact_secrets(sanitize_text(completed.stdout or "", limit=_MAX_OUTPUT_CHARS), settings)
    stderr = redact_secrets(sanitize_text(completed.stderr or "", limit=_MAX_OUTPUT_CHARS), settings)
    passed = completed.returncode == 0
    summary_line = ""
    for line in reversed((completed.stdout or "").splitlines()):
        if line.strip():
            summary_line = line.strip()[:200]
            break
    return {
        "status": "passed" if passed else "failed",
        "ran": True,
        "executed": passed,
        "tests_passed": passed,
        "returncode": int(completed.returncode),
        "reason": "tests_passed" if passed else "tests_failed",
        "detail": (
            "Isolated prototype tests passed. The prototype is NOT wired into the application and nothing was deployed."
            if passed
            else "Isolated prototype tests failed. The source repository was not modified and nothing was deployed."
        ),
        "summary_line": summary_line,
        "stdout_excerpt": stdout,
        "stderr_excerpt": stderr,
        "command": "python -m pytest -q -p no:cacheprovider --disable-warnings test_span_attributes.py",
        "isolated_workspace": f"agent-workspaces/{target.name}",
        "artifact_files": sorted([*recipe.keys(), "proposal.md", "manifest.json"]),
        "wired_into_app": False,
        "deployment": {"performed": False, "note": "Deployment always requires separate explicit operator approval."},
    }
