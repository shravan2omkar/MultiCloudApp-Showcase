import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { Alert, Badge, Card, ErrorState, LoadingState, PageHeader } from "../components/ui";

const GITHUB_URL = "https://github.com/shravan2omkar/MultiCloudApp-Showcase";

interface RoadmapCapability {
  id: string;
  name: string;
  category: string;
  implementation_status: string;
  roadmap_status: string;
  configuration_status: string;
  test_evidence: string[];
}

interface RoadmapPhase {
  phase: string;
  title: string;
  status: string;
  detail: string;
  capability_ids?: string[];
}

interface RoadmapPayload {
  verified_on: string;
  derived_from: string;
  status_vocabulary: string[];
  phases: RoadmapPhase[];
  summary: { total: number; implemented: number; partial: number; missing: number };
  status_counts: Record<string, number>;
  capabilities: RoadmapCapability[];
}

const AGENTS = [
  {
    name: "Knowledge Agent",
    code: "KNOWLEDGE",
    status: "IMPLEMENTED AND VERIFIED",
    purpose: "Explain the application architecture, documentation, source code and engineering decisions.",
    example: "Explain the complete application architecture.",
    capabilities: [
      "Architecture walkthroughs with file citations",
      "Document and decision lookup over the bundled repository snapshot",
      "Searchable FAQ and capability registry",
    ],
    dependencies: "Bundled knowledge snapshot regenerated from README, docs, schema, routes and registry.",
  },
  {
    name: "Operations Agent",
    code: "OPERATIONS",
    status: "IMPLEMENTED AND VERIFIED",
    purpose: "Assist with monitoring, health checks, incident investigation and troubleshooting.",
    example: "Is AWS connected?",
    capabilities: [
      "Live read-only probes of readiness, metrics and tenant connection state",
      "Monitoring overview with persisted telemetry and deterministic incident detection",
      "Safe diagnostics that never mutate cloud resources",
    ],
    dependencies: "Existing application database, in-process metrics and monitoring routes.",
  },
  {
    name: "Engineering Agent",
    code: "ENGINEERING",
    status: "IMPLEMENTED AND VERIFIED",
    purpose: "Identify improvements, evaluate missing capabilities and prepare approval-gated technical proposals.",
    example: "What is missing from the monitoring architecture?",
    capabilities: [
      "Gap analysis derived from the capability registry",
      "Structured implementation plans",
      "Approval requests bound to the exact action, user and tenant; never auto-deploys",
    ],
    dependencies: "Capability registry, knowledge snapshot and the approval workflow with audit logging.",
  },
  {
    name: "Cost Intelligence Agent",
    code: "COST",
    status: "IMPLEMENTED AND VERIFIED",
    purpose: "Classify cloud pricing from dated research, free-tier restrictions and zero-budget options.",
    example: "Is Render free?",
    capabilities: [
      "Free / free-tier-limited / paid classification with checked dates",
      "INR monthly estimates for the target budget",
      "Explicit unverified warning when a service is not in the research snapshot",
    ],
    dependencies: "Bundled dated cost research; never connects to billing or provider APIs.",
  },
  {
    name: "Interview Coach Agent",
    code: "INTERVIEW",
    status: "IMPLEMENTED AND VERIFIED",
    purpose: "Explain the project clearly to architects, engineering managers, CTOs and technical interviewers.",
    example: "Explain this project to a CTO.",
    capabilities: [
      "60-second and deeper architecture narratives",
      "Trade-off and decision explanations",
      "Demo preparation grounded in verified facts",
    ],
    dependencies: "Knowledge Agent grounding, capability registry and honest LIVE / DEMO / UNAVAILABLE labels.",
  },
];

function statusTone(status: string): "ok" | "warn" | "danger" | "neutral" | "info" {
  if (status.includes("IMPLEMENTED AND VERIFIED")) return "ok";
  if (status.includes("UNVERIFIED") || status.includes("PARTIALLY")) return "warn";
  if (status === "BLOCKED") return "danger";
  return "neutral";
}

