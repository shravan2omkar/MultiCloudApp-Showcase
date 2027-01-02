"""HTTP API for MultiCloudApp Intelligence (the integrated AI engineering agent).

Endpoints (all require an authenticated session; CSRF + Origin on mutations):

- ``GET  /api/agent/status``                      agent, engine, workflow and snapshot status
- ``GET  /api/agent/capabilities``                live capability registry / matrix
- ``GET  /api/agent/faq``                         searchable FAQ knowledge centre
- ``GET  /api/agent/costs``                       dated cost classification and INR estimates
- ``POST /api/agent/ask``                         stateless grounded answer (allowed in showcase)
- ``GET  /api/agent/conversations``               tenant-scoped persisted conversations
- ``POST /api/agent/conversations``               create a conversation
- ``GET  /api/agent/conversations/<id>``          conversation with messages
- ``DELETE /api/agent/conversations/<id>``        delete a conversation
- ``GET  /api/agent/conversations/<id>/export``   Markdown export
- ``POST /api/agent/chat``                        persisted conversation turn
- ``GET  /api/agent/approvals``                   tenant-scoped approval requests
- ``POST /api/agent/approvals``                   create a pending approval request
- ``GET  /api/agent/approvals/<id>``              read one approval request
- ``POST /api/agent/approvals/<id>/decision``     explicit human approve/reject
- ``POST /api/agent/approvals/<id>/execute``      run an approved allowlisted isolated prototype

The agent never merges, pushes, deploys or purchases. In showcase mode the auth
layer blocks everything except stateless ``/api/agent/ask`` and read-only GETs.
"""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, current_app, g, request
from sqlalchemy import delete, func, select

from ..auth.service import ip_rate_limit, json_no_store, require_auth, user_rate_limit
from ..errors import AppError, NotFoundError, ValidationError
from ..models import AgentConversation, AgentMessage, utcnow
from ..observability import sentry_status
from ..security.ratelimit import client_ip
from ..services.audit import record_audit
from .security import contains_secret_like, redact_secret_like, redact_secrets, sanitize_text
from .service import AGENT_LABELS, AgentService, derive_title, message_to_dict
from .workflow import (
    approval_to_dict,
    create_approval,
    decide_approval,
    execute_approval,
    get_approval,
    list_approvals,
)

agent_bp = Blueprint("agent", __name__, url_prefix="/api/agent")

_PERSISTED_METADATA_KEYS = (
    "agent",
    "agent_label",
    "confidence",
    "grounded",
    "engine",
    "llm",
    "sources",
    "tool_calls",
    "capability_ids",
    "follow_ups",
    "suggested_actions",
    "blocked_reasons",
    "cost_analysis",
    "plan",
    "approval_proposal",
    "disclaimer",
    "unable_to_answer",
    "snapshot",
)

_MAX_QUESTION_CHARS = 2000
_MAX_ASK_HISTORY = 10
_MAX_PERSISTED_HISTORY = 10


# ---------------------------------------------------------------- helpers
def _json_body() -> dict[str, Any]:
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.", code="invalid_body")
    return payload


def _service(*, require_enabled: bool = True) -> AgentService:
    settings = current_app.extensions["settings"]
    if require_enabled and not bool(getattr(settings, "agent_enabled", True)):
        raise AppError(
            "The AI Intelligence agent is disabled on this server (AGENT_ENABLED=false).",
            code="agent_disabled",
            status_code=503,
        )
    runtime = {
        "engine": current_app.extensions.get("engine"),
        "metrics": current_app.extensions.get("metrics"),
        "telemetry": current_app.extensions.get("telemetry"),
        "db": g.db,
        "user": g.user,
        "sentry_status": sentry_status(),
    }
    return AgentService(settings=settings, runtime=runtime)


