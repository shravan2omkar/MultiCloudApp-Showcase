# AI_INTELLIGENCE_ROADMAP.md — MultiCloudApp Intelligence (PLANNED)

**Status: FUTURE DEVELOPMENT ROADMAP — PLANNED, NOT YET IMPLEMENTED.**
No AI agents, active chatbot, LLM inference, model hosting or paid AI service exists in the current application. Nothing described here is available at runtime today.

## Future vision

Multi-cloud visibility → AI-assisted insights → context-aware recommendations → human-approved agentic operations.

Governance, tenant isolation, safety and auditability govern every stage. The existing fail-closed policy engine and explicit confirmation model are prerequisites for any future automation.

## Proposed chatbot — Cloud Engineering AI Assistant

Planned capabilities: natural-language questions, architecture explanations, application knowledge assistance, troubleshooting guidance, cloud operations questions, security recommendations, cost awareness and context-aware responses.

The in-app preview at `/app/ai-roadmap` is a **static CONCEPT PREVIEW — NOT AN ACTIVE AI CHATBOT**: no text input is accepted and no inference occurs.

## Five specialized AI agents (proposed)

| Agent | Purpose | Example question | Proposed capabilities | Dependencies | Next milestone | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Knowledge Agent | Understand architecture, docs, source code and engineering decisions | “Explain the complete application architecture.” | Architecture walkthroughs, document lookup, cited answers | Indexed docs, README, schema, reviewed source | Phase 2 — retrieval + citations | PLANNED |
| Operations Agent | Health, monitoring, incident investigation and troubleshooting | “Why is the application unhealthy?” | Probe interpretation, log/metric correlation, read-only triage | Read-only operational views, redacted data, authorization | Phase 3 — safe read-only tools | PLANNED |
| Engineering Agent | Identify improvements and prepare implementation proposals | “What is required to introduce distributed tracing?” | Gap analysis, trade-off comparisons, proposals | Knowledge grounding, repo context, human review | Phase 4 — proposal generation | PLANNED |
| Cost Intelligence Agent | Pricing risks, free-tier restrictions and optimization | “Will this cloud configuration generate charges?” | Catalog interpretation, billing-risk explanations | Versioned catalog, provider pricing docs; no billing writes | Phase 5 — policy-grounded guidance | PLANNED |
| Interview Coach Agent | Explain the project to architects, leaders and interviewers | “Explain this architecture to a CTO.” | Tailored narratives, decision explanations, demo narration | Verified facts, honest LIVE/DEMO/PLANNED labels | Phase 6 — presentation support | PLANNED |

## Proposed integration architecture

```text
Frontend chatbot (authenticated)
        │
        ▼
Backend AI orchestration (session, CSRF, tenant scope, redaction)
        │
        ▼
Agent router ──► Knowledge retrieval (docs, catalog, decisions)
        │     └──► Authorized read-only tools (health, policy)
        ▼
Model inference service (separate layer, explicit timeouts)
        │
        ▼
Audited response + source citations (request ID, no secrets)
```

The existing Render free service does **not** host an LLM. Model inference would live in a separate layer with no write access to cloud resources and no cloud credentials in prompts.

## Model hosting plan

- **Local development options:** useful for offline prototyping; Render free tier (512 MB RAM, limited CPU, ephemeral disk) cannot host a practical model inside the web container.
- **Separate inference hosting (recommended):** decouples memory/CPU from the web service and isolates cold-start impact.
- **External hosted model API:** lowest operational footprint but introduces per-token cost, data-handling review and provider-availability dependency.
- **Privacy and security:** preserve OAuth sessions and AES-256-GCM vault; redact context, use public documentation and non-secret tenant-authorized metadata only.
- **No LLM deployment or paid service in this phase.**

## Development roadmap (status vocabulary: PLANNED / IN DEVELOPMENT / IMPLEMENTED / VERIFIED)

| Phase | Milestone | Status |
| --- | --- | --- |
| 1 | AI chatbot interface (concept → authenticated UI) | PLANNED |
| 2 | Knowledge Agent | PLANNED |
| 3 | Operations Agent | PLANNED |
| 4 | Engineering Agent | PLANNED |
| 5 | Cost Intelligence Agent | PLANNED |
| 6 | Interview Coach Agent | PLANNED |
| 7 | Human-approved agentic workflows with audit gates | PLANNED |

If the future model provider is unavailable, the intended design degrades gracefully: the core application keeps working, the chatbot shows an explicit unavailable state, and no cloud operation is blocked or executed implicitly. This is a design goal, not an implemented behaviour.
