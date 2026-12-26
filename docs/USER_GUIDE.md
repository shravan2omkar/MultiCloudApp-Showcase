# User Guide

This guide walks through using the web application after it is running (locally or on Render). It assumes no prior knowledge of the code.

> **Cost safety:** the policy engine protects against configurations outside its versioned free-tier catalog. It cannot guarantee zero cost. Provider free tiers have usage caps, eligibility rules and billable overages (egress, public IPs, extra storage, plan changes). You are responsible for your cloud accounts.

## 1. Sign in

- **Google**: click **Continue with Google**. The account email must be verified by Google.
- **GitHub**: click **Continue with GitHub** if the server operator configured a GitHub OAuth App. A verified email is required.
- **Development sign-in**: only shown when the server runs outside production with `DEV_AUTH_ENABLED=true` (for example the Docker Compose local stack). Enter any email to create a local test session. It is rejected in production.

After sign-in you land on the **Dashboard** (`/app`). Every user has an isolated tenant: credentials, cached instances, plans, operations and audit logs are visible only to their owner.

## 2. Connect a cloud provider

1. Open **Providers** (`/app/providers`).
2. Choose the **AWS**, **GCP** or **OCI** tab.
3. Paste a least-privilege credential (see the setup guide for that provider) and optionally a label:
   - **AWS**: access key ID, secret access key, optional session token.
   - **GCP**: full service-account JSON key; project ID only if the JSON lacks it.
   - **OCI**: tenancy OCID, user OCID, API key fingerprint, PEM private key, home region; optional compartment OCID and PEM passphrase.
4. Click **Validate & connect …**. The server validates the credential directly with the provider. On success:
   - the form clears,
   - only non-secret metadata (account/project IDs, home region, ...) is shown,
   - the credential is encrypted with AES-256-GCM and stored server-side.
5. Use **Check account eligibility** to see whether provisioning is allowed:
   - `verified` — the server could verify eligibility (or an operator explicitly allowlisted the account/project);
   - `requires_verification` — fail-closed; provisioning is blocked;
   - `ineligible` — blocked.
6. **Re-validate stored credential** repeats live validation. **Disconnect** removes the stored ciphertext and cached real inventory for that provider; it **does not** change anything in the cloud.

## 3. Dashboard and inventory

- **Dashboard** (`/app`) summarises connected providers, inventory counts, recent policy decisions and operations, and links to the main workflows.
- **Instances** (`/app/instances`) lists instances synced from each connected provider. Click **Refresh from providers** to fetch live data; the view reports per-provider sync errors without discarding cached rows. Filter by provider or state.
- Rows marked **DEMO DATA** are simulated records and are never treated as real resources.

### Demo mode

If the server has `DEMO_MODE_ENABLED=true` (default), the inventory page shows **Seed demo instances** and **Clear demo records**. Demo rows:

- are stored only in your tenant with an explicit `DEMO DATA - not a real cloud resource` label,
- never call any provider API,
- can be filtered out with **Show demo records**,
- are the only simulated operations in the app. The creation wizard never creates demo rows.

## 4. Free-tier policy and audit

- **Free-tier policy** (`/app/policy`) shows the catalog version, the exact allowlisted regions/machine types/disks/images and status definitions as returned by `/api/meta`.
- **Audit log** (`/app/audit`) lists sign-ins, credential changes, policy plans (allowed and blocked), confirmations, lifecycle actions, operations, demo changes and profile updates. Expand an entry to see scrubbed details. Use filters to narrow by action/outcome.
- **Profile & settings** (`/app/settings`) shows your identity, session information and lets you edit your display name.

## 5. Create an instance (10-step wizard)

Open **Create instance** (`/app/create`). Each step unlocks the next only when valid. Changing any earlier value invalidates an existing policy check and confirmation.

