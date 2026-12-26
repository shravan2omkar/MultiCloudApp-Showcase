# Free-Tier Policy

The policy engine is **central, server-side, deterministic and fail-closed**. It lives in `backend/app/policies/` and is evaluated on every provision request, again at confirmation time, and for guarded lifecycle actions. The current catalog version is **`2026-12-26.1`** (last reviewed 2026-12-26), also returned by `/api/meta`.

> **What “eligible” means:** the requested configuration matches the allowlist below. It is **not** a guarantee of zero cost. Cloud providers bill for usage outside free allowances, overages, data egress, public IPs, snapshots, support plans and accounts/plans that do not qualify for free tier. The app never displays “100% free”.

## Core rules

1. **Explicit allowlists only.** Regions, machine types, image projects, disk types and sizes must appear in the catalog. Anything else is blocked — never assumed free.
2. **No auto-upgrades or paid fallbacks.** The app never resizes to a larger shape, switches region, or retries with a chargeable option when capacity is unavailable.
3. **Verify or block.** Account eligibility must be `verified`; `requires_verification` and `ineligible` block provisioning.
4. **Explicit confirmation.** A passed check creates a plan and a short-lived one-time token (10 minutes). Provisioning only happens on `POST /api/instances/confirm`, where policy is re-evaluated with fresh data.
5. **Public IP requests are blocked.** Public IPv4/external IPs are flagged `potentially_chargeable` and block provisioning for all three providers.
6. **Unknown configuration = blocked.** Malformed specs, unknown providers, unverifiable images, missing identifiers and unexpected fields fail closed.
7. **No infrastructure beyond the instance.** The app does not create VPCs, subnets, security groups, NAT gateways, load balancers or extra block volumes. It uses existing networking only (and fails if none exists).

## AWS EC2

| Item | Allowed |
| --- | --- |
| Regions | Configurable `AWS_ALLOWED_REGIONS` allowlist. Default: `ap-south-1`, `us-east-1`, `us-west-2`, `eu-central-1`. |
| Machine types | `t3.micro` (2 vCPU, 1 GiB, x86_64), `t3.small` (2 vCPU, 2 GiB, x86_64), `t4g.micro` (2 vCPU, 1 GiB, arm64), `t4g.small` (2 vCPU, 2 GiB, arm64). |
| Images | Must be resolvable via `ec2:DescribeImages` and its architecture must match the machine type. |
| Disk | EBS type `gp3`, `gp2` or `standard`; size 1–30 GB. Root volume only. |
| Instance count | At most 1 policy-managed instance in allowlisted regions (active + cached). |
| Total storage | Existing EBS storage in allowlisted regions plus the new disk must stay ≤ 30 GB. |
| Public IP | `assign_public_ip: true` is **blocked** (potentially chargeable, ~$0.005/hour per public IPv4 outside free allowances). |
| Networking | Uses the default VPC/subnet and default security group, or an existing `subnet_id` / `security_group_ids`. The app never creates networking. |
| Eligibility | `verified` required. Use `AWS_VERIFIED_ACCOUNT_IDS` for accounts whose Free-plan credit eligibility an operator has confirmed; otherwise the adapter attempts account verification and returns `requires_verification` when it cannot confirm. |

Notes: AWS retired the legacy 12-month `t2.micro` offer; the catalog reflects the credits-based Free plan (launched 15 July 2025). EC2 usage consumes Free-plan credits and paid billing begins if credits run out or the plan changes. EBS beyond 30 GB, snapshots, Elastic IPs, data transfer and public IPv4 are billable outside allowances. Instance metadata enforces IMDSv2 (`HttpTokens=required`).

## Google Compute Engine

| Item | Allowed |
| --- | --- |
| Regions | `us-west1` (Oregon), `us-central1` (Iowa), `us-east1` (South Carolina). |
| Machine types | `e2-micro` only (2 vCPU shared, 1 GiB, x86_64). |
| Images | Public images from allowlisted projects `debian-cloud` or `ubuntu-os-cloud`; architecture must be x86_64. |
| Disk | `pd-standard` only; 1–30 GB. |
| Instance count | At most 1 eligible `e2-micro` in the three Always Free regions. |
| Total storage | Existing eligible disk usage plus the new disk must stay ≤ 30 GB. |
| Public IP | `assign_public_ip: true` is **blocked** (external IPv4 billed ~$0.005/hour after one free hour/month). |
| Networking | Default network (`global/networks/default`); no external access config unless requested (and blocked). The app never creates VPCs/firewalls. |
| Eligibility | `verified` when the project is in `GCP_VERIFIED_PROJECT_IDS` **or** the Cloud Billing API confirms `billingEnabled: true` using the connected service account. Billing disabled → `ineligible`; unable to verify (403/404/network) → `requires_verification` (blocked). |

