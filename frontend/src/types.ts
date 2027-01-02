export type ProviderId = "aws" | "gcp" | "oci";

export interface User {
  id: string;
  email: string;
  name: string;
  avatar_url: string | null;
  is_admin: boolean;
  created_at: string | null;
  last_login_at: string | null;
  email_verified?: boolean;
  has_password?: boolean;
}

export interface ProvidersStatus {
  google: boolean;
  github: boolean;
  dev: boolean;
}

export interface EmailDeliveryStatus {
  configured: boolean;
  provider: string | null;
  reason: string;
  note?: string;
}

export interface AuthenticationCapabilities {
  password: boolean;
  oauth?: ProvidersStatus;
  showcase: boolean;
}

export interface AuthConfigResponse {
  password_auth_enabled: boolean;
  registration_enabled: boolean;
  demo_mode_enabled: boolean;
  showcase_mode_enabled: boolean;
  email_delivery: EmailDeliveryStatus;
}

export interface EmailVerificationOutcome {
  available?: boolean;
  sent: boolean;
  verified?: boolean;
  status?: string;
  message?: string;
  already_verified?: boolean;
}

export interface AuthMeResponse {
  authenticated: boolean;
  user: User | null;
  csrf_token: string | null;
  providers: ProvidersStatus;
  demo_mode_enabled: boolean;
  showcase_mode_enabled?: boolean;
  read_only?: boolean;
  password_auth_enabled?: boolean;
  registration_enabled?: boolean;
  email_delivery?: EmailDeliveryStatus;
  authentication?: AuthenticationCapabilities;
}

export interface AuthSessionResponse {
  authenticated: boolean;
  user: User;
  csrf_token: string;
  read_only?: boolean;
  showcase_mode_enabled?: boolean;
  email_delivery?: EmailDeliveryStatus;
  email_verification?: EmailVerificationOutcome;
}

export interface CredentialInfo {
  provider: ProviderId;
  label: string;
  status: string;
  message: string;
  last_validated_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  metadata: Record<string, unknown>;
}

export interface AccountEligibility {
  status: "verified" | "requires_verification" | "ineligible" | string;
  message: string;
  source: string;
  details: Record<string, unknown>;
}

export interface Region {
  id: string;
  display_name: string;
  free_tier_eligible: boolean;
  zones: string[];
  note: string;
}

export interface MachineType {
  id: string;
  display_name: string;
  vcpus: number;
  memory_mb: number;
  architecture: string;
  free_tier_eligible: boolean;
  shape?: string | null;
  ocpus?: number | null;
  memory_gb?: number | null;
}

export interface ImageOption {
  id: string;
  name: string;
  project: string;
  architecture: string;
  family: string;
}

export interface InstanceRecord {
  id: string;
  external_id: string;
  provider: ProviderId;
  name: string;
  state: string;
  region: string;
  zone: string;
  machine_type: string;
  architecture: string;
  private_ip: string | null;
  public_ip: string | null;
  disk_type: string;
  disk_gb: number;
  is_demo: boolean;
  demo_label: string | null;
  provider_metadata: Record<string, unknown>;
  last_synced_at: string | null;
}

export interface PolicyCheck {
  code: string;
  status: string;
  message: string;
  blocking: boolean;
}

export interface PolicyDecision {
  provider: string;
  allowed: boolean;
  status: string;
  catalog_version: string;
  checks: PolicyCheck[];
  warnings: string[];
  normalized_spec: Record<string, unknown>;
  requires_confirmation: boolean;
}

export interface CreatePlanResponse {
  allowed: boolean;
  status: string;
  decision: PolicyDecision;
  catalog_version: string;
  confirmation_token: string | null;
  plan_id: string | null;
  expires_at: string | null;
  requires_confirmation: boolean;
}

export interface OperationRecord {
  id: string;
  provider: string;
  credential_id: string | null;
  instance_external_id: string;
  action: string;
  status: string;
  provider_request_id: string | null;
  error_code: string | null;
  message: string | null;
  idempotency_key: string | null;
  request_spec: Record<string, unknown>;
  result: Record<string, unknown>;
  created_at: string | null;
  completed_at: string | null;
}

export interface ConfirmResponse {
  operation: OperationRecord;
  instance: InstanceRecord | null;
  replayed: boolean;
}

export interface ActionResponse extends ConfirmResponse {
  demo: boolean;
}

export interface AuditLogEntry {
  id: string;
  action: string;
  outcome: string;
  provider: string | null;
  resource_type: string | null;
  resource_id: string | null;
  message: string;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string | null;
  actor_email: string | null;
}

