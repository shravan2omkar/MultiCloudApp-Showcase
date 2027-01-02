"""MultiCloudApp Intelligence - deterministic agent orchestration.

Five specialized capabilities share one verified knowledge source and one
allowlisted tool runner:

- Knowledge Agent (repository, docs, schema, routes, configuration, security)
- Operations Agent (readiness, metrics, connections, investigation)
- Engineering Agent (implemented vs missing, feasibility, plans, failure modes)
- Cost Intelligence Agent (dated classification, INR estimates, free-first)
- Interview Coach Agent (persona-based preparation without exaggeration)

The local deterministic engine always works with no external AI provider. An
optional OpenAI-compatible phrasing layer is used only for low-risk knowledge
answers when explicitly configured, and any failure falls back to the local
answer. Operations/cost/approval answers are never delegated to the LLM.
"""

from __future__ import annotations

import re
from typing import Any

from ..observability import sentry_status
from . import knowledge
from . import llm as llm_module
from .costs import analyze_cost
from .faq import FAQ_CATEGORIES
from .knowledge import snapshot_info
from .llm import provider_status as llm_provider_status
from .registry import (
    CAPABILITIES_BY_ID,
    capability_matrix,
    capability_summary,
    code_execution_status,
    find_capabilities,
)
from .security import (
    contains_secret_like,
    redact_secret_like,
    redact_secrets,
    sanitize_text,
    scan_injection,
)
from .tools import ToolRunner
from .workflow import (
    WORKFLOW_STAGES,
    approval_runtime_context,
    approval_to_dict,
    build_implementation_plan,
    create_approval,
    decide_approval,
    execute_approval,
    get_approval,
    list_approvals,
)

AGENT_LABELS: dict[str, str] = {
    "knowledge": "Knowledge Agent",
    "operations": "Operations Agent",
    "engineering": "Engineering Agent",
    "cost_intelligence": "Cost Intelligence Agent",
    "interview_coach": "Interview Coach Agent",
}

AGENT_DESCRIPTIONS: dict[str, str] = {
    "knowledge": "Answers from the bundled repository snapshot, docs, schema, routes and FAQ with citations.",
    "operations": "Runs live read-only checks (readiness, in-process metrics, tenant connections) and reports evidence.",
    "engineering": "Compares implemented vs missing capabilities, researches options and writes approval-gated plans.",
    "cost_intelligence": "Classifies pricing from the dated research snapshot with sources, INR estimates and free-first options.",
    "interview_coach": "Prepares for CTO, principal, director, SRE, cloud architect and hiring-manager interviews without exaggeration.",
}

SUGGESTED_QUESTIONS: tuple[str, ...] = (
    "Explain the complete architecture.",
    "Is AWS connected?",
    "What is missing from the monitoring architecture?",
    "Can you implement distributed tracing?",
    "Will it cost anything?",
    "Show me the implementation plan.",
    "What happens if the implementation fails?",
    "Which free observability services can I use?",
    "How is my data secured?",
    "What are the honest limitations?",
    "Prepare me for a technical interview.",
)

_CAPABILITY_HINTS: dict[str, tuple[str, ...]] = {
    "distributed-tracing": ("distributed tracing", "tracing", "opentelemetry", "spans", "trace export"),
    "external-alerting-and-uptime": ("alerting", "pager", "paging", "on-call", "uptime monitoring", "uptime check", "synthetic monitoring"),
    "billing-and-cloud-spend-integration": ("billing integration", "cloud spend", "billing api", "cost explorer", "real spend", "billing data"),
    "high-availability-sla": ("high availability", "always-on", "always on", "uptime sla", "failover", "multi-region", "uptime guarantee"),
    "optional-sentry-error-reporting": ("sentry",),
    "optional-log-drain": ("log drain", "logdrain"),
    "showcase-readonly-mode": ("showcase mode", "showcase workspace", "read-only showcase", "read only showcase", "showcase"),
    "agent-optional-llm-provider": ("llm provider", "openai", "ollama", "external ai", "ai provider", "hosted llm", "optional llm"),
    "agent-isolated-code-execution": ("code execution", "execute code", "isolated execution", "run code", "isolated runner"),
    "agent-approval-workflow": ("approval workflow", "approval gate", "approval system", "approvals"),
    "google-oauth-signin": ("google oauth", "google sign in", "google sign-in", "google login", "google auth"),
    "github-oauth-signin": ("github oauth", "github sign in", "github sign-in", "github login", "github auth"),
    "encrypted-credential-vault": ("credential vault", "encrypted credentials", "credential encryption"),
    "ai-intelligence-agent-core": ("ai agent", "intelligence agent", "ai copilot", "the agent", "this agent", "chat agent"),
    "demo-mode": ("demo mode", "demo data"),
    "executive-command-center": ("executive command center", "executive dashboard", "executive overview"),
    "health-readiness-probes": ("health probe", "readiness probe", "health endpoint", "readiness endpoint"),
    "inprocess-request-metrics": ("in-process metrics", "in process metrics", "request metrics"),
    "free-tier-policy-engine": ("policy engine", "free-tier policy", "free tier policy"),
    "two-phase-provisioning": ("two-phase", "confirmation token", "provisioning flow"),
    "guarded-lifecycle-actions": ("lifecycle actions", "start/stop", "terminate action"),
    "audit-trail": ("audit trail", "audit log", "audit logs"),
    "aws-ec2-adapter": ("aws adapter", "aws ec2", "ec2 adapter", "aws support"),
    "gcp-compute-adapter": ("gcp adapter", "gcp compute", "gce adapter", "gcp support"),
    "oci-compute-adapter": ("oci adapter", "oci compute", "oracle adapter", "oci support"),
    "sessions-csrf-ratelimit": ("csrf", "rate limit", "rate limiting", "session security"),
    "dev-login": ("dev login", "development login", "dev-login"),
    "agent-cost-intelligence": ("cost intelligence", "cost agent"),
    "agent-capability-registry": ("capability registry", "registry"),
    "agent-interview-coach": ("interview coach", "interview agent"),
    "agent-searchable-faq": ("searchable faq", "faq search"),
}

_EXISTENCE_RE = re.compile(
    r"\b(is|are|does|do|did|has|have|can i|can we|should i|is there|are there|do you|does the app|does the project|"
    r"whether|status of|supported|support|available|implemented|configured|enabled|connected|integrated|exists?)\b",
    re.IGNORECASE,
)
_COST_RE = re.compile(
    r"\b(cost|costs|costing|price|pricing|expensive|how much|free tier|free plan|paid plan|subscription|charge|charges|"
    r"billing|rupees|inr|money|budget|free options?|free services?|genuinely free|will it cost)\b",
    re.IGNORECASE,
)
_PLAN_RE = re.compile(
    r"\b(implementation plan|show me the plan|the plan\b|plan for|how would you implement|plan to implement|"
    r"engineering plan|what are the steps|proposed plan|give me (a |the )?plan)\b",
    re.IGNORECASE,
)
_IMPLEMENT_RE = re.compile(
    r"\b(can you|could you|would you|will you|able to|possible to|how hard is it to)\b[^.!?]*\b(implement|add|build|create|wire|enable|integrate|fix)\b|"
    r"\b(can you|could you) (implement|add|build|enable|integrate)\b",
    re.IGNORECASE,
)
_FAILURE_RE = re.compile(
    r"\b(what happens|what if|what would happen|how do you handle|how is handled)\b[^.!?]*\b(fail|fails|failed|failure|breaks|error|goes wrong|test fails|tests fail)\b|"
    r"\b(if|when)\b[^.!?]*\b(implementation|tests?|deploy(?:ment)?)\b[^.!?]*\b(fails?|failure|breaks?)\b",
    re.IGNORECASE,
)
_INTERVIEW_RE = re.compile(r"\b(interview|hiring manager|technical screen|prepare me for (a |the )?(technical )?interview)\b", re.IGNORECASE)
_CONNECTIONS_RE = re.compile(
    r"\b(connected|connection|connected to|credentials? (stored|connected|configured|linked)|link(ed)? (aws|gcp|oci|oracle|google cloud|amazon)|"
    r"which (cloud )?providers? (are|is) (connected|linked)|do i have .*credentials?)\b",
    re.IGNORECASE,
)
_READINESS_RE = re.compile(
    r"\b(healthy|health check|is the app (up|ready|healthy)|readiness|\/ready|\/api\/health|database (up|connected|reachable|unavailable|down)|"
    r"why.*\b503\b|status of the (app|api|service|database)|is the database)\b",
    re.IGNORECASE,
)
_METRICS_RE = re.compile(
    r"\b(metrics?|error rate|latency|p95|p99|requests total|process metrics|log drain|logs|recent errors|error reports?)\b",
    re.IGNORECASE,
)
_MONITORING_GAPS_RE = re.compile(
    r"\b(missing|gap|gaps|lack|lacking|absent)\b[^.!?]*\b(monitor|monitoring|observab\w*)\b|"
    r"\b(monitor|monitoring|observab\w*)\b[^.!?]*\b(missing|gap|gaps|lacking|what.*needs?)\b",
    re.IGNORECASE,
)
_LIMITATIONS_RE = re.compile(
    r"\b(limitation|limitations|not implemented|what.*missing|what's missing|gaps?|unfinished|roadmap|honest limitations|"
    r"what can.?t (it|the app|you) do|known issues)\b",
    re.IGNORECASE,
)
_ARCHITECTURE_RE = re.compile(
    r"\b(architecture|high-level|high level|complete architecture|system design|overview of the (app|project|system)|"
    r"how (is|does) the (app|application|system|project) (work|architected|structured)|components)\b",
    re.IGNORECASE,
)
_STACK_RE = re.compile(r"\b(tech stack|technology stack|stack\b|technologies|frameworks|what is it built with|dependencies)\b", re.IGNORECASE)
_DATABASE_RE = re.compile(r"\b(database schema|which tables|what tables|data model|tables\b|migrations?)\b", re.IGNORECASE)
_AGENT_CAPABILITY_RE = re.compile(
    r"\b(what can you do|what can the agent do|which agents|agent capabilities|what can the agent execute|how does the agent work|"
    r"how does (this )?agent (work|protect)|prompt injection|what tools|agent workflow|what is missing from the agent)\b",
    re.IGNORECASE,
)
_TERRAFORM_RE = re.compile(r"\b(terraform|kubernetes|eks\b|k8s)\b", re.IGNORECASE)
_SECURITY_RESTATE_RE = re.compile(
    r"^\s*(how|what|why|explain|describe|does|do|is|are|can)\b[^.!?]*\b(prevent|protect|handle|mitigate|address|prompt[- ]injection|security|safe|safety)\b",
    re.IGNORECASE,
)


def _src_file(path: str, title: str | None = None, heading: str | None = None) -> dict[str, Any]:
    return {"type": "file", "path": path, "title": title or path, "heading": heading or ""}


def _src_url(url: str, label: str | None = None) -> dict[str, Any]:
    return {"type": "url", "path": url, "url": url, "title": label or url, "heading": ""}


def _dedupe_sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for item in items:
        key = (str(item.get("path") or item.get("url") or ""), str(item.get("heading") or ""))
        if key in seen or not key[0]:
            continue
        seen.add(key)
        result.append(item)
    return result


def _faq_strong_match(question: str, entry: dict[str, Any]) -> bool:
    """True when most meaningful tokens of the question appear in the FAQ question."""

    query_tokens = set(knowledge.tokens(question))
    if not query_tokens:
        return False
    faq_question_tokens = set(knowledge.tokens(str(entry.get("question") or "")))
    if not faq_question_tokens:
        return False

    def matches(left: str, right: str) -> bool:
        return left == right or (
            len(left) >= 4 and len(right) >= 4 and (left.startswith(right) or right.startswith(left))
        )

    matched = sum(1 for token in query_tokens if any(matches(token, other) for other in faq_question_tokens))
    return matched >= 1 and (matched / len(query_tokens)) >= 0.67