Notes: Always Free covers one non-preemptible `e2-micro` per month in those regions plus 30 GB `pd-standard` and limited North America egress. Balanced/SSD disks, other machine types, GPUs, other regions and extra egress are billable.

## Oracle Cloud Infrastructure Compute

| Item | Allowed |
| --- | --- |
| Region | Tenancy **home region only**, resolved from the tenancy's region subscriptions. If it cannot be established, the region check `requires_verification` (blocked). |
| Machine types | `VM.Standard.A1.Flex` with (1 OCPU, 6 GB) or (2 OCPU, 12 GB), and `VM.Standard.E2.1.Micro` (AMD micro). |
| Images | Platform images in the compartment from Oracle Linux or Ubuntu (architecture must match: arm64 for A1, x86_64 for Micro). |
| Disk | Boot volume only (`boot`); 50–200 GB per volume, subject to the tenancy-wide Always Free storage cap. |
| AMD Micro | Up to 2 instances. |
| Ampere A1 | Total A1 OCPU ≤ 2 and total A1 memory ≤ 12 GB across existing A1 instances plus the new one. |
| Total storage | Existing boot/block storage in the compartment plus the new boot volume must stay ≤ 200 GB. |
| Public IP | `assign_public_ip: true` is **blocked** — whether a public IP is Always Free depends on the subnet and cannot be verified here. |
| Networking | Uses an existing subnet in the compartment (optional `subnet_id`, otherwise the first existing subnet); availability domain defaults to the first AD or an existing validated AD. The app never creates VCNs, subnets or gateways. |
| Eligibility | Always Free resources are available only in the home region; eligibility reports `verified` with the home region when the tenancy subscriptions can be read, otherwise `requires_verification`/`ineligible`. |

Notes: Always Free compute is reclaimed if idle for 7 days below 20% CPU/network/memory. A1 capacity may be unavailable (“out of host capacity”) — the app reports the failure and never falls back to a paid shape or another region. Outbound data above the Always Free allowance (10 TB/month) is billable.

## Lifecycle guardrails

| Action | Policy |
| --- | --- |
| `start`, `reboot` | Allowed only when the instance's machine type is in the verified catalog and its region is allowlisted (AWS configured allowlist / GCP Always Free regions / OCI home region). Otherwise blocked with `policy_blocked` before any provider call. Demo rows are simulated locally. |
| `stop` | Always allowed (stopping reduces usage and cannot increase cost). |
| `terminate` | Always allowed but requires explicit `confirm: true`; also requires explicit UI confirmation. |
| Any action | Recorded as an `Operation` (accepted/failed) and an `AuditLog` entry. Failures are reported, never hidden. |

## Decision statuses

| Status | Meaning | `allowed` |
| --- | --- | --- |
| `eligible` | All checks passed against the catalog; explicit confirmation still required. | `true` |
| `blocked_by_policy` | An allowlist/validation rule failed (unknown type, invalid input, etc.). | `false` |
| `ineligible` | The account, plan, region or quota is not eligible. | `false` |
| `requires_verification` | Eligibility or configuration could not be verified. Fail-closed. | `false` |
| `potentially_chargeable` | Known chargeable option (e.g. public IP) requested. Blocked. | `false` |

Every check (`code`, `status`, `message`, `blocking`) and all cost-protection warnings are returned to the UI and stored with audit entries.

## Catalog maintenance

- The catalog is code (`backend/app/policies/catalog.py`), versioned via `CATALOG_VERSION` and reviewed periodically against provider documentation.
- Changing allowlists requires code review, updated tests, and a version bump. The Render blueprint never provisions resources.
- Operators can narrow AWS regions via `AWS_ALLOWED_REGIONS`; they cannot widen machine types, disk limits or public IP rules through environment variables.