export interface AuditLogsResponse {
  items: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface DashboardResponse {
  connected_providers: CredentialInfo[];
  instances: {
    real_total: number;
    demo_total: number;
    running_real?: number;
    stopped_real?: number;
    by_provider: Record<string, { total: number; running: number; stopped: number }>;
    by_region?: Record<string, { total: number; running: number; stopped: number }>;
    by_state: Record<string, number>;
    last_synced_at?: string | null;
  };
  recent_operations: OperationRecord[];
  recent_audit_logs: AuditLogEntry[];
  catalog_version: string;
  demo_mode_enabled: boolean;
}

export type DataBasis = "live" | "demo" | "unavailable";

export interface ExecutiveMetric {
  id: string;
  label: string;
  value: string | number | boolean | null;
  unit: string;
  definition: string;
  source: string;
  as_of: string;
  data_basis: DataBasis;
  note?: string;
  status?: string;
}

export interface ExecutiveChartItem {
  label: string;
  value: number;
}

export interface ExecutiveChart {
  id: string;
  title: string;
  description: string;
  unit: string;
  items: ExecutiveChartItem[];
}

export interface ExecutiveSection {
  id: string;
  title: string;
  description: string;
  metrics: ExecutiveMetric[];
  charts: ExecutiveChart[];
}

export interface ExecutiveOverview {
  generated_at: string;
  window: string;
  window_start: string | null;
  provider: string;
  app_version: string;
  catalog_version: string;
  release: string;
  environment: string;
  demo_mode_enabled: boolean;
  filters: {
    window: string;
    provider: string;
    windows: string[];
    providers: string[];
  };
  metric_contract: Record<string, string>;
  connected_provider_ids?: string[];
  sections: ExecutiveSection[];
}

export interface CatalogMachineType {
  display_name: string;
  vcpus: number;
  memory_mb: number;
  architecture: string;
  shape?: string;
  ocpus?: number | null;
}

export interface CatalogProvider {
  display_name: string;
  region_source?: string;
  regions?: Array<{ id: string; display_name: string }> | string;
  machine_types: Record<string, CatalogMachineType>;
  disk_types: string[];
  max_disk_gb?: number;
  max_instances?: number;
  min_boot_gb?: number;
  max_storage_gb?: number;
  max_micro_instances?: number;
  max_a1_ocpus?: number;
  max_a1_memory_gb?: number;
  allowed_image_projects?: string[];
  verification: string;
  warnings: string[];
}

export interface CatalogSnapshot {
  version: string;
  last_reviewed: string;
  providers: Record<ProviderId, CatalogProvider>;
}

export interface MetaResponse {
  app_version: string;
  catalog: CatalogSnapshot;
  demo_mode_enabled: boolean;
  policy: {
    catalog_version: string;
    requires_confirmation: boolean;
    auto_upgrade_blocked: boolean;
    unknown_configuration_policy: string;
  };
}

export interface InstancesListResponse {
  instances: InstanceRecord[];
  provider_errors: Record<string, { code: string; message: string }>;
  synced_at: string;
  refreshed: boolean;
}

export interface CreateSpecInput {
  name: string;
  region: string;
  zone?: string | null;
  machine_type: string;
  image_id: string;
  disk_type: string;
  disk_gb: number;
  assign_public_ip: boolean;
  subnet_id?: string | null;
  security_group_ids?: string[];
}

/* ---------------------------------------------------------------- Monitoring */

export interface FreshnessInfo {
  as_of: string;
  last_collected_at: string | null;
  age_seconds: number | null;
  stale: boolean;
}

export interface MonitoringSummary {
  requests: number;
  status_classes: { "2xx": number; "3xx": number; "4xx": number; "5xx": number };
  server_error_rate_percent: number | null;
  client_error_rate_percent: number | null;
  open_incidents: number;
  resolved_incidents: number;
  coverage_counts: Record<string, number>;
  data_scope: string;
}

export interface LatencyStats {
  count?: number;
  avg?: number | null;
  p50?: number | null;
  p95?: number | null;
  p99?: number | null;
  max?: number | null;
  approximate?: boolean;
  method?: string;
  note?: string;
}

export interface HistoryPoint {
  bucket_start: string;
  requests: number;
  s4xx: number;
  s5xx: number;
  server_error_rate_percent: number;
  avg_ms: number;
  max_ms: number;
}

export interface RouteErrorRow {
  route: string;
  method: string;
  requests: number;
  s2xx: number;
  s3xx: number;
  s4xx: number;
  s5xx: number;
  error_rate_percent: number;
  avg_ms: number;
  max_ms: number;
}

export interface ExceptionRow {
  id: string;
  request_id: string;
  error_type: string;
  method: string;
  route: string;
  status_code: number;
  created_at: string | null;
}

export interface IncidentRecord {
  id: string;
  kind: string;
  severity: string;
  status: string;
  title: string;
  summary: string;
  route: string | null;
  detected_by: string;
  evidence: Record<string, unknown>;
  evidence_type: string;
  ai_hypothesis: boolean;
  recommended_remediation: string | null;
  opened_at: string | null;
  last_seen_at: string | null;
  resolved_at: string | null;
  recovery_verified: boolean;
}

export interface CoverageItem {
  id: string;
  label: string;
  status: string;
  data_basis: string;
  detail: string;
  source: string;
  freshness: FreshnessInfo;
}

export interface LiveProcessSnapshot {
  scope: string;
  process_started_at: string;
  uptime_seconds: number;
  requests_total: number;
  status_classes: { "2xx": number; "3xx": number; "4xx": number; "5xx": number };
  server_error_rate_percent: number | null;
  client_error_rate_percent: number | null;
  latency_ms: LatencyStats;
  routes: Array<{
    route: string;
    requests: number;
    server_errors: number;
    avg_ms: number;
    max_ms: number;
  }>;
  excluded_probe_routes: string[];
  freshness: FreshnessInfo;
  note: string;
}

export interface MonitoringOverview {
  generated_at: string;
  window: string;
  window_start: string;
  window_seconds: number;
  available_windows: string[];
  labels: Record<string, string>;
  summary: MonitoringSummary;
  latency: {
    historical: LatencyStats;
    historical_note: string;
    live_process: LatencyStats & { approximate: boolean; note?: string };
  };
  history: {
    source: string;
    granularity: string;
    points: HistoryPoint[];
    retention_days: number;
    persisted_bucket_count: number;
    note: string;
  };
  live_process: LiveProcessSnapshot;
  errors: {
    recent_exceptions: ExceptionRow[];
    routes: RouteErrorRow[];
  };
  database: {
    status: string;
    ready: boolean;
    latency_ms: number | null;
    active_sessions: number | null;
    checked_at: string | null;
    error_type: string | null;
    note: string;
  };
  resources: {
    process_cpu_percent: number | null;
    process_rss_mb: number | null;
    load_avg_1m: number | null;
    uptime_seconds: number | null;
    sampled_at: string | null;
    host_metrics_available: boolean;
    note: string;
  };
  auth: {
    login_success: number;
    login_failure: number;
    registrations: number;
    registration_rejections: number;
    password_resets: number;
    password_reset_requests: number;
    email_verified: number;
    logout: number;
    active_sessions: number | null;
    note: string;
  };
  analytics: {
    total_events_window: number;
    total_events_retained: number;
    events: Array<{ event: string; category: string; count: number }>;
    retention_days: number;
    privacy: string;
  };
  deployments: Array<{
    id: string;
    release: string | null;
    environment: string | null;
    app_version: string | null;
    started_at: string | null;
    note: string | null;
  }>;
  incidents: {
    open: IncidentRecord[];
    resolved: IncidentRecord[];
    detection: {
      engine: string;
      evidence_type: string;
      ai_hypotheses_included: boolean;
      window_minutes: number;
      baseline_window_minutes: number;
      thresholds: Record<string, string>;
      note: string;
    };
    alerts: { configured: boolean; status: string; note: string };
    recovery_verification: string;
  };
  coverage: CoverageItem[];
  coverage_counts: Record<string, number>;
  evidence_boundaries: string[];
}

/* ---------------------------------------------------------------- Agent */

export interface AgentStatusResponse {
  enabled: boolean;
  name: string;
  tagline: string;
  engine: {
    mode: string;
    description: string;
    llm: {
      configured?: boolean;
      enabled?: boolean;
      provider?: string | null;
      model?: string | null;
      reason?: string;
    };
    fallback: string;
    streaming: boolean;
    streaming_note: string;
  };
  agents: Array<{ id: string; label: string; description: string }>;
  workflow: Array<Record<string, unknown>>;
  capabilities_summary: Record<string, unknown>;
  code_execution: Record<string, unknown>;
  knowledge_snapshot: Record<string, unknown>;
  suggested_questions: string[];
  faq_categories: string[];
  final_deploy_note: string;
  verified_on: string;
}

export interface AgentSource {
  type?: string;
  path?: string;
  title?: string;
  heading?: string;
  url?: string;
  label?: string;
}

export interface AgentToolCall {
  tool?: string;
  status?: string;
  summary?: string;
  executed?: boolean;
  mutating?: boolean;
  approval_required?: boolean;
  duration_ms?: number;
  error?: string;
}

export interface AgentAnswer {
  agent: string;
  agent_label: string;
  answer: string;
  confidence: string;
  grounded: boolean;
  engine: string;
  llm: {
    configured: boolean;
    enabled: boolean;
    provider: string | null;
    model: string | null;
    used: boolean;
    reason: string;
  };
  sources: AgentSource[];
  tool_calls: AgentToolCall[];
  capability_ids: string[];
  follow_ups: string[];
  blocked_reasons: string[];
  suggested_actions?: Array<Record<string, unknown>>;
  disclaimer: string;
  snapshot?: { generated_on?: string; source?: string };
  [key: string]: unknown;
}

export interface AgentAskResponse {
  answer: AgentAnswer;
  stateless?: boolean;
}

export interface AgentChatResponse extends AgentAskResponse {
  conversation?: { id: string; title: string; message_count?: number };
  created_conversation?: boolean;
}
