import { Link } from "react-router-dom";

import { Alert, Badge, Card, PageHeader } from "../components/ui";

const GITHUB_URL = "https://github.com/shravan2omkar/MultiCloudApp-Showcase";

const AGENTS = [
  {
    name: "Knowledge Agent",
    code: "KNOWLEDGE",
    purpose: "Explain the application architecture, documentation, source code and engineering decisions.",
    example: "Explain the complete application architecture.",
    capabilities: ["Architecture walkthroughs", "Document and decision lookup", "Codebase-grounded answers with citations"],
    dependencies: "Indexed architecture docs, README, Alembic schema and reviewed source snapshots.",
    milestone: "Phase 2 — knowledge retrieval and citation layer.",
  },
  {
    name: "Operations Agent",
    code: "OPERATIONS",
    purpose: "Assist with monitoring, health checks, incident investigation and troubleshooting.",
    example: "Why is the application unhealthy?",
    capabilities: ["Health probe interpretation", "Log and metric correlation", "Read-only incident triage guidance"],
    dependencies: "Read-only operational views, redacted health data, explicit authorization.",
    milestone: "Phase 3 — read-only operational tools and safe diagnostics.",
  },
  {
    name: "Engineering Agent",
    code: "ENGINEERING",
    purpose: "Identify improvements, evaluate missing capabilities and prepare technical implementation proposals.",
    example: "How can distributed tracing be introduced?",
    capabilities: ["Gap analysis", "Implementation proposals", "Architecture trade-off comparisons"],
    dependencies: "Knowledge Agent grounding, repository context, human review gate.",
    milestone: "Phase 4 — proposal generation with no automated code changes.",
  },
  {
    name: "Cost Intelligence Agent",
    code: "COST",
    purpose: "Analyze cloud pricing risks, free-tier restrictions and cost optimization opportunities.",
    example: "Will this configuration generate charges?",
    capabilities: ["Free-tier catalog interpretation", "Billing risk explanations", "Cost-awareness guidance"],
    dependencies: "Versioned policy catalog, provider pricing documentation, no billing write access.",
    milestone: "Phase 5 — policy-grounded cost explanations.",
  },
  {
    name: "Interview Coach Agent",
    code: "INTERVIEW",
    purpose: "Explain the project clearly to architects, engineering managers, CTOs and technical interviewers.",
    example: "Explain this project to a CTO.",
    capabilities: ["Audience-tailored narratives", "Trade-off and decision explanations", "Demo narration support"],
    dependencies: "Knowledge Agent, verified project facts, honest LIVE / DEMO / PLANNED labelling.",
    milestone: "Phase 6 — presentation and Q&A preparation.",
  },
];

const PHASES = [
  { phase: "Phase 1", title: "AI chatbot interface", status: "PLANNED", detail: "Conceptual UI with explicit disclaimer, authorization gate and no active LLM." },
  { phase: "Phase 2", title: "Knowledge Agent", status: "PLANNED", detail: "Document-grounded retrieval with citations from verified architecture docs." },
  { phase: "Phase 3", title: "Operations Agent", status: "PLANNED", detail: "Read-only health and incident analysis with redacted operational context." },
  { phase: "Phase 4", title: "Engineering Agent", status: "PLANNED", detail: "Technical improvement and implementation proposals for human review." },
  { phase: "Phase 5", title: "Cost Intelligence Agent", status: "PLANNED", detail: "Free-tier restrictions, pricing risk and cost-awareness guidance." },
  { phase: "Phase 6", title: "Interview Coach Agent", status: "PLANNED", detail: "Audience-specific explanation and demo preparation." },
  { phase: "Phase 7", title: "Human-approved agentic workflows", status: "PLANNED", detail: "Only after safety, authorization and audit controls are verified; never silent provisioning." },
];

