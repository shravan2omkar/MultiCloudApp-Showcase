import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { AuthProvider } from "../auth";

const USER = {
  id: "user-1",
  email: "owner@example.com",
  name: "Cloud Owner",
  avatar_url: null,
  is_admin: false,
  created_at: "2026-01-01T00:00:00Z",
  last_login_at: "2026-01-02T00:00:00Z",
};

const AUTH_ME = {
  authenticated: true,
  user: USER,
  csrf_token: "csrf-token",
  providers: { google: false, github: false, dev: true },
  demo_mode_enabled: true,
  showcase_mode_enabled: true,
  password_auth_enabled: true,
  registration_enabled: true,
  read_only: false,
};

const AGENT_STATUS = {
  enabled: true,
  name: "MultiCloudApp Intelligence",
  tagline: "Grounded copilot",
  engine: {
    mode: "local_deterministic",
    description: "Bundled repository knowledge snapshot plus live read-only probes.",
    llm: { configured: false, enabled: false, provider: "openai_compatible", model: null, reason: "disabled" },
    fallback: "local_knowledge_engine",
    streaming: false,
    streaming_note: "Responses are request/response JSON; token streaming is not implemented.",
  },
  agents: [
    { id: "knowledge", label: "Knowledge Agent", description: "Knowledge" },
    { id: "operations", label: "Operations Agent", description: "Operations" },
    { id: "engineering", label: "Engineering Agent", description: "Engineering" },
    { id: "cost_intelligence", label: "Cost Intelligence Agent", description: "Costs" },
    { id: "interview_coach", label: "Interview Coach Agent", description: "Interview" },
  ],
  workflow: [{ id: "DISCOVER", label: "Discover", description: "Identify the request." }],
  capabilities_summary: { total: 2, implemented: 1, partial: 0, missing: 1 },
  code_execution: { available: false },
  knowledge_snapshot: { generated_on: "2027-01-02" },
  suggested_questions: ["Is AWS connected?"],
  faq_categories: ["Architecture"],
  final_deploy_note: "The agent never merges, pushes, deploys or purchases.",
  verified_on: "2027-01-02",
};

const ANSWER = {
  agent: "operations",
  agent_label: "Operations Agent",
  answer: "AWS is not connected for this tenant. No provider API was called.",
  confidence: "high",
  grounded: true,
  engine: "local_deterministic",
  llm: { configured: false, enabled: false, provider: null, model: null, used: false, reason: "disabled" },
  sources: [{ type: "file", path: "backend/app/agent/service.py", title: "Service" }],
  tool_calls: [{ tool: "operations.connections", status: "ok", executed: true, summary: "Read tenant connections" }],
  capability_ids: ["aws-ec2-adapter"],
  follow_ups: [],
  blocked_reasons: [],
  disclaimer: "Grounded in the bundled repository snapshot and live read-only probes.",
};

const CAPABILITIES = {
  items: [
    {
      id: "encrypted-credential-vault",
      name: "Encrypted credential vault",
      category: "security",
      description: "AES-256-GCM encrypted credentials.",
      implementation_status: "implemented",
      configuration_status: "configured",
      configuration_detail: "Master key configured.",
      operational_status: "operational",
      source_files: ["backend/app/security/crypto.py"],
      config_keys: ["CREDENTIAL_MASTER_KEY"],
      dependencies: ["cryptography"],
      test_files: ["backend/tests/test_crypto.py"],
      test_evidence: ["backend/tests/test_crypto.py (3 test definitions in repository)"],
      security_implications: "Secrets are never returned.",
      cost_implications: "Free.",
      limitations: "None.",
      last_verification_date: "2026-12-27",
    },
    {
      id: "distributed-tracing",
      name: "Distributed tracing",
      category: "observability",
      description: "End-to-end spans.",
      implementation_status: "missing",
      configuration_status: "not_configured",
      configuration_detail: "Not installed.",
      operational_status: "missing",
      source_files: ["backend/app/observability.py"],
      config_keys: [],
      dependencies: ["OpenTelemetry"],
      test_files: [],
      test_evidence: [],
      security_implications: "Allowlisted attributes only.",
      cost_implications: "Open source.",
      limitations: "Not implemented.",
      last_verification_date: "2026-12-27",
    },
  ],
  summary: { total: 2, implemented: 1, partial: 0, missing: 1 },
  snapshot: { generated_on: "2027-01-02" },
  note: "Live probes",
};

