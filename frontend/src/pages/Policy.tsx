import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { Alert, Badge, Card, ErrorState, LoadingState, PageHeader, ProviderBadge } from "../components/ui";
import { formatMemoryMb, humanize, providerLabel } from "../format";
import type { CatalogProvider, MetaResponse, ProviderId } from "../types";

const PROVIDERS: ProviderId[] = ["aws", "gcp", "oci"];

const PILLARS = [
  {
    title: "Explicit allowlists only",
    body: "Only configurations listed in the versioned catalog may be provisioned. Anything not recognised is blocked — never guessed as free.",
  },
  {
    title: "No auto-upgrades or fallbacks",
    body: "The platform never resizes to a larger paid shape, switches regions, or retries with a chargeable option when capacity is unavailable.",
  },
  {
    title: "Verify, or block",
    body: "If free-tier eligibility cannot be verified from the connected account, provisioning is blocked with 'requires verification' rather than assuming $0.",
  },
  {
    title: "Explicit confirmation",
    body: "A passed policy check issues a short-lived, one-time confirmation token. Nothing is provisioned until you confirm, and the policy is re-evaluated at that moment.",
  },
  {
    title: "Public IPs are potentially chargeable",
    body: "Requests for public IPv4 addresses are flagged as potentially chargeable and blocked by default because providers charge for them outside narrow allowances.",
  },
  {
    title: "Honest messaging",
    body: "The app never claims a deployment is '100% free'. It reports what is inside the verified allowlist and lists what could still accrue charges.",
  },
];

function ProviderPolicyCard({ provider, data }: { provider: ProviderId; data: CatalogProvider }) {
  const regions = Array.isArray(data.regions) ? data.regions : [];
  return (
    <Card
      title={providerLabel(provider)}
      subtitle={data.display_name}
      actions={<ProviderBadge provider={provider} />}
    >
      <div className="policy-grid">
        <div>
          <h4>Regions</h4>
          {Array.isArray(data.regions) ? (
            regions.length > 0 ? (
              <ul className="list-tight">
                {regions.map((region) => (
                  <li key={region.id}>
                    <code>{region.id}</code> <span className="small muted">{region.display_name}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small muted">No static region list. Regions come from {data.region_source ?? "the provider"}.</p>
            )
          ) : (
            <p className="small muted">{data.regions}</p>
          )}
          {data.region_source && Array.isArray(data.regions) ? (
            <p className="small muted">Source: {data.region_source}</p>
          ) : null}
        </div>

        <div>
          <h4>Machine types</h4>
          <ul className="list-tight">
            {Object.entries(data.machine_types).map(([id, mt]) => (
              <li key={id}>
                <code>{id}</code>
                <span className="small muted">
                  {" "}
                  — {mt.display_name} · {mt.vcpus} vCPU · {formatMemoryMb(mt.memory_mb)} · {mt.architecture}
                </span>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <h4>Storage</h4>
          <p className="small">
            Disk types:{" "}
            {data.disk_types.map((type) => (
              <Badge key={type} tone="info">
                {type}
              </Badge>
            ))}
          </p>
          {data.max_disk_gb != null ? (
            <p className="small">Maximum disk size: {data.max_disk_gb} GB per volume.</p>
          ) : null}
          {data.min_boot_gb != null ? <p className="small">Minimum boot volume: {data.min_boot_gb} GB.</p> : null}
          {data.max_storage_gb != null ? (
            <p className="small">Maximum total block/boot storage: {data.max_storage_gb} GB.</p>
          ) : null}
        </div>

        <div>
          <h4>Limits &amp; image allowlist</h4>
          {data.max_instances != null ? <p className="small">Free-tier instance cap: {data.max_instances}</p> : null}
          {data.max_micro_instances != null ? (
            <p className="small">Micro instances cap: {data.max_micro_instances}</p>
          ) : null}
          {data.max_a1_ocpus != null ? (
            <p className="small">
              Ampere A1 cap: {data.max_a1_ocpus} OCPU / {data.max_a1_memory_gb} GB memory
            </p>
          ) : null}
          {data.allowed_image_projects ? (
            <p className="small">
              Image projects: <code>{data.allowed_image_projects.join(", ")}</code>
            </p>
          ) : null}
        </div>
      </div>

      <div className="policy-notes">
        <Alert tone="info" title="Verification requirement">
          {data.verification}
        </Alert>
        {data.warnings.length > 0 ? (
          <Alert tone="warning" title="Charge-risk notices">
            <ul className="list-tight">
              {data.warnings.map((warning, index) => (
                <li key={index}>{warning}</li>
              ))}
            </ul>
          </Alert>
        ) : null}
      </div>
    </Card>
  );
}

export default function PolicyPage() {
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setMeta(await apiFetch<MetaResponse>("/api/meta"));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="page">
      <PageHeader
        eyebrow="Cost protection"
        title="Free-tier policy"
        description="This is the exact, versioned catalog the server-side policy engine evaluates for every provisioning request and lifecycle action."
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => void load()} disabled={loading}>
              Reload catalog
            </button>
            <Link to="/app/create" className="btn btn-primary">
              Create instance
            </Link>
          </>
        }
      />

      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      <Alert tone="warning" title="What “eligible” does and does not mean">
        A policy decision of <strong>eligible</strong> means the requested configuration matches this verified allowlist
        and can be provisioned after explicit confirmation. It is <strong>not</strong> a guarantee of zero cost.
        Accounts ineligible for Always Free/Free Tier terms, data egress, public IPv4 addresses, extra volumes beyond
        the stated limits, snapshots and support plans can still be billed directly by the provider. Review provider
        pricing and your account terms before confirming.
      </Alert>

      {loading && !meta ? (
        <LoadingState label="Loading policy catalog…" />
      ) : meta ? (
        <>
          <Card title="Policy guarantees" subtitle={`Catalog version ${meta.catalog.version}`}>
            <dl className="kv-grid">
              <div className="kv">
                <dt>Catalog version</dt>
                <dd className="mono">{meta.catalog.version}</dd>
              </div>
              <div className="kv">
                <dt>Last reviewed</dt>
                <dd>{meta.catalog.last_reviewed}</dd>
              </div>
              <div className="kv">
                <dt>Explicit confirmation</dt>
                <dd>{meta.policy.requires_confirmation ? "Required for every provision" : "Not required"}</dd>
              </div>
              <div className="kv">
                <dt>Automatic upgrades / paid fallbacks</dt>
                <dd>{meta.policy.auto_upgrade_blocked ? "Always blocked" : "Allowed"}</dd>
              </div>
              <div className="kv">
                <dt>Unknown configuration policy</dt>
                <dd>{humanize(meta.policy.unknown_configuration_policy)} (fail closed)</dd>
              </div>
              <div className="kv">
                <dt>Demo mode</dt>
                <dd>{meta.demo_mode_enabled ? "Available, clearly labelled, never calls provider APIs" : "Disabled"}</dd>
              </div>
            </dl>
            <div className="grid grid-3 pillar-grid">
              {PILLARS.map((pillar) => (
                <div key={pillar.title} className="pillar">
                  <h3>{pillar.title}</h3>
                  <p className="small muted">{pillar.body}</p>
                </div>
              ))}
            </div>
          </Card>

          {PROVIDERS.map((provider) => (
            <ProviderPolicyCard
              key={provider}
              provider={provider}
              data={meta.catalog.providers[provider]}
            />
          ))}
        </>
      ) : null}
    </div>
  );
}