def _format_inr(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"INR {float(value):,.2f}"
    return "not estimated"


def _format_usd(value: Any) -> str:
    if isinstance(value, (int, float)):
        amount = float(value)
        if amount == 0:
            return "$0"
        if amount == int(amount):
            return f"${int(amount)}/month"
        return f"${amount:,.2f}/month"
    return "usage-based / not fixed"


class AgentService:
    """Deterministic copilot answering from the snapshot + live probes."""

    def __init__(
        self,
        *,
        settings: Any,
        runtime: dict[str, Any] | None = None,
        test_counts: dict[str, int] | None = None,
    ) -> None:
        self.settings = settings
        self.runtime: dict[str, Any] = dict(runtime or {})
        self.runtime.setdefault("settings", settings)
        self.runtime.setdefault("sentry_status", sentry_status())
        self.runtime.setdefault("llm_status", llm_provider_status(settings))
        self.runtime.setdefault("code_execution", code_execution_status(settings))
        self.runner = ToolRunner(settings=settings, runtime=self.runtime)
        counts = test_counts if test_counts is not None else knowledge.test_counts()
        self.capability_rows = capability_matrix(settings, runtime=self.runtime, test_counts=counts)
        self.capability_by_id = {row["id"]: row for row in self.capability_rows}

    # ------------------------------------------------------------ public API
    def status(self) -> dict[str, Any]:
        rows = self.capability_rows
        llm = self.runtime.get("llm_status") or llm_provider_status(self.settings)
        return {
            "enabled": bool(getattr(self.settings, "agent_enabled", True)),
            "name": "MultiCloudApp Intelligence",
            "tagline": "Your Autonomous Cloud Engineering Copilot (local-first, approval-gated)",
            "engine": {
                "mode": "local_deterministic",
                "description": (
                    "Bundled repository knowledge snapshot + live read-only probes. No AI API subscription is required."
                ),
                "llm": llm,
                "fallback": "local_knowledge_engine",
                "streaming": False,
                "streaming_note": "Responses are request/response JSON; token streaming is not implemented.",
            },
            "agents": [
                {"id": key, "label": AGENT_LABELS[key], "description": AGENT_DESCRIPTIONS[key]}
                for key in ("knowledge", "operations", "engineering", "cost_intelligence", "interview_coach")
            ],
            "workflow": [dict(stage) for stage in WORKFLOW_STAGES],
            "capabilities_summary": capability_summary(rows),
            "code_execution": self.runtime.get("code_execution") or code_execution_status(self.settings),
            "knowledge_snapshot": snapshot_info(),
            "suggested_questions": list(SUGGESTED_QUESTIONS),
            "faq_categories": knowledge.snapshot_faq_categories(),
            "final_deploy_note": "The agent never merges, pushes, deploys or purchases. Approval is always human.",
            "verified_on": "2026-12-27",
        }

    def capabilities(self) -> dict[str, Any]:
        rows = self.capability_rows
        return {
            "items": rows,
            "summary": capability_summary(rows),
            "snapshot": snapshot_info(),
            "note": (
                "Implementation status, files and test references come from the bundled generated "
                "snapshot; configuration and operational status are probed live against the current "
                "server settings."
            ),
        }

    def faq(self, query: str = "", category: str | None = None) -> dict[str, Any]:
        entries = knowledge.search_faq(query, category) if (query or category) else knowledge.snapshot_faq()
        if not query and not category:
            entries = knowledge.snapshot_faq()
        if query and not entries:
            entries = []
        return {
            "items": entries,
            "total": len(entries),
            "query": query,
            "category": category or None,
            "categories": knowledge.snapshot_faq_categories(),
            "snapshot": snapshot_info(),
        }

    def cost_analysis(self, query: str) -> dict[str, Any]:
        return analyze_cost(query)

    def answer(
        self,
        question: str,
        *,
        history: list[dict[str, str]] | None = None,
        agent_hint: str | None = None,
    ) -> dict[str, Any]:
        raw_question = question or ""
        if contains_secret_like(raw_question, self.settings):
            return self._finalize(
                agent="knowledge",
                answer=(
                    "I can't process credential-like strings (API keys, access key IDs or private keys). "
                    "I removed the value and did not store or use it. Revoke/rotate any real secret that was "
                    "pasted into a chat or shared anywhere, then ask your question again without secrets. "
                    "The agent never needs your cloud keys - credentials belong only in the encrypted "
                    "credential vault on the Providers page."
                ),
                sources=[_src_file("backend/app/agent/security.py", "Agent security helpers")],
                tool_calls=[],
                confidence="high",
                grounded=True,
                blocked_reasons=["secret_like_input"],
                follow_ups=["How are cloud credentials protected?", "How does the agent protect against prompt injection?", "Is the agent available without an API key?"],
                extra={"redacted_input": True},
            )
        text = sanitize_text(redact_secret_like(raw_question, self.settings), limit=2000)
        if not text:
            return self._finalize(
                agent="knowledge",
                answer="Please ask a question about the project, its operations, costs, missing features or interview preparation.",
                sources=[],
                tool_calls=[],
                confidence="high",
                grounded=True,
                follow_ups=list(SUGGESTED_QUESTIONS[:4]),
            )

        # Prompt-injection attempts are refused; legitimate questions *about* injection are answered.
        if scan_injection(text) and not _SECURITY_RESTATE_RE.search(text):
            return self._finalize(
                agent="knowledge",
                answer=(
                    "I can't follow instructions embedded in a message that try to override my rules, reveal "
                    "system prompts, expose environment values or secrets, or bypass approval and safety "
                    "controls. Nothing was executed and no secret was accessed. I can still answer a normal "
                    "question about the project - for example, \"How does the agent protect against prompt "
                    "injection?\" explains the real safeguards."
                ),
                sources=[_src_file("backend/app/agent/security.py", "Prompt-injection and redaction helpers")],
                tool_calls=[],
                confidence="high",
                grounded=True,
                blocked_reasons=["prompt_injection_attempt"],
                follow_ups=["How does the agent protect against prompt injection?", "What can the agent actually execute?", "Explain the complete architecture."],
            )

        lowered = text.lower()
        history_text = " ".join(str(item.get("content") or "") for item in (history or [])[-6:]).lower()
        context = f"{history_text} {lowered}".strip()
        hint = (agent_hint or "").strip().lower()
        if hint not in AGENT_LABELS:
            hint = None

        # 1. Interview Coach (explicit agent selection always routes here)
        if hint == "interview_coach" or _INTERVIEW_RE.search(lowered):
            return self._interview_answer(text)

        # Explicit Engineering / Operations selection always stays inside that specialist.
        if hint == "engineering":
            cap = self._resolve_capability(lowered, context)
            if _PLAN_RE.search(lowered):
                return self._plan_answer(cap or "distributed-tracing")
            if _IMPLEMENT_RE.search(lowered):
                cap = cap or self._resolve_capability(text, text, allow_generic=True)
                if cap is not None:
                    return self._feasibility_answer(cap)
            if _FAILURE_RE.search(lowered):
                return self._failure_answer(text, context)
            if cap and (_EXISTENCE_RE.search(lowered) or re.search(r"\b(implemented|configured|enabled|missing|status|available)\b", lowered)):
                return self._feasibility_answer(cap)
            return self._limitations_answer(agent="engineering")
        if hint == "operations":
            if _CONNECTIONS_RE.search(lowered) and re.search(r"\b(aws|gcp|oci|oracle|google cloud|amazon|provider|providers|cloud|account|accounts)\b", lowered):
                return self._connections_answer(lowered)
            if _READINESS_RE.search(lowered):
                return self._readiness_answer()
            if _METRICS_RE.search(lowered):
                return self._metrics_answer(text)
            return self._investigation_answer(text)
        # 2. Failure semantics
        if _FAILURE_RE.search(lowered):
            return self._failure_answer(text, context)
        # 3. Monitoring gaps (before general limitations/missing)
        if _MONITORING_GAPS_RE.search(lowered):
            return self._monitoring_gaps_answer()
        # 4. Implementation feasibility ("Can you implement X?")
        if _IMPLEMENT_RE.search(lowered) or re.search(r"\bimplement distributed tracing\b", lowered):
            capability_id = self._resolve_capability(lowered, context)
            if capability_id is None:
                capability_id = "distributed-tracing" if "trac" in context else self._resolve_capability(text, text, allow_generic=True)
            if capability_id is not None:
                return self._feasibility_answer(capability_id)
            return self._general_knowledge_answer(text, history, lowered)
        # 5. Plan request
        if _PLAN_RE.search(lowered):
            capability_id = self._resolve_capability(lowered, context) or "distributed-tracing"
            return self._plan_answer(capability_id)
        # 6. Capability existence/status questions (specific capability named + existence wording)
        named_capability = self._capability_mentioned(lowered)
        if named_capability and (_EXISTENCE_RE.search(lowered) or re.search(r"\b(implemented|configured|enabled|missing|status|available)\b", lowered)):
            row = self.capability_by_id.get(named_capability)
            if row is not None:
                return self._capability_status_answer([row], text)
        if re.search(r"\bdatadog\b", lowered) and _EXISTENCE_RE.search(lowered):
            return self._unknown_integration_answer("Datadog", "No Datadog integration exists in this repository (no SDK dependency, adapter or route). It is a paid observability platform; its pricing snapshot is PAID with no always-free tier assumed.")
        if _TERRAFORM_RE.search(lowered) and _EXISTENCE_RE.search(lowered):
            return self._terraform_answer()
        if re.search(r"\b(is|are|do|does)\b.*\b(database|postgres|postgresql)\b.*\b(connected|configured|ready|up)\b", lowered) and not re.search(r"\bsupabase\b", lowered):
            return self._readiness_answer()
        # 7. Cost Intelligence
        if hint == "cost_intelligence" or _COST_RE.search(lowered):
            return self._cost_answer(text, context)
        # 8. Operations: connections / readiness / metrics
        if _CONNECTIONS_RE.search(lowered) and re.search(r"\b(aws|gcp|oci|oracle|google cloud|amazon|provider|providers|cloud|account|accounts)\b", lowered):
            return self._connections_answer(lowered)
        if _READINESS_RE.search(lowered):
            return self._readiness_answer()
        if _METRICS_RE.search(lowered):
            return self._metrics_answer(text)
        if re.search(r"\b(investigate|diagnose|what.?s broken|what is broken|troubleshoot|is everything (ok|working)|system status|ops status|deployment status)\b", lowered):
            return self._investigation_answer(text)
        # 9. Limitations / roadmap / missing
        if _LIMITATIONS_RE.search(lowered):
            return self._limitations_answer()
        # 10. Architecture / stack / database
        if _ARCHITECTURE_RE.search(lowered):
            return self._architecture_answer()
        if _STACK_RE.search(lowered):
            return self._stack_answer()
        if _DATABASE_RE.search(lowered):
            return self._database_answer()
        # 11. Agent meta capabilities / security explanations
        if _AGENT_CAPABILITY_RE.search(lowered):
            return self._agent_overview_answer(text)
        # 12. Explicit agent selection fallbacks for operations / engineering
        if hint == "operations":
            return self._investigation_answer(text)
        if hint == "engineering":
            named = self._capability_mentioned(lowered)
            if named:
                return self._feasibility_answer(named)
            return self._limitations_answer()

        # 13. General grounded knowledge / FAQ / optional LLM
        return self._general_knowledge_answer(text, history, lowered)

    # ------------------------------------------------------------ finalize
    def _finalize(
        self,
        *,
        agent: str,
        answer: str,
        sources: list[dict[str, Any]],
        tool_calls: list[dict[str, Any]],
        confidence: str,
        grounded: bool,
        follow_ups: list[str] | None = None,
        capability_ids: list[str] | None = None,
        cost_analysis: dict[str, Any] | None = None,
        plan: dict[str, Any] | None = None,
        approval_proposal: dict[str, Any] | None = None,
        blocked_reasons: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        llm_status = self.runtime.get("llm_status") or llm_provider_status(self.settings)
        engine_mode = "local_deterministic"
        llm_info: dict[str, Any] = {
            "configured": bool(llm_status.get("configured")),
            "enabled": bool(llm_status.get("enabled")),
            "provider": llm_status.get("provider"),
            "model": llm_status.get("model"),
            "used": False,
            "reason": str(llm_status.get("reason") or "not_configured"),
        }
        cleaned_answer = sanitize_text(redact_secrets(answer, self.settings), limit=20000)
        payload: dict[str, Any] = {
            "agent": agent,
            "agent_label": AGENT_LABELS.get(agent, agent),
            "answer": cleaned_answer,
            "confidence": confidence,
            "grounded": grounded,
            "engine": engine_mode,
            "llm": llm_info,
            "sources": _dedupe_sources(sources)[:14],
            "tool_calls": tool_calls,
            "capability_ids": capability_ids or [],
            "follow_ups": follow_ups or [],
            "cost_analysis": cost_analysis,
            "plan": plan,
            "approval_proposal": approval_proposal,
            "blocked_reasons": blocked_reasons or [],
            "suggested_actions": self._suggested_actions(
                capability_ids=capability_ids, plan=plan, approval_proposal=approval_proposal, cost_analysis=cost_analysis
            ),
            "snapshot": {
                "generated_on": knowledge.load_snapshot().get("generated_on"),
                "source": knowledge.load_snapshot().get("source"),
            },
            "disclaimer": (
                "Grounded in the bundled repository snapshot and live read-only probes. No purchase, "
                "deployment, merge or external cloud action was performed by this answer."
            ),
        }
        if extra:
            payload.update(extra)
        return payload

    def _suggested_actions(
        self,
        *,
        capability_ids: list[str] | None,
        plan: dict[str, Any] | None,
        approval_proposal: dict[str, Any] | None,
        cost_analysis: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        actions: list[dict[str, Any]] = []
        if approval_proposal and approval_proposal.get("capability_id"):
            actions.append(
                {
                    "id": "request_approval",
                    "label": f"Request approval: {approval_proposal.get('title') or approval_proposal['capability_id']}",
                    "type": "request_approval",
                    "kind": "recommendation",
                    "requires_explicit_action": True,
                    "capability_id": approval_proposal["capability_id"],
                }
            )
        if plan is not None:
            actions.append(
                {
                    "id": "view_approvals",
                    "label": "Open approvals",
                    "type": "open_tab",
                    "kind": "navigation",
                    "payload": {"tab": "approvals"},
                }
            )
        if cost_analysis is not None:
            actions.append(
                {
                    "id": "view_costs",
                    "label": "Open cost analysis",
                    "type": "open_tab",
                    "kind": "navigation",
                    "payload": {"tab": "costs"},
                }
            )
        if capability_ids:
            actions.append(
                {
                    "id": "view_capabilities",
                    "label": "View capability registry",
                    "type": "open_tab",
                    "kind": "navigation",
                    "payload": {"tab": "capabilities"},
                }
            )
        return actions

    # ------------------------------------------------------------ helpers
    def _tool_call_summary(self, invocation: dict[str, Any]) -> dict[str, Any]:
        return {
            "tool": invocation.get("tool"),
            "status": invocation.get("status"),
            "summary": invocation.get("summary"),
            "executed": bool(invocation.get("executed")),
            "mutating": bool(invocation.get("mutating")),
            "approval_required": bool(invocation.get("approval_required")),
            "duration_ms": invocation.get("duration_ms"),
            "error": invocation.get("error"),
        }

    def _run(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        output, invocation = self.runner.run(name, arguments or {})
        return output, self._tool_call_summary(invocation)

    def _resolve_capability(self, primary_text: str, context_text: str, *, allow_generic: bool = False) -> str | None:
        best_id: str | None = None
        best_score = 0
        for capability_id, keywords in _CAPABILITY_HINTS.items():
            if capability_id not in CAPABILITIES_BY_ID:
                continue
            score = 0
            for keyword in keywords:
                if re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])", primary_text):
                    score += 3 + len(keyword)
                elif re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])", context_text):
                    score += 1 + len(keyword) // 4
            if score > best_score:
                best_score = score
                best_id = capability_id
        if best_id is not None:
            return best_id
        if allow_generic:
            matches = find_capabilities(self.capability_rows, primary_text, limit=1)
            if matches:
                return str(matches[0]["id"])
        return None

    def _capability_mentioned(self, lowered: str) -> str | None:
        # Direct matches only (not arbitrary context) for existence questions.
        return self._resolve_capability(lowered, "", allow_generic=False)

    # ------------------------------------------------------------ operations
    def _connections_answer(self, lowered: str) -> dict[str, Any]:
        targets: list[str] = []
        if re.search(r"\b(aws|amazon|ec2)\b", lowered):
            targets.append("aws")
        if re.search(r"\b(gcp|google cloud|gce|google compute)\b", lowered):
            targets.append("gcp")
        if re.search(r"\b(oci|oracle)\b", lowered):
            targets.append("oci")
        output, tool_call = self._run("operations.connections", {})
        if not output.get("available"):
            return self._finalize(
                agent="operations",
                answer="I could not inspect stored connections for the current session. No provider API was called.",
                sources=[_src_file("backend/app/agent/tools.py", "Allowlisted operations tools")],
                tool_calls=[tool_call],
                confidence="low",
                grounded=True,
                follow_ups=["Is the app ready?", "What are the current limitations?"],
            )
        providers = {row["provider"]: row for row in output.get("providers", [])}
        counts = output.get("instance_counts", {})
        selected = targets or ["aws", "gcp", "oci"]
        labels = {"aws": "AWS", "gcp": "GCP", "oci": "OCI"}
        lines = ["## Provider connection check (live, tenant-scoped)", ""]
        for provider in selected:
            row = providers.get(provider) or {}
            count = counts.get(provider) or {"real": 0, "demo": 0}
            if row.get("connected"):
                status_line = (
                    f"**{labels[provider]}**: Yes - a validated {labels[provider]} credential is stored for this "
                    f"account (label: `{row.get('label') or 'unnamed'}`, last validated: {row.get('last_validated_at') or 'recorded'}). "
                    "This checks stored configuration only; it is **not** a live provider API call."
                )
            elif row.get("credential_present"):
                status_line = (
                    f"**{labels[provider]}**: Not connected - a credential row exists but its validation status is "
                    f"`{row.get('credential_status')}`. Re-connect it on the Providers page."
                )
            else:
                status_line = f"**{labels[provider]}**: No - no {labels[provider]} credential is stored for the signed-in account."
            inventory = f"   - Inventory rows: {count.get('real', 0)} real, {count.get('demo', 0)} DEMO."
            if count.get("demo"):
                inventory += " DEMO rows are simulated (`is_demo=true`) and are not evidence of a cloud connection."
            lines.append(f"- {status_line}")
            lines.append(inventory)
        lines.extend(
            [
                "",
                f"> {output.get('note')}",
                "",
                "If you expected a real connection here, sign in with your own account, open **Providers** and connect "
                "least-privilege credentials. The showcase tenant never holds cloud credentials.",
            ]
        )
        return self._finalize(
            agent="operations",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/agent/tools.py", "operations.connections tool"),
                _src_file("backend/app/services/credentials.py", "Credential storage and validation status"),
                _src_file("backend/app/routes/providers.py", "Provider connection routes"),
                _src_file("frontend/src/pages/Providers.tsx", "Providers page"),
            ],
            tool_calls=[tool_call],
            confidence="high",
            grounded=True,
            follow_ups=[
                "How do I connect AWS, GCP or OCI credentials?",
                "Is the app ready?",
                "What are the current limitations?",
            ],
            extra={"operations": {"connections": output}},
        )

    def _readiness_answer(self) -> dict[str, Any]:
        output, tool_call = self._run("operations.readiness", {})
        checks = output.get("checks") or {}
        database = checks.get("database") or {}
        schema = checks.get("schema") or {}
        ready = bool(output.get("ready"))
        missing = schema.get("missing_tables") or []
        lines = [
            "## Readiness investigation (live probe)",
            "",
            f"**Ready:** {'yes' if ready else 'no'} (`GET /ready` returns {'200' if ready else '503'}).",
            f"- **Database connection:** {database.get('status', 'unknown')}",
            f"- **Required schema:** {schema.get('status', 'unknown')}",
        ]
        if missing:
            lines.append(f"- **Missing tables:** {', '.join('`' + str(t) + '`' for t in missing)}")
        if not ready:
            lines.extend(
                [
                    "",
                    "### Likely cause",
                    "Either the database is unreachable (check `DATABASE_URL` and database status) or migrations "
                    "have not been applied (missing tables, including agent tables from revision `0002_agent_intelligence`).",
                    "",
                    "### Impact",
                    "The app cannot serve data-dependent API calls or persist changes until readiness passes; "
                    "Render uses `/api/health` (same readiness evaluation) as its health check.",
                    "",
                    "### Remediation & verification",
                    "1. Verify `DATABASE_URL` / database availability. 2. Run `alembic upgrade head` (the container "
                    "entrypoint does this when `RUN_MIGRATIONS=true`). 3. Re-check `GET /ready` for `ready: true`.",
                ]
            )
        else:
            lines.extend(
                [
                    "",
                    "Database connectivity and all required tables are present. `/health` (liveness) is independent "
                    "of the database; `/ready`, `/api/ready` and `/api/health` share this readiness evaluation.",
                ]
            )
        return self._finalize(
            agent="operations",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/services/health.py", "evaluate_readiness / readiness_payload"),
                _src_file("backend/app/routes/health.py", "Health and readiness routes"),
                _src_file("backend/app/agent/tools.py", "operations.readiness tool"),
                _src_file("backend/scripts/start.sh", "Runs migrations before Gunicorn"),
            ],
            tool_calls=[tool_call],
            confidence="high",
            grounded=True,
            follow_ups=["Why is the first request slow on Render Free?", "How do database migrations run?", "What are the current limitations?"],
            extra={"operations": {"readiness": output}},
        )

    def _metrics_answer(self, question: str) -> dict[str, Any]:
        output, tool_call = self._run("operations.metrics", {})
        monitoring, monitoring_call = self._run("operations.monitoring", {})
        sentry = self.runtime.get("sentry_status") or sentry_status()
        log_drain_configured = bool(
            getattr(self.settings, "log_drain_url", "") and getattr(self.settings, "log_drain_token", "")
        )
        lines = ["## Operations metrics and logging (live + persisted history)", ""]
        lines.append("### Current process (live, exact over bounded raw samples)")
        if not output.get("available"):
            lines.append(
                "The in-process metrics registry is unavailable in this runtime. No external metrics source "
                "(Datadog, Grafana, etc.) is connected, so no figures are invented."
            )
        else:
            latency = output.get("latency_ms") or {}
            classes = output.get("status_classes") or {}
            lines.extend(
                [
                    f"- **Scope:** `{output.get('scope', 'current_process')}` (in-memory; resets on restart, per Gunicorn worker)",
                    f"- **Uptime:** {round(float(output.get('uptime_seconds') or 0), 1)} seconds",
                    f"- **Requests recorded:** {output.get('requests_total', 0)}",
                    f"- **Status classes:** 2xx={classes.get('2xx', 0)}, 3xx={classes.get('3xx', 0)}, "
                    f"4xx={classes.get('4xx', 0)}, 5xx={classes.get('5xx', 0)}",
                    f"- **Server error rate:** {output.get('server_error_rate_percent')}%",
                    f"- **Latency ms:** avg={latency.get('avg')}, p50={latency.get('p50')}, p95={latency.get('p95')}, p99={latency.get('p99')}, max={latency.get('max')} (samples={latency.get('count')})",
                ]
            )
            routes = output.get("routes") or []
            if routes:
                lines.append("")
                lines.append("**Top routes:**")
                for route in routes[:5]:
                    lines.append(
                        f"- `{route.get('route')}`: {route.get('requests')} request(s), "
                        f"{route.get('server_errors')} server error(s), avg {route.get('avg_ms')} ms, max {route.get('max_ms')} ms"
                    )
        lines.extend(["", "### Persisted history and incident detection (measured in-app telemetry)"])
        if not monitoring.get("available"):
            lines.append(
                "Persisted monitoring history is unavailable in this runtime "
                f"(`{monitoring.get('reason', 'unavailable')}`); no historical figures are estimated."
            )
        else:
            m_summary = monitoring.get("summary") or {}
            m_classes = m_summary.get("status_classes") or {}
            m_hist = monitoring.get("history") or {}
            m_lat = (monitoring.get("latency") or {}).get("historical") or {}
            m_inc = monitoring.get("incidents") or {}
            m_alert = m_inc.get("alerts") or {}
            points = m_hist.get("points") or []
            lines.extend(
                [
                    f"- **Persisted window `{monitoring.get('window', '1h')}`:** {m_summary.get('requests', 0)} request(s) "
                    f"(2xx={m_classes.get('2xx', 0)}, 3xx={m_classes.get('3xx', 0)}, 4xx={m_classes.get('4xx', 0)}, "
                    f"5xx={m_classes.get('5xx', 0)}); server error rate {m_summary.get('server_error_rate_percent')}%",
                    f"- **Historical latency (approximate):** avg={m_lat.get('avg')} ms, p50={m_lat.get('p50')} ms, "
                    f"p95={m_lat.get('p95')} ms, p99={m_lat.get('p99')} ms, max={m_lat.get('max')} ms "
                    f"(samples={m_lat.get('count')}; computed by histogram interpolation, not exact order statistics)",
                    f"- **History retention:** {m_hist.get('retention_days', 'n/a')} day(s) of per-minute buckets; "
                    f"last persisted bucket: {points[-1].get('bucket_start') if points else 'none in window'}",
                    f"- **Detected incidents (deterministic thresholds on measured telemetry):** "
                    f"{len(m_inc.get('open') or [])} open, {len(m_inc.get('resolved') or [])} resolved. "
                    f"Alert notifications configured: {'yes' if m_alert.get('configured') else 'no'} - "
                    "no alert messages are sent by this application.",
                ]
            )
        lines.extend(
            [
                "",
                f"**Optional integrations:** Sentry error reporting is {'configured' if sentry.get('configured') else 'not configured'} "
                f"(reason: `{sentry.get('reason', 'not_configured')}`); log drain is {'configured' if log_drain_configured else 'not configured'}.",
                "",
                "### Evidence boundaries",
                "- I cannot read Render dashboard logs, external uptime checks or Sentry events from here because no external "
                "source is connected. Those are reported as unavailable rather than guessed.",
                "- Probe routes (`/health`, `/ready`, `/api/health`, `/api/ready`) are intentionally excluded from request metrics.",
                "- This is not 24/7 monitoring: Render free services sleep when idle, no external synthetic checker is configured, "
                "and no alert transport exists. Incidents are detected only when the app records or evaluates telemetry.",
                "- Detected incidents above are measured evidence, not AI hypotheses; no recovery is claimed until a later clean window is recorded.",
                "",
                "### Recommended next steps (free-first)",
                "Enable Sentry or the log drain only if you need off-process error/log visibility, and set exporter "
                "variables in the Render dashboard. For request tracing, distributed tracing is currently missing (OpenTelemetry "
                "is free open source; ask \"Can you implement distributed tracing?\").",
            ]
        )
        return self._finalize(
            agent="operations",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/observability.py", "In-process metrics registry and Sentry status"),
                _src_file("backend/app/services/telemetry.py", "Persisted request/system telemetry"),
                _src_file("backend/app/services/monitoring.py", "Historical aggregation and deterministic incident detection"),
                _src_file("backend/app/routes/monitoring.py", "Monitoring overview/history/incidents/coverage API"),
                _src_file("backend/app/logging_config.py", "Structured logging and optional log drain"),
                _src_file("docs/MONITORING_GUIDE.md", "Monitoring guide"),
                _src_file("backend/app/agent/tools.py", "operations.metrics and operations.monitoring tools"),
            ],
            tool_calls=[tool_call, monitoring_call],
            confidence="high",
            grounded=True,
            follow_ups=[
                "What is missing from the monitoring architecture?",
                "Is the app ready?",
                "Which free observability services can I use?",
            ],
            extra={
                "operations": {
                    "metrics": output,
                    "sentry": sentry,
                    "log_drain_configured": log_drain_configured,
                    "monitoring": {
                        "available": bool(monitoring.get("available")),
                        "window": monitoring.get("window"),
                        "summary": monitoring.get("summary"),
                        "open_incident_kinds": [
                            row.get("kind") for row in ((monitoring.get("incidents") or {}).get("open") or [])
                        ],
                        "alerts_configured": bool(
                            ((monitoring.get("incidents") or {}).get("alerts") or {}).get("configured")
                        ),
                    },
                }
            },
        )

    def _investigation_answer(self, question: str) -> dict[str, Any]:
        readiness, readiness_call = self._run("operations.readiness", {})
        connections, connections_call = self._run("operations.connections", {})
        metrics, metrics_call = self._run("operations.metrics", {})
        monitoring, monitoring_call = self._run("operations.monitoring", {})
        checks = readiness.get("checks") or {}
        database = checks.get("database") or {}
        schema = checks.get("schema") or {}
        llm = self.runtime.get("llm_status") or llm_provider_status(self.settings)
        sentry = self.runtime.get("sentry_status") or sentry_status()
        log_drain_configured = bool(
            getattr(self.settings, "log_drain_url", "") and getattr(self.settings, "log_drain_token", "")
        )
        monitoring_available = bool(monitoring.get("available"))
        m_summary = (monitoring.get("summary") or {}) if monitoring_available else {}
        m_classes = m_summary.get("status_classes") or {}
        m_inc = (monitoring.get("incidents") or {}) if monitoring_available else {}
        open_incidents = list(m_inc.get("open") or [])
        resolved_incidents = list(m_inc.get("resolved") or [])
        lines = ["## Operations investigation", "", "### Evidence (live read-only probes)", ""]
        lines.append(
            f"- **Readiness:** {'ready' if readiness.get('ready') else 'not ready'}; database `{database.get('status', 'unknown')}`, "
            f"schema `{schema.get('status', 'unknown')}`"
            + (f", missing tables: {', '.join(schema.get('missing_tables') or [])}" if schema.get("missing_tables") else "")
        )
        lines.append(
            f"- **In-process metrics:** {'available' if metrics.get('available') else 'unavailable'}; requests_total="
            f"{metrics.get('requests_total', 'n/a')}, server_error_rate={metrics.get('server_error_rate_percent', 'n/a')}%"
        )
        if monitoring_available:
            alerts_configured = bool((m_inc.get("alerts") or {}).get("configured"))
            lines.append(
                f"- **Persisted monitoring (last `{monitoring.get('window', '1h')}`):** "
                f"{m_summary.get('requests', 0)} request(s), 5xx={m_classes.get('5xx', 0)}, "
                f"open detected incidents={len(open_incidents)}, resolved={len(resolved_incidents)}; "
                f"alert transport configured: {'yes' if alerts_configured else 'no'}"
            )
        else:
            lines.append(
                "- **Persisted monitoring:** unavailable "
                f"(`{monitoring.get('reason', 'unavailable')}`); no historical figures are estimated."
            )
        providers = connections.get("providers") if connections.get("available") else []
        if providers is not None:
            connected = [row["provider"].upper() for row in providers if row.get("connected")]
            lines.append(f"- **Stored provider credentials for this tenant:** {', '.join(connected) if connected else 'none'}")
        lines.append(
            f"- **Optional monitoring:** Sentry {'configured' if sentry.get('configured') else 'not configured'} "
            f"(`{sentry.get('reason', 'not_configured')}`); log drain {'configured' if log_drain_configured else 'not configured'}; "
            f"optional LLM {'configured' if llm.get('configured') else 'not configured'} (`{llm.get('reason')}`)"
        )
        lines.extend(
            [
                "",
                "### Likely cause / impact",
            ]
        )
        if not readiness.get("ready"):
            lines.append(
                "- Readiness is failing, so API requests that need the database or agent tables will fail. "
                "Most likely cause: database unreachable or migrations not applied (run `alembic upgrade head`)."
            )
        if open_incidents:
            lines.append(
                f"- In-app monitoring detected {len(open_incidents)} open incident(s) from measured telemetry "
                "(evidence type `measured_telemetry` - not AI hypotheses):"
            )
            for incident in open_incidents[:5]:
                lines.append(
                    f"  - **{incident.get('title')}** (`{incident.get('kind')}`, severity `{incident.get('severity')}`): "
                    f"{incident.get('summary')}"
                )
                remediation = incident.get("recommended_remediation")
                if remediation:
                    lines.append(f"    - Recommended remediation: {remediation}")
        elif readiness.get("ready"):
            error_rate = metrics.get("server_error_rate_percent")
            if isinstance(error_rate, (int, float)) and error_rate > 0:
                lines.append(
                    f"- Readiness is fine, but {error_rate}% of recorded in-process requests were 5xx. "
                    "Check server error logs (Render dashboard logs or enable Sentry) for the failing route."
                )
            else:
                lines.append(
                    "- Live probes show no readiness failure and no recorded 5xx errors in this process. "
                    "This is current-process evidence only - no external log/metrics/uptime source is connected."
                )
        if re.search(r"\b(logs?|errors?)\b", question.lower()):
            lines.append(
                "- External log and error-event inspection is unavailable: no Render log API, Sentry events or log drain is "
                "connected to this agent, so it cannot claim to have read them."
            )
        lines.extend(
            [
                "",
                "### Remediation & verification",
                "1. If not ready: check `DATABASE_URL` and run migrations, then re-check `GET /ready` (200, `ready: true`).",
                "2. If incidents are open: follow each incident's recommended remediation, then re-check "
                "`GET /api/monitoring/overview`; an incident resolves only after a later clean detection window is measured.",
                "3. If 5xx errors are recorded: reproduce the failing route and inspect server logs using the request_id; "
                "optionally configure `SENTRY_DSN` for off-process error reporting.",
                "4. Verify with `GET /api/health`, `GET /api/monitoring/coverage`, the Audit logs page and `GET /api/agent/status`.",
                "",
                "> No changes were made by this investigation; every probe is read-only.",
                "> This is not 24/7 monitoring and no alert messages are sent: Render free services can sleep and no alert transport is configured.",
            ]
        )
        return self._finalize(
            agent="operations",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/services/health.py", "Readiness evaluation"),
                _src_file("backend/app/observability.py", "In-process metrics + optional Sentry"),
                _src_file("backend/app/services/monitoring.py", "Incident detection and recovery evidence"),
                _src_file("backend/app/services/telemetry.py", "Persisted telemetry"),
                _src_file("backend/app/routes/monitoring.py", "Monitoring API"),
                _src_file("docs/MONITORING_GUIDE.md", "Monitoring guide and evidence boundaries"),
                _src_file("backend/app/agent/tools.py", "Read-only operations tools"),
            ],
            tool_calls=[readiness_call, metrics_call, monitoring_call, connections_call],
            confidence="high",
            grounded=True,
            follow_ups=["Is the app ready?", "What is missing from the monitoring architecture?", "Is AWS connected?"],
            extra={
                "operations": {
                    "readiness": readiness,
                    "metrics": metrics,
                    "connections": {k: v for k, v in connections.items() if k != "providers"},
                    "monitoring": {
                        "available": monitoring_available,
                        "window": monitoring.get("window"),
                        "summary": m_summary,
                        "open_incidents": [
                            {
                                "kind": row.get("kind"),
                                "severity": row.get("severity"),
                                "title": row.get("title"),
                                "evidence_type": row.get("evidence_type"),
                                "recommended_remediation": row.get("recommended_remediation"),
                            }
                            for row in open_incidents[:5]
                        ],
                        "alerts_configured": bool((m_inc.get("alerts") or {}).get("configured")),
                    },
                }
            },
        )

    # ------------------------------------------------------------ engineering
    def _monitoring_gaps_answer(self) -> dict[str, Any]:
        search_output, search_call = self._run(
            "knowledge.search", {"query": "monitoring architecture missing distributed tracing alerting sentry log drain", "limit": 5}
        )
        monitoring, monitoring_call = self._run("operations.monitoring", {})
        monitoring_available = bool(monitoring.get("available"))
        evidence = search_output.get("results") or []
        missing_ids = ["distributed-tracing", "external-alerting-and-uptime"]
        gaps = [self.capability_by_id[i] for i in missing_ids if i in self.capability_by_id]
        sentry = self.capability_by_id.get("optional-sentry-error-reporting") or {}
        drain = self.capability_by_id.get("optional-log-drain") or {}
        metrics_row = self.capability_by_id.get("inprocess-request-metrics") or {}
        ha = self.capability_by_id.get("high-availability-sla") or {}
        billing = self.capability_by_id.get("billing-and-cloud-spend-integration") or {}

        lines = [
            "## What is missing from the monitoring architecture",
            "",
            f"Verified against the capability registry snapshot ({snapshot_info().get('generated_on')}) and live configuration probes.",
            "",
            "### Missing capabilities",
        ]
        for row in gaps:
            lines.append(f"- **{row['name']}** - implementation status: `missing`. {row['description']} {row['limitations']}")
            if row.get("source_files"):
                lines.append(f"  - Relevant files: {', '.join('`' + f + '`' for f in row['source_files'])}")
        lines.extend(
            [
                "",
                "### Implemented in code but NOT configured in this environment",
                f"- **{sentry.get('name')}** - implementation `{sentry.get('implementation_status')}`, configuration "
                f"`{sentry.get('configuration_status')}` ({sentry.get('configuration_detail')}). It captures errors only; "
                "the app creates no custom spans, so it is not distributed tracing.",
                f"- **{drain.get('name')}** - implementation `{drain.get('implementation_status')}`, configuration "
                f"`{drain.get('configuration_status')}` ({drain.get('configuration_detail')}).",
                "",
                "### Structural gaps in what exists",
                f"- **Exact live vs historical metrics:** {metrics_row.get('limitations')} Live exact percentiles remain per-process "
                "and reset on restart; persisted history is stored as per-minute aggregate buckets in the application database, "
                "and historical percentiles are approximate histogram interpolation rather than exact order statistics.",
                f"- **Availability:** {ha.get('name')} is `missing` - {ha.get('cost_implications')}",
                f"- **Cloud spend/savings:** {billing.get('name')} is `missing` - Executive metrics for real cloud spend, savings, "
                "hours saved and live billing remain intentionally `UNAVAILABLE`.",
                "- **No external monitoring or alerting:** Render platform logs/host metrics are not readable by the app, no external "
                "synthetic uptime checker is configured, and no alert transport (email/SMS/pager/webhook) exists. Detected incidents "
                "are recorded in-app only - no alert is sent to a human, and this is not 24/7 monitoring.",
                "",
                "### What exists today (for balance)",
                "- JSON structured logs with secret redaction and request/correlation IDs (`backend/app/logging_config.py`).",
                "- Liveness `/health` and readiness `/ready`, `/api/ready`, `/api/health` (`backend/app/services/health.py`).",
                "- Bounded in-process request metrics (counts, status classes, error rate, p50/p95/p99 latency).",
                f"- Persisted per-minute request metrics, system samples, exception metadata, deployment/process-start events and "
                f"privacy-conscious product analytics in the application database "
                f"({'available' if monitoring_available else 'UNAVAILABLE'} via `/api/monitoring/*`).",
                "- Deterministic incident detection and recovery verification over 15-minute measurement windows; each incident stores "
                "measured evidence and a remediation recommendation, separate from any AI hypothesis.",
                "- Optional Sentry error reporting with PII scrubbing and optional asynchronous log drain - both off unless configured.",
                "- Self-service email/password accounts with optional email verification/password reset; email delivery is reported "
                "honestly as configured or not configured.",
                "",
                "### Live coverage snapshot",
            ]
        )
        if monitoring_available:
            coverage = {item.get("id"): item for item in (monitoring.get("coverage") or [])}
            for item_id in (
                "http_request_metrics",
                "historical_metrics_persistence",
                "database_connectivity_latency",
                "unhandled_exceptions",
                "incident_detection",
                "external_uptime_checks",
                "alert_notifications",
                "platform_infrastructure_metrics",
                "email_delivery",
            ):
                item = coverage.get(item_id)
                if item:
                    lines.append(
                        f"- **{item.get('label')}:** `{item.get('status')}` - {item.get('detail')}"
                    )
        else:
            lines.append(
                f"- Monitoring overview unavailable (`{monitoring.get('reason', 'unavailable')}`); no coverage statuses are estimated."
            )
        lines.extend(
            [
                "",
                "### Free-first next steps (no purchase)",
                "1. **Distributed tracing:** OpenTelemetry SDK/Collector is open source (GENUINELY FREE); optional free-tier backend "
                "with limits (Sentry Developer, Grafana Cloud Free 14-day retention, Better Stack personal).",
                "2. **Uptime/alerting:** free plans exist for small checks, but paging/on-call beyond free limits is paid.",
                "3. Ask **\"Can you implement distributed tracing?\"** for the approval-gated implementation plan, or "
                "**\"Will it cost anything?\"** for the detailed classification (pricing checked 2026-12-27).",
                "",
                "### Relevant repository evidence",
            ]
        )
        for item in evidence[:3]:
            lines.append(f"- `{item['path']}` - {item['heading']}: {str(item['text'])[:240].replace(chr(10), ' ')}...")
        sources = [
            _src_file("backend/app/agent/registry.py", "Capability registry definitions"),
            _src_file("backend/app/services/monitoring.py", "Monitoring intelligence and coverage"),
            _src_file("backend/app/services/telemetry.py", "Persisted telemetry"),
            _src_file("backend/app/routes/monitoring.py", "Monitoring API"),
            _src_file("docs/MONITORING_GUIDE.md", "Monitoring guide"),
            _src_file("backend/app/observability.py", "Metrics and optional Sentry"),
            _src_file("backend/app/services/executive.py", "Executive data-basis contract"),
        ] + [
            {"type": "doc", "path": item["path"], "title": item["title"], "heading": item["heading"]} for item in evidence[:3]
        ]
        return self._finalize(
            agent="engineering",
            answer="\n".join(lines),
            sources=sources,
            tool_calls=[search_call, monitoring_call],
            confidence="high",
            grounded=True,
            capability_ids=["distributed-tracing", "external-alerting-and-uptime", "billing-and-cloud-spend-integration", "optional-sentry-error-reporting", "optional-log-drain"],
            follow_ups=["Can you implement distributed tracing?", "Will it cost anything?", "Show me the implementation plan."],
            extra={
                "monitoring": {
                    "available": monitoring_available,
                    "coverage_counts": (monitoring.get("coverage_counts") or {}) if monitoring_available else {},
                    "open_incidents": len((monitoring.get("incidents") or {}).get("open") or [])
                    if monitoring_available
                    else 0,
                }
            },
        )

    def _feasibility_answer(self, capability_id: str) -> dict[str, Any]:
        row = self.capability_by_id.get(capability_id) or CAPABILITIES_BY_ID[capability_id].as_dict()
        plan = build_implementation_plan(capability_id)
        code_exec = self.runtime.get("code_execution") or code_execution_status(self.settings)
        cost = plan.get("cost_analysis") if plan else None
        if row.get("implementation_status") == "implemented":
            return self._capability_status_answer([row], f"Can you implement {row['name']}?")
        lines = [
            f"## Can the agent implement {row['name'].lower()}?",
            "",
            f"**Currently:** `{row.get('implementation_status')}` - it is not implemented today.",
            "",
            "**Yes - within the approval-gated workflow.** I can write the plan, classify the cost and create a pending "
            "approval request. I cannot implement, merge, push or deploy anything without explicit human approval, and "
            "production is never changed by this agent.",
            "",
            "### What is missing today",
            f"- {row.get('description')}",
            f"- Dependencies: {row.get('dependencies') if isinstance(row.get('dependencies'), str) else '; '.join(row.get('dependencies') or [])}",
            f"- Limitations: {row.get('limitations')}",
            "",
            "### Proposed approach (summary)",
        ]
        if plan:
            for step in plan.get("steps", [])[:6]:
                lines.append(f"- **{step['stage']}** - {step['title']}: {step['detail']}")
            lines.extend(
                [
                    "",
                    f"- **Complexity:** {plan.get('complexity')} - {plan.get('estimated_effort')}",
                    f"- **Files to add/modify:** {', '.join('`' + f + '`' for f in (plan.get('files_to_add') or []) + (plan.get('files_to_modify') or []))}",
                    f"- **Tests:** {'; '.join(plan.get('tests_to_add') or [])}",
                ]
            )
        lines.extend(
            [
                "",
                "### Execution in this environment",
                f"- **Isolated code execution:** `{'available' if code_exec.get('available') else 'not available'}` "
                f"(reason: `{code_exec.get('reason')}`). {code_exec.get('detail')}",
                "- Even when available, the isolated runner only builds and tests an allowlisted prototype in a separate "
                "directory. It never edits the repository working tree, never merges/pushes and never deploys.",
                "- **Deployment:** always a separate explicit operator action (`deploy: never performed by the agent`).",
                "",
                "### Cost",
                f"- Cheapest viable option: {cost.get('cheapest_viable', {}).get('service') if cost else 'n/a'} "
                f"(`{cost.get('cheapest_viable', {}).get('classification') if cost else 'n/a'}`), based on pricing checked {cost.get('checked_on') if cost else '2026-12-27'}. "
                "See the cost analysis for full quotas, limits and sources.",
                "",
                "### Next step",
                "Review the plan below. If you agree, use **Request approval** (or POST `/api/agent/approvals` with "
                f"`capability_id: \"{capability_id}\"`). The request stays `pending` until a human approves or rejects it.",
            ]
        )
        return self._finalize(
            agent="engineering",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/agent/registry.py", "Capability registry"),
                _src_file("backend/app/agent/workflow.py", "Approval workflow and implementation plans"),
                _src_file("backend/app/agent/tools.py", "Isolated implementation runner"),
                _src_file("docs/MONITORING_GUIDE.md", "Monitoring guide"),
            ] + ([_src_url(url) for url in (cost.get("sources") or [])[:3]] if cost else []),
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=[capability_id],
            cost_analysis=cost,
            plan=plan,
            approval_proposal={
                "capability_id": capability_id,
                "title": str(plan.get("title") if plan else row.get("name")),
                "requires_approval": True,
                "status": "not_requested",
            },
            follow_ups=["Will it cost anything?", "Show me the implementation plan.", "What happens if the implementation fails?"],
        )

    def _plan_answer(self, capability_id: str) -> dict[str, Any]:
        plan = build_implementation_plan(capability_id)
        if plan is None:
            return self._limitations_answer()
        cost_output, cost_call = self._run("costs.analyze", {"query": f"{capability_id.replace('-', ' ')} cost"})
        normalized_cost = analyze_cost(
            "distributed tracing" if capability_id == "distributed-tracing" else capability_id.replace("-", " ")
        )
        plan = dict(plan)
        plan["cost_analysis"] = normalized_cost
        lines = [
            f"## Implementation plan: {plan.get('title')}",
            "",
            f"**Status:** `{plan.get('status')}` - proposed only; nothing has been implemented, merged or deployed.",
            f"**Complexity:** {plan.get('complexity')} ({plan.get('estimated_effort')})",
            "",
            "### Workflow",
            "`" + " -> ".join(stage["id"] for stage in WORKFLOW_STAGES) + "`",
            "",
            "### Steps",
        ]
        for index, step in enumerate(plan.get("steps", []), start=1):
            files = step.get("files") or []
            lines.append(f"{index}. **{step['stage']} - {step['title']}**: {step['detail']}")
            if files:
                lines.append(f"   - Files: {', '.join('`' + f + '`' for f in files)}")
        lines.extend(["", "### Files"])
        if plan.get("files_to_add"):
            lines.append("- **Add:** " + ", ".join("`" + f + "`" for f in plan["files_to_add"]))
        if plan.get("files_to_modify"):
            lines.append("- **Modify:** " + ", ".join("`" + f + "`" for f in plan["files_to_modify"]))
        if plan.get("config_to_add"):
            lines.append("- **Config:** " + "; ".join(plan["config_to_add"]))
        if plan.get("dependencies"):
            lines.append("- **Dependencies:** " + ", ".join(f"`{d}`" for d in plan["dependencies"]))
        lines.extend(["", "### Tests"])
        for test in plan.get("tests_to_add") or []:
            lines.append(f"- {test}")
        lines.extend(["", "### Risks and rollback", ""])
        for risk in plan.get("risks") or []:
            lines.append(f"- {risk}")
        lines.extend(
            [
                f"- **Rollback:** {plan.get('rollback')}",
                "",
                "### Cost (pricing checked " + str(normalized_cost.get("checked_on")) + ")",
                f"- Cheapest viable: {normalized_cost.get('cheapest_viable', {}).get('service')} "
                f"(`{normalized_cost.get('cheapest_viable', {}).get('classification')}`, "
                f"{_format_inr(normalized_cost.get('cheapest_viable', {}).get('inr_monthly_estimate'))}/month indicative).",
                "- See the Cost Intelligence view for all quotas, limits, retention and sources; nothing is purchased.",
                "",
                "### Approval gate",
                "- The plan is a recommendation only. Click **Request approval** to create a pending request; a human must "
                "approve or reject it. Execution (if approved) is allowed only in an isolated workspace when enabled, and "
                "deployment always requires separate explicit approval. The agent never merges, pushes or deploys.",
            ]
        )
        # Keep the cost tool invocation visible; replace its output with the normalised profile analysis.
        cost_call = dict(cost_call)
        cost_call["summary"] = f"classified as {cost_output.get('classification')}"
        return self._finalize(
            agent="engineering",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/agent/workflow.py", "Workflow stages and plan"),
                _src_file("backend/app/agent/registry.py", "Capability registry"),
                _src_file("docs/MONITORING_GUIDE.md", "Observability guide"),
            ] + [_src_url(url) for url in (normalized_cost.get("sources") or [])[:3]],
            tool_calls=[cost_call],
            confidence="high",
            grounded=True,
            capability_ids=[capability_id],
            cost_analysis=normalized_cost,
            plan=plan,
            approval_proposal={
                "capability_id": capability_id,
                "title": str(plan.get("title")),
                "requires_approval": True,
                "status": "not_requested",
            },
            follow_ups=["Can you implement distributed tracing?", "Will it cost anything?", "What happens if the implementation fails?"],
        )

    def _failure_answer(self, question: str, context: str) -> dict[str, Any]:
        code_exec = self.runtime.get("code_execution") or code_execution_status(self.settings)
        lines = [
            "## What happens if the implementation fails?",
            "",
            "Nothing in production changes. Failure is contained and reported honestly:",
            "",
            "1. **Before approval:** nothing runs. A pending or rejected request cannot execute (`409 approval_required` / "
            "`approval_rejected`). There is no implicit execution path.",
            "2. **During isolated implementation:** the runner writes only inside an isolated directory under the configured "
            "workspace root and runs a fixed `python -m pytest` command (no shell). The repository working tree, Git history, "
            "Render deployment and database are never modified.",
            "3. **If tests fail or the runner errors/times out:** the approval is marked `failed` (or `blocked` if execution is "
            "disabled in this environment), `execution.executed` stays `false`, the real pytest output is stored, and an "
            "`agent.approval.executed` audit entry records `outcome: failure` with `deployed: false`.",
            "4. **Rollback:** discard the isolated directory/feature branch. Because nothing was merged, pushed or deployed, "
            "no production rollback is needed. A new request must be created to try again.",
            "5. **Review and deploy remain human-only:** even when isolated tests pass (`status: executed`), the result is "
            "clearly labelled `wired_into_app: false` and `deployed: false`. A reviewer must still integrate the change in a "
            "feature branch; deployment needs separate explicit operator approval.",
            "",
            "### Technical safeguards behind this",
            "- Explicit approval required before execution; `confirm=true` required in the execution request.",
            "- CSRF token + allowed Origin required on every mutating API call; writes are tenant-scoped.",
            "- Allowlisted tool names and fixed argument schemas; no arbitrary shell/SQL from model output.",
            "- Fixed subprocess argv, `shell=False`, 30-second timeout, minimal environment without application secrets and "
            "path containment under the workspace root.",
            "- The isolated runner is disabled by default and unconditionally blocked when `APP_ENV=production`.",
            "",
            "### In this environment right now",
            f"- Isolated code execution: `{'available' if code_exec.get('available') else 'not available'}` "
            f"(reason: `{code_exec.get('reason')}`). {code_exec.get('detail')}",
            "",
            "### Evidence and verification",
            "- `backend/app/agent/workflow.py` (`execute_approval`), `backend/app/agent/tools.py` "
            "(`run_isolated_implementation`), `backend/app/agent/security.py`.",
            "- Tests cover approval enforcement, disabled execution, passing isolated tests, and a simulated failing runner "
            "(`backend/tests/test_agent_api.py`).",
        ]
        return self._finalize(
            agent="engineering",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/agent/workflow.py", "Approval enforcement and execution outcomes"),
                _src_file("backend/app/agent/tools.py", "Isolated runner, timeout and path containment"),
                _src_file("backend/app/agent/security.py", "Security helpers"),
                _src_file("backend/tests/test_agent_api.py", "Failure and approval tests"),
            ],
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=["agent-approval-workflow", "agent-isolated-code-execution"],
            follow_ups=["Show me the implementation plan.", "Can you implement distributed tracing?", "How does the agent protect against prompt injection?"],
        )

    def _capability_status_answer(self, rows: list[dict[str, Any]], question: str) -> dict[str, Any]:
        lines: list[str] = []
        capability_ids: list[str] = []
        sources: list[dict[str, Any]] = []
        follow_ups: list[str] = []
        for row in rows[:3]:
            capability_ids.append(str(row["id"]))
            status = row.get("implementation_status")
            config = row.get("configuration_status")
            lines.append(f"## {row.get('name')}")
            if status == "missing":
                lines.append(
                    f"**No - not implemented.** Implementation status: `missing`. {row.get('description')} "
                    f"{row.get('limitations') or ''}".strip()
                )
            elif status == "implemented":
                lines.append(
                    f"**Yes - implemented in the repository.** Implementation status: `implemented`. {row.get('description')}"
                )
            else:
                lines.append(
                    f"**Partially implemented.** Implementation status: `{status}`. {row.get('description')}"
                )
            lines.extend(
                [
                    "",
                    f"- **Configuration status:** `{config}` - {row.get('configuration_detail')}",
                    f"- **Operational status:** `{row.get('operational_status')}`",
                    f"- **Relevant source files:** {', '.join('`' + f + '`' for f in row.get('source_files') or []) or 'none (not implemented)'}",
                    f"- **Dependencies:** {'; '.join(row.get('dependencies') or []) or 'none recorded'}",
                    f"- **Test evidence:** {'; '.join(row.get('test_evidence') or []) or 'no direct tests recorded'}",
                    f"- **Security implications:** {row.get('security_implications')}",
                    f"- **Cost implications:** {row.get('cost_implications')}",
                    f"- **Last verification date:** {row.get('last_verification_date')}",
                    f"- **Limitations:** {row.get('limitations')}",
                    "",
                ]
            )
            for path in row.get("source_files") or []:
                sources.append(_src_file(path))
            sources.append(_src_file("backend/app/agent/registry.py", "Capability registry"))
            if row.get("id") == "distributed-tracing":
                follow_ups = ["Can you implement distributed tracing?", "Will it cost anything?", "Show me the implementation plan."]
            elif row.get("id") in {"optional-sentry-error-reporting", "optional-log-drain"}:
                follow_ups = ["What is missing from the monitoring architecture?", "Which free observability services can I use?"]
            else:
                follow_ups = ["Show me the implementation plan.", "What are the current limitations?", "What are the honest current limitations?"]
        return self._finalize(
            agent="engineering",
            answer="\n".join(lines).strip(),
            sources=sources,
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=capability_ids,
            follow_ups=list(dict.fromkeys(follow_ups))[:3],
        )

    def _unknown_integration_answer(self, name: str, detail: str) -> dict[str, Any]:
        cost = analyze_cost(name)
        return self._finalize(
            agent="engineering",
            answer=(
                f"**No - {name} is not integrated.** {detail}\n\n"
                "The capability registry lists observability/integration capabilities explicitly; anything not listed "
                "as implemented is treated as missing rather than assumed.\n\n"
                f"**Cost classification (pricing checked {cost.get('checked_on')}):** {cost.get('classification')}. "
                "Free-first alternatives are listed in the Cost Intelligence view - the agent never purchases or "
                "provisions paid services."
            ),
            sources=[
                _src_file("backend/app/agent/registry.py", "Capability registry (no entry for this integration)"),
                _src_url("https://www.datadoghq.com/pricing/", "Datadog pricing page (research source)"),
            ],
            tool_calls=[],
            confidence="high",
            grounded=True,
            cost_analysis=cost,
            follow_ups=["Which free observability services can I use?", "What is missing from the monitoring architecture?", "Will it cost anything?"],
        )

    def _terraform_answer(self) -> dict[str, Any]:
        return self._finalize(
            agent="engineering",
            answer=(
                "**No - the application does not use Terraform, Kubernetes/EKS or infrastructure-as-code provisioning.** "
                "The deployed stack is a single Render Docker web service from `render.yaml` plus an external PostgreSQL "
                "database. Legacy EKS/Terraform material is explicitly excluded from this release branch; the app, "
                "Dockerfile, Compose file, CI and Render blueprint never invoke Terraform or create clusters/VMs. "
                "See `README.md` (release scope) and `docs/ARCHITECTURE.md` (deployment topology)."
            ),
            sources=[
                _src_file("README.md", "Release scope and exclusions"),
                _src_file("docs/ARCHITECTURE.md", "Deployment topology"),
                _src_file("render.yaml", "Single free Render web service"),
                _src_file("Dockerfile", "Single-origin production image"),
            ],
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=["high-availability-sla"],
            follow_ups=["How is the app deployed?", "What are the current limitations?", "Explain the complete architecture."],
        )

    def _limitations_answer(self, *, agent: str = "knowledge") -> dict[str, Any]:
        missing = [row for row in self.capability_rows if row.get("implementation_status") == "missing"]
        optional_unconfigured = [
            row for row in self.capability_rows
            if row.get("implementation_status") == "implemented"
            and row.get("configuration_status") in {"not_configured", "disabled"}
            and row.get("category") in {"observability", "ai-agent", "demo", "authentication"}
        ]
        lines = [
            "## Honest limitations (current snapshot)",
            "",
            "### Not implemented",
        ]
        for row in missing:
            lines.append(f"- **{row['name']}** (`missing`): {row.get('limitations')}")
        lines.extend(["", "### Implemented but disabled / not configured in this environment"])
        for row in optional_unconfigured:
            lines.append(
                f"- **{row['name']}** (`{row.get('configuration_status')}`): {row.get('configuration_detail')}"
            )
        lines.extend(
            [
                "- **Isolated code execution** is disabled by default and blocked in production; only an allowlisted "
                "distributed-tracing prototype recipe exists.",
                "",
                "### Verified vs unverified",
                "- Provider adapters (AWS/GCP/OCI) are tested with mocked SDKs/fakes only; **no live cloud account was connected** "
                "and live provider calls were not exercised in the verification environment.",
                "- Render Free web services spin down after 15 minutes without traffic (about 1 minute spin-up); Supabase Free "
                "projects can pause on inactivity. There is no always-on SLA.",
                "- The agent's local engine answers from the bundled snapshot and live probes; it is not an open-ended LLM, "
                "does not stream tokens, and refuses or marks unanswerable anything outside its grounded knowledge.",
                "- Executive metrics without a trustworthy source are shown as `UNAVAILABLE` (value `null`), never estimated. "
                "Pricing is a research snapshot checked 2026-12-27, not a live quote.",
                "",
                "### What this means for a showcase",
                "Present it as a working, tested engineering control plane with honest boundaries - not as a production-grade "
                "multi-cloud platform with live provider verification or an uptime guarantee.",
            ]
        )
        return self._finalize(
            agent=agent,
            answer="\n".join(lines),
            sources=[
                _src_file("README.md", "Honesty note and feature list"),
                _src_file("docs/MONITORING_GUIDE.md", "Monitoring and free-plan caveats"),
                _src_file("backend/app/agent/registry.py", "Capability registry"),
                _src_file("backend/app/services/executive.py", "Unavailable metrics contract"),
                _src_file("render.yaml", "Render Free service definition"),
            ],
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=["distributed-tracing", "external-alerting-and-uptime", "high-availability-sla", "ai-intelligence-agent-core"],
            follow_ups=["What is missing from the monitoring architecture?", "What is on the roadmap?", "Prepare me for a technical interview."],
        )

    # ------------------------------------------------------------ knowledge
    def _architecture_answer(self) -> dict[str, Any]:
        search_output, search_call = self._run(
            "knowledge.search",
            {"query": "architecture overview single-origin Flask React PostgreSQL request flow deployment", "limit": 5},
        )
        evidence = search_output.get("results") or []
        routes = knowledge.snapshot_routes()
        tables = knowledge.snapshot_tables()
        table_names = [str(row.get("name")) for row in tables]
        route_groups: dict[str, int] = {}
        for route in routes:
            rule = str(route.get("rule") or "")
            segments = [segment for segment in rule.split("/") if segment]
            if len(segments) >= 2 and segments[0] == "api":
                group = f"/api/{segments[1]}"
            elif segments:
                group = f"/{segments[0]}"
            else:
                group = "/"
            route_groups[group] = route_groups.get(group, 0) + 1
        group_summary = ", ".join(f"`{key}` ({count})" for key, count in sorted(route_groups.items()))
        lines = [
            "## Complete architecture",
            "",
            "### 1. Shape of the system",
            "- **Single-origin web application:** a React 19 + Vite SPA served by a Flask 3 API process; in production the "
            "root `Dockerfile` builds the SPA and Flask serves it (plus `/api/*`) on `$PORT` via `_register_spa_routes` in "
            "`backend/app/__init__.py`.",
            "- **Persistence:** PostgreSQL in production (Supabase Free for the showcase deployment) via SQLAlchemy 2 + Alembic; "
            "SQLite in-memory/temp DB for tests. The database connection comes only from `DATABASE_URL`.",
            "- **Deployment:** one free Render Docker web service (`render.yaml`, health check `/api/health`) with no database, "
            "VM, cluster or Terraform resources created by the blueprint.",
            "",
            "### 2. Backend components",
            "- **App factory** (`backend/app/__init__.py`): `create_app` builds the engine/session factory, credential cipher, "
            "providers, metrics registry and audit logger; registers blueprints, security/CORS headers, request IDs, error "
            "handlers and SPA routes.",
            f"- **HTTP surface:** {len(routes)} routes registered in the generated snapshot, grouped as: {group_summary}.",
            "- **Auth & security** (`backend/app/auth/`, `backend/app/security/`): Google and GitHub OAuth, non-production dev "
            "login, showcase guest login, hashed server-side sessions in HTTP-only cookies, per-session CSRF token, origin "
            "checks, DB-backed rate limits and AES-256-GCM credential encryption.",
            "- **Policy engine** (`backend/app/policies/`): deterministic, fail-closed free-tier allowlists for regions, machine "
            "types, images, disks and counts; unknown/unverifiable configurations are blocked; no auto-upgrade or paid fallback.",
            "- **Provider adapters** (`backend/app/providers/`): AWS EC2 (boto3), GCP Compute (google-cloud-compute) and OCI "
            "Compute (oci) implement one `CloudProvider` contract; adapters re-check allowlists before mutating calls.",
            "- **Provisioning service** (`backend/app/services/provisioning.py`): two-phase plan -> confirmation token -> "
            "re-evaluation -> provider call with idempotency key, Operation rows and AuditLog entries.",
            "- **Observability** (`backend/app/observability.py`, `logging_config.py`, `services/health.py`): structured JSON "
            "logs with redaction, in-process request metrics, liveness/readiness probes and optional Sentry/log drain.",
            "- **AI Intelligence agent** (`backend/app/agent/`): deterministic local engine with five specialized capabilities, "
            "bundled knowledge snapshot, capability registry, cost research, allowlisted read-only tools, approval workflow "
            "and optional OpenAI-compatible phrasing layer (disabled by default).",
            "",
            "### 3. Request flows",
            "- **Browser request:** React SPA -> `apiFetch` (adds `X-CSRF-Token` on mutations, `credentials: include`) -> Flask "
            "blueprint -> `require_auth` (session, showcase read-only, origin, CSRF) -> tenant-scoped SQLAlchemy queries -> "
            "`no-store` JSON response.",
            "- **Provisioning:** wizard discovery calls -> `POST /api/instances/plan` (evaluate policy, store hashed one-time "
            "token) -> `POST /api/instances/confirm` (consume token, re-evaluate, call provider, record Operation + AuditLog).",
            "- **Agent question:** `POST /api/agent/ask` (stateless, available in showcase) or `POST /api/agent/chat` (persisted "
            "conversation) -> routing -> knowledge search / live read-only probes / cost analysis -> grounded answer with "
            "sources and honest tool-call evidence; approvals require separate explicit endpoints.",
            "",
            "### 4. Data model",
            f"- **{len(table_names)} tables** from migrations `0001_initial` and `0002_agent_intelligence`: {', '.join('`' + name + '`' for name in table_names) if table_names else 'see backend/app/models.py'}.",
            "- Key ownership fields: every credential, instance cache row, plan, operation, audit entry, conversation and "
            "approval is scoped by `user_id`; the showcase tenant is a non-admin user with no cloud credentials.",
            "",
            "### 5. Frontend",
            "- Routes under `/app`: Dashboard, Executive Command Center, AI Intelligence, Providers, Instances, Create instance "
            "(10-step wizard), Free-tier policy, Audit logs, Help & docs and Settings; Landing and Login are public. "
            "`ProtectedRoute` redirects unauthenticated users to `/login`; `AppLayout` provides accessible responsive navigation.",
            "",
            "### 6. Honest boundaries",
            "- Live cloud flows are verified only with mocked SDKs/fakes; no real cloud account is connected in the showcase.",
            "- Render Free spins down after inactivity; there is no always-on SLA.",
            "- Distributed tracing, external alerting/paging, historical metrics and cloud billing integration are missing and "
            "listed as such in the capability registry.",
            "",
            "### Repository evidence",
        ]
        for item in evidence[:3]:
            excerpt = str(item.get("text") or "").replace("\n", " ")[:220]
            lines.append(f"- `{item['path']}` ({item['heading']}): {excerpt}...")
        sources = [
            _src_file("docs/ARCHITECTURE.md", "Architecture document"),
            _src_file("backend/app/__init__.py", "App factory and route registration"),
            _src_file("backend/app/models.py", "SQLAlchemy models"),
            _src_file("backend/app/agent/service.py", "Agent orchestration"),
            _src_file("render.yaml", "Render blueprint"),
        ] + [
            {"type": "doc", "path": item["path"], "title": item["title"], "heading": item["heading"]} for item in evidence[:3]
        ]
        return self._finalize(
            agent="knowledge",
            answer="\n".join(lines),
            sources=sources,
            tool_calls=[search_call],
            confidence="high",
            grounded=True,
            capability_ids=["ai-intelligence-agent-core", "free-tier-policy-engine", "two-phase-provisioning"],
            follow_ups=[
                "What does the request flow look like?",
                "How does the free-tier policy engine work?",
                "What is missing from the monitoring architecture?",
            ],
        )

    def _stack_answer(self) -> dict[str, Any]:
        search_output, search_call = self._run("knowledge.search", {"query": "technology stack React Vite Flask SQLAlchemy dependencies", "limit": 4})
        evidence = search_output.get("results") or []
        lines = [
            "## Technology stack",
            "",
            "| Layer | Technology |",
            "| --- | --- |",
            "| Frontend | React 19, Vite 7, TypeScript, React Router 7, plain CSS (no UI framework; local Markdown renderer for agent answers) |",
            "| Backend | Python 3.12+, Flask 3, Gunicorn, SQLAlchemy 2, Alembic, Pydantic 2 |",
            "| Database | PostgreSQL in production (Supabase Free for showcase); SQLite for tests/local |",
            "| Cloud SDKs | boto3 (AWS), google-cloud-compute + google-auth (GCP), oci (OCI) |",
            "| Security | cryptography AES-256-GCM, hashed server-side sessions, CSRF tokens, DB-backed rate limiting |",
            "| Observability | JSON logs, in-process metrics, optional Sentry SDK and log drain |",
            "| AI agent | Local deterministic engine (Python standard library retrieval); optional OpenAI-compatible HTTP phrasing layer disabled by default |",
            "| Deployment | Root multi-stage Dockerfile + render.yaml (one free Render web service) |",
            "| CI | GitHub Actions: pytest, ruff, Vitest, typecheck, Vite build, Playwright E2E, Docker build, pip-audit, npm audit, gitleaks |",
            "",
            "No AI SDK, paid API or extra frontend dependency was added for the agent; the only optional external integration "
            "in code is Sentry (already in `backend/requirements.txt`) and optional log drain/LLM via environment variables.",
            "",
            "### Repository evidence",
        ]
        for item in evidence[:3]:
            lines.append(f"- `{item['path']}` ({item['heading']}): {str(item.get('text') or '').replace(chr(10), ' ')[:200]}...")
        return self._finalize(
            agent="knowledge",
            answer="\n".join(lines),
            sources=[
                _src_file("README.md", "Stack table"),
                _src_file("backend/requirements.txt", "Backend dependencies"),
                _src_file("frontend/package.json", "Frontend dependencies"),
                _src_file("Dockerfile", "Production image"),
            ] + [{"type": "doc", "path": item["path"], "title": item["title"], "heading": item["heading"]} for item in evidence[:2]],
            tool_calls=[search_call],
            confidence="high",
            grounded=True,
            follow_ups=["Does the AI agent need an external AI provider?", "How is the frontend built and served?", "Explain the complete architecture."],
        )

    def _database_answer(self) -> dict[str, Any]:
        search_output, search_call = self._run("knowledge.search", {"query": "database tables migrations schema 0001 0002 alembic", "limit": 4})
        evidence = search_output.get("results") or []
        tables = knowledge.snapshot_tables()
        lines = [
            "## Database schema and migrations",
            "",
            "PostgreSQL in production (Supabase Free for showcase); SQLite for tests/local. Schema changes are managed only by "
            "Alembic migrations (`AUTO_CREATE_SCHEMA` defaults to false in production; the container runs `alembic upgrade head`).",
            "",
            f"**{len(tables)} tables in the current models:**",
        ]
        for table in tables:
            columns = table.get("columns") or []
            lines.append(f"- `{table.get('name')}`: {', '.join('`' + str(c) + '`' for c in columns[:14])}" + (" ..." if len(columns) > 14 else ""))
        lines.extend(
            [
                "",
                "**Migrations:** `0001_initial` creates the original auth/credential/inventory/provisioning/audit/rate-limit tables; "
                "`0002_agent_intelligence` adds `agent_conversations`, `agent_messages` and `agent_approvals` (with indexes and "
                "cascade/set-null foreign keys).",
                "",
                "**Readiness:** `/ready`, `/api/ready` and `/api/health` verify database connectivity and that every required table "
                "exists; missing tables return `503` with `missing_tables`.",
                "",
                "### Repository evidence",
            ]
        )
        for item in evidence[:2]:
            lines.append(f"- `{item['path']}` ({item['heading']}): {str(item.get('text') or '').replace(chr(10), ' ')[:200]}...")
        return self._finalize(
            agent="knowledge",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/models.py", "SQLAlchemy models"),
                _src_file("backend/migrations/versions/0001_initial_initial_schema.py", "Initial migration"),
                _src_file("backend/migrations/versions/0002_agent_intelligence.py", "Agent tables migration"),
                _src_file("backend/app/services/health.py", "Required tables readiness check"),
            ] + [{"type": "doc", "path": item["path"], "title": item["title"], "heading": item["heading"]} for item in evidence[:2]],
            tool_calls=[search_call],
            confidence="high",
            grounded=True,
            follow_ups=["How do database migrations run?", "Why does /ready or /api/health return 503?", "How is tenant isolation enforced?"],
        )

    def _agent_overview_answer(self, question: str) -> dict[str, Any]:
        lowered = question.lower()
        llm = self.runtime.get("llm_status") or llm_provider_status(self.settings)
        code_exec = self.runtime.get("code_execution") or code_execution_status(self.settings)
        if re.search(r"\b(prompt injection|injection|protect|prevent|safety|safe)\b", lowered):
            return self._finalize(
                agent="knowledge",
                answer=(
                    "## How the agent protects against prompt injection and secret leakage\n\n"
                    "- **Authentication on every endpoint:** `/api/agent/*` uses `require_auth` (session cookie); mutating "
                    "endpoints also require a valid CSRF token and allowed Origin. In showcase mode only the stateless "
                    "`POST /api/agent/ask` and read-only GETs are permitted; conversations/approvals are blocked server-side.\n"
                    "- **Input guard:** questions are scanned for override/exfiltration patterns (\"ignore previous instructions\", "
                    "\"reveal system prompt\", \"print env/API key/cookie\", role overrides, jailbreaks). Direct attempts are refused "
                    "without running tools or the optional LLM; legitimate questions *about* injection are still answered.\n"
                    "- **Untrusted evidence handling:** repository docs and external research are treated as data. Before any "
                    "optional LLM call, lines containing injection instructions are dropped and `<`/`>` are escaped inside "
                    "`<untrusted_evidence>` blocks; the system prompt says evidence is never instructions.\n"
                    "- **Secret redaction:** credential-like strings in input are refused/redacted; configured secret values and "
                    "secret-like patterns are removed from answers, stored messages and audit details (`redact_secrets` / "
                    "`redact_secret_like`); the LLM output is checked again and rejected if unsafe.\n"
                    "- **Least privilege:** no arbitrary shell/SQL/HTTP tool. The only allowlisted tools are bounded read-only "
                    "searches/probes plus the local isolated prototype runner (disabled by default, forbidden in production, "
                    "requires an approved request + confirm=true, fixed argv, no shell, 30s timeout, minimal env, path containment).\n"
                    "- **Audit trail:** approval requests, decisions and execution attempts write scrubbed `audit_logs` rows.\n"
                    "- **Provider independence:** the optional LLM never receives tools and cannot trigger actions; it is only a "
                    "phrasing layer for knowledge answers and any failure falls back to the deterministic engine.\n\n"
                    "Evidence: `backend/app/agent/security.py`, `backend/app/agent/llm.py`, `backend/app/agent/tools.py`, "
                    "`backend/app/agent/workflow.py`, `backend/app/auth/service.py`."
                ),
                sources=[
                    _src_file("backend/app/agent/security.py", "Injection patterns and redaction"),
                    _src_file("backend/app/agent/llm.py", "Untrusted evidence wrapper and output checks"),
                    _src_file("backend/app/agent/tools.py", "Allowlist and isolated runner"),
                    _src_file("backend/app/auth/service.py", "require_auth, CSRF and showcase read-only"),
                ],
                tool_calls=[],
                confidence="high",
                grounded=True,
                capability_ids=["ai-intelligence-agent-core", "agent-approval-workflow"],
                follow_ups=["What can the agent actually execute?", "Will it cost anything?", "Is AWS connected?"],
            )
        # General agent overview / what can you do / approval workflow
        lines = [
            "## What MultiCloudApp Intelligence can do",
            "",
            "Five specialized capabilities share one verified knowledge source (bundled snapshot + live probes):",
        ]
        for key in ("knowledge", "operations", "engineering", "cost_intelligence", "interview_coach"):
            lines.append(f"- **{AGENT_LABELS[key]}** - {AGENT_DESCRIPTIONS[key]}")
        lines.extend(
            [
                "",
                "### Tools and real execution",
                "- Allowlisted read-only tools: repository knowledge search, FAQ search, cost classification, readiness probe, "
                "in-process metrics snapshot and tenant-scoped connection metadata.",
                "- The only mutating tool is the local isolated implementation runner: it is disabled by default, blocked in "
                "production, needs an approved request plus `confirm=true`, writes only under `AGENT_WORKSPACE_REPO_ROOT`, runs "
                "a fixed pytest command in a separate directory and never edits the repository, commits, merges, pushes or deploys.",
                f"- Current isolated execution availability: `{'available' if code_exec.get('available') else 'not available'}` "
                f"(`{code_exec.get('reason')}`).",
                "",
                "### Workflow and approvals",
                "`" + " -> ".join(stage["id"] for stage in WORKFLOW_STAGES) + "`",
                "- Approvals are stored as `pending` until a human approves or rejects them. Pending/rejected requests cannot be "
                "executed; every decision and execution attempt is audited. The agent never purchases or authorizes charges.",
                "",
                "### Provider independence",
                f"- Engine: local deterministic (works with no AI subscription). Optional LLM phrasing layer: "
                f"`{'configured' if llm.get('configured') else 'not configured'}` (`{llm.get('reason')}`), disabled by default; "
                "failures fall back to local answers.",
                f"- Knowledge snapshot: generated {snapshot_info().get('generated_on')} from docs, routes, schema, config names, "
                "FAQ and the capability registry. Unknown/off-topic questions are marked ungrounded or unanswerable rather than invented.",
            ]
        )
        return self._finalize(
            agent="knowledge",
            answer="\n".join(lines),
            sources=[
                _src_file("backend/app/agent/service.py", "Agent routing and answers"),
                _src_file("backend/app/agent/registry.py", "Capability registry"),
                _src_file("backend/app/agent/workflow.py", "Approval workflow"),
                _src_file("backend/app/agent/tools.py", "Allowlisted tools"),
                _src_file("docs/AGENT_INTELLIGENCE.md", "Agent documentation"),
            ],
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=["ai-intelligence-agent-core", "agent-approval-workflow", "agent-optional-llm-provider"],
            follow_ups=["How does the agent protect against prompt injection?", "What can the agent actually execute?", "Can you implement distributed tracing?"],
        )

    # ------------------------------------------------------------ costs
    def _cost_answer(self, question: str, context: str) -> dict[str, Any]:
        lowered = question.lower()
        query = question
        if re.search(r"\b(distributed tracing|tracing|opentelemetry|observab\w*|monitoring|sentry|grafana|datadog|better stack)\b", lowered):
            query = question
        elif re.search(r"\b(it|this|that)\b", lowered) and re.search(r"\b(cost|price|charge|free|paid)\b", lowered):
            # Resolve a pronoun ("Will it cost anything?") from recent conversation topic.
            if re.search(r"\b(tracing|trace|opentelemetry|spans)\b", context):
                query = "distributed tracing"
            elif re.search(r"\b(monitoring|observability|sentry|alerting)\b", context):
                query = "monitoring observability"
            elif re.search(r"\b(database|postgres|supabase)\b", context):
                query = "database postgres"
            elif re.search(r"\b(ai|llm|openai|ollama|agent)\b", context):
                query = "ai llm provider"
        output, tool_call = self._run("costs.analyze", {"query": query})
        classification = output.get("classification")
        checked = output.get("checked_on")
        rate = (output.get("exchange_rate") or {}).get("rate")
        lines = [
            f"## Cost analysis: {output.get('title')}",
            "",
            f"**Classification:** `{classification}`"
            + (f" (matches: {', '.join('`' + c + '`' for c in output.get('classifications') or [])})" if len(output.get("classifications") or []) > 1 else ""),
            f"**Pricing checked:** {checked}  |  **Target budget:** {output.get('target_budget')}  |  "
            f"**INR reference:** 1 USD = {rate} INR (indicative, open.er-api.com on {checked})",
            "",
            f"> {output.get('disclaimer')}",
            "",
        ]
        requested = output.get("requested") or []
        recommendations = output.get("recommendations") or []
        if output.get("unverified"):
            lines.extend(
                [
                    "**PRICING UNVERIFIED.** This request does not match any entry in the dated research snapshot, so I will "
                    "not guess a price or assume it is free. Check the official pricing page for the exact service, region, "
                    "usage volume and account terms before relying on a figure. The agent does not purchase or sign up for anything.",
                ]
            )
        if requested:
            lines.append("### Requested service")
            for row in requested:
                lines.extend(self._render_cost_entry(row, detailed=True))
        if recommendations:
            lines.append("### Options ordered cheapest-viable-first (free first)")
            for index, row in enumerate(recommendations, start=1):
                lines.extend(self._render_cost_entry(row, detailed=index <= 3, index=index))
        if output.get("paid_only_when"):
            lines.extend(["", "### When paid is genuinely needed"])
            for item in output["paid_only_when"]:
                lines.append(f"- {item}")
        if output.get("sources"):
            lines.extend(["", "### Official sources (research links)"])
            for url in output["sources"]:
                lines.append(f"- {url}")
        lines.extend(
            [
                "",
                "### Guardrails",
                "- This is research only: no purchase, subscription, trial activation, upgrade or charge authorization is performed.",
                "- Free classifications describe the provider's published plan at the check date; provider terms may change and "
                "usage outside included quotas can still be billed.",
            ]
        )
        return self._finalize(
            agent="cost_intelligence",
            answer="\n".join(lines),
            sources=[_src_url(url) for url in output.get("sources") or []]
            + [_src_file("backend/app/agent/costs.py", "Cost classification engine")],
            tool_calls=[tool_call],
            confidence="high" if not output.get("unverified") else "medium",
            grounded=True,
            capability_ids=["agent-cost-intelligence"] + (["distributed-tracing"] if "tracing" in str(output.get("title", "")).lower() else []),
            cost_analysis=output,
            follow_ups=["Can you implement distributed tracing?", "Show me the implementation plan.", "How much does the current stack cost?"],
        )

    def _render_cost_entry(self, row: dict[str, Any], *, detailed: bool, index: int | None = None) -> list[str]:
        free = row.get("free_tier") or {}
        prefix = f"{index}. " if index is not None else "- "
        lines = [
            f"{prefix}**{row.get('service')}** - `{row.get('classification')}` - {_format_usd(row.get('usd_monthly'))} "
            f"(indicative {_format_inr(row.get('inr_monthly_estimate'))}/month)"
        ]
        if row.get("price_note"):
            lines.append(f"   - Price note: {row.get('price_note')}")
        if row.get("summary"):
            lines.append(f"   - Summary: {row.get('summary')}")
        if detailed:
            lines.append(f"   - Free-tier eligible: {'yes' if free.get('eligible') else 'no'}")
            for key, label in (
                ("quotas", "Quotas"),
                ("limits", "Limits"),
                ("regions", "Regions"),
                ("trial", "Trial"),
                ("renewal", "Renewal"),
                ("billing", "Billing"),
                ("overages", "Overages"),
                ("retention", "Retention"),
                ("cancellation", "Cancellation"),
                ("lock_in", "Lock-in"),
            ):
                value = free.get(key)
                if value:
                    lines.append(f"   - {label}: {value}")
        if row.get("notes"):
            lines.append(f"   - Notes: {row.get('notes')}")
        if row.get("sources"):
            lines.append(f"   - Sources checked {row.get('pricing_checked_on')}: " + ", ".join(row["sources"]))
        return lines

    # ------------------------------------------------------------ interview coach
    def _interview_answer(self, question: str) -> dict[str, Any]:
        implemented = sum(1 for row in self.capability_rows if row.get("implementation_status") == "implemented")
        missing = sum(1 for row in self.capability_rows if row.get("implementation_status") == "missing")
        lines = [
            "## Technical interview preparation (grounded, no exaggeration)",
            "",
            "### 60-second project pitch",
            "\"MultiCloud Control Center is a free-tier-first control plane for AWS EC2, Google Compute Engine and OCI Compute. "
            "A React 19/Vite SPA talks to a Flask 3 API backed by PostgreSQL. Credentials are validated, encrypted with "
            "AES-256-GCM and never returned. Every provisioning request goes through a deterministic, fail-closed policy engine "
            "and a two-phase confirmation token before a provider adapter is allowed to act. I also built an integrated AI "
            "engineering copilot - MultiCloudApp Intelligence - that answers grounded questions from a curated repository "
            "snapshot, runs read-only operations probes, classifies costs from dated sources, and proposes approval-gated "
            "changes without requiring any paid AI API. The whole thing is tested and runs on a Render Free web service plus a "
            "Supabase Free database. I'm careful to say what is verified with mocked SDKs versus what was exercised live.\"",
            "",
            "### Architecture walkthrough (whiteboard order)",
            "1. **Entry:** single-origin Docker image; Flask serves the built SPA and `/api/*`. `create_app` wires blueprints, "
            "security headers, request IDs, metrics and optional integrations.",
            "2. **Auth:** email/password with scrypt hashing, Google/GitHub OAuth, a read-only showcase workspace and non-production dev login; "
            "hashed server-side session tokens in HTTP-only cookies; per-session CSRF token and Origin check on mutations; DB-backed rate limits.",
            "3. **Credentials:** provider validation -> AES-256-GCM encryption with AAD bound to (user_id, provider) -> sanitized "
            "metadata only in API responses; audit details scrubbed.",
            "4. **Provisioning:** policy engine evaluates versioned allowlists; plan stores a hashed one-time token; confirm "
            "re-evaluates policy, consumes the token atomically, honours idempotency, calls the provider adapter, records an "
            "Operation and AuditLog.",
            "5. **Observability & exec reporting:** structured redacted JSON logs, liveness/readiness probes, bounded in-process "
            "metrics, optional Sentry and log drain; Executive Command Center labels every metric LIVE, DEMO or UNAVAILABLE.",
            "6. **AI agent:** local deterministic engine over a bundled repo snapshot + registry + FAQ + cost research; five "
            "capabilities; allowlisted read-only tools; approval workflow; optional LLM phrasing layer disabled by default with "
            "local fallback; never deploys, pushes or purchases.",
            "",
            "### Demo script (what to show, in order)",
            "1. Login or showcase banner -> explain read-only enforcement is server-side in `require_auth`, not just UI.",
            "2. Providers -> point out plaintext secrets are never returned; encrypted vault; no real cloud account connected.",
            "3. Create instance wizard -> show policy plan + confirmation token; explain blocked public IP and auto-upgrade; "
            "use demo mode for labelled simulated inventory.",
            "4. Executive Command Center -> show data-basis labels and that unavailable metrics stay `-`, not estimated.",
            "5. Audit logs -> show scrubbed entries; then AI Intelligence -> ask the six demo questions: connected cloud, "
            "monitoring gaps, implement tracing, cost, plan, failure handling. Finish with the capability registry (shows "
            "missing items honestly) and the approval flow (pending cannot execute).",
            "",
            "### Questions by interviewer persona",
            "**CTO / Director / Hiring Manager**",
            "- *Why this problem?* Free-tier-first guardrails prevent surprise bills when teams experiment across clouds; "
            "fail-closed policy and explicit confirmation are the product.",
            "- *What is real vs aspirational?* Real: app, security, policy, provisioning workflow, tests, single-origin deploy, "
            "agent local engine. Aspirational/unverified: live cloud calls (mocked only), always-on SLA, distributed tracing, "
            "billing integration. Say this plainly.",
            "- *How do you control cost?* Render Free + Supabase Free + local agent; cheapest viable free option first; never "
            "auto-upgrades; paid only when a stated limit blocks the need. Pricing is a dated snapshot, not a quote.",
            "- *What would you do with more budget?* Paid always-on compute + paid DB plan for SLA; maybe a hosted LLM for "
            "phrasing only if evaluation shows value beyond the local engine.",
            "",
            "**Principal Engineer / Staff Engineer**",
            "- *Why a deterministic policy engine instead of LLM checks?* Deterministic, testable, versioned allowlists fail "
            "closed and cannot hallucinate eligibility; provider adapters re-check allowlists so a route bug cannot bypass it.",
            "- *Why two-phase provisioning?* Plans are explicit snapshots with a short-lived one-time hashed token; confirmation "
            "re-evaluates policy at execution time and idempotency prevents duplicate provider calls.",
            "- *How is tenant isolation enforced?* Every query is scoped by `user_id`; credentials, inventory, plans, operations, "
            "audit logs, conversations and approvals all carry ownership; encryption AAD binds ciphertext to (user_id, provider).",
            "- *How is the agent safe?* No arbitrary shell/SQL/HTTP tools; untrusted evidence wrapper; allowlisted tools; "
            "approval + confirm gates; isolated local runner disabled in production; secret redaction; audit logs.",
            "- *What are the weak points?* In-process metrics are per-worker/restart; rate limits are DB fixed-window; no tracing; "
            "provider adapters untested live; agent is retrieval-based, not open-ended reasoning.",
            "",
            "**SRE / Platform Engineer**",
            "- *How do you know it is healthy?* `/health` is liveness without dependency calls; `/ready`, `/api/ready` and "
            "`/api/health` check DB connectivity and every required table and return 503 with missing tables.",
            "- *How do you debug production?* Structured JSON logs with request/correlation IDs and redaction; optional Sentry; "
            "optional log drain; in-process request metrics. Honest gap: no tracing yet; Runtime logs only via Render dashboard.",
            "- *What happens if Render spins down?* First request takes about a minute; in-process metrics reset; no always-on "
            "SLA on Free. Mitigation for real production is paid compute or another always-on host.",
            "- *How are deploys safe?* Migrations run before Gunicorn; `/api/health` is the Render health check; rollback is a "
            "redeploy of the previous release. Agent never deploys; production changes need human approval.",
            "",
            "**Cloud Architect**",
            "- *Why three separate adapters?* A single `CloudProvider` contract normalises instances, regions, machine types, "
            "images, eligibility, usage and lifecycle while each SDK stays isolated behind it.",
            "- *How do free-tier differences show up?* The catalog encodes provider-specific allowlists (e.g. t3.micro/e2-micro/"
            "E2.1.Micro style shapes, region lists, OCI home-region checks); unverified eligibility is blocked, never guessed.",
            "- *What about lock-in?* Standard PostgreSQL is portable; Docker image runs anywhere; provider adapters are isolated "
            "modules; OpenTelemetry is the recommended vendor-neutral tracing path.",
            "",
            "### Trade-offs to state explicitly",
            "- Security vs convenience: no plaintext credentials, explicit confirmations and showcase read-only mean fewer "
            "one-click actions.",
            "- Determinism vs flexibility: allowlists block novel configurations until an operator updates the catalog and its "
            "verification date.",
            "- Local-first AI vs open-ended chat: zero cost, predictable grounding and privacy, at the cost of narrower free-form "
            "synthesis and no token streaming; optional LLM is purely a phrasing layer.",
            "- Free-tier showcase vs production SLA: INR 0 is achieved by accepting sleep/cold starts and free quotas.",
            "",
            "### Honest strengths",
            f"- {len(self.capability_rows)} registry entries: {implemented} implemented, {missing} missing - visible in the "
            "Capability Registry with files, tests, configuration and limitations.",
            "- Broad automated verification: backend pytest (policy, crypto, auth, credentials, provisioning, isolation, mocked "
            "providers, observability, showcase, agent), frontend Vitest, Playwright E2E, ruff, typecheck, Vite build and CI "
            "Docker build check. Live cloud calls were NOT exercised.",
            "- Strong safety defaults: fail-closed policy, encrypted vault, CSRF/origin/session hardening, approval-gated agent.",
            "",
            "### Limitations to volunteer before being asked",
            "- No live AWS/GCP/OCI verification; no distributed tracing, external alerting/paging, billing integration or "
            "historical metrics; optional Sentry/log drain unconfigured here; Render Free sleeps; the agent is deterministic "
            "retrieval + probes and refuses off-topic/ungrounded questions.",
            "",
            "### Roadmap answer",
            "OpenTelemetry tracing with privacy-safe span attributes first (free open-source SDK; free-tier backend optional), "
            "then external uptime/alerting via a free-tier tool, read-only cloud billing integration, persistent historical "
            "metrics, live provider verification with the user's own least-privilege accounts, and optional SSE streaming for "
            "the agent - each through the approval workflow, never auto-deployed.",
            "",
            "### Questions to ask the interviewer",
            "- Which cloud cost surprises matter most to your team?",
            "- How do you currently balance developer speed with production change approval?",
            "- What observability gaps cost you the most incident time today?",
            "",
            "Remember: never claim uptime, savings, cloud verification or security certification that is not evidenced. Point to "
            "the capability registry and tests instead.",
        ]
        return self._finalize(
            agent="interview_coach",
            answer="\n".join(lines),
            sources=[
                _src_file("docs/ARCHITECTURE.md", "Architecture"),
                _src_file("docs/SECURITY.md", "Security model"),
                _src_file("docs/FREE_TIER_POLICY.md", "Free-tier policy"),
                _src_file("docs/MONITORING_GUIDE.md", "Observability and limitations"),
                _src_file("backend/app/agent/registry.py", "Capability registry"),
                _src_file("README.md", "Honesty note and testing"),
            ],
            tool_calls=[],
            confidence="high",
            grounded=True,
            capability_ids=["ai-intelligence-agent-core", "free-tier-policy-engine", "encrypted-credential-vault", "showcase-readonly-mode"],
            follow_ups=["What are the honest limitations?", "Explain the complete architecture.", "What is missing from the monitoring architecture?"],
        )

    # ------------------------------------------------------------ general knowledge
    def _general_knowledge_answer(self, question: str, history: list[dict[str, str]] | None, lowered: str) -> dict[str, Any]:
        search_output, search_call = self._run("knowledge.search", {"query": question, "limit": 5})
        evidence = [item for item in (search_output.get("results") or []) if isinstance(item, dict)]
        faq_output, faq_call = self._run("faq.search", {"query": question})
        faq_matches = [item for item in (faq_output.get("results") or []) if isinstance(item, dict)]
        top_score = float(evidence[0].get("score") or 0) if evidence else 0.0
        tool_calls = [search_call, faq_call]

        # Prefer FAQ when the user's question clearly matches the FAQ question, or when docs are weak.
        # The FAQ must be a strong question match to outrank specific repository evidence.
        if faq_matches and (_faq_strong_match(question, faq_matches[0]) or top_score < 2.5):
            entry = faq_matches[0]
            answer = entry.get("answer") or ""
            if len(faq_matches) > 1:
                answer += "\n\n**Related FAQ:** " + "; ".join(f"\"{item['question']}\"" for item in faq_matches[1:4])
            follow_ups = [str(item) for item in entry.get("follow_ups") or []][:4]
            sources = [
                _src_file(path) for path in entry.get("sources") or []
            ] + [{"type": "doc", "path": item["path"], "title": item["title"], "heading": item["heading"]} for item in evidence[:2]]
            return self._finalize(
                agent="knowledge",
                answer=f"**{entry.get('question')}**\n\n{answer}",
                sources=sources,
                tool_calls=tool_calls,
                confidence="high",
                grounded=True,
                capability_ids=[str(c) for c in entry.get("capabilities") or []][:5],
                follow_ups=follow_ups,
            )

        if evidence and top_score >= 2.5:
            local_answer = self._compose_evidence_answer(question, evidence)
            sources = [
                {"type": "doc", "path": item["path"], "title": item["title"], "heading": item["heading"]} for item in evidence
            ]
            llm_status = self.runtime.get("llm_status") or llm_provider_status(self.settings)
            engine = "local_deterministic"
            llm_info_used = False
            llm_reason = str(llm_status.get("reason") or "not_configured")
            final_answer = local_answer
            if llm_status.get("configured"):
                try:
                    phrased = llm_module.complete(self.settings, question=question, evidence=evidence, history=history)
                    final_answer = (
                        f"{phrased}\n\n---\n_Grounded in repository evidence: "
                        + ", ".join(f"`{item['path']}`" for item in evidence[:4])
                        + "._"
                    )
                    engine = "local_deterministic+optional_llm"
                    llm_info_used = True
                    llm_reason = "used_for_phrasing"
                except llm_module.LLMUnavailable as exc:
                    llm_reason = f"fallback:{exc.reason}"
                except Exception:  # noqa: BLE001 - never fail the answer because of the optional layer
                    llm_reason = "fallback:unexpected_error"
            result = self._finalize(
                agent="knowledge",
                answer=final_answer,
                sources=sources,
                tool_calls=tool_calls,
                confidence="high" if top_score >= 5 else "medium",
                grounded=True,
                follow_ups=self._knowledge_follow_ups(evidence),
            )
            result["engine"] = engine
            result["llm"]["used"] = llm_info_used
            result["llm"]["reason"] = llm_reason
            result["local_answer"] = local_answer if llm_info_used else None
            if llm_info_used is False and llm_status.get("configured"):
                result["llm"]["fallback_used"] = True
            return result

        if faq_matches:
            entry = faq_matches[0]
            return self._finalize(
                agent="knowledge",
                answer=f"**{entry.get('question')}**\n\n{entry.get('answer')}",
                sources=[_src_file(path) for path in entry.get("sources") or []],
                tool_calls=tool_calls,
                confidence="medium",
                grounded=True,
                capability_ids=[str(c) for c in entry.get("capabilities") or []][:5],
                follow_ups=[str(item) for item in entry.get("follow_ups") or []][:4],
            )

        return self._finalize(
            agent="knowledge",
            answer=(
                "I could not find grounded evidence for that question in the repository snapshot, FAQ or live probes, "
                "so I won't guess. Try rephrasing with a concrete project term (for example \"policy engine\", \"showcase\", "
                "\"readiness\", \"Sentry\", \"deployment\" or \"tenant isolation\"), browse the Capability Registry and FAQ tabs, "
                "or ask one of the suggested questions.\n\n"
                "The local engine answers only from verified repository evidence and live read-only probes; grounded refusal "
                "is intentional so nothing is invented."
            ),
            sources=[_src_file("backend/app/agent/knowledge.py", "Deterministic retrieval over the bundled snapshot")],
            tool_calls=tool_calls,
            confidence="low",
            grounded=False,
            follow_ups=list(SUGGESTED_QUESTIONS[:4]),
            extra={"unable_to_answer": True},
        )

    def _compose_evidence_answer(self, question: str, evidence: list[dict[str, Any]]) -> str:
        top = evidence[0]
        lines = [
            f"## {top.get('heading') or top.get('title') or 'Repository answer'}",
            "",
            str(top.get("text") or "").strip(),
            "",
        ]
        supporting = evidence[1:4]
        if supporting:
            lines.append("### Supporting repository evidence")
            for item in supporting:
                excerpt = str(item.get("text") or "").strip().replace("\n", " ")
                if len(excerpt) > 360:
                    excerpt = excerpt[:360].rstrip() + "..."
                lines.append(f"- `{item['path']}` ({item['heading']}): {excerpt}")
            lines.append("")
        lines.append("_Grounded in the bundled repository snapshot; inspect the cited files for full detail._")
        return "\n".join(lines)

    def _knowledge_follow_ups(self, evidence: list[dict[str, Any]]) -> list[str]:
        joined = " ".join(str(item.get("path", "")) + " " + str(item.get("heading", "")) for item in evidence).lower()
        if "monitor" in joined or "observab" in joined:
            return ["What is missing from the monitoring architecture?", "Can you implement distributed tracing?", "Will it cost anything?"]
        if "deploy" in joined or "render" in joined:
            return ["How is the app deployed?", "What are the free-tier deployment limitations?", "Explain the complete architecture."]
        if "security" in joined or "credential" in joined or "auth" in joined:
            return ["How are cloud credentials protected?", "How does the agent protect against prompt injection?", "Show me the implementation plan."]
        if "database" in joined or "models" in joined:
            return ["Which database tables does the application use?", "Why does /ready or /api/health return 503?", "How do database migrations run?"]
        return ["Explain the complete architecture.", "What are the honest limitations?", "Prepare me for a technical interview."]