def _normalise_question(body: dict[str, Any]) -> str:
    raw = body.get("message")
    if raw is None:
        raw = body.get("question")
    if not isinstance(raw, str):
        raise ValidationError("A string 'message' (or 'question') is required.", code="empty_question")
    if len(raw) > _MAX_QUESTION_CHARS:
        raise ValidationError(
            f"Questions are limited to {_MAX_QUESTION_CHARS} characters.", code="question_too_long"
        )
    if not raw.strip():
        raise ValidationError("Please enter a question.", code="empty_question")
    return raw


def _agent_hint(body: dict[str, Any]) -> str | None:
    raw = body.get("agent_hint")
    if raw is None or raw == "" or raw == "auto":
        return None
    if not isinstance(raw, str):
        raise ValidationError("'agent_hint' must be a string agent id.", code="invalid_agent")
    hint = raw.strip().lower()
    if hint not in AGENT_LABELS:
        raise ValidationError(
            "Unknown agent_hint. Use 'auto' or one of the five registered agents.",
            code="invalid_agent",
            details={"allowed_agents": sorted(AGENT_LABELS)},
        )
    return hint


def _clean_history(value: Any, settings: Any, *, limit: int) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError("'history' must be a list of {role, content} objects.", code="invalid_history")
    cleaned: list[dict[str, str]] = []
    for item in value[-limit:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        text = sanitize_text(redact_secret_like(content, settings), limit=_MAX_QUESTION_CHARS)
        if text:
            cleaned.append({"role": role, "content": text})
    return cleaned


def _question_storage_text(raw: str, result: dict[str, Any], settings: Any) -> str:
    if result.get("redacted_input"):
        return "[message containing credential-like text was redacted and not stored]"
    return sanitize_text(redact_secret_like(raw, settings), limit=_MAX_QUESTION_CHARS) or "(empty)"


def _answer_metadata(result: dict[str, Any], settings: Any) -> dict[str, Any]:
    """Select the durable answer evidence, scrubbed of any configured secrets."""

    metadata = {key: result[key] for key in _PERSISTED_METADATA_KEYS if key in result}
    if not metadata:
        return {}
    try:
        serialised = redact_secrets(json.dumps(metadata, default=str), settings)
        cleaned = json.loads(serialised)
    except (TypeError, ValueError):
        return {}
    return cleaned if isinstance(cleaned, dict) else {}


def _conversation_dict(row: AgentConversation, *, message_count: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": row.id,
        "title": row.title,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if message_count is not None:
        payload["message_count"] = message_count
    return payload


def _owned_conversation(conversation_id: str) -> AgentConversation:
    row = g.db.scalar(
        select(AgentConversation).where(
            AgentConversation.id == conversation_id, AgentConversation.user_id == g.user.id
        )
    )
    if row is None:
        raise NotFoundError("Conversation not found.")
    return row


def _conversation_messages(conversation_id: str) -> list[AgentMessage]:
    return list(
        g.db.scalars(
            select(AgentMessage)
            .where(AgentMessage.conversation_id == conversation_id)
            .order_by(AgentMessage.created_at.asc(), AgentMessage.id.asc())
        ).all()
    )


def _export_markdown(conversation: AgentConversation, messages: list[AgentMessage]) -> str:
    lines = [
        f"# {conversation.title}",
        "",
        f"_Exported from MultiCloudApp Intelligence on {utcnow().isoformat()}_",
        "",
        "> Answers are grounded in the bundled repository snapshot and live read-only probes, "
        "or phrased by an optional LLM layer when configured. This export is conversation history, "
        "not proof of any deployment, purchase or external action.",
        "",
    ]
    for message in messages:
        stamp = message.created_at.isoformat() if message.created_at else ""
        if message.role == "user":
            lines.extend([f"## You · {stamp}", "", message.content, ""])
            continue
        metadata = message.message_metadata or {}
        label = metadata.get("agent_label") or "MultiCloudApp Intelligence"
        lines.extend([f"## {label} · {stamp}", ""])
        lines.extend([message.content, ""])
        sources = metadata.get("sources") or []
        if sources:
            lines.append("**Sources**")
            for source in sources[:10]:
                if isinstance(source, dict):
                    path = source.get("path") or source.get("url")
                    heading = source.get("heading")
                    if path:
                        lines.append(f"- `{path}`" + (f" ({heading})" if heading else ""))
            lines.append("")
        tool_calls = metadata.get("tool_calls") or []
        if tool_calls:
            lines.append("**Tool calls**")
            for call in tool_calls:
                if isinstance(call, dict):
                    lines.append(
                        f"- `{call.get('tool')}` — status `{call.get('status')}`, "
                        f"executed `{str(bool(call.get('executed'))).lower()}`: {call.get('summary')}"
                    )
            lines.append("")
    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------- status / registry / FAQ / costs
@agent_bp.get("/status")
@require_auth
def agent_status():
    service = _service(require_enabled=False)
    payload = service.status()
    if not payload.get("enabled"):
        payload["disabled_note"] = "AGENT_ENABLED=false; chat and other agent endpoints return 503 agent_disabled."
    return json_no_store(payload)


@agent_bp.get("/capabilities")
@require_auth
def agent_capabilities():
    return json_no_store(_service().capabilities())


@agent_bp.get("/faq")
@require_auth
def agent_faq():
    service = _service()
    query = (request.args.get("q") or request.args.get("query") or "").strip()[:300]
    category = (request.args.get("category") or "").strip()
    allowed = service.status()["faq_categories"]
    if category and category not in allowed:
        raise ValidationError(
            "Unknown FAQ category.",
            code="invalid_category",
            details={"allowed_categories": allowed},
        )
    return json_no_store(service.faq(query, category or None))


@agent_bp.get("/costs")
@require_auth
def agent_costs():
    service = _service()
    query = (request.args.get("q") or request.args.get("query") or "").strip()[:300]
    analysis = service.cost_analysis(query)
    analysis["snapshot"] = service.status().get("knowledge_snapshot")
    return json_no_store(analysis)


# ---------------------------------------------------------------- stateless ask
@agent_bp.post("/ask")
@require_auth
def agent_ask():
    settings = current_app.extensions["settings"]
    # Stateless: no conversation/message/approval rows and no audit writes. Rate limit per IP.
    ip_rate_limit("agent_ask", limit=60, window_seconds=60)
    service = _service()
    body = _json_body()
    raw_question = _normalise_question(body)
    history = _clean_history(body.get("history"), settings, limit=_MAX_ASK_HISTORY)
    result = service.answer(raw_question, history=history, agent_hint=_agent_hint(body))
    return json_no_store({"answer": result, "stateless": True})


# ---------------------------------------------------------------- conversations
@agent_bp.get("/conversations")
@require_auth
def list_conversations():
    _service()
    rows = list(
        g.db.scalars(
            select(AgentConversation)
            .where(AgentConversation.user_id == g.user.id)
            .order_by(AgentConversation.updated_at.desc())
            .limit(50)
        ).all()
    )
    items: list[dict[str, Any]] = []
    for row in rows:
        count = g.db.scalar(
            select(func.count()).select_from(AgentMessage).where(AgentMessage.conversation_id == row.id)
        )
        payload = _conversation_dict(row, message_count=int(count or 0))
        last = g.db.scalar(
            select(AgentMessage)
            .where(AgentMessage.conversation_id == row.id)
            .order_by(AgentMessage.created_at.desc())
            .limit(1)
        )
        if last is not None:
            preview = " ".join((last.content or "").split())
            payload["last_message_preview"] = (preview[:117] + "...") if len(preview) > 120 else preview
        items.append(payload)
    return json_no_store({"items": items, "total": len(items)})


@agent_bp.post("/conversations")
@require_auth
def create_conversation():
    settings = current_app.extensions["settings"]
    _service()
    user_rate_limit("agent_conversation", limit=30, window_seconds=3600)
    body = _json_body()
    raw_title = body.get("title")
    title = "New conversation"
    if raw_title is not None:
        if not isinstance(raw_title, str):
            raise ValidationError("'title' must be a string.", code="invalid_title")
        cleaned = sanitize_text(redact_secret_like(raw_title, settings), limit=160)
        if cleaned:
            title = cleaned
    now = utcnow()
    row = AgentConversation(user_id=g.user.id, title=title, created_at=now, updated_at=now)
    g.db.add(row)
    g.db.flush()
    return json_no_store({"conversation": _conversation_dict(row, message_count=0)}, 201)


@agent_bp.get("/conversations/<conversation_id>")
@require_auth
def get_conversation(conversation_id: str):
    _service()
    row = _owned_conversation(conversation_id)
    messages = _conversation_messages(row.id)
    return json_no_store(
        {
            "conversation": _conversation_dict(row, message_count=len(messages)),
            "messages": [message_to_dict(message) for message in messages],
        }
    )


@agent_bp.delete("/conversations/<conversation_id>")
@require_auth
def delete_conversation(conversation_id: str):
    _service()
    user_rate_limit("agent_conversation_delete", limit=60, window_seconds=3600)
    row = _owned_conversation(conversation_id)
    g.db.execute(delete(AgentMessage).where(AgentMessage.conversation_id == row.id))
    g.db.delete(row)
    record_audit(
        g.db,
        action="agent.conversation.deleted",
        outcome="success",
        user=g.user,
        resource_type="agent_conversation",
        resource_id=row.id,
        message="Agent conversation and its messages were deleted by the owner.",
        details={},
        ip_address=client_ip(request),
    )
    return json_no_store({"deleted": True, "id": row.id})


@agent_bp.get("/conversations/<conversation_id>/export")
@require_auth
def export_conversation(conversation_id: str):
    _service()
    row = _owned_conversation(conversation_id)
    messages = _conversation_messages(row.id)
    return json_no_store(
        {
            "conversation": _conversation_dict(row, message_count=len(messages)),
            "filename": f"intelligence-conversation-{row.id}.md",
            "content_type": "text/markdown; charset=utf-8",
            "markdown": _export_markdown(row, messages),
        }
    )


# ---------------------------------------------------------------- persisted chat
@agent_bp.post("/chat")
@require_auth
def agent_chat():
    settings = current_app.extensions["settings"]
    user_rate_limit("agent_chat", limit=40, window_seconds=60)
    service = _service()
    body = _json_body()
    raw_question = _normalise_question(body)
    conversation_id = body.get("conversation_id")
    if conversation_id is not None and not isinstance(conversation_id, str):
        raise ValidationError("'conversation_id' must be a string.", code="invalid_conversation")
    now = utcnow()
    created = False
    if conversation_id:
        conversation = _owned_conversation(conversation_id)
    else:
        first_title = derive_title(raw_question if not contains_secret_like(raw_question, settings) else "Question")
        conversation = AgentConversation(
            user_id=g.user.id, title=first_title or "New conversation", created_at=now, updated_at=now
        )
        g.db.add(conversation)
        g.db.flush()
        created = True

    previous = _conversation_messages(conversation.id)
    history = [
        {"role": message.role, "content": message.content}
        for message in previous[-_MAX_PERSISTED_HISTORY:]
        if message.role in {"user", "assistant"}
    ]

    result = service.answer(raw_question, history=history, agent_hint=_agent_hint(body))

    user_content = _question_storage_text(raw_question, result, settings)
    user_row = AgentMessage(
        conversation_id=conversation.id,
        role="user",
        agent=None,
        content=user_content,
        message_metadata={},
        created_at=utcnow(),
    )
    assistant_row = AgentMessage(
        conversation_id=conversation.id,
        role="assistant",
        agent=str(result.get("agent") or "knowledge")[:40],
        content=str(result.get("answer") or ""),
        message_metadata=_answer_metadata(result, settings),
        created_at=utcnow(),
    )
    g.db.add(user_row)
    g.db.add(assistant_row)
    if not previous:
        conversation.title = derive_title(user_content) or conversation.title
    conversation.updated_at = utcnow()
    g.db.flush()
    return json_no_store(
        {
            "answer": result,
            "conversation": _conversation_dict(conversation, message_count=len(previous) + 2),
            "user_message": message_to_dict(user_row),
            "assistant_message": message_to_dict(assistant_row),
            "created_conversation": created,
        }
    )


# ---------------------------------------------------------------- approvals
@agent_bp.get("/approvals")
@require_auth
def agent_approvals():
    _service()
    limit_raw = request.args.get("limit")
    limit = 50
    if limit_raw:
        try:
            limit = max(1, min(int(limit_raw), 100))
        except ValueError:
            limit = 50
    rows = list_approvals(g.db, user=g.user, limit=limit)
    return json_no_store({"items": [approval_to_dict(row) for row in rows], "total": len(rows)})


@agent_bp.post("/approvals")
@require_auth
def agent_create_approval():
    _service()
    user_rate_limit("agent_approval_create", limit=20, window_seconds=3600)
    body = _json_body()
    capability_id = body.get("capability_id")
    if not isinstance(capability_id, str) or not capability_id.strip():
        raise ValidationError("'capability_id' is required.", code="capability_required")
    title = body.get("title")
    if title is not None and not isinstance(title, str):
        raise ValidationError("'title' must be a string.", code="invalid_title")
    conversation_id = body.get("conversation_id")
    if conversation_id is not None and not isinstance(conversation_id, str):
        raise ValidationError("'conversation_id' must be a string.", code="invalid_conversation")
    row = create_approval(
        g.db,
        user=g.user,
        settings=current_app.extensions["settings"],
        capability_id=capability_id.strip()[:80],
        title=title,
        conversation_id=conversation_id or None,
        ip_address=client_ip(request),
    )
    g.db.flush()
    return json_no_store({"approval": approval_to_dict(row)}, 201)


@agent_bp.get("/approvals/<approval_id>")
@require_auth
def agent_get_approval(approval_id: str):
    _service()
    row = get_approval(g.db, user=g.user, approval_id=approval_id)
    return json_no_store({"approval": approval_to_dict(row)})


@agent_bp.post("/approvals/<approval_id>/decision")
@require_auth
def agent_decide_approval(approval_id: str):
    _service()
    user_rate_limit("agent_approval_decision", limit=60, window_seconds=3600)
    body = _json_body()
    decision = body.get("decision")
    if not isinstance(decision, str):
        raise ValidationError("'decision' must be 'approve' or 'reject'.", code="invalid_decision")
    note = body.get("note")
    if note is not None and not isinstance(note, str):
        raise ValidationError("'note' must be a string.", code="invalid_note")
    row = decide_approval(
        g.db,
        user=g.user,
        approval_id=approval_id,
        decision=decision.strip().lower(),
        note=note,
        ip_address=client_ip(request),
    )
    g.db.flush()
    return json_no_store({"approval": approval_to_dict(row)})


@agent_bp.post("/approvals/<approval_id>/execute")
@require_auth
def agent_execute_approval(approval_id: str):
    _service()
    user_rate_limit("agent_approval_execute", limit=20, window_seconds=3600)
    body = _json_body()
    confirm = body.get("confirm")
    if confirm is not True:
        raise ValidationError("Execution requires explicit confirm=true.", code="confirmation_required")
    row, result = execute_approval(
        g.db,
        user=g.user,
        approval_id=approval_id,
        confirm=True,
        settings=current_app.extensions["settings"],
        ip_address=client_ip(request),
    )
    g.db.flush()
    return json_no_store(
        {
            "approval": approval_to_dict(row),
            "execution": result,
            "executed": bool(result.get("executed")),
            "tests_passed": bool(result.get("tests_passed")),
            "deployed": False,
        }
    )
