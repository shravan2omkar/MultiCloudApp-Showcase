import { Fragment, useCallback, useEffect, useState } from "react";

import { apiFetch, errorMessage } from "../api";
import { Badge, Card, EmptyState, ErrorState, LoadingState, PageHeader, ProviderBadge } from "../components/ui";
import { formatDate, formatJson, providerLabel } from "../format";
import type { AuditLogEntry, AuditLogsResponse, OperationRecord } from "../types";

const PAGE_SIZE = 50;

export default function AuditPage() {
  const [items, setItems] = useState<AuditLogEntry[]>([]);
  const [operations, setOperations] = useState<OperationRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [outcome, setOutcome] = useState("all");
  const [provider, setProvider] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const load = useCallback(
    async (nextOffset: number) => {
      setLoading(true);
      setError(null);
      try {
        const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(nextOffset) });
        if (outcome !== "all") params.set("outcome", outcome);
        if (provider !== "all") params.set("provider", provider);
        const [logs, ops] = await Promise.all([
          apiFetch<AuditLogsResponse>(`/api/audit-logs?${params.toString()}`),
          apiFetch<{ items: OperationRecord[] }>("/api/operations?limit=25"),
        ]);
        setItems(logs.items);
        setTotal(logs.total);
        setOffset(logs.offset);
        setOperations(ops.items);
      } catch (err) {
        setError(errorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [outcome, provider],
  );

  useEffect(() => {
    void load(0);
  }, [load]);

  const pageEnd = Math.min(offset + PAGE_SIZE, total);

  return (
    <div className="page">
      <PageHeader
        eyebrow="Transparency"
        title="Audit logs &amp; operations"
        description="Policy decisions, confirmations, blocked requests, credential changes and provider operations for your account."
        actions={
          <button type="button" className="btn btn-secondary" onClick={() => void load(offset)} disabled={loading}>
            Refresh
          </button>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load(offset)} /> : null}

      <Card title="Filters" subtitle="Only entries for your own tenant are ever returned.">
        <div className="filter-row">
          <label className="field field-inline">
            <span>Outcome</span>
            <select value={outcome} onChange={(event) => setOutcome(event.target.value)}>
              <option value="all">All outcomes</option>
              <option value="success">Success</option>
              <option value="failure">Failure</option>
            </select>
          </label>
          <label className="field field-inline">
            <span>Provider</span>
            <select value={provider} onChange={(event) => setProvider(event.target.value)}>
              <option value="all">All providers</option>
              <option value="aws">AWS</option>
              <option value="gcp">Google Cloud</option>
              <option value="oci">Oracle Cloud</option>
              <option value="google">Google sign-in</option>
              <option value="github">GitHub sign-in</option>
              <option value="dev">Development login</option>
            </select>
          </label>
          <span className="small muted">
            Showing {total === 0 ? 0 : offset + 1}–{pageEnd} of {total} entries
          </span>
        </div>
      </Card>

      <Card title="Audit log" subtitle="Secrets are never written to audit details.">
        {loading && items.length === 0 ? (
          <LoadingState label="Loading audit logs…" />
        ) : items.length === 0 ? (
          <EmptyState title="No audit entries found">
            <p>Try clearing the filters, or perform an action such as connecting a provider or running a policy check.</p>
          </EmptyState>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Action</th>
                    <th>Outcome</th>
                    <th>Provider</th>
                    <th>Resource</th>
                    <th>Message</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {items.map((entry) => (
                    <Fragment key={entry.id}>
                      <tr>
                        <td className="small nowrap">{formatDate(entry.created_at)}</td>
                        <td>
                          <code>{entry.action}</code>
                        </td>
                        <td>
                          <Badge tone={entry.outcome === "success" ? "ok" : "danger"}>{entry.outcome}</Badge>
                        </td>
                        <td>{entry.provider ? <ProviderBadge provider={entry.provider} /> : "—"}</td>
                        <td className="small">
                          {entry.resource_type ? (
                            <>
                              <span className="muted">{entry.resource_type}</span>
                              <br />
                              <span className="mono break-word">{entry.resource_id || "—"}</span>
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="small">{entry.message}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-ghost btn-small"
                            onClick={() => setExpanded(expanded === entry.id ? null : entry.id)}
                            aria-expanded={expanded === entry.id}
                          >
                            {expanded === entry.id ? "Hide" : "Details"}
                          </button>
                        </td>
                      </tr>
                      {expanded === entry.id ? (
                        <tr className="detail-row">
                          <td colSpan={7}>
                            <div className="audit-detail">
                              <p className="small muted">
                                Entry <code>{entry.id}</code> · IP {entry.ip_address ?? "—"} · Actor{" "}
                                {entry.actor_email ?? "system"}
                              </p>
                              <pre>{formatJson(entry.details)}</pre>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="pagination">
              <button
                type="button"
                className="btn btn-secondary btn-small"
                disabled={loading || offset === 0}
                onClick={() => void load(Math.max(0, offset - PAGE_SIZE))}
              >
                ← Newer
              </button>
              <span className="small muted">
                Page {Math.floor(offset / PAGE_SIZE) + 1} of {Math.max(1, Math.ceil(total / PAGE_SIZE))}
              </span>
              <button
                type="button"
                className="btn btn-secondary btn-small"
                disabled={loading || offset + PAGE_SIZE >= total}
                onClick={() => void load(offset + PAGE_SIZE)}
              >
                Older →
              </button>
            </div>
          </>
        )}
      </Card>

      <Card title="Recent operations" subtitle="Provisioning and lifecycle requests sent to cloud providers, plus simulated demo actions.">
        {operations.length === 0 ? (
          <EmptyState title="No operations recorded yet" />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Provider</th>
                  <th>Action</th>
                  <th>Status</th>
                  <th>Instance</th>
                  <th>Provider request ID</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {operations.map((operation) => (
                  <tr key={operation.id}>
                    <td className="small nowrap">{formatDate(operation.created_at)}</td>
                    <td>
                      <ProviderBadge provider={operation.provider} />
                    </td>
                    <td className="mono">{operation.action}</td>
                    <td>
                      <Badge
                        tone={
                          operation.status === "accepted" || operation.status === "succeeded"
                            ? "ok"
                            : operation.status === "failed"
                              ? "danger"
                              : "warn"
                        }
                      >
                        {operation.status}
                      </Badge>
                    </td>
                    <td className="mono small break-word">{operation.instance_external_id || "—"}</td>
                    <td className="mono small break-word">{operation.provider_request_id || "—"}</td>
                    <td className="small">
                      {operation.message || "—"}
                      {operation.error_code ? (
                        <>
                          {" "}
                          <code>{operation.error_code}</code>
                        </>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="small muted">
          Operations are for {providerLabel("aws")}, {providerLabel("gcp")} and {providerLabel("oci")}. A failed
          operation means the provider rejected the request; no resource was created by this app in that case.
        </p>
      </Card>
    </div>
  );
}