export default function AiRoadmapPage() {
  const [roadmap, setRoadmap] = useState<RoadmapPayload | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await apiFetch<RoadmapPayload>("/api/roadmap");
        if (active) setRoadmap(data);
      } catch (err) {
        if (active) setError(errorMessage(err));
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="page demo-page roadmap-page">
      <PageHeader
        eyebrow="Evidence-derived roadmap"
        title="MultiCloudApp Intelligence"
        description="Five specialized agents with a shared deterministic engine, capability registry, read-only tools, approval workflow and audit trail."
        actions={
          <div className="inline-actions wrap">
            <Badge tone="info">LIVE IN APPLICATION</Badge>
            <Link to="/app/demo" className="btn btn-secondary btn-small">
              View Demo &amp; Architecture
            </Link>
            <Link to="/app/agent" className="btn btn-primary btn-small">
              Open AI Assistant
            </Link>
          </div>
        }
      />

      <Alert tone="info" title="Implemented and gated - not an autonomous agent">
        The five agents run on a local deterministic engine and require no paid AI API. An optional
        OpenAI-compatible provider can phrase low-risk answers, and every failure falls back to local answers with an
        explicit notice. The agents never push, merge, deploy, purchase cloud resources or modify infrastructure.
      </Alert>

      <Card title="1. Current architecture" subtitle="One shared orchestration layer for all five agents">
        <div
          className="arch-diagram"
          role="img"
          aria-label="Implemented architecture: frontend agent console to authenticated API to shared agent service with knowledge snapshot, capability registry, read-only tools, approval workflow and audit log"
        >
          <div className="arch-row">
            <div className="arch-node">React agent console (/app/agent)</div>
            <div className="arch-arrow" aria-hidden="true">
              →
            </div>
            <div className="arch-node arch-node-accent">Flask API (auth, CSRF, tenant scope, redaction)</div>
            <div className="arch-arrow" aria-hidden="true">
              →
            </div>
            <div className="arch-node">Shared agent service + router</div>
          </div>
          <div className="arch-branch">
            <div className="arch-node">Knowledge snapshot (docs, routes, schema, FAQ)</div>
            <div className="arch-node">Capability registry + dated cost research</div>
            <div className="arch-node">Read-only tools + approval workflow + audit log</div>
          </div>
          <div className="arch-row">
            <div className="arch-node">Local deterministic engine (always available)</div>
            <div className="arch-arrow" aria-hidden="true">
              ↔
            </div>
            <div className="arch-node">Optional LLM phrasing provider (disabled by default)</div>
            <div className="arch-arrow" aria-hidden="true">
              →
            </div>
            <div className="arch-node">Grounded answer + citations + disclaimer</div>
          </div>
        </div>
        <p className="small muted">
          No LLM is hosted on the free Render web service and no paid inference service is configured. Without an LLM the
          banner reads: &quot;Knowledge and rule-based assistance active. Generative AI provider not configured.&quot;
        </p>
      </Card>

      <Card title="2. Five specialized AI agents" subtitle="All five are implemented and covered by automated tests">
        <div className="agent-grid">
          {AGENTS.map((agent) => (
            <article key={agent.name} className="agent-card">
              <span className="agent-tag">{agent.code} AGENT</span>
              <h3>{agent.name}</h3>
              <p>
                <strong>Purpose:</strong> {agent.purpose}
              </p>
              <blockquote className="agent-example">&ldquo;{agent.example}&rdquo;</blockquote>
              <p className="small">
                <strong>Current capabilities:</strong> {agent.capabilities.join(" · ")}
              </p>
              <p className="small">
                <strong>Evidence / dependencies:</strong> {agent.dependencies}
              </p>
              <Badge tone="ok">{agent.status}</Badge>
            </article>
          ))}
        </div>
      </Card>

      <Card title="3. Safety and governance" subtitle="Consequential actions require explicit human approval">
        <ul className="list-tight">
          <li>Read-only tools only; mutation requests are converted into approval proposals.</li>
          <li>
            Approval is bound to the exact action, parameters, resource, user and tenant. Pending requests cannot execute
            and rejected requests are final.
          </li>
          <li>Prompt-injection attempts are refused and surfaced as safety controls, not followed.</li>
          <li>Secrets are redacted before storage, logging or display; tenant isolation applies to conversations and approvals.</li>
          <li>
            The optional isolated code runner is disabled by default and blocked in production, so approval does not
            imply deployment.
          </li>
          <li>Every approval creation, decision and execution attempt is written to the tenant-scoped audit log.</li>
        </ul>
      </Card>

      <Card
        title="4. Development roadmap"
        subtitle={
          roadmap
            ? `Derived from ${roadmap.derived_from}; last verified ${roadmap.verified_on}`
            : "Derived from the capability registry and bundled test evidence"
        }
      >
        {error ? <ErrorState message={error} /> : null}
        {!roadmap && !error ? <LoadingState label="Loading evidence-derived roadmap..." /> : null}
        {roadmap ? (
          <>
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
                  {roadmap.phases.map((item) => (
                    <tr key={item.phase}>
                      <td className="mono nowrap">{item.phase}</td>
                      <td>{item.title}</td>
                      <td>
                        <Badge tone={statusTone(item.status)}>{item.status}</Badge>
                      </td>
                      <td className="small muted">{item.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small muted">
              Status vocabulary: {roadmap.status_vocabulary.join(", ")}. A capability is only{" "}
              <code>IMPLEMENTED AND VERIFIED</code> when its implementation exists and referenced test files contain test
              definitions. Cloud adapters tested with mocked SDKs and the disabled isolated runner remain{" "}
              <code>IMPLEMENTED BUT UNVERIFIED</code> until exercised against real accounts or environments.
            </p>
            <div className="chip-row" style={{ marginTop: "0.75rem" }}>
              {Object.entries(roadmap.status_counts).map(([status, count]) => (
                <Badge key={status} tone={statusTone(status)}>
                  {status}: {count}
                </Badge>
              ))}
            </div>
            <details style={{ marginTop: "0.75rem" }}>
              <summary>Capability evidence ({roadmap.capabilities.length})</summary>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Capability</th>
                      <th>Category</th>
                      <th>Roadmap status</th>
                      <th>Configuration</th>
                      <th>Test evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {roadmap.capabilities.map((row) => (
                      <tr key={row.id}>
                        <td>
                          {row.name}
                          <br />
                          <span className="small muted mono">{row.id}</span>
                        </td>
                        <td>{row.category}</td>
                        <td>
                          <Badge tone={statusTone(row.roadmap_status)}>{row.roadmap_status}</Badge>
                        </td>
                        <td>{row.configuration_status}</td>
                        <td className="small">{row.test_evidence.join("; ") || "none"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        ) : null}
      </Card>

      <Card title="5. Honest boundaries" subtitle="What remains missing or unverified">
        <ul className="list-tight">
          <li>
            <strong>Not implemented:</strong> distributed tracing/OpenTelemetry export, external uptime probing and
            paging/alert transport, cloud billing/spend integration, and external APM or Render API integration.
          </li>
          <li>
            <strong>Blocked by the zero-cost constraint:</strong> an always-on multi-region high-availability SLA cannot
            be guaranteed on a single free Render instance.
          </li>
          <li>
            <strong>Implemented but unverified:</strong> real AWS/GCP/OCI connectivity is exercised only through mocked
            contract tests; no real cloud account is connected in this environment.
          </li>
          <li>
            <strong>Optional configuration:</strong> SMTP email delivery, Sentry, log drain and an LLM provider are
            implemented but disabled unless the operator configures them; no paid service is purchased.
          </li>
        </ul>
      </Card>

      <Card title="6. Return to demo" subtitle="Explore what is already built and verified">
        <div className="inline-actions wrap">
          <Link to="/app/agent" className="btn btn-primary btn-small">
            Open AI Assistant
          </Link>
          <Link to="/app/demo" className="btn btn-secondary btn-small">
            View Demo &amp; Architecture
          </Link>
          <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="btn btn-ghost btn-small">
            View Source Code
          </a>
        </div>
      </Card>
    </div>
  );
}
