import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, apiFetch, errorMessage } from "../api";
import { useAuth } from "../auth";
import { PolicyDecisionView } from "../components/PolicyDecisionView";
import { Alert, Badge, Card, KeyValue, LoadingState, PageHeader, StateBadge } from "../components/ui";
import { formatDate, formatMemoryMb, humanize, providerLabel, randomIdempotencyKey } from "../format";
import type {
  AccountEligibility,
  ConfirmResponse,
  CreatePlanResponse,
  CreateSpecInput,
  CredentialInfo,
  ImageOption,
  MachineType,
  MetaResponse,
  ProviderId,
  Region,
} from "../types";

const STEPS = [
  "Provider",
  "Eligibility",
  "Instance name",
  "Region",
  "Zone / AD",
  "Machine type",
  "Image",
  "Storage",
  "Networking",
  "Review & confirm",
] as const;

const PROVIDERS: ProviderId[] = ["aws", "gcp", "oci"];
const NAME_RE = /^[a-z][a-z0-9-]{0,61}[a-z0-9]$/;

const DEFAULT_DISK: Record<ProviderId, { type: string; gb: number }> = {
  aws: { type: "gp3", gb: 8 },
  gcp: { type: "pd-standard", gb: 10 },
  oci: { type: "boot", gb: 50 },
};

function initialName(): string {
  return `vm-${Math.random().toString(36).slice(2, 7)}`;
}

