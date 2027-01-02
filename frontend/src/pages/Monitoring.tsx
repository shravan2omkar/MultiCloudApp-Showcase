import { useCallback, useEffect, useState } from "react";

import { apiFetch, errorMessage } from "../api";
import { Alert, Badge, Card, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { formatDate } from "../format";
import type { CoverageItem, IncidentRecord, MonitoringOverview } from "../types";

const WINDOW_LABELS: Record<string, string> = {
  "1h": "1 hour",
  "6h": "6 hours",
  "24h": "24 hours",
  "7d": "7 days",
};

function fmt(value: number | null | undefined, suffix = ""): string {
  if (value === null || value === undefined) return "UNAVAILABLE";
  return `${Number.isInteger(value) ? value.toLocaleString() : value.toFixed(2)}${suffix}`;
}

function coverageTone(status: string): "ok" | "warn" | "danger" | "neutral" | "info" {
  const normalized = status.toUpperCase();
  if (normalized === "LIVE") return "ok";
  if (normalized === "UNVERIFIED") return "warn";
  if (normalized === "UNAVAILABLE") return "danger";
  if (normalized === "NOT CONFIGURED") return "info";
  return "neutral";
}

function CoverageList({ items }: { items: CoverageItem[] }) {
  if (items.length === 0) return <EmptyState title="No coverage information reported" />;
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Signal</th>
            <th>Status</th>
            <th>Detail</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <td>{item.label}</td>
              <td>
                <Badge tone={coverageTone(item.status)}>{item.status}</Badge>
              </td>
              <td>{item.detail}</td>
              <td className="small muted">{item.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function IncidentList({ incidents, emptyLabel }: { incidents: IncidentRecord[]; emptyLabel: string }) {
  if (incidents.length === 0) return <p className="muted small">{emptyLabel}</p>;
  return (
    <ul className="stack-list">
      {incidents.map((incident) => (
        <li key={incident.id}>
          <div>
            <Badge tone={incident.severity === "critical" ? "danger" : "warn"}>{incident.severity}</Badge>{" "}
            <strong>{incident.title}</strong>
          </div>
          <p className="small muted">{incident.summary}</p>
          <p className="small muted">
            Detected {formatDate(incident.opened_at)} - evidence: {incident.evidence_type}
            {incident.route ? ` - route ${incident.route}` : ""}
          </p>
          {incident.recommended_remediation ? (
            <p className="small">{incident.recommended_remediation}</p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export default function MonitoringPage() {
  const [windowKey, setWindowKey] = useState("1h");
  const [data, setData] = useState<MonitoringOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ window: windowKey });
      setData(await apiFetch<MonitoringOverview>(`/api/monitoring/overview?${params.toString()}`));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [windowKey]);

  useEffect(() => {
    void load();
  }, [load]);

  const windows = data?.available_windows ?? ["1h", "6h", "24h", "7d"];

  return (
    <div className="page monitoring-page">
      <PageHeader
        eyebrow="In-app monitoring"
        title="Monitoring & Incident Detection"
        description="Aggregate telemetry measured by this deployment. Every signal is labelled LIVE, UNVERIFIED, UNAVAILABLE or NOT CONFIGURED; no external uptime, paging or cloud provider monitoring is connected."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => void load()} disabled={loading}>
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        }
      />

      <Card title="Reporting window" subtitle="Select a bounded aggregation window.">
        <div className="segmented-control" role="group" aria-label="Monitoring time window">
          {windows.map((item) => (
            <button
              key={item}
              type="button"
              className={`segment ${windowKey === item ? "segment-active" : ""}`}
              aria-pressed={windowKey === item}
              onClick={() => setWindowKey(item)}
            >
              {WINDOW_LABELS[item] ?? item}
            </button>
          ))}
        </div>
        {data ? (
          <p className="small muted">
            Generated {formatDate(data.generated_at)} - window starts {formatDate(data.window_start)}
          </p>
        ) : null}
      </Card>

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {loading && !data ? (
        <LoadingState label="Loading monitoring telemetry..." />
      ) : data ? (
        <>
          <div className="grid grid-4">
            <div className="stat-card">
              <span className="stat-label">Requests in window</span>
              <span className="stat-value">{data.summary.requests.toLocaleString()}</span>
              <span className="stat-foot">{data.summary.data_scope}</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Server error rate (5xx)</span>
              <span className="stat-value">{fmt(data.summary.server_error_rate_percent, "%")}</span>
              <span className="stat-foot">Persisted aggregate</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Client error rate (4xx)</span>
              <span className="stat-value">{fmt(data.summary.client_error_rate_percent, "%")}</span>
              <span className="stat-foot">Persisted aggregate</span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Open incidents</span>
              <span className="stat-value">{data.summary.open_incidents}</span>
              <span className="stat-foot">{data.summary.resolved_incidents} resolved</span>
            </div>
          </div>

          <div className="grid grid-2">
            <Card title="Latency (measured)" subtitle="Exact current-process percentiles; historical percentiles are approximate histograms.">
              <dl className="kv">
                <dt>p50</dt>
                <dd>{fmt(data.latency.live_process.p50, " ms")}</dd>
                <dt>p95</dt>
                <dd>{fmt(data.latency.live_process.p95, " ms")}</dd>
                <dt>p99</dt>
                <dd>{fmt(data.latency.live_process.p99, " ms")}</dd>
                <dt>Historical avg</dt>
                <dd>{fmt(data.latency.historical.avg, " ms")}</dd>
                <dt>Historical p95</dt>
                <dd>{fmt(data.latency.historical.p95, " ms")}</dd>
              </dl>
              <p className="small muted">{data.latency.historical_note}</p>
            </Card>

            <Card title="Process & runtime" subtitle="Current worker process only; restarts reset counters.">
              <dl className="kv">
                <dt>Uptime</dt>
                <dd>{fmt(data.live_process.uptime_seconds, " s")}</dd>
                <dt>Process requests</dt>
                <dd>{fmt(data.live_process.requests_total)}</dd>
                <dt>CPU</dt>
                <dd>{fmt(data.resources.process_cpu_percent, "%")}</dd>
                <dt>Resident memory</dt>
                <dd>{fmt(data.resources.process_rss_mb, " MB")}</dd>
                <dt>Load average (1m)</dt>
                <dd>{fmt(data.resources.load_avg_1m)}</dd>
              </dl>
              <p className="small muted">{data.resources.note}</p>
            </Card>

            <Card title="Database" subtitle="Readiness probe and active sessions.">
              <dl className="kv">
                <dt>Status</dt>
                <dd>
                  <Badge tone={data.database.ready ? "ok" : "danger"}>{data.database.status.toUpperCase()}</Badge>
                </dd>
                <dt>Probe latency</dt>
                <dd>{fmt(data.database.latency_ms, " ms")}</dd>
                <dt>Active sessions</dt>
                <dd>{fmt(data.database.active_sessions)}</dd>
                <dt>Checked at</dt>
                <dd>{data.database.checked_at ? formatDate(data.database.checked_at) : "UNAVAILABLE"}</dd>
              </dl>
              <p className="small muted">{data.database.note}</p>
            </Card>

            <Card title="Authentication activity" subtitle="Aggregate counts only; no identities are exposed.">
              <dl className="kv">
                <dt>Successful sign-ins</dt>
                <dd>{data.auth.login_success}</dd>
                <dt>Failed sign-ins</dt>
                <dd>{data.auth.login_failure}</dd>
                <dt>Registrations</dt>
                <dd>{data.auth.registrations}</dd>
                <dt>Password resets</dt>
                <dd>{data.auth.password_resets}</dd>
                <dt>Email verifications</dt>
                <dd>{data.auth.email_verified}</dd>
              </dl>
              <p className="small muted">{data.auth.note}</p>
            </Card>
          </div>

          <Card
            title="Incidents"
            subtitle={data.incidents.detection.note}
            actions={
              <Badge tone={data.incidents.alerts.configured ? "ok" : "info"}>
                Alerts: {data.incidents.alerts.status}
              </Badge>
            }
          >
            <p className="small muted">
              Detection engine: {data.incidents.detection.engine}. Evidence type:{" "}
              {data.incidents.detection.evidence_type}. AI hypotheses included:{" "}
              {data.incidents.detection.ai_hypotheses_included ? "yes" : "no"}.
            </p>
            <p className="small muted">{data.incidents.alerts.note}</p>
            <h3>Open incidents</h3>
            <IncidentList incidents={data.incidents.open} emptyLabel="No open incidents recorded." />
            <h3>Resolved incidents</h3>
            <IncidentList incidents={data.incidents.resolved} emptyLabel="No resolved incidents recorded." />
            <p className="small muted">{data.incidents.recovery_verification}</p>
          </Card>

          <Card
            title="Telemetry coverage"
            subtitle="Honest inventory of what this deployment can and cannot observe."
            actions={
              <div className="status-legend">
                {Object.entries(data.coverage_counts).map(([status, count]) => (
                  <Badge key={status} tone={coverageTone(status)}>
                    {status.replace(/_/g, " ").toUpperCase()}: {count}
                  </Badge>
                ))}
              </div>
            }
          >
            <CoverageList items={data.coverage} />
            {data.evidence_boundaries.length > 0 ? (
              <Alert tone="info" title="Evidence boundaries">
                <ul>
                  {data.evidence_boundaries.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </Alert>
            ) : null}
          </Card>

          <Card title="Recent deployment / process-start events" subtitle="A process start is not proof of a successful deployment.">
            {data.deployments.length === 0 ? (
              <EmptyState title="No deployment events recorded yet" />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Started</th>
                      <th>Release</th>
                      <th>Environment</th>
                      <th>Version</th>
                      <th>Note</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.deployments.map((row) => (
                      <tr key={row.id}>
                        <td>{formatDate(row.started_at)}</td>
                        <td className="mono">{row.release ?? "-"}</td>
                        <td>{row.environment ?? "-"}</td>
                        <td>{row.app_version ?? "-"}</td>
                        <td>{row.note ?? "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      ) : null}
    </div>
  );
}
