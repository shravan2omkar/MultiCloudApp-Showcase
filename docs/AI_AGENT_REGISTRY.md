# AI Agent Registry

**Last verified:** 2026-12-31
**Scope:** MultiCloudApp Intelligence (`backend/app/agent/`)
**Overall status:** five agents implemented and covered by automated tests; see `docs/AI_ROADMAP.md` for evidence-derived verification labels.

## Shared platform contract

Every agent uses the same components and controls:

- **Entry points:** `POST /api/agent/ask` (stateless) and `POST /api/agent/chat` (persisted); optional `agent_hint` selects a specialist explicitly, otherwise the deterministic router chooses.
- **Engine:** local deterministic `AgentService` as the primary engine; optional OpenAI-compatible LLM phrasing only when configured.
- **Knowledge:** bundled `knowledge_snapshot.json` regenerated from README, docs, routes, schema, config and capability registry.
- **Capability registry:** `app.agent.registry.CAPABILITIES` (source of truth for implemented/missing and roadmap status).
- **Tools:** read-only allowlisted probes only; every tool call is reported in `tool_calls` with executed status.
- **Authorization:** authenticated tenant scope; CSRF/origin on mutations; read-only showcase tenant can only use stateless `/ask` and read-only GETs.
- **Approvals:** any consequential request creates a proposal bound to the exact action/parameters/resource/user/tenant. Pending cannot execute; rejected cannot execute; execution requires explicit confirm and an allowlisted local runner that is disabled by default and blocked in production.
- **Audit:** approval creation, decision and execution attempts are written to the tenant audit log.
- **Conversation management:** tenant-scoped list/read/export/delete; stored content redacts secret-like values.
- **Error handling:** validation errors return structured JSON; optional LLM failures fall back to local answers; no stack traces or secrets are returned.
- **Provider independence:** endpoints and UI do not depend on a specific AI provider; no provider is required for the feature to work.

## Agents

### 1. Knowledge Agent (`knowledge`)

- **Purpose:** explain architecture, stack, database schema, routes, security controls, FAQ and engineering decisions with citations.
- **Example questions:** "Explain the complete application architecture." / "What is stored in the credential vault and how is it protected?"
- **Tools:** repository snapshot search, FAQ search, capability lookup; no external calls by default.
- **Grounding:** file paths and headings from the snapshot; answers disclose when no grounded match exists.
- **API:** `POST /api/agent/ask`, `POST /api/agent/chat`, `GET /api/agent/faq`, `GET /api/agent/capabilities`.
- **Tests:** `backend/tests/test_agent_api.py`, `frontend/src/test/intelligence.test.tsx`.
- **Status:** IMPLEMENTED AND VERIFIED.

### 2. Operations Agent (`operations`)

- **Purpose:** read-only operational checks and diagnostics: readiness, database health, in-process metrics, tenant connection state, monitoring overview/incidents/coverage.
- **Example questions:** "Is AWS connected?" / "What is missing from the monitoring architecture?"
- **Tools (read-only):**
  - `operations.connections` - checks tenant provider credential metadata only;
  - `operations.readiness` - database/schema readiness;
  - `operations.metrics` - bounded in-process metrics snapshot;
  - monitoring overview data from persisted telemetry when available.
- **Limits:** never contacts cloud provider APIs for this check, never mutates resources, never reports a provider as connected without a stored credential; external alerting/tracing are reported as not implemented/not configured.
- **API:** `POST /api/agent/ask`, `POST /api/agent/chat`, `GET /api/monitoring/*`.
- **Tests:** `backend/tests/test_agent_api.py`, `backend/tests/test_monitoring.py`, `frontend/src/test/intelligence.test.tsx`.
- **Status:** IMPLEMENTED AND VERIFIED.

### 3. Engineering Agent (`engineering`)

- **Purpose:** compare requested capability against the registry, explain gaps and trade-offs, and produce approval-gated implementation proposals.
- **Example questions:** "Can you implement distributed tracing?" / "What is missing from the monitoring architecture?"
- **Behavior:** missing capabilities are reported as missing; plans use stages (discover, analyze, research, design, implement, test, verify, review, deploy approval); every proposal states that nothing was implemented, merged, pushed or deployed.
- **Approval flow:** `POST /api/agent/approvals` -> `decision` -> optional `execute` (requires `confirm: true`; blocked unless the disabled-by-default runner is explicitly enabled in a non-production environment).
- **Tests:** `backend/tests/test_agent_api.py`, `frontend/src/test/intelligence.test.tsx`.
- **Status:** IMPLEMENTED AND VERIFIED. Isolated code execution: IMPLEMENTED BUT UNVERIFIED (disabled by default, blocked in production).

### 4. Cost Intelligence Agent (`cost_intelligence`)

- **Purpose:** answer pricing/free-tier questions using dated research with classifications, sources and INR estimates for the zero-budget target.
- **Example questions:** "Is Render free?" / "How much does Supabase cost?" / "What will an LLM API cost?"
- **Behavior:** returns FREE / FREE-TIER-LIMITED / PAID classifications and caveats; unknown services return an explicit unverified warning instead of assuming free; disclaims that official pricing must be checked before committing.
- **Data:** `backend/app/agent/data/cost_research.json`; no billing or provider pricing API is connected.
- **API:** `GET /api/agent/costs?q=`, chat/ask routing.
- **Tests:** `backend/tests/test_agent_api.py`, `frontend/src/test/intelligence.test.tsx`.
- **Status:** IMPLEMENTED AND VERIFIED.

### 5. Interview Coach Agent (`interview_coach`)

- **Purpose:** prepare honest explanations for CTO, principal, director, SRE, cloud architect and hiring-manager audiences; includes project pitch, trade-offs, likely questions and demo narration.
- **Example questions:** "Explain this project to a CTO." / "Help me prepare for an interview on this project."
- **Behavior:** uses only registry/snapshot facts; labels live/demo/unavailable boundaries and does not exaggerate.
- **Tests:** `backend/tests/test_agent_api.py`.
- **Status:** IMPLEMENTED AND VERIFIED.

## Safety controls

| Control | Implementation | Verification |
| --- | --- | --- |
| Prompt injection refusal | `security.py` detection; `blocked_reasons` includes `prompt_injection_attempt` | `test_prompt_injection_refused_and_secrets_redacted` |
| Secret redaction | Secret-like input detected/redacted before storage/display | `test_prompt_injection_refused_and_secrets_redacted`, `test_secret_never_persisted_in_agent_messages` |
| Tenant isolation | Conversation/approval queries scoped by `user_id` | `test_conversation_persists_isolated_exportable_and_redacts_secret`, `test_approvals_are_isolated_between_tenants` |
| Read-only showcase | Server-side mutation allowlist; only `/api/agent/ask` allowed | `test_showcase_can_ask_statelessly_but_cannot_persist_chat_or_approvals` |
| Approval gate | Pending/rejected cannot execute; execution needs explicit confirm | `test_approval_workflow_binds_status_and_audit` |
| Audit trail | Approval request/decision/execution recorded | `test_approval_workflow_binds_status_and_audit` |
| Honest fallback | Deterministic engine works with LLM disabled; provider failure falls back | `test_agent_status_lists_five_agents_and_honest_fallback`, `test_optional_llm_failure_falls_back_to_local_engine` |
| No fake deployment | Plans/proposals state not deployed; mutating tool calls never executed | `test_agent_never_reports_fake_deployment_or_tool_execution` |
