import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Alert, Badge, Card, DemoNotice, EmptyState, ErrorState, LoadingState, PageHeader, ProviderBadge, StateBadge } from "../components/ui";
import { formatDate, providerLabel } from "../format";
import type { InstanceRecord, InstancesListResponse, ProviderId } from "../types";

export default function InstancesPage() {
  const { demoModeEnabled, readOnly } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<InstancesListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [providerFilter, setProviderFilter] = useState<string>(searchParams.get("provider") ?? "all");
  const [stateFilter, setStateFilter] = useState<string>("all");
  const [showDemo, setShowDemo] = useState(true);

  const load = useCallback(
    async (refresh: boolean) => {
      setLoading(true);
      setError(null);
      try {
        const result = await apiFetch<InstancesListResponse>(`/api/instances?refresh=${refresh ? "1" : "0"}`);
        setData(result);
      } catch (err) {
        setError(errorMessage(err));
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void load(true);
  }, [load]);

  const instances = data?.instances ?? [];
  const providersPresent = useMemo(
    () => Array.from(new Set(instances.map((item) => item.provider))).sort(),
    [instances],
  );
  const statesPresent = useMemo(
    () => Array.from(new Set(instances.map((item) => item.state))).sort(),
    [instances],
  );
  const filtered = useMemo(
    () =>
      instances.filter((item) => {
        if (!showDemo && item.is_demo) return false;
        if (providerFilter !== "all" && item.provider !== providerFilter) return false;
        if (stateFilter !== "all" && item.state !== stateFilter) return false;
        return true;
      }),
    [instances, showDemo, providerFilter, stateFilter],
  );
  const providerErrors = Object.entries(data?.provider_errors ?? {});

  async function seedDemo() {
    setBusy("seed");
    setNotice(null);
    setError(null);
    try {
      const result = await apiFetch<{ instances: InstanceRecord[]; notice: string }>("/api/instances/demo", {
        method: "POST",
        json: {},
      });
      setNotice(
        result.instances.length > 0
          ? `${result.notice} Seeded ${result.instances.length} demo record(s).`
          : "Demo records already exist for the available providers. No new rows were added.",
      );
      await load(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function clearDemo() {
    setBusy("clear");
    setNotice(null);
    setError(null);
    try {
      const result = await apiFetch<{ removed: number }>("/api/instances/demo", { method: "DELETE" });
      setNotice(`Removed ${result.removed} demo record(s). Real cloud resources were not touched.`);
      await load(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  function changeProvider(value: string) {
    setProviderFilter(value);
    if (value === "all") {
      searchParams.delete("provider");
    } else {
      searchParams.set("provider", value);
    }
    setSearchParams(searchParams, { replace: true });
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow="Inventory"
        title="Instances"
        description="Instances synced from your connected providers, plus clearly labelled simulated demo records."
        actions={
          <>
            <Link to="/app/create" className="btn btn-primary">
              Create instance
            </Link>
            <button type="button" className="btn btn-secondary" onClick={() => void load(true)} disabled={loading}>
              {loading ? "Syncing…" : "Refresh from providers"}
            </button>
          </>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load(true)} /> : null}
      {notice ? <Alert tone="info">{notice}</Alert> : null}
      {providerErrors.length > 0 ? (
        <Alert tone="warning" title="Some providers could not be refreshed">
          <ul className="list-tight">
            {providerErrors.map(([provider, detail]) => (
              <li key={provider}>
                <strong>{providerLabel(provider)}</strong>: {detail.message} <code>({detail.code})</code>
              </li>
            ))}
          </ul>
          <p className="small">Cached data remains visible until a later sync succeeds.</p>
        </Alert>
      ) : null}

      {instances.some((item) => item.is_demo) ? <DemoNotice /> : null}

      <Card
        title="Filters and demo controls"
        subtitle={
          data
            ? `Last synced ${formatDate(data.synced_at)}${data.refreshed ? " (live refresh)" : " (cached view)"}`
            : undefined
        }
      >
        <div className="filter-row">
          <label className="field field-inline">
            <span>Provider</span>
            <select value={providerFilter} onChange={(event) => changeProvider(event.target.value)}>
              <option value="all">All providers</option>
              {Array.from(new Set<ProviderId | string>(["aws", "gcp", "oci", ...providersPresent])).map((provider) => (
                <option key={provider} value={provider}>
                  {providerLabel(provider)}
                </option>
              ))}
            </select>
          </label>
          <label className="field field-inline">
            <span>State</span>
            <select value={stateFilter} onChange={(event) => setStateFilter(event.target.value)}>
              <option value="all">All states</option>
              {statesPresent.map((state) => (
                <option key={state} value={state}>
                  {state}
                </option>
              ))}
            </select>
          </label>
          <label className="checkbox-inline">
            <input type="checkbox" checked={showDemo} onChange={(event) => setShowDemo(event.target.checked)} />
            <span>Show demo records</span>
          </label>
        </div>
        {demoModeEnabled ? (
          <div className="inline-actions wrap">
            {readOnly ? (
              <span className="small muted">
                Read-only showcase: these demo records are pre-seeded for the shared workspace and cannot be changed.
              </span>
            ) : (
              <>
                <button type="button" className="btn btn-secondary btn-small" onClick={() => void seedDemo()} disabled={busy !== null}>
                  {busy === "seed" ? "Seeding demo data…" : "Seed demo instances"}
                </button>
                <button
                  type="button"
                  className="btn btn-danger-outline btn-small"
                  onClick={() => void clearDemo()}
                  disabled={busy !== null || !instances.some((item) => item.is_demo)}
                >
                  {busy === "clear" ? "Clearing…" : "Clear demo records"}
                </button>
                <span className="small muted">Demo mode is enabled. Seeded rows are marked DEMO DATA and never call provider APIs.</span>
              </>
            )}
          </div>
        ) : (
          <p className="small muted">Demo mode is disabled on this server.</p>
        )}
      </Card>

      {loading && !data ? (
        <LoadingState label="Loading instances…" />
      ) : filtered.length === 0 ? (
        <Card>
          <EmptyState title={instances.length === 0 ? "No instances yet" : "No instances match these filters"}>
            {instances.length === 0 ? (
              <>
                <p>
                  Connect a provider and refresh to list real instances, create a new free-tier-eligible instance, or
                  seed clearly labelled demo data to explore the interface.
                </p>
                <div className="inline-actions center">
                  <Link to="/app/providers" className="btn btn-secondary">
                    Connect a provider
                  </Link>
                  <Link to="/app/create" className="btn btn-primary">
                    Create instance
                  </Link>
                </div>
              </>
            ) : (
              <p>Adjust or clear the filters above.</p>
            )}
          </EmptyState>
        </Card>
      ) : (
        <Card title={`Instances (${filtered.length})`} subtitle="Select an instance to view details and guarded lifecycle actions.">
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Provider</th>
                  <th>State</th>
                  <th>Region / zone</th>
                  <th>Machine type</th>
                  <th>Disk</th>
                  <th>IPs</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {filtered.map((instance) => (
                  <tr key={`${instance.provider}-${instance.is_demo ? "demo" : "real"}-${instance.external_id}`}>
                    <td>
                      <div className="row-title">
                        <strong>{instance.name}</strong>
                        {instance.is_demo ? <Badge tone="warn">DEMO DATA</Badge> : null}
                      </div>
                      <span className="small muted mono">{instance.external_id}</span>
                    </td>
                    <td>
                      <ProviderBadge provider={instance.provider} />
                    </td>
                    <td>
                      <StateBadge value={instance.state} />
                    </td>
                    <td>
                      <span>{instance.region || "—"}</span>
                      <br />
                      <span className="small muted">{instance.zone || "—"}</span>
                    </td>
                    <td className="mono">{instance.machine_type || "—"}</td>
                    <td>
                      {instance.disk_gb} GB
                      <br />
                      <span className="small muted">{instance.disk_type || "—"}</span>
                    </td>
                    <td className="small">
                      <span>Private: {instance.private_ip || "—"}</span>
                      <br />
                      <span>Public: {instance.public_ip || "none"}</span>
                    </td>
                    <td>
                      <Link
                        className="btn btn-secondary btn-small"
                        to={`/app/instances/detail?provider=${instance.provider}&external_id=${encodeURIComponent(instance.external_id)}`}
                      >
                        Details
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
