export type ProviderId = "aws" | "gcp" | "oci";

export interface User {
  id: string;
  email: string;
  name: string;
  avatar_url: string | null;
  is_admin: boolean;
  created_at: string | null;
  last_login_at: string | null;
}

export interface ProvidersStatus {
  google: boolean;
  github: boolean;
  dev: boolean;
}

export interface AuthMeResponse {
  authenticated: boolean;
  user: User | null;
  csrf_token: string | null;
  providers: ProvidersStatus;
  demo_mode_enabled: boolean;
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