1. **Provider** — only providers with a connected, validated credential can continue.
2. **Eligibility** — the server checks live account eligibility. Only `verified` proceeds.
3. **Instance name** — lowercase letters, digits and hyphens; starts with a letter, ends with a letter or digit, 2–63 characters.
4. **Region** — only free-tier-allowlisted regions are listed:
   - AWS: configured `AWS_ALLOWED_REGIONS`;
   - GCP: `us-west1`, `us-central1`, `us-east1`;
   - OCI: the tenancy home region only.
5. **Zone / availability domain** — optional; blank auto-selects the first available zone/AD.
6. **Machine type** — only catalog shapes available in the chosen region:
   - AWS: `t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`;
   - GCP: `e2-micro`;
   - OCI: `VM.Standard.E2.1.Micro`, `VM.Standard.A1.Flex` with 1 OCPU/6 GB or 2 OCPU/12 GB.
7. **Image** — images fetched from the provider and filtered to the catalog (AWS public AMIs; GCP `debian-cloud`/`ubuntu-os-cloud`; OCI Oracle Linux/Ubuntu platform images). Architecture must match the machine type.
8. **Storage** — disk type and size within catalog bounds:
   - AWS: `gp3`/`gp2`/`standard`, 1–30 GB;
   - GCP: `pd-standard`, 1–30 GB;
   - OCI: boot volume 50–200 GB.
9. **Networking** — public IP (`assign_public_ip`) is **blocked by policy** because it is potentially chargeable. For AWS/OCI you may optionally specify an existing subnet/security group; the app never creates networking. GCP uses the default network.
10. **Review & confirm** —
    1. Click **Run free-tier policy check**. This sends `POST /api/instances/plan`; **nothing is provisioned**. The server revalidates eligibility, usage, quotas, image, and catalog rules.
    2. Review the decision panel (checks, warnings, cost-protection notes).
    3. If allowed, tick the explicit confirmation checkbox and click **Confirm & provision …**. The server consumes the one-time token (valid 10 minutes), re-evaluates policy with fresh data, and only then calls the provider.
    4. The result shows the operation status and the created instance, or the real error message. Failed provisioning is reported as a failed operation; the app never fabricates success.

If a confirmation is rejected because policy changed, re-run the policy check. To create another instance, click **Start over** or **Create another**.

## 6. Instance details and actions

Open **Details** on any row (`/app/instances/detail?provider=…&external_id=…`).

- See provider, external ID, state, region/zone, machine type, architecture, disk, private/public IPs and demo label.
- Available actions: **Start**, **Stop**, **Reboot**, **Terminate**.
  - Start/reboot are permitted only when the instance's machine type is in the verified catalog and its region is allowlisted; otherwise blocked by policy. (If a real instance uses another shape/region, it can still be stopped or terminated.)
  - Stop and terminate are allowed; terminate requires confirming in the dialog and sends `confirm: true`.
  - Demo rows are acted on locally and the response is marked `demo: true`.
  - Actions update the cached row and create an operation and audit entry. Failures are shown, never hidden.
- To refresh a single row, return to the inventory and refresh from providers.

## 7. Help and reference

- **Help** (`/app/help`) summarises workflows and links to the catalog version.
- Repository documentation: [README](../README.md), [Free-tier policy](FREE_TIER_POLICY.md), provider setup guides ([AWS](AWS_SETUP.md), [GCP](GCP_SETUP.md), [OCI](OCI_SETUP.md)), [Troubleshooting](TROUBLESHOOTING.md), [Security](SECURITY.md), [Render deployment](RENDER_DEPLOYMENT.md).

## 8. Safety checklist before provisioning

- Confirm the credential is least-privilege and not a personal admin/root key.
- Confirm the account/project is eligible for the provider's free tier and you accept the provider's current terms.
- Keep disks at or below the catalog limit and do not request public IPs through this app.
- Do not leave instances running indefinitely; OCI Always Free resources can be reclaimed when idle, and other providers may bill overages.
- Review **Audit log** to verify exactly what was planned, blocked or executed.