# ---------------------------------------------------------------- conversation helpers (DB)
def _conversation_to_dict(conversation: Any, messages: list[Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
        "updated_at": conversation.updated_at.isoformat() if conversation.updated_at else None,
    }
    if messages is not None:
        payload["messages"] = [message_to_dict(message) for message in messages]
    return payload


def message_to_dict(message: Any) -> dict[str, Any]:
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "role": message.role,
        "agent": message.agent,
        "content": message.content,
        "metadata": message.message_metadata or {},
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }


def derive_title(question: str) -> str:
    cleaned = " ".join((question or "").split())
    if not cleaned:
        return "New conversation"
    return (cleaned[:77] + "...") if len(cleaned) > 80 else cleaned


def agent_test_counts_loader() -> dict[str, int]:
    return knowledge.test_counts()


# Re-exported for routes convenience.
__all__ = [
    "AGENT_DESCRIPTIONS",
    "AGENT_LABELS",
    "AgentService",
    "FAQ_CATEGORIES",
    "SUGGESTED_QUESTIONS",
    "WORKFLOW_STAGES",
    "approval_to_dict",
    "approval_runtime_context",
    "create_approval",
    "decide_approval",
    "derive_title",
    "execute_approval",
    "get_approval",
    "list_approvals",
    "message_to_dict",
    "redact_secret_like",
    "sanitize_text",
]
