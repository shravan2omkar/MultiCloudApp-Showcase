# Oracle Cloud Infrastructure Setup (Compute, Always Free)

The app uses an OCI **API signing key** for a least-privilege IAM user and creates/ manages compute instances only in your tenancy's **home region** using existing networking.

## 1. Prerequisites

- An OCI tenancy (Always Free or paid; the policy catalog only permits Always Free shapes/limits).
- Know your **home region** (e.g. `ap-mumbai-1`, `us-ashburn-1`). Always Free compute is available only there. The adapter reads region subscriptions to confirm it.
- A **compartment** for the instances (or use a dedicated one). The optional `compartment_ocid` credential field defaults to the tenancy root if omitted.
- An existing **VCN and subnet** in the home region/compartment. **The app never creates VCNs, subnets, internet gateways or security lists.** If no subnet exists, instance creation fails with a validation message before launching anything.

## 2. Create the IAM group, user and policy

1. **Identity → Domains → Default → Groups**: create `multicloud-operators`.
2. Create an IAM user (e.g. `multicloud-control-center`) with no console password, and add it to the group.
3. Create a policy in the compartment (or tenancy) granting only what the adapter calls:

```text
Allow group multicloud-operators to manage instance-family in compartment <compartment-name>
Allow group multicloud-operators to use virtual-network-family in compartment <compartment-name>
Allow group multicloud-operators to read volume-family in compartment <compartment-name>
Allow group multicloud-operators to read tenancies in tenancy
Allow group multicloud-operators to inspect compartments in tenancy
```

Adjust compartment scope as needed. The app uses:

- `identity.list_region_subscriptions` (home region) and `identity.get_user` (validation)
- Compute: list instances, get instance, list shapes, list images, list availability domains, launch instance, instance actions (`START`, `STOP`, `SOFTRESET`, `TERMINATE`)
- Virtual network: list subnets, list/get VNICs and VNIC attachments (to read private/public IPs)
- Block storage: list boot volumes/volumes (to report disk sizes and total storage)

It does not create or modify networking or extra block volumes.

## 3. Add an API signing key

1. Open the IAM user → **API keys → Add API key → Generate API key pair**.
2. Download the private key (PEM). Copy the **fingerprint** shown in the console.
3. (Optional) Protect the private key with a passphrase; enter it in the optional passphrase field. Unencrypted PEM is also accepted.
4. Note the user OCID and tenancy OCID from the console (Profile → Tenancy / user details).

The app accepts the PEM content directly in the credential form; you do not upload a file.

## 4. Connect and validate

1. Open **Providers → Oracle Cloud**.
2. Fill in:
   - **Tenancy OCID** (`ocid1.tenancy.oc1..…`)
   - **User OCID** (`ocid1.user.oc1..…`)
   - **API key fingerprint** (`aa:bb:…`)
   - **Private key (PEM)** — full `-----BEGIN PRIVATE KEY-----` block
   - **Home region** (e.g. `ap-mumbai-1`) — must be your tenancy home region
   - Optional: **Compartment OCID** (defaults to tenancy root), **passphrase**
3. Click **Validate & connect Oracle Cloud**. The adapter verifies the user, reads region subscriptions to confirm the home region, and tests compute access in the compartment.
4. Use **Check account eligibility** to verify the home-region status.

## 5. Allowed Always Free configuration

- Region: tenancy **home region only**.
- Shapes/configurations:
  - `VM.Standard.E2.1.Micro` (AMD micro), up to **2** instances.
  - `VM.Standard.A1.Flex` with **1 OCPU / 6 GB** or **2 OCPU / 12 GB** (Ampere A1), with total A1 usage ≤ **2 OCPU / 12 GB**.
- Boot volume only: **50–200 GB**, total compartment storage ≤ **200 GB**.
- Images: Oracle Linux or Ubuntu platform images in the compartment matching the shape architecture.
- Public IP: **blocked** (`assign_public_ip: true`) because eligibility depends on the subnet and cannot be verified.
- Availability domain: chosen from the home region (first AD by default, or supply an existing AD name).
- Subnet: first existing subnet in the compartment by default, or supply an existing subnet OCID.

## 6. Cost-safety reminders

- Always Free compute is reclaimable if idle for 7 days below 20% CPU/network/memory.
- Ampere A1 capacity can be unavailable ("out of host capacity"); the app returns the provider error and **never** falls back to a paid shape or another region.
- Outbound data transfer above the Always Free allowance (10 TB/month) can be billed.
- Upgrading the tenancy or exceeding Always Free limits can incur charges; the app only enforces its catalog and cannot control your OCI account settings.