const MONITORING = {
  generated_at: "2027-01-02T10:00:00Z",
  window: "1h",
  window_start: "2027-01-02T09:00:00Z",
  window_seconds: 3600,
  available_windows: ["1h", "6h", "24h", "7d"],
  labels: {},
  summary: {
    requests: 42,
    status_classes: { "2xx": 40, "3xx": 0, "4xx": 1, "5xx": 1 },
    server_error_rate_percent: 2.38,
    client_error_rate_percent: 2.38,
    open_incidents: 1,
    resolved_incidents: 0,
    coverage_counts: { live: 1, unavailable: 1 },
    data_scope: "Persisted aggregate history plus current-process live metrics",
  },
  latency: {
    historical: { count: 42, avg: 12.5, p50: 10, p95: 25, p99: 40, max: 50, approximate: true },
    historical_note: "Approximate percentiles from histogram buckets.",
    live_process: { count: 3, avg: 8, p50: 7, p95: 12, p99: 14, max: 15, approximate: false },
  },
  history: {
    source: "request_metric_buckets",
    granularity: "minute",
    points: [],
    retention_days: 8,
    persisted_bucket_count: 2,
    note: "Probe routes excluded.",
  },
  live_process: {
    scope: "current_process",
    process_started_at: "2027-01-02T09:30:00Z",
    uptime_seconds: 1800,
    requests_total: 3,
    status_classes: { "2xx": 3, "3xx": 0, "4xx": 0, "5xx": 0 },
    server_error_rate_percent: 0,
    client_error_rate_percent: 0,
    latency_ms: { count: 3, avg: 8, p50: 7, p95: 12, p99: 14, max: 15 },
    routes: [],
    excluded_probe_routes: ["/api/health"],
    freshness: { as_of: "2027-01-02T10:00:00Z", last_collected_at: null, age_seconds: 0, stale: false },
    note: "Current worker process only.",
  },
  errors: { recent_exceptions: [], routes: [] },
  database: {
    status: "ok",
    ready: true,
    latency_ms: 12,
    active_sessions: 4,
    checked_at: "2027-01-02T10:00:00Z",
    error_type: null,
    note: "SELECT 1 succeeded.",
  },
  resources: {
    process_cpu_percent: 1.5,
    process_rss_mb: 120,
    load_avg_1m: null,
    uptime_seconds: 1800,
    sampled_at: "2027-01-02T10:00:00Z",
    host_metrics_available: false,
    note: "Host-level metrics are not visible inside the container.",
  },
  auth: {
    login_success: 5,
    login_failure: 1,
    registrations: 2,
    registration_rejections: 0,
    password_resets: 0,
    password_reset_requests: 0,
    email_verified: 0,
    logout: 1,
    active_sessions: 4,
    note: "Aggregate counts only.",
  },
  analytics: { total_events_window: 0, total_events_retained: 0, events: [], retention_days: 90, privacy: "No PII" },
  deployments: [
    {
      id: "dep-1",
      release: "abc123",
      environment: "production",
      app_version: "2.0.0",
      started_at: "2027-01-02T09:30:00Z",
      note: "Process start observed.",
    },
  ],
  incidents: {
    open: [
      {
        id: "inc-1",
        kind: "server_error_rate",
        severity: "warning",
        status: "open",
        title: "HTTP 5xx failures detected (1 in 15m)",
        summary: "Measured server error rate above threshold.",
        route: "/api/dashboard",
        detected_by: "deterministic_threshold",
        evidence: { evidence_type: "measured_telemetry" },
        evidence_type: "measured_telemetry",
        ai_hypothesis: false,
        recommended_remediation: "Inspect recent exception metadata.",
        opened_at: "2027-01-02T09:59:00Z",
        last_seen_at: "2027-01-02T09:59:00Z",
        resolved_at: null,
        recovery_verified: false,
      },
    ],
    resolved: [],
    detection: {
      engine: "deterministic thresholds on measured telemetry",
      evidence_type: "measured_telemetry",
      ai_hypotheses_included: false,
      window_minutes: 15,
      baseline_window_minutes: 120,
      thresholds: {},
      note: "No AI hypotheses.",
    },
    alerts: { configured: false, status: "not_configured", note: "No alert transport configured." },
    recovery_verification: "Recovery is verified only after a clean window.",
  },
  coverage: [
    {
      id: "http_request_metrics",
      label: "HTTP request counts",
      status: "LIVE",
      data_basis: "live",
      detail: "42 persisted request(s) in window.",
      source: "Persisted request_metric_buckets",
      freshness: { as_of: "2027-01-02T10:00:00Z", last_collected_at: "2027-01-02T09:59:00Z", age_seconds: 60, stale: false },
    },
    {
      id: "external_uptime_checks",
      label: "External uptime checks",
      status: "NOT CONFIGURED",
      data_basis: "unavailable",
      detail: "No external checker is configured.",
      source: "None",
      freshness: { as_of: "2027-01-02T10:00:00Z", last_collected_at: null, age_seconds: null, stale: true },
    },
  ],
  coverage_counts: { live: 1, unavailable: 1 },
  evidence_boundaries: ["No Render API integration is connected."],
};

