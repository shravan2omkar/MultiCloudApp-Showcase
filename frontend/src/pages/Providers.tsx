import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { apiFetch, errorMessage } from "../api";
import { useAuth } from "../auth";
import { Alert, Card, ErrorState, LoadingState, PageHeader, ProviderBadge, StateBadge } from "../components/ui";
import { formatDate, providerLabel, providerLongName } from "../format";
import type { AccountEligibility, CredentialInfo, ProviderId } from "../types";

const PROVIDERS: ProviderId[] = ["aws", "gcp", "oci"];

const PROVIDER_SUMMARY: Record<ProviderId, string> = {
  aws: "Connect an IAM user access key scoped to EC2 read/launch/start/stop/reboot/terminate and STS GetCallerIdentity. No root credentials.",
  gcp: "Connect a dedicated service account key with Compute Engine access and Cloud Billing read access so eligibility can be verified.",
  oci: "Connect an API signing key for a least-privilege IAM user in a compartment that already has a VCN/subnet. The app never creates networking resources.",
};

const DOC_LINKS: Record<ProviderId, string> = {
  aws: "docs/AWS_SETUP.md",
  gcp: "docs/GCP_SETUP.md",
  oci: "docs/OCI_SETUP.md",
};

const EMPTY_FORM: Record<ProviderId, Record<string, string>> = {
  aws: { aws_access_key_id: "", aws_secret_access_key: "", aws_session_token: "" },
  gcp: { service_account_json: "", project_id: "" },
  oci: {
    tenancy_ocid: "",
    user_ocid: "",
    fingerprint: "",
    private_key: "",
    region: "",
    compartment_ocid: "",
    passphrase: "",
  },
};

const FIELD_LABELS: Record<string, string> = {
  aws_access_key_id: "Access key ID",
  aws_secret_access_key: "Secret access key",
  aws_session_token: "Session token (optional)",
  service_account_json: "Service account key JSON",
  project_id: "Project ID (optional if present in JSON)",
  tenancy_ocid: "Tenancy OCID",
  user_ocid: "User OCID",
  fingerprint: "API key fingerprint",
  private_key: "Private key (PEM)",
  region: "Home region (e.g. ap-mumbai-1)",
  compartment_ocid: "Compartment OCID (optional, defaults to tenancy)",
  passphrase: "Key passphrase (optional)",
};

