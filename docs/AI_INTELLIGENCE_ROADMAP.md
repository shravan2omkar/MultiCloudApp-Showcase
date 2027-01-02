# AI Intelligence Roadmap (Superseded)

This document previously described AI features as entirely `PLANNED`. That is no longer accurate: MultiCloudApp Intelligence now implements five deterministic/optional-LLM agents with a capability registry, safety controls, approval workflow, audit logging and tests.

**Current evidence-derived roadmap:** see [`AI_ROADMAP.md`](./AI_ROADMAP.md).
**Architecture:** see [`AI_ARCHITECTURE.md`](./AI_ARCHITECTURE.md).
**Agent details:** see [`AI_AGENT_REGISTRY.md`](./AI_AGENT_REGISTRY.md).
**Capability matrix:** see [`CAPABILITY_REGISTRY.md`](./CAPABILITY_REGISTRY.md).

Runtime roadmap data is served by `GET /api/roadmap` and displayed at `/app/ai-roadmap`. Statuses are derived from the capability registry plus bundled test-snapshot counts, instead of being hand-written in this file.

Remaining gaps that are still accurately `PLANNED`: distributed tracing, external uptime/alerting transport and cloud billing/spend integration. The always-on multi-region SLA is `BLOCKED` by the zero-cost single-instance constraint.