function renderApp(initialPath: string) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

function installFetch() {
  const calls: Array<{ url: string; method: string; body: unknown }> = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      let body: unknown = null;
      if (typeof init?.body === "string" && init.body) body = JSON.parse(init.body);
      calls.push({ url, method, body });
      let payload: unknown = { ok: true };
      let status = 200;
      if (url.startsWith("/api/auth/me")) payload = AUTH_ME;
      else if (url === "/api/agent/status") payload = AGENT_STATUS;
      else if (url === "/api/agent/conversations") payload = { items: [], total: 0 };
      else if (url === "/api/agent/chat") {
        payload = { answer: ANSWER, conversation: { id: "conv-1", title: "Is AWS connected?" } };
        status = 200;
      } else if (url === "/api/agent/capabilities") payload = CAPABILITIES;
      else if (url.startsWith("/api/monitoring/overview")) payload = MONITORING;
      return { ok: status >= 200 && status < 300, status, text: async () => JSON.stringify(payload) } as Response;
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("MultiCloudApp Intelligence page", () => {
  it("shows the deterministic fallback banner and sends real chat requests", async () => {
    const calls = installFetch();
    const user = userEvent.setup();
    renderApp("/app/agent");

    expect(
      await screen.findByText(/Knowledge and rule-based assistance active\./i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Generative AI provider not configured/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Your question/i), "Is AWS connected?");
    await user.click(screen.getByRole("button", { name: "Send question" }));

    expect(await screen.findByText(/AWS is not connected for this tenant/i)).toBeInTheDocument();
    expect(screen.getAllByText("Operations Agent").length).toBeGreaterThan(0);
    expect(screen.getByText(/operations\.connections/)).toBeInTheDocument();
    expect(screen.getByText(/backend\/app\/agent\/service\.py/)).toBeInTheDocument();

    const chatCall = calls.find((call) => call.url === "/api/agent/chat");
    expect(chatCall?.method).toBe("POST");
    expect(chatCall?.body).toMatchObject({ message: "Is AWS connected?" });
  });

  it("loads the capability registry with implemented and missing statuses", async () => {
    installFetch();
    const user = userEvent.setup();
    renderApp("/app/agent");
    await screen.findByText(/Knowledge and rule-based assistance active\./i);

    await user.click(screen.getByRole("tab", { name: "Capability registry" }));
    expect(await screen.findByText("Encrypted credential vault")).toBeInTheDocument();
    expect(screen.getByText("Distributed tracing")).toBeInTheDocument();
    expect(screen.getAllByText("IMPLEMENTED").length).toBeGreaterThan(0);
    expect(screen.getByText("MISSING")).toBeInTheDocument();
  });
});

describe("Monitoring page", () => {
  it("renders measured telemetry from the real API and labels unavailable boundaries", async () => {
    const calls = installFetch();
    renderApp("/app/monitoring");

    expect(await screen.findByRole("heading", { level: 1, name: "Monitoring & Incident Detection" })).toBeInTheDocument();
    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(screen.getAllByText("2.38%").length).toBeGreaterThan(0);
    expect(screen.getAllByText("NOT CONFIGURED").length).toBeGreaterThan(0);
    expect(screen.getByText(/HTTP 5xx failures detected \(1 in 15m\)/i)).toBeInTheDocument();
    expect(screen.getByText(/No Render API integration is connected/i)).toBeInTheDocument();
    expect(calls.some((call) => call.url.startsWith("/api/monitoring/overview?window=1h"))).toBe(true);
  });
});