export default function ProvidersPage() {
  const { readOnly } = useAuth();
  const [credentials, setCredentials] = useState<CredentialInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ProviderId>("aws");
  const [forms, setForms] = useState<Record<ProviderId, Record<string, string>>>({
    aws: { ...EMPTY_FORM.aws },
    gcp: { ...EMPTY_FORM.gcp },
    oci: { ...EMPTY_FORM.oci },
  });
  const [labels, setLabels] = useState<Record<ProviderId, string>>({ aws: "", gcp: "", oci: "" });
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ tone: "success" | "danger" | "warning" | "info"; text: string } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<ProviderId | null>(null);
  const [eligibility, setEligibility] = useState<Partial<Record<ProviderId, AccountEligibility>>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const result = await apiFetch<{ credentials: CredentialInfo[] }>("/api/credentials");
      setCredentials(result.credentials);
    } catch (err) {
      setLoadError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function updateField(provider: ProviderId, field: string, value: string) {
    setForms((current) => ({ ...current, [provider]: { ...current[provider], [field]: value } }));
  }

  function credentialById(provider: ProviderId): CredentialInfo | undefined {
    return credentials.find((item) => item.provider === provider);
  }

  async function handleConnect(event: FormEvent, provider: ProviderId) {
    event.preventDefault();
    if (readOnly) return;
    setMessage(null);
    const raw = forms[provider];
    const credentialsPayload: Record<string, string> = {};
    for (const [key, value] of Object.entries(raw)) {
      if (value.trim()) credentialsPayload[key] = value.trim();
    }
    if (provider === "gcp" && credentialsPayload.service_account_json) {
      // Keep PEM newlines intact: only trim the outer whitespace.
      credentialsPayload.service_account_json = raw.service_account_json.trim();
    }
    if (provider === "oci" && credentialsPayload.private_key) {
      credentialsPayload.private_key = raw.private_key.trim();
    }
    setBusy(`connect-${provider}`);
    try {
      const result = await apiFetch<{ credential: CredentialInfo }>("/api/credentials", {
        method: "POST",
        json: { provider, label: labels[provider].trim(), credentials: credentialsPayload },
      });
      setMessage({
        tone: "success",
        text: `${providerLabel(provider)} credential validated and stored encrypted (${result.credential.message}).`,
      });
      setForms((current) => ({ ...current, [provider]: { ...EMPTY_FORM[provider] } }));
      setLabels((current) => ({ ...current, [provider]: "" }));
      setEligibility((current) => ({ ...current, [provider]: undefined }));
      await load();
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(null);
    }
  }

  async function handleValidate(provider: ProviderId) {
    if (readOnly) return;
    setMessage(null);
    setBusy(`validate-${provider}`);
    try {
      const result = await apiFetch<{ valid: boolean; credential: CredentialInfo }>(
        `/api/credentials/${provider}/validate`,
        { method: "POST" },
      );
      setMessage({
        tone: result.valid ? "success" : "warning",
        text: `${providerLabel(provider)} validation ${result.valid ? "succeeded" : "failed"}: ${result.credential.message}`,
      });
      await load();
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(null);
    }
  }

  async function handleEligibility(provider: ProviderId) {
    setMessage(null);
    setBusy(`eligibility-${provider}`);
    try {
      const result = await apiFetch<{ eligibility: AccountEligibility }>(`/api/providers/${provider}/eligibility`);
      setEligibility((current) => ({ ...current, [provider]: result.eligibility }));
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(null);
    }
  }

  async function handleDelete(provider: ProviderId) {
    if (readOnly) return;
    setMessage(null);
    setBusy(`delete-${provider}`);
    try {
      await apiFetch<{ ok: boolean }>(`/api/credentials/${provider}`, { method: "DELETE" });
      setConfirmDelete(null);
      setEligibility((current) => ({ ...current, [provider]: undefined }));
      setMessage({
        tone: "success",
        text: `${providerLabel(provider)} credential removed. Credentials are deleted from the vault; cached real instances were cleared. Instances in the cloud were not changed.`,
      });
      await load();
    } catch (err) {
      setMessage({ tone: "danger", text: errorMessage(err) });
    } finally {
      setBusy(null);
    }
  }

  const activeCredential = credentialById(selected);

  return (
    <div className="page">
      <PageHeader
        eyebrow="Providers"
        title="Connect cloud providers"
        description="Select a provider, connect least-privilege credentials, and validate them before using any resource workflow."
      />

      {readOnly ? (
        <Alert tone="warning" title="Read-only showcase">
          Cloud provider connections are disabled in the public showcase workspace. No credentials can be entered or
          stored and no provider API is called. Sign in with a configured OAuth account to connect your own provider.
        </Alert>
      ) : null}
      {message ? (
        <Alert tone={message.tone === "success" ? "success" : message.tone === "danger" ? "danger" : message.tone === "warning" ? "warning" : "info"}>
          {message.text}
        </Alert>
      ) : null}
      {loadError ? <ErrorState message={loadError} onRetry={() => void load()} /> : null}

      <div className="provider-tabs" role="tablist" aria-label="Cloud providers">
        {PROVIDERS.map((provider) => {
          const credential = credentialById(provider);
          return (
            <button
              key={provider}
              type="button"
              role="tab"
              aria-selected={selected === provider}
              className={`provider-tab ${selected === provider ? "provider-tab-active" : ""}`}
              onClick={() => setSelected(provider)}
            >
              <span className="row-title">
                <ProviderBadge provider={provider} />
                <strong>{providerLabel(provider)}</strong>
              </span>
              <span className="small muted">{credential ? `Connected · ${credential.status}` : "Not connected"}</span>
            </button>
          );
        })}
      </div>

      {loading && credentials.length === 0 ? (
        <LoadingState label="Loading credentials…" />
      ) : (
        <div className="grid grid-provider">
          <Card
            title={`${providerLongName(selected)} credential`}
            subtitle={PROVIDER_SUMMARY[selected]}
          >
            {activeCredential ? (
              <div className="connected-panel">
                <Alert tone="success" title="Credential connected">
                  <div className="kv-list">
                    <div className="kv">
                      <dt>Label</dt>
                      <dd>{activeCredential.label || "—"}</dd>
                    </div>
                    <div className="kv">
                      <dt>Status</dt>
                      <dd>
                        <StateBadge value={activeCredential.status} />
                      </dd>
                    </div>
                    <div className="kv">
                      <dt>Last validated</dt>
                      <dd>{formatDate(activeCredential.last_validated_at)}</dd>
                    </div>
                    <div className="kv">
                      <dt>Provider message</dt>
                      <dd>{activeCredential.message || "—"}</dd>
                    </div>
                    {Object.entries(activeCredential.metadata).map(([key, value]) => (
                      <div className="kv" key={key}>
                        <dt>{key}</dt>
                        <dd className="mono break-word">{Array.isArray(value) ? value.join(", ") : String(value)}</dd>
                      </div>
                    ))}
                  </div>
                </Alert>

                <div className="inline-actions wrap">
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => void handleValidate(selected)}
                    disabled={readOnly || busy !== null}
                  >
                    {busy === `validate-${selected}` ? "Validating…" : "Re-validate stored credential"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => void handleEligibility(selected)}
                    disabled={busy !== null}
                  >
                    {busy === `eligibility-${selected}` ? "Checking…" : "Check account eligibility"}
                  </button>
                  <Link to="/app/create" className="btn btn-primary">
                    Create an instance
                  </Link>
                </div>

                {eligibility[selected] ? (
                  <Alert
                    tone={
                      eligibility[selected]!.status === "verified"
                        ? "success"
                        : eligibility[selected]!.status === "requires_verification"
                          ? "warning"
                          : "danger"
                    }
                    title={`Eligibility: ${eligibility[selected]!.status.replace(/_/g, " ")}`}
                  >
                    <p>{eligibility[selected]!.message}</p>
                    <p className="small muted">Source: {eligibility[selected]!.source}</p>
                  </Alert>
                ) : null}

                <div className="danger-zone">
                  {confirmDelete === selected ? (
                    <div className="confirm-box">
                      <p>
                        <strong>Disconnect {providerLabel(selected)}?</strong> This removes the stored credential and
                        cached real instance rows for this provider. Cloud resources themselves are not modified.
                      </p>
                      <div className="inline-actions">
                        <button
                          type="button"
                          className="btn btn-danger"
                          onClick={() => void handleDelete(selected)}
                          disabled={busy !== null}
                        >
                          {busy === `delete-${selected}` ? "Disconnecting…" : "Yes, disconnect"}
                        </button>
                        <button type="button" className="btn btn-ghost" onClick={() => setConfirmDelete(null)}>
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button type="button" className="btn btn-danger-outline" onClick={() => setConfirmDelete(selected)} disabled={readOnly}>
                      Disconnect {providerLabel(selected)}
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <form className="form-stack" onSubmit={(event) => void handleConnect(event, selected)}>
                <label className="field">
                  <span>Label (optional)</span>
                  <input
                    type="text"
                    maxLength={80}
                    placeholder={`e.g. ${providerLabel(selected)} personal`}
                    value={labels[selected]}
                    onChange={(event) => setLabels((current) => ({ ...current, [selected]: event.target.value }))}
                  />
                </label>
                {Object.keys(EMPTY_FORM[selected]).map((field) => {
                  const isLong =
                    field === "service_account_json" || field === "private_key";
                  const isSecret =
                    field === "aws_secret_access_key" ||
                    field === "aws_session_token" ||
                    field === "private_key" ||
                    field === "passphrase" ||
                    field === "service_account_json";
                  return (
                    <label className="field" key={field}>
                      <span>{FIELD_LABELS[field] ?? field}</span>
                      {isLong ? (
                        <textarea
                          rows={field === "private_key" ? 4 : 6}
                          className="mono"
                          spellCheck={false}
                          autoComplete="off"
                          value={forms[selected][field]}
                          onChange={(event) => updateField(selected, field, event.target.value)}
                          required={field === "service_account_json" || field === "private_key"}
                        />
                      ) : (
                        <input
                          type={isSecret ? "password" : "text"}
                          autoComplete="off"
                          spellCheck={false}
                          value={forms[selected][field]}
                          onChange={(event) => updateField(selected, field, event.target.value)}
                          required={
                            ["aws_access_key_id", "aws_secret_access_key", "tenancy_ocid", "user_ocid", "fingerprint", "region"].includes(field)
                          }
                        />
                      )}
                    </label>
                  );
                })}
                <Alert tone="info" title="Credential handling">
                  Credentials are sent over HTTPS in a request body, validated directly with {providerLabel(selected)}, and
                  stored encrypted with AES-256-GCM. They are never returned by the API, logged, or placed in audit
                  details, and this form is cleared after connecting.
                </Alert>
                <button type="submit" className="btn btn-primary" disabled={readOnly || busy !== null}>
                  {busy === `connect-${selected}` ? "Validating with provider…" : readOnly ? "Connections disabled in showcase" : `Validate & connect ${providerLabel(selected)}`}
                </button>
                <p className="small muted">
                  Setup guide: <code>{DOC_LINKS[selected]}</code> in the repository docs folder. Never use root account
                  keys or broad administrator credentials.
                </p>
              </form>
            )}
          </Card>

          <Card title="Credential vault" subtitle="Only non-secret metadata is shown for connected providers.">
            {credentials.length === 0 ? (
              <p className="muted">No providers connected yet. Choose a provider and validate a least-privilege credential to begin.</p>
            ) : (
              <ul className="provider-list">
                {credentials.map((credential) => (
                  <li key={credential.provider} className="provider-row">
                    <div>
                      <div className="row-title">
                        <ProviderBadge provider={credential.provider} />
                        <strong>{credential.label || providerLabel(credential.provider)}</strong>
                      </div>
                      <p className="small muted">
                        Updated {formatDate(credential.updated_at)} · Validated {formatDate(credential.last_validated_at)}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      onClick={() => setSelected(credential.provider)}
                    >
                      Details
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="divider">
              <span>Why least privilege?</span>
            </div>
            <ul className="list-tight small">
              <li>Each provider adapter only calls operations needed for the workflows in this app.</li>
              <li>Disconnecting deletes the ciphertext row; keys cannot be retrieved after removal.</li>
              <li>Rotating the server master key requires reconnecting stored credentials.</li>
              <li>Account eligibility is checked separately from credential validity; unverified accounts are blocked from provisioning.</li>
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}
