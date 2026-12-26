# Google Cloud Setup (Compute Engine, least privilege)

The app uses a dedicated Google Cloud **service account** with Compute Engine permissions and read access to Cloud Billing status (or explicit operator verification of the project).

## 1. Enable APIs

In the target project:

```bash
gcloud services enable compute.googleapis.com cloudbilling.googleapis.com
```

- **Compute Engine API** — instance discovery, creation, lifecycle, machine types, images, zones.
- **Cloud Billing API** — read `billingInfo` for the project so eligibility can be verified. If you cannot grant billing read access, the project can instead be explicitly verified with `GCP_VERIFIED_PROJECT_IDS`.

## 2. Create the service account

```bash
gcloud iam service-accounts create multicloud-control-center \
  --display-name="MultiCloud Control Center"
```

Grant only what the adapter needs:

```bash
PROJECT_ID="<your-project-id>"
SA="multicloud-control-center@${PROJECT_ID}.iam.gserviceaccount.com"

# Compute Engine instance/disk management (list, create, start, stop, reset, delete)
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${SA}" \
  --role="roles/compute.instanceAdmin.v1"

# Required to launch instances with the default Compute Engine service account
gcloud iam service-accounts add-iam-policy-binding \
  "$(gcloud compute project-info describe --project "$PROJECT_ID" --format='value(defaultServiceAccountEmail)')" \
  --member="serviceAccount:${SA}" \
  --role="roles/iam.serviceAccountUser"
```

### Billing read access (pick one)

1. **Grant billing viewer on the Cloud Billing account** (recommended if you want automatic verification):
   In **Billing → Account management → Permissions**, add the service account with role **Billing Account Viewer** (`roles/billing.viewer`). The adapter calls `GET https://cloudbilling.googleapis.com/v1/projects/{project}/billingInfo`; a 200 response with `billingEnabled: true` marks the project `verified`.
2. **Explicit operator verification** (no billing permission needed):
   After confirming yourself that the project has billing enabled and qualifies for Always Free, add the project ID to `GCP_VERIFIED_PROJECT_IDS` in the server environment. The app will skip the billing API call and mark it verified with source `operator_verification`.

Without one of these, eligibility is `requires_verification` and provisioning is blocked.

### Minimal custom role (optional)

If you prefer a custom role instead of `roles/compute.instanceAdmin.v1`, include at least:

- `compute.instances.create`, `compute.instances.delete`, `compute.instances.get`, `compute.instances.list`, `compute.instances.start`, `compute.instances.stop`, `compute.instances.reset`
- `compute.disks.create`, `compute.disks.get`, `compute.disks.list`, `compute.disks.delete`, `compute.disks.use`
- `compute.images.get`, `compute.images.list`, `compute.images.useReadOnly`
- `compute.machineTypes.get`, `compute.machineTypes.list`
- `compute.zones.get`, `compute.zones.list`
- `compute.subnetworks.use`, `compute.networks.use` (default network)
- `compute.projects.get`
- `iam.serviceAccounts.actAs` on the Compute Engine default service account

The app never creates VPC networks, subnets, firewall rules or external IPs; instances attach to the existing `global/networks/default` network without an access config when `assign_public_ip` is false (and public IP requests are blocked by policy).

## 3. Create a JSON key

```bash
gcloud iam service-accounts keys create multicloud-key.json \
  --iam-account="${SA}"
```

The JSON file contains `client_email`, `private_key`, `project_id` and related fields. Treat it as a secret. Delete the local file after connecting; the app stores the encrypted JSON server-side.

> Key hygiene: service-account JSON keys do not expire by default. Create a rotation reminder, use a dedicated project/service account, and delete keys you no longer use with `gcloud iam service-accounts keys delete`.

## 4. Region and image rules

- Allowed regions: `us-west1`, `us-central1`, `us-east1` (Always Free regions).
- Allowed machine type: `e2-micro` only.
- Allowed images: public images from projects `debian-cloud` or `ubuntu-os-cloud`, architecture `x86_64`.
- Allowed disk: `pd-standard`, 1–30 GB.
- Quota enforced by policy: at most 1 eligible `e2-micro` in those regions and ≤ 30 GB total eligible disk.

## 5. Connect and validate

1. Open **Providers → Google Cloud**.
2. Paste the full service-account JSON (and optionally a `project_id` if not present in the file).
3. Click **Validate & connect Google Cloud**. The adapter lists zones in the project via the Compute Engine API.
4. Use **Check account eligibility** to see `verified`, `requires_verification` or `ineligible`.

## 6. Cost-safety reminders

- Always Free covers one non-preemptible `e2-micro` in us-west1/us-central1/us-east1, 30 GB `pd-standard` total and limited North America egress.
- External IPv4 addresses are billed about **$0.005/hour** after one free hour per month and are blocked by this app (`assign_public_ip: true`).
- Balanced/SSD disks, larger machine types, GPUs, other regions, extra disks and egress over the free allowance are billable.
- Billing must be enabled for Compute Engine usage, but that does **not** mean everything is free — the policy engine only allows the exact allowlist above and still warns that overages can be charged.