export default function CreateInstancePage() {
  const { demoModeEnabled, readOnly } = useAuth();
  const [step, setStep] = useState(0);
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [credentials, setCredentials] = useState<CredentialInfo[]>([]);
  const [metaError, setMetaError] = useState<string | null>(null);

  const [provider, setProvider] = useState<ProviderId | "">("");
  const [name, setName] = useState(initialName());
  const [region, setRegion] = useState("");
  const [zone, setZone] = useState("");
  const [machineType, setMachineType] = useState("");
  const [imageId, setImageId] = useState("");
  const [diskType, setDiskType] = useState("");
  const [diskGb, setDiskGb] = useState("8");
  const [assignPublicIp, setAssignPublicIp] = useState(false);
  const [subnetId, setSubnetId] = useState("");
  const [securityGroupIds, setSecurityGroupIds] = useState("");
  const [showAdvancedNetwork, setShowAdvancedNetwork] = useState(false);

  const [eligibility, setEligibility] = useState<AccountEligibility | null>(null);
  const [eligibilityLoading, setEligibilityLoading] = useState(false);
  const [eligibilityError, setEligibilityError] = useState<string | null>(null);
  const [regions, setRegions] = useState<Region[]>([]);
  const [regionsLoading, setRegionsLoading] = useState(false);
  const [regionsError, setRegionsError] = useState<string | null>(null);
  const [machineTypes, setMachineTypes] = useState<MachineType[]>([]);
  const [machineTypesLoading, setMachineTypesLoading] = useState(false);
  const [machineTypesError, setMachineTypesError] = useState<string | null>(null);
  const [images, setImages] = useState<ImageOption[]>([]);
  const [imagesLoading, setImagesLoading] = useState(false);
  const [imagesError, setImagesError] = useState<string | null>(null);

  const [plan, setPlan] = useState<CreatePlanResponse | null>(null);
  const [planning, setPlanning] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [result, setResult] = useState<ConfirmResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiFetch<MetaResponse>("/api/meta")
      .then((data) => {
        if (!cancelled) setMeta(data);
      })
      .catch((err) => {
        if (!cancelled) setMetaError(errorMessage(err));
      });
    apiFetch<{ credentials: CredentialInfo[] }>("/api/credentials")
      .then((data) => {
        if (!cancelled) setCredentials(data.credentials);
      })
      .catch(() => {
        /* credential errors surface when the provider step is evaluated */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const connectedProviders = useMemo(
    () => new Set(credentials.map((credential) => credential.provider)),
    [credentials],
  );

  const catalogProvider = provider && meta ? meta.catalog.providers[provider] : null;
  const diskTypes = catalogProvider?.disk_types ?? (provider ? [DEFAULT_DISK[provider].type] : []);
  const maxDiskGb = provider === "oci" ? catalogProvider?.max_storage_gb ?? 200 : catalogProvider?.max_disk_gb ?? 30;
  const minDiskGb = provider === "oci" ? catalogProvider?.min_boot_gb ?? 50 : 1;

  const selectedRegion = regions.find((item) => item.id === region);
  const selectedMachine = machineTypes.find((item) => item.id === machineType);
  const selectedImage = images.find((item) => item.id === imageId);

  // Reset everything downstream whenever the provider changes.
  function chooseProvider(next: ProviderId) {
    if (next === provider) return;
    setProvider(next);
    setEligibility(null);
    setEligibilityError(null);
    setRegions([]);
    setRegionsError(null);
    setMachineTypes([]);
    setImages([]);
    setRegion("");
    setZone("");
    setMachineType("");
    setImageId("");
    setDiskType(DEFAULT_DISK[next].type);
    setDiskGb(String(DEFAULT_DISK[next].gb));
    setSubnetId("");
    setSecurityGroupIds("");
    setAssignPublicIp(false);
    setShowAdvancedNetwork(false);
    setPlan(null);
    setConfirmChecked(false);
    setConfirmError(null);
    setResult(null);
  }

  // Any change to the requested spec invalidates an existing plan / confirmation.
  useEffect(() => {
    setPlan(null);
    setConfirmChecked(false);
    setConfirmError(null);
    setResult(null);
  }, [provider, name, region, zone, machineType, imageId, diskType, diskGb, assignPublicIp, subnetId, securityGroupIds]);

  // Step 1: eligibility
  useEffect(() => {
    if (step !== 1 || !provider) return;
    let cancelled = false;
    setEligibilityLoading(true);
    setEligibilityError(null);
    setEligibility(null);
    apiFetch<{ eligibility: AccountEligibility }>(`/api/providers/${provider}/eligibility`)
      .then((data) => {
        if (!cancelled) setEligibility(data.eligibility);
      })
      .catch((err) => {
        if (!cancelled) setEligibilityError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setEligibilityLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [step, provider]);

  // Step 3: regions
  useEffect(() => {
    if (step !== 3 || !provider) return;
    let cancelled = false;
    setRegionsLoading(true);
    setRegionsError(null);
    apiFetch<{ regions: Region[] }>(`/api/providers/${provider}/regions`)
      .then((data) => {
        if (cancelled) return;
        const eligible = data.regions.filter((item) => item.free_tier_eligible);
        setRegions(eligible);
        if (eligible.length === 1) {
          setRegion((current) => current || eligible[0].id);
        }
      })
      .catch((err) => {
        if (!cancelled) setRegionsError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setRegionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [step, provider]);

  // Step 5: machine types for the chosen region
  useEffect(() => {
    if (step !== 5 || !provider || !region) return;
    let cancelled = false;
    setMachineTypesLoading(true);
    setMachineTypesError(null);
    apiFetch<{ machine_types: MachineType[] }>(
      `/api/providers/${provider}/machine-types?region=${encodeURIComponent(region)}`,
    )
      .then((data) => {
        if (cancelled) return;
        setMachineTypes(data.machine_types);
        setMachineType((current) =>
          data.machine_types.some((item) => item.id === current) ? current : "",
        );
      })
      .catch((err) => {
        if (!cancelled) setMachineTypesError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setMachineTypesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [step, provider, region]);

  // Step 6: images for the chosen region
  useEffect(() => {
    if (step !== 6 || !provider || !region) return;
    let cancelled = false;
    setImagesLoading(true);
    setImagesError(null);
    apiFetch<{ images: ImageOption[] }>(`/api/providers/${provider}/images?region=${encodeURIComponent(region)}`)
      .then((data) => {
        if (cancelled) return;
        setImages(data.images);
        setImageId((current) => (data.images.some((item) => item.id === current) ? current : ""));
      })
      .catch((err) => {
        if (!cancelled) setImagesError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setImagesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [step, provider, region]);

  const diskNumber = Number(diskGb);
  const diskValid =
    diskType.length > 0 &&
    Number.isInteger(diskNumber) &&
    diskNumber >= minDiskGb &&
    diskNumber <= maxDiskGb;

  const stepErrors: Record<number, string | null> = useMemo(
    () => ({
      0:
        !provider
          ? "Select a provider."
          : !connectedProviders.has(provider)
            ? `Connect and validate a ${providerLabel(provider)} credential first on the Providers page.`
            : null,
      1:
        eligibilityLoading
          ? null
          : eligibilityError
            ? eligibilityError
            : !eligibility
              ? "Eligibility has not been checked yet."
              : eligibility.status === "verified"
                ? null
                : `Account eligibility is '${eligibility.status.replace(/_/g, " ")}'. Provisioning is blocked until verification succeeds.`,
      2: NAME_RE.test(name) ? null : "Use 2–63 lowercase letters, digits or hyphens, starting with a letter.",
      3: region ? null : "Select an eligible region.",
      4: null,
      5: machineType ? null : "Select a machine type from the verified free-tier catalog.",
      6: imageId ? null : "Select an image.",
      7: diskValid ? null : `Choose a disk type and size between ${minDiskGb} and ${maxDiskGb} GB.`,
      8: null,
      9: null,
    }),
    [
      provider,
      connectedProviders,
      eligibilityLoading,
      eligibilityError,
      eligibility,
      name,
      region,
      machineType,
      imageId,
      diskValid,
      minDiskGb,
      maxDiskGb,
    ],
  );

  const currentError = stepErrors[step];
  const canGoNext = step < STEPS.length - 1 && !currentError;

  function goNext() {
    if (canGoNext) setStep((current) => Math.min(STEPS.length - 1, current + 1));
  }

  function goBack() {
    setStep((current) => Math.max(0, current - 1));
  }

  function buildSpec(): CreateSpecInput {
    const spec: CreateSpecInput = {
      name,
      region,
      zone: zone.trim() || null,
      machine_type: machineType,
      image_id: imageId,
      disk_type: diskType,
      disk_gb: Number(diskGb),
      assign_public_ip: assignPublicIp,
    };
    if (subnetId.trim()) spec.subnet_id = subnetId.trim();
    if (provider === "aws" && securityGroupIds.trim()) {
      spec.security_group_ids = securityGroupIds
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
    }
    return spec;
  }

  async function runPolicyCheck() {
    if (!provider || readOnly) return;
    setPlanning(true);
    setPlanError(null);
    setConfirmError(null);
    setResult(null);
    setConfirmChecked(false);
    try {
      const response = await apiFetch<CreatePlanResponse>("/api/instances/plan", {
        method: "POST",
        json: { provider, spec: buildSpec() },
      });
      setPlan(response);
    } catch (err) {
      setPlan(null);
      setPlanError(errorMessage(err));
    } finally {
      setPlanning(false);
    }
  }

  async function confirmProvision() {
    if (readOnly || !plan?.confirmation_token || !plan.allowed || !confirmChecked) return;
    setConfirming(true);
    setConfirmError(null);
    try {
      const response = await apiFetch<ConfirmResponse>("/api/instances/confirm", {
        method: "POST",
        json: {
          confirmation_token: plan.confirmation_token,
          idempotency_key: randomIdempotencyKey("create"),
        },
      });
      setResult(response);
    } catch (err) {
      const code = err instanceof ApiError ? err.code : "";
      setConfirmError(errorMessage(err));
      if (code === "policy_blocked" || code === "invalid_confirmation" || code === "confirmation_used" || code === "confirmation_expired") {
        setPlan(null);
      }
    } finally {
      setConfirming(false);
    }
  }

  function startOver() {
    setStep(0);
    setProvider("");
    setEligibility(null);
    setRegions([]);
    setMachineTypes([]);
    setImages([]);
    setRegion("");
    setZone("");
    setMachineType("");
    setImageId("");
    setDiskType("");
    setDiskGb("8");
    setAssignPublicIp(false);
    setSubnetId("");
    setSecurityGroupIds("");
    setShowAdvancedNetwork(false);
    setName(initialName());
    setPlan(null);
    setPlanError(null);
    setConfirmError(null);
    setConfirmChecked(false);
    setResult(null);
  }

  if (metaError) {
    return (
      <div className="page">
        <PageHeader eyebrow="Provisioning" title="Create instance" />
        <Alert tone="danger" title="Policy catalog unavailable">
          {metaError}
        </Alert>
      </div>
    );
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow="Policy-gated provisioning"
        title="Create instance"
        description="A 10-step wizard. Every option is checked against the server-side free-tier policy and nothing is provisioned without explicit confirmation."
        actions={
          <button type="button" className="btn btn-ghost" onClick={startOver} disabled={planning || confirming}>
            Start over
          </button>
        }
      />

      {demoModeEnabled ? (
        <Alert tone="info" title="Demo mode">
          Demo mode is enabled for exploring the inventory. The wizard only provisions through real connected provider
          credentials; it never creates demo rows.
        </Alert>
      ) : null}
      {readOnly ? (
        <Alert tone="warning" title="Read-only showcase">
          Provisioning is disabled in the public showcase workspace. No cloud provider is connected and no credentials
          can be stored; the live provisioning flow requires signing in with a configured OAuth account.
        </Alert>
      ) : null}

      <ol className="stepper" aria-label="Create instance steps">
        {STEPS.map((label, index) => (
          <li
            key={label}
            className={`stepper-item ${index === step ? "stepper-active" : ""} ${index < step ? "stepper-done" : ""}`}
            aria-current={index === step ? "step" : undefined}
          >
            <button
              type="button"
              className="stepper-button"
              onClick={() => {
                if (index <= step) setStep(index);
              }}
              disabled={index > step || planning || confirming}
            >
              <span className="stepper-number">{index + 1}</span>
              <span className="stepper-label">{label}</span>
            </button>
          </li>
        ))}
      </ol>

      <Card title={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}`}>
        {step === 0 ? (
          <div className="form-stack">
            <p className="muted">
              Choose the cloud provider for this instance. You can only continue with a provider whose credential is
              connected and validated.
            </p>
            <div className="choice-grid">
              {PROVIDERS.map((providerId) => {
                const connected = connectedProviders.has(providerId);
                return (
                  <button
                    key={providerId}
                    type="button"
                    className={`choice-card ${provider === providerId ? "choice-card-selected" : ""}`}
                    onClick={() => chooseProvider(providerId)}
                  >
                    <span className="row-title">
                      <span className={`provider-badge provider-${providerId}`}>{providerId.toUpperCase()}</span>
                      <strong>{providerLabel(providerId)}</strong>
                    </span>
                    <span className="small muted">
                      {connected ? "Credential connected" : "Not connected — connect on Providers page"}
                    </span>
                  </button>
                );
              })}
            </div>
            {provider && !connectedProviders.has(provider) ? (
              <Alert tone="warning" title="Credential required">
                <Link to="/app/providers" className="btn btn-primary btn-small">
                  Connect {providerLabel(provider)}
                </Link>
              </Alert>
            ) : null}
          </div>
        ) : null}

        {step === 1 && provider ? (
          <div className="form-stack">
            <p className="muted">
              The server checks whether {providerLabel(provider)} free-tier eligibility can be verified for your
              connected account. Unverifiable accounts are blocked by default.
            </p>
            {eligibilityLoading ? <LoadingState label="Checking account eligibility…" /> : null}
            {eligibilityError ? (
              <Alert tone="danger" title="Eligibility check failed">
                <p>{eligibilityError}</p>
                <button type="button" className="btn btn-secondary btn-small" onClick={() => setStep(1)}>
                  You can go back and try again
                </button>
              </Alert>
            ) : null}
            {eligibility ? (
              <>
                <div className="row-title">
                  <StateBadge value={eligibility.status} />
                  <span className="small muted">Source: {eligibility.source}</span>
                </div>
                <Alert
                  tone={
                    eligibility.status === "verified"
                      ? "success"
                      : eligibility.status === "requires_verification"
                        ? "warning"
                        : "danger"
                  }
                  title={
                    eligibility.status === "verified"
                      ? "Eligibility verified"
                      : eligibility.status === "requires_verification"
                        ? "Additional verification required"
                        : "Account ineligible"
                  }
                >
                  {eligibility.message}
                </Alert>
                <p className="small muted">
                  Eligibility does not guarantee zero cost. Always respect free-tier limits: overages, public IPs,
                  extra storage or egress can still be billed by the provider.
                </p>
              </>
            ) : null}
          </div>
        ) : null}

        {step === 2 ? (
          <div className="form-stack">
            <label className="field">
              <span>Instance name</span>
              <input
                type="text"
                value={name}
                maxLength={63}
                onChange={(event) => setName(event.target.value.toLowerCase())}
                placeholder="web-01"
                autoComplete="off"
              />
            </label>
            <p className="small muted">
              2–63 characters, lowercase letters, digits and hyphens, starting with a letter and ending with a letter or
              digit. This name is applied as a provider tag/display name and included in audit logs.
            </p>
            {!NAME_RE.test(name) ? (
              <Alert tone="warning">Instance name is not valid yet.</Alert>
            ) : null}
          </div>
        ) : null}

        {step === 3 && provider ? (
          <div className="form-stack">
            <p className="muted">
              Only regions permitted by the {providerLabel(provider)} free-tier allowlist are listed.
              {provider === "aws" ? " The allowlist is configured by the deployment operator (AWS_ALLOWED_REGIONS)." : null}
              {provider === "gcp" ? " Only GCP Always Free regions are listed." : null}
              {provider === "oci" ? " Always Free resources are available only in your tenancy home region." : null}
            </p>
            {regionsLoading ? <LoadingState label="Loading eligible regions…" /> : null}
            {regionsError ? <Alert tone="danger">{regionsError}</Alert> : null}
            {!regionsLoading && !regionsError && regions.length === 0 ? (
              <Alert tone="warning" title="No eligible regions">
                The provider returned no free-tier-eligible regions for this account. Provisioning is blocked.
              </Alert>
            ) : null}
            {regions.length > 0 ? (
              <div className="choice-grid">
                {regions.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`choice-card ${region === item.id ? "choice-card-selected" : ""}`}
                    onClick={() => {
                      if (item.id !== region) {
                        setRegion(item.id);
                        setZone("");
                        setMachineType("");
                        setImageId("");
                      }
                    }}
                  >
                    <strong>{item.id}</strong>
                    <span className="small muted">{item.display_name}</span>
                    <span className="small">{item.note || "Free-tier eligible"}</span>
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}

        {step === 4 && provider ? (
          <div className="form-stack">
            <label className="field">
              <span>Zone / availability domain (optional)</span>
              {provider !== "oci" && selectedRegion && selectedRegion.zones.length > 0 ? (
                <select value={zone} onChange={(event) => setZone(event.target.value)}>
                  <option value="">Auto-select first available zone</option>
                  {selectedRegion.zones.map((item) => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={zone}
                  placeholder={provider === "oci" ? "Auto-select first availability domain (e.g. AD-1)" : "Auto-select first available zone"}
                  onChange={(event) => setZone(event.target.value.trim())}
                />
              )}
            </label>
            <p className="small muted">
              {provider === "oci"
                ? "The app validates the availability domain against the tenancy when you confirm. If capacity is unavailable, the request fails with an out-of-capacity message; it never falls back to a paid shape or another region."
                : "Leaving this blank lets the provider adapter pick the first available zone in the chosen region. The policy engine uses the actual instance configuration returned by the provider."}
            </p>
          </div>
        ) : null}

        {step === 5 && provider ? (
          <div className="form-stack">
            <p className="muted">
              Only machine types present in the verified free-tier catalog and available in <code>{region}</code> are
              shown.
            </p>
            {machineTypesLoading ? <LoadingState label="Loading machine types…" /> : null}
            {machineTypesError ? <Alert tone="danger">{machineTypesError}</Alert> : null}
            {!machineTypesLoading && !machineTypesError && machineTypes.length === 0 ? (
              <Alert tone="warning" title="No eligible machine types">
                No verified free-tier machine type is available in this region. Choose another region or provider;
                paid or unknown types are blocked by policy.
              </Alert>
            ) : null}
            {machineTypes.length > 0 ? (
              <div className="choice-grid">
                {machineTypes.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`choice-card ${machineType === item.id ? "choice-card-selected" : ""}`}
                    onClick={() => setMachineType(item.id)}
                  >
                    <span className="mono">
                      <strong>{item.display_name || item.id}</strong>
                    </span>
                    <span className="small muted">
                      {item.vcpus} vCPU · {formatMemoryMb(item.memory_mb)} · {item.architecture}
                    </span>
                    {item.shape ? <span className="small muted">Shape: {item.shape}</span> : null}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}

        {step === 6 && provider ? (
          <div className="form-stack">
            <p className="muted">
              Images are listed from the provider and must be allowlisted by the policy engine (AWS public AMIs, GCP
              debian-cloud/ubuntu-os-cloud families, or OCI Oracle Linux/Ubuntu images).
            </p>
            {imagesLoading ? <LoadingState label="Loading images…" /> : null}
            {imagesError ? <Alert tone="danger">{imagesError}</Alert> : null}
            {!imagesLoading && !imagesError && images.length === 0 ? (
              <Alert tone="warning" title="No allowlisted images found">
                No eligible image was found in this region. Provisioning is blocked until an allowlisted image exists.
              </Alert>
            ) : null}
            {images.length > 0 ? (
              <label className="field">
                <span>Image</span>
                <select value={imageId} onChange={(event) => setImageId(event.target.value)}>
                  <option value="">Select an image…</option>
                  {images.map((image) => (
                    <option key={image.id} value={image.id}>
                      {image.name} · {image.project} · {image.architecture}
                      {image.family ? ` · ${image.family}` : ""}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            {selectedImage ? (
              <p className="small muted mono break-word">Selected image ID: {selectedImage.id}</p>
            ) : null}
          </div>
        ) : null}

        {step === 7 && provider ? (
          <div className="form-stack">
            <div className="grid grid-2">
              <label className="field">
                <span>Disk type</span>
                <select value={diskType} onChange={(event) => setDiskType(event.target.value)}>
                  {diskTypes.map((item) => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>
                  Disk size in GB ({minDiskGb}–{maxDiskGb} GB allowed)
                </span>
                <input
                  type="number"
                  min={minDiskGb}
                  max={maxDiskGb}
                  step={1}
                  value={diskGb}
                  onChange={(event) => setDiskGb(event.target.value)}
                />
              </label>
            </div>
            {!diskValid ? (
              <Alert tone="warning">
                Disk configuration must use an allowlisted type and an integer size between {minDiskGb} and {maxDiskGb} GB.
              </Alert>
            ) : null}
            {provider === "oci" ? (
              <Alert tone="info" title="OCI Always Free storage">
                The boot volume must be at least 50 GB. Total block/boot storage across the tenancy is limited to 200 GB,
                and the policy engine also checks Ampere A1 OCPU/memory allocations before allowing creation.
              </Alert>
            ) : (
              <Alert tone="info" title="Storage guardrail">
                Only free-tier-eligible disk types up to {maxDiskGb} GB are permitted. Larger volumes are blocked by the
                policy engine and are never resized or upgraded automatically.
              </Alert>
            )}
          </div>
        ) : null}

        {step === 8 && provider ? (
          <div className="form-stack">
            <Alert tone="warning" title="Public IP addresses are blocked by policy">
              A public IPv4/external IP is potentially chargeable outside free allowances. Leaving this unchecked is
              required for most free-tier configurations; requesting one will be blocked by the policy check. Configure
              private networking or provider-native access separately if needed.
            </Alert>
            <label className="checkbox-inline">
              <input
                type="checkbox"
                checked={assignPublicIp}
                onChange={(event) => setAssignPublicIp(event.target.checked)}
              />
              <span>Request a public IP address (assign_public_ip) — expected to be blocked by policy</span>
            </label>
            {assignPublicIp ? (
              <Alert tone="danger" title="Will be blocked">
                The policy engine marks public IP requests as potentially chargeable and blocks provisioning. You can
                still run the check on the final step to see the decision.
              </Alert>
            ) : null}

            {provider === "aws" || provider === "oci" ? (
              <div className="form-stack">
                <label className="checkbox-inline">
                  <input
                    type="checkbox"
                    checked={showAdvancedNetwork}
                    onChange={(event) => setShowAdvancedNetwork(event.target.checked)}
                  />
                  <span>Use an existing subnet / security group (optional)</span>
                </label>
                {showAdvancedNetwork ? (
                  <>
                    <label className="field">
                      <span>{provider === "oci" ? "Existing subnet OCID (optional)" : "Existing subnet ID (optional)"}</span>
                      <input
                        type="text"
                        value={subnetId}
                        onChange={(event) => setSubnetId(event.target.value)}
                        placeholder={provider === "oci" ? "ocid1.subnet.oc1..…" : "subnet-…"}
                        autoComplete="off"
                      />
                    </label>
                    {provider === "aws" ? (
                      <label className="field">
                        <span>Existing security group IDs (comma separated, optional)</span>
                        <input
                          type="text"
                          value={securityGroupIds}
                          onChange={(event) => setSecurityGroupIds(event.target.value)}
                          placeholder="sg-…, sg-…"
                          autoComplete="off"
                        />
                      </label>
                    ) : null}
                    <p className="small muted">
                      The app never creates or modifies VPCs, subnets or security groups. If left blank, provider
                      defaults/existing resources are used only when present; otherwise provisioning fails safely.
                    </p>
                  </>
                ) : null}
              </div>
            ) : (
              <p className="small muted">
                Google Cloud instances use the default network. The app never adds external IP addresses when{" "}
                <code>assign_public_ip</code> is false.
              </p>
            )}
          </div>
        ) : null}

        {step === 9 && provider ? (
          <div className="form-stack">
            {result ? (
              <div className="result-panel">
                <Alert
                  tone={result.operation.status === "accepted" ? "success" : "danger"}
                  title={result.operation.status === "accepted" ? "Provisioning request accepted" : "Provisioning failed"}
                >
                  <p>{result.operation.message || "No message returned."}</p>
                  <p className="small">
                    Operation <code>{result.operation.id}</code> · status{" "}
                    <strong>{humanize(result.operation.status)}</strong>
                    {result.operation.provider_request_id ? (
                      <>
                        {" "}
                        · provider request <code>{result.operation.provider_request_id}</code>
                      </>
                    ) : null}
                  </p>
                </Alert>
                {result.instance ? (
                  <>
                    <dl className="kv-grid">
                      <KeyValue label="Instance ID">
                        <span className="mono break-word">{result.instance.external_id}</span>
                      </KeyValue>
                      <KeyValue label="Name">{result.instance.name}</KeyValue>
                      <KeyValue label="State">
                        <StateBadge value={result.instance.state} />
                      </KeyValue>
                      <KeyValue label="Region / zone">
                        {result.instance.region} / {result.instance.zone || "—"}
                      </KeyValue>
                      <KeyValue label="Machine type">
                        <span className="mono">{result.instance.machine_type}</span>
                      </KeyValue>
                      <KeyValue label="Disk">
                        {result.instance.disk_gb} GB · {result.instance.disk_type}
                      </KeyValue>
                    </dl>
                    <div className="inline-actions">
                      <Link
                        to={`/app/instances/detail?provider=${result.instance.provider}&external_id=${encodeURIComponent(result.instance.external_id)}`}
                        className="btn btn-primary"
                      >
                        View instance details
                      </Link>
                      <Link to="/app/instances" className="btn btn-secondary">
                        Open inventory
                      </Link>
                      <button type="button" className="btn btn-ghost" onClick={startOver}>
                        Create another
                      </button>
                    </div>
                  </>
                ) : (
                  <button type="button" className="btn btn-secondary" onClick={startOver}>
                    Start a new request
                  </button>
                )}
              </div>
            ) : (
              <>
                <div className="review-grid">
                  <dl className="kv-grid">
                    <KeyValue label="Provider">{providerLabel(provider)}</KeyValue>
                    <KeyValue label="Instance name">{name}</KeyValue>
                    <KeyValue label="Region">{region}</KeyValue>
                    <KeyValue label="Zone / AD">{zone || "Auto-select"}</KeyValue>
                    <KeyValue label="Machine type">
                      <span className="mono">{machineType}</span>
                      {selectedMachine ? (
                        <>
                          {" "}
                          · {selectedMachine.vcpus} vCPU · {formatMemoryMb(selectedMachine.memory_mb)} ·{" "}
                          {selectedMachine.architecture}
                        </>
                      ) : null}
                    </KeyValue>
                    <KeyValue label="Image">
                      <span className="break-word">{selectedImage ? `${selectedImage.name} (${selectedImage.project})` : imageId}</span>
                    </KeyValue>
                    <KeyValue label="Image ID">
                      <span className="mono small break-word">{imageId}</span>
                    </KeyValue>
                    <KeyValue label="Disk">
                      {diskGb} GB · {diskType}
                    </KeyValue>
                    <KeyValue label="Public IP requested">{assignPublicIp ? "Yes (blocked by policy)" : "No"}</KeyValue>
                    <KeyValue label="Subnet">{subnetId || "Provider default / auto"}</KeyValue>
                    {provider === "aws" ? (
                      <KeyValue label="Security groups">{securityGroupIds || "Provider default / auto"}</KeyValue>
                    ) : null}
                  </dl>
                </div>

                <div className="inline-actions">
                  <button type="button" className="btn btn-primary" onClick={() => void runPolicyCheck()} disabled={readOnly || planning}>
                    {planning ? "Running policy check…" : plan ? "Re-run policy check" : "Run free-tier policy check"}
                  </button>
                  <span className="small muted">This does not provision anything yet.</span>
                </div>

                {planError ? (
                  <Alert tone="danger" title="Policy check request failed">
                    {planError}
                  </Alert>
                ) : null}

                {plan ? (
                  <>
                    <PolicyDecisionView decision={plan.decision} />
                    {plan.allowed && plan.confirmation_token ? (
                      <div className="confirm-panel">
                        <Alert tone="warning" title="Explicit confirmation required">
                          <p>
                            Review the configuration above. Confirming sends a single provisioning request to{" "}
                            {providerLabel(provider)}. The policy engine re-checks eligibility and limits at
                            confirmation time; if anything changed, provisioning is blocked.
                          </p>
                          <p className="small">
                            Confirmation token expires {formatDate(plan.expires_at)} and can be used once.
                          </p>
                        </Alert>
                        <label className="checkbox-inline">
                          <input
                            type="checkbox"
                            checked={confirmChecked}
                            onChange={(event) => setConfirmChecked(event.target.checked)}
                            disabled={confirming}
                          />
                          <span>
                            I have reviewed this configuration and confirm that I want to provision it using my connected{" "}
                            {providerLabel(provider)} account.
                          </span>
                        </label>
                        {confirmError ? (
                          <Alert tone="danger" title="Confirmation failed">
                            <p>{confirmError}</p>
                            <button
                              type="button"
                              className="btn btn-secondary btn-small"
                              onClick={() => void runPolicyCheck()}
                              disabled={readOnly}
                            >
                              Re-run policy check
                            </button>
                          </Alert>
                        ) : null}
                        <button
                          type="button"
                          className="btn btn-primary btn-large"
                          onClick={() => void confirmProvision()}
                          disabled={readOnly || !confirmChecked || confirming}
                        >
                          {confirming ? "Provisioning…" : `Confirm & provision ${providerLabel(provider)} instance`}
                        </button>
                      </div>
                    ) : (
                      <Alert tone="danger" title="No provisioning token issued">
                        {plan.allowed
                          ? "The server did not issue a confirmation token. Re-run the check."
                          : "The configuration was blocked by policy. Go back and adjust the highlighted fields."}
                      </Alert>
                    )}
                  </>
                ) : null}
              </>
            )}
          </div>
        ) : null}

        {currentError && step !== 1 && step !== 9 ? (
          <Alert tone="warning">{currentError}</Alert>
        ) : null}
        {currentError && step === 1 && !eligibilityLoading ? (
          <Alert tone="warning">{currentError}</Alert>
        ) : null}

        {!result ? (
          <div className="wizard-nav">
            <button type="button" className="btn btn-secondary" onClick={goBack} disabled={step === 0 || planning || confirming}>
              ← Back
            </button>
            {step < STEPS.length - 1 ? (
              <button type="button" className="btn btn-primary" onClick={goNext} disabled={!canGoNext || readOnly}>
                Continue →
              </button>
            ) : (
              <Badge tone={plan?.allowed ? "ok" : "neutral"}>
                {plan ? (plan.allowed ? "Policy check passed" : "Blocked by policy") : "Run the policy check to continue"}
              </Badge>
            )}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
