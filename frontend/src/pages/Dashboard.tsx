import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Alert, Card, EmptyState, ErrorState, LoadingState, PageHeader, ProviderBadge, StateBadge } from "../components/ui";
import { formatDate, humanize, providerLabel } from "../format";
import type { DashboardResponse, InstanceRecord } from "../types";

export default function DashboardPage() {
  const { demoModeEnabled, readOnly } = useAuth();
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await apiFetch<DashboardResponse>("/api/dashboard"));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function seedDemo() {
    setBusy("seed");
    setNotice(null);
    try {
      const result = await apiFetch<{ instances: InstanceRecord[]; notice: string }>("/api/instances/demo", {
        method: "POST",
        json: {},
      });
      setNotice(result.notice);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function clearDemo() {
    setBusy("clear");
    setNotice(null);
    try {
      const result = await apiFetch<{ removed: number }>("/api/instances/demo", { method: "DELETE" });
      setNotice(`Removed ${result.removed} demo record(s). Real cloud resources were not touched.`);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow="Overview"
        title="Dashboard"
        description="Your connected providers, cached inventory, policy version and recent activity."
        actions={
          <>
            <Link to="/app/executive" className="btn btn-secondary">
              Executive Command Center
            </Link>
            <Link to="/app/create" className="btn btn-primary">
              Create instance
            </Link>
            <button type="button" className="btn btn-secondary" onClick={() => void load()} disabled={loading}>
              Refresh
            </button>
          </>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}
      {notice ? <Alert tone="info">{notice}</Alert> : null}

      {loading && !data ? (
        <LoadingState label="Loading dashboard…" />
      ) : data ? (
        <>
          <div className="grid grid-4 stat-grid">
            <div className="stat-card">
              <span className="stat-label">Connected providers</span>
              <span className="stat-value">{data.connected_providers.length} / 3</span>
              <span className="stat-foot">
                {data.connected_providers.length > 0
                  ? data.connected_providers.map((credential) => credential.provider.toUpperCase()).join(" · ")
                  : "No credentials connected yet"}
              </span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Cached real instances</span>
              <span className="stat-value">{data.instances.real_total}</span>
              <span className="stat-foot">
                Synced from providers · Running {data.instances.running_real ?? 0} · Stopped{" "}
                {data.instances.stopped_real ?? 0}
              </span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Demo records</span>
              <span className="stat-value">{data.instances.demo_total}</span>
              <span className="stat-foot">Simulated locally, not real resources</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Policy catalog</span>
              <span className="stat-value stat-value-small mono">{data.catalog_version}</span>
              <span className="stat-foot">Fail-closed, explicit allowlists</span>
            </div>
          </div>

          <div className="grid grid-2">
            <Card
              title="Connected providers"
              subtitle="Credentials are encrypted at rest. Re-validate at any time."
              actions={
                <Link to="/app/providers" className="btn btn-secondary btn-small">
                  Manage providers
                </Link>
              }
            >
              {data.connected_providers.length === 0 ? (
                <EmptyState title="No providers connected">
                  <p>Connect an AWS, Google Cloud or Oracle Cloud credential to discover and manage real instances.</p>
                  <Link to="/app/providers" className="btn btn-primary btn-small">
                    Connect a provider
                  </Link>
                </EmptyState>
              ) : (
                <ul className="provider-list">
                  {data.connected_providers.map((credential) => (
                    <li key={credential.provider} className="provider-row">
                      <div>
                        <div className="row-title">
                          <ProviderBadge provider={credential.provider} />
                          <strong>{credential.label || providerLabel(credential.provider)}</strong>
                        </div>
                        <p className="small muted">
                          Validated {formatDate(credential.last_validated_at)} · {credential.message || "No message"}
                        </p>
                      </div>
                      <StateBadge value={credential.status} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Inventory by provider" subtitle="Real instances from your last successful sync.">
              {Object.keys(data.instances.by_provider).length === 0 ? (
                <EmptyState title="No real instances cached">
                  <p>Sync your providers from the Instances page, or create a new free-tier-eligible instance.</p>
                </EmptyState>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Provider</th>
                        <th>Total</th>
                        <th>Running</th>
                        <th>Stopped</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(data.instances.by_provider).map(([provider, counts]) => (
                        <tr key={provider}>
                          <td>
                            <ProviderBadge provider={provider} />
                          </td>
                          <td>{counts.total}</td>
                          <td>{counts.running}</td>
                          <td>{counts.stopped}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="inline-actions">
                <Link to="/app/instances" className="btn btn-secondary btn-small">
                  Open inventory
                </Link>
                <Link to="/app/policy" className="btn btn-ghost btn-small">
                  View free-tier policy
                </Link>
              </div>
            </Card>
          </div>

          <Card
            title="Region inventory & synchronization"
            subtitle="Regions represented by cached real instances. Last successful sync is read from the inventory cache metadata."
          >
            {Object.keys(data.instances.by_region ?? {}).length === 0 ? (
              <EmptyState title="No real instances cached yet">
                <p>Region details appear after a provider sync or a confirmed provider create operation.</p>
              </EmptyState>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Region</th>
                      <th>Total</th>
                      <th>Running</th>
                      <th>Stopped</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(data.instances.by_region ?? {}).map(([region, counts]) => (
                      <tr key={region}>
                        <td className="mono">{region}</td>
                        <td>{counts.total}</td>
                        <td>{counts.running}</td>
                        <td>{counts.stopped}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p className="small muted">
              Last synchronization:{" "}
              {data.instances.last_synced_at ? formatDate(data.instances.last_synced_at) : "No sync recorded yet"}
            </p>
          </Card>

          {demoModeEnabled ? (
            <Card
              title="Demo mode"
              subtitle="Explore the interface with clearly labelled placeholder instances. No cloud provider is contacted."
            >
              <div className="inline-actions wrap">
                {readOnly ? (
                  <Alert tone="info" title="Read-only showcase">
                    Demo records are pre-seeded for this shared workspace and cannot be changed. No cloud provider is
                    connected and provisioning is disabled.
                  </Alert>
                ) : (
                  <>
                    <button type="button" className="btn btn-secondary" onClick={() => void seedDemo()} disabled={busy !== null}>
                      {busy === "seed" ? "Seeding…" : "Seed demo instances"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger-outline"
                      onClick={() => void clearDemo()}
                      disabled={busy !== null || data.instances.demo_total === 0}
                    >
                      {busy === "clear" ? "Clearing…" : "Clear demo records"}
                    </button>
                    <span className="small muted">Demo rows are stored only in your tenant and never call provider APIs.</span>
                  </>
                )}
              </div>
            </Card>
          ) : (
            <Alert tone="info">Demo mode is disabled on this server.</Alert>
          )}

          <div className="grid grid-2">
            <Card
              title="Recent operations"
              subtitle="Provider operations recorded for your account."
              actions={
                <Link to="/app/audit" className="btn btn-ghost btn-small">
                  All activity
                </Link>
              }
            >
              {data.recent_operations.length === 0 ? (
                <EmptyState title="No operations yet">
                  <p>Operation records appear after you confirm a create request or run a lifecycle action.</p>
                </EmptyState>
              ) : (
                <ul className="activity-list">
                  {data.recent_operations.map((operation) => (
                    <li key={operation.id}>
                      <div className="row-title">
                        <ProviderBadge provider={operation.provider} />
                        <strong>{humanize(operation.action)}</strong>
                        <StateBadge value={operation.status} />
                      </div>
                      <p className="small muted">
                        {operation.instance_external_id || "—"} · {operation.message || "No message"} ·{" "}
                        {formatDate(operation.created_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="Recent audit logs"
              subtitle="Policy decisions and sensitive actions are always recorded."
              actions={
                <Link to="/app/audit" className="btn btn-ghost btn-small">
                  Full audit log
                </Link>
              }
            >
              {data.recent_audit_logs.length === 0 ? (
                <EmptyState title="No audit entries yet" />
              ) : (
                <ul className="activity-list">
                  {data.recent_audit_logs.map((entry) => (
                    <li key={entry.id}>
                      <div className="row-title">
                        <strong className="mono">{entry.action}</strong>
                        <StateBadge value={entry.outcome} />
                      </div>
                      <p className="small muted">
                        {entry.message} · {formatDate(entry.created_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}