export default function AiRoadmapPage() {
  return (
    <div className="page demo-page roadmap-page">
      <PageHeader
        eyebrow="Future development roadmap"
        title="MultiCloudApp Intelligence"
        description="The Next Evolution: AI-Assisted Cloud Engineering"
        actions={
          <div className="inline-actions wrap">
            <Badge tone="neutral">FUTURE DEVELOPMENT ROADMAP</Badge>
            <Link to="/app/demo" className="btn btn-secondary btn-small">
              View Demo &amp; Architecture
            </Link>
          </div>
        }
      />

      <Alert tone="warning" title="PLANNED — NOT YET IMPLEMENTED">
        No AI agents, chatbot service or LLM inference are running in this application today. Every element on this page
        is a design proposal for a future phase. Nothing on this page executes a model call, cloud operation or paid
        service.
      </Alert>

      <Card title="1. Future vision" subtitle="From visibility to governed assistance">
        <div className="arch-diagram" role="img" aria-label="Vision progression: multi-cloud visibility to AI-assisted insights to context-aware recommendations to human-approved agentic operations">
          <div className="arch-row">
            <div className="arch-node">Multi-cloud visibility</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">AI-assisted insights</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">Context-aware recommendations</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node arch-node-accent">Human-approved agentic operations</div>
          </div>
        </div>
        <p className="small muted">
          Governance, safety and auditability remain the governing constraints at every stage. The existing fail-closed
          policy engine and explicit confirmation model are prerequisites, not obstacles, for any future automation.
        </p>
      </Card>

      <Card title="2. Proposed AI chatbot" subtitle="Cloud Engineering AI Assistant">
        <div className="grid grid-2">
          <div>
            <h3>Planned capabilities</h3>
            <ul className="list-tight">
              <li>Natural-language questions about architecture, operations and cloud concepts</li>
              <li>Application architecture and engineering knowledge assistance</li>
              <li>Troubleshooting guidance grounded in documented behaviour</li>
              <li>Cloud operations questions and security recommendations</li>
              <li>Cost awareness tied to the versioned free-tier catalog</li>
              <li>Context-aware responses scoped to the signed-in user's permissions</li>
            </ul>
            <Badge tone="neutral">PLANNED — NOT AN ACTIVE AI SERVICE</Badge>
          </div>
          <div className="chat-preview" aria-label="Conceptual chatbot preview, not an active AI service">
            <div className="chat-preview-head">
              <span>Cloud Engineering AI Assistant</span>
              <Badge tone="danger">CONCEPT PREVIEW — NOT AN ACTIVE AI CHATBOT</Badge>
            </div>
            <div className="chat-preview-body">
              <div className="chat-bubble chat-bubble-user">
                Why is the application unhealthy?
              </div>
              <div className="chat-bubble chat-bubble-ai">
                <em>Conceptual response only — no model is connected.</em> A future Operations Agent would check the
                readiness probe, database connectivity and recent redacted error events, then cite the evidence and
                suggest safe next steps.
              </div>
              <div className="chat-bubble chat-bubble-user">
                Will this configuration generate charges?
              </div>
              <div className="chat-bubble chat-bubble-ai">
                <em>Conceptual response only.</em> A future Cost Intelligence Agent would cross-check catalog
                “2026-12-26.1”, eligibility status and provider billing caveats, without claiming a zero-cost guarantee.
              </div>
            </div>
            <div className="chat-preview-foot">Static illustration · no input accepted · no inference performed</div>
          </div>
        </div>
      </Card>

      <Card title="3. Five specialized AI agents" subtitle="Proposed responsibilities with explicit development status">
        <div className="agent-grid">
          {AGENTS.map((agent) => (
            <article key={agent.name} className="agent-card">
              <span className="agent-tag">{agent.code} AGENT</span>
              <h3>{agent.name}</h3>
              <p><strong>Purpose:</strong> {agent.purpose}</p>
              <blockquote className="agent-example">“{agent.example}”</blockquote>
              <p className="small"><strong>Proposed capabilities:</strong> {agent.capabilities.join(" · ")}</p>
              <p className="small"><strong>Dependencies:</strong> {agent.dependencies}</p>
              <p className="small"><strong>Next milestone:</strong> {agent.milestone}</p>
              <Badge tone="neutral">PLANNED — NOT IMPLEMENTED</Badge>
            </article>
          ))}
        </div>
      </Card>

      <Card title="4. Proposed AI architecture" subtitle="Security boundaries and audited responses">
        <div className="arch-diagram" role="img" aria-label="Proposed AI architecture: frontend chatbot to backend orchestration to agent router to knowledge retrieval and authorized read-only tools to model inference service to audited response">
          <div className="arch-row">
            <div className="arch-node">Frontend chatbot (authenticated)</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node arch-node-accent">Backend AI orchestration</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">Agent router</div>
          </div>
          <div className="arch-branch">
            <div className="arch-node">Knowledge retrieval (docs, catalog, decisions)</div>
            <div className="arch-node">Authorized read-only tools (health, policy)</div>
            <div className="arch-node">Security: session, CSRF, tenant scope, redaction</div>
          </div>
          <div className="arch-row">
            <div className="arch-node arch-node-accent">Model inference service (separate layer)</div>
            <div className="arch-arrow" aria-hidden="true">→</div>
            <div className="arch-node">Audited response + sources</div>
          </div>
        </div>
        <p className="small muted">
          The existing Render free service does <strong>not</strong> host an LLM. Model inference would live in a
          separate layer with explicit timeouts, failure handling and no write access to cloud resources. Every response
          would be logged with request IDs and sanitized context.
        </p>
      </Card>

      <Card title="5. Model hosting plan" subtitle="Realistic constraints and privacy considerations">
        <div className="grid grid-2">
          <div>
            <h3>Options under evaluation</h3>
            <ul className="list-tight">
              <li><strong>Local development models:</strong> useful for offline prototyping, but the Render free tier (512 MB RAM, limited CPU, ephemeral disk) cannot host a practical model inside the web container.</li>
              <li><strong>Separate inference hosting:</strong> recommended for future trials — decouples memory/CPU needs from the web service and keeps cold-start impact isolated.</li>
              <li><strong>External hosted model API:</strong> lowest operational footprint, but introduces per-token cost, data-handling review and provider-availability dependency.</li>
            </ul>
          </div>
          <div>
            <h3>Recommended approach</h3>
            <p>
              Start with a <strong>separate, opt-in inference layer</strong> behind a backend orchestration boundary:
              no model deployment or paid service during this phase, redacted context only, no cloud credentials in
              prompts, and a documented fallback that keeps the core application fully usable when the model provider
              is unavailable.
            </p>
            <p className="small muted">
              Privacy: OAuth sessions and AES-256-GCM credential vault controls remain unchanged; prompt context is
              limited to public documentation and non-secret, tenant-authorized operational metadata.
            </p>
            <Badge tone="neutral">PLANNED — NO LLM DEPLOYED OR PURCHASED</Badge>
          </div>
        </div>
      </Card>

      <Card title="6. Development roadmap" subtitle="Status labels derived from actual evidence">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Phase</th>
                <th>Milestone</th>
                <th>Status</th>
                <th>Scope</th>
              </tr>
            </thead>
            <tbody>
              {PHASES.map((item) => (
                <tr key={item.phase}>
                  <td className="mono nowrap">{item.phase}</td>
                  <td>{item.title}</td>
                  <td><Badge tone="neutral">{item.status}</Badge></td>
                  <td className="small muted">{item.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="small muted">
          Status vocabulary: <code>PLANNED</code>, <code>IN DEVELOPMENT</code>, <code>IMPLEMENTED</code>,{" "}
          <code>VERIFIED</code>. All AI phases are currently <code>PLANNED</code>; no AI code or tests exist in this
          application.
        </p>
      </Card>

      <Card title="7. Return to demo" subtitle="Explore what is already built and verified">
        <div className="inline-actions wrap">
          <Link to="/app" className="btn btn-primary btn-small">Explore Current Application</Link>
          <Link to="/app/demo" className="btn btn-secondary btn-small">View Demo &amp; Architecture</Link>
          <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="btn btn-ghost btn-small">
            View Source Code
          </a>
        </div>
      </Card>
    </div>
  );
}
