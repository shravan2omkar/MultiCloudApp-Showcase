import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Alert, Badge, Card, DemoNotice, ErrorState, KeyValue, LoadingState, PageHeader, ProviderBadge, StateBadge } from "../components/ui";
import { formatDate, formatJson, humanize, providerLabel, randomIdempotencyKey } from "../format";
import type { ActionResponse, InstanceRecord } from "../types";

type LifecycleAction = "start" | "stop" | "reboot" | "terminate";

export default function InstanceDetailPage() {
  const { readOnly } = useAuth();
  const [searchParams] = useSearchParams();
  const provider = searchParams.get("provider") ?? "";
  const externalId = searchParams.get("external_id") ?? "";
  const [instance, setInstance] = useState<InstanceRecord | null>(null);
  const [source, setSource] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionResult, setActionResult] = useState<ActionResponse | null>(null);
  const [busy, setBusy] = useState<LifecycleAction | null>(null);
  const [confirmTerminate, setConfirmTerminate] = useState(false);
  const [terminated, setTerminated] = useState(false);

  const load = useCallback(async () => {
    if (!provider || !externalId) {
      setError("Missing provider or external_id query parameter.");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await apiFetch<{ instance: InstanceRecord; source: string }>(
        `/api/instances/${encodeURIComponent(provider)}?external_id=${encodeURIComponent(externalId)}`,
      );
      setInstance(result.instance);
      setSource(result.source);
      setTerminated(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [provider, externalId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function runAction(action: LifecycleAction) {
    if (!instance || readOnly) return;
    setBusy(action);
    setActionError(null);
    setActionResult(null);
    try {
      const result = await apiFetch<ActionResponse>("/api/instances/action", {
        method: "POST",
        json: {
          provider: instance.provider,
          external_id: instance.external_id,
          action,
          confirm: action === "terminate",
          idempotency_key: randomIdempotencyKey(action),
        },
      });
      setActionResult(result);
      if (action === "terminate") {
        setTerminated(true);
        setInstance(null);
        setConfirmTerminate(false);
      } else if (result.instance) {
        setInstance(result.instance);
      } else {
        await load();
      }
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  if (loading && !instance && !error) {
    return (
      <div className="page">
        <LoadingState label="Loading instance details…" />
      </div>
    );
  }

  if (error && !instance) {
    return (
      <div className="page">
        <PageHeader eyebrow="Instance" title="Instance details" />
        <ErrorState message={error} onRetry={() => void load()} />
        <Link to="/app/instances" className="btn btn-secondary">
          ← Back to instances
        </Link>
      </div>
    );
  }

  if (terminated) {
    return (
      <div className="page">
        <PageHeader eyebrow="Instance" title="Termination requested" />
        {actionResult ? (
          <Alert tone="success" title={actionResult.demo ? "Demo record removed" : "Provider accepted termination request"}>
            <p>{actionResult.operation.message}</p>
            {actionResult.demo ? (
              <p className="small">This was a simulated demo record; no cloud provider was contacted.</p>
            ) : null}
          </Alert>
        ) : null}
        <Link to="/app/instances" className="btn btn-primary">
          Back to instances
        </Link>
      </div>
    );
  }

  if (!instance) return null;

  const isDemo = instance.is_demo;

  return (
    <div className="page">
      <PageHeader
        eyebrow="Instance details"
        title={instance.name}
        description={
          <span className="row-title">
            <ProviderBadge provider={instance.provider} />
            <span className="mono small">{instance.external_id}</span>
            <StateBadge value={instance.state} />
            {isDemo ? <Badge tone="warn">DEMO DATA</Badge> : null}
          </span>
        }
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => void load()} disabled={busy !== null}>
              Refresh
            </button>
            <Link to="/app/instances" className="btn btn-ghost">
              ← Inventory
            </Link>
          </>
        }
      />

      {isDemo ? <DemoNotice /> : null}
      {readOnly ? (
        <Alert tone="info" title="Read-only showcase">
          Lifecycle actions are disabled in the public showcase workspace. Nothing can be started, stopped, rebooted or
          terminated.
        </Alert>
      ) : null}
      {source === "demo" ? (
        <Alert tone="warning">
          Loaded from local demo records. No cloud provider was queried, and lifecycle actions below only mutate the
          demo row.
        </Alert>
      ) : null}
      {actionError ? (
        <Alert tone="danger" title="Action failed">
          {actionError}
        </Alert>
      ) : null}
      {actionResult ? (
        <Alert tone="success" title={actionResult.demo ? "Demo action recorded" : "Provider request accepted"}>
          <p>{actionResult.operation.message}</p>
          <p className="small">
            Status: <strong>{humanize(actionResult.operation.status)}</strong>
            {actionResult.operation.provider_request_id ? (
              <>
                {" "}
                · Provider request ID: <code>{actionResult.operation.provider_request_id}</code>
              </>
            ) : null}
          </p>
        </Alert>
      ) : null}

      <div className="grid grid-2">
        <Card title="Instance metadata" subtitle="Details from the synced provider inventory record.">
          <dl className="kv-grid">
            <KeyValue label="Provider">{providerLabel(instance.provider)}</KeyValue>
            <KeyValue label="External ID">
              <span className="mono break-word">{instance.external_id}</span>
            </KeyValue>
            <KeyValue label="Name">{instance.name}</KeyValue>
            <KeyValue label="Data source">{isDemo ? "Demo data (simulated)" : "Provider inventory"}</KeyValue>
            <KeyValue label="State">
              <StateBadge value={instance.state} />
            </KeyValue>
            <KeyValue label="Region">{instance.region || "—"}</KeyValue>
            <KeyValue label="Zone / availability domain">{instance.zone || "—"}</KeyValue>
            <KeyValue label="Machine type">
              <span className="mono">{instance.machine_type || "—"}</span>
            </KeyValue>
            <KeyValue label="Architecture">{instance.architecture || "—"}</KeyValue>
            <KeyValue label="Private IP">
              <span className="mono">{instance.private_ip || "—"}</span>
            </KeyValue>
            <KeyValue label="Public IP">
              <span className="mono">{instance.public_ip || "none"}</span>
            </KeyValue>
            <KeyValue label="Boot disk">
              {instance.disk_gb} GB · {instance.disk_type || "unknown"}
            </KeyValue>
            <KeyValue label="Last synced">{formatDate(instance.last_synced_at)}</KeyValue>
            <KeyValue label="Demo label">{instance.demo_label ?? "—"}</KeyValue>
          </dl>
          <details className="details-block">
            <summary>Provider metadata</summary>
            <pre>{formatJson(instance.provider_metadata)}</pre>
          </details>
        </Card>

        <Card
          title="Lifecycle actions"
          subtitle="Power actions (start/reboot) are allowed only for machine types and regions inside the verified free-tier catalog. Stop and terminate are always allowed."
        >
          {isDemo ? (
            <Alert tone="warning" title="Simulation only">
              These buttons update the local demo record. They do not call any cloud provider API and do not create,
              start or stop real resources.
            </Alert>
          ) : (
            <Alert tone="info" title="Free-tier guard">
              Starting or rebooting a non-catalog or non-allowlisted instance is blocked by the server-side policy
              engine. The app never upgrades, resizes or switches to a paid shape automatically.
            </Alert>
          )}

          <div className="action-grid">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void runAction("start")}
              disabled={readOnly || busy !== null}
            >
              {busy === "start" ? "Starting…" : "Start"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void runAction("stop")}
              disabled={readOnly || busy !== null}
            >
              {busy === "stop" ? "Stopping…" : "Stop"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void runAction("reboot")}
              disabled={readOnly || busy !== null}
            >
              {busy === "reboot" ? "Rebooting…" : "Reboot"}
            </button>
            <button
              type="button"
              className="btn btn-danger-outline"
              onClick={() => setConfirmTerminate(true)}
              disabled={readOnly || busy !== null}
            >
              Terminate…
            </button>
          </div>

          {confirmTerminate ? (
            <div className="confirm-box danger-box">
              <p>
                <strong>Terminate {instance.name}?</strong> This asks {providerLabel(instance.provider)} to terminate
                the instance. This action is irreversible and requires explicit confirmation.
              </p>
              <div className="inline-actions">
                <button
                  type="button"
                  className="btn btn-danger"
                  onClick={() => void runAction("terminate")}
                  disabled={readOnly || busy !== null}
                >
                  {busy === "terminate" ? "Terminating…" : "Confirm terminate"}
                </button>
                <button type="button" className="btn btn-ghost" onClick={() => setConfirmTerminate(false)}>
                  Cancel
                </button>
              </div>
            </div>
          ) : null}

          {actionResult?.operation ? (
            <div className="operation-box">
              <h3>Last operation</h3>
              <dl className="kv-grid">
                <KeyValue label="Operation ID">
                  <span className="mono small">{actionResult.operation.id}</span>
                </KeyValue>
                <KeyValue label="Action">{humanize(actionResult.operation.action)}</KeyValue>
                <KeyValue label="Status">
                  <StateBadge value={actionResult.operation.status} />
                </KeyValue>
                <KeyValue label="Provider request ID">
                  <span className="mono small">{actionResult.operation.provider_request_id ?? "—"}</span>
                </KeyValue>
                <KeyValue label="Recorded">{formatDate(actionResult.operation.created_at)}</KeyValue>
              </dl>
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
