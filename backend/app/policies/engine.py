"""Central free-tier policy engine. Evaluates every create request server-side."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..config import Settings
from ..providers.base import AccountEligibility, AccountUsage
from . import catalog

STATUS_ELIGIBLE = "eligible"
STATUS_INELIGIBLE = "ineligible"
STATUS_REQUIRES_VERIFICATION = "requires_verification"
STATUS_POTENTIALLY_CHARGEABLE = "potentially_chargeable"
STATUS_BLOCKED = "blocked_by_policy"

_BLOCKING_STATUSES = {STATUS_BLOCKED, STATUS_INELIGIBLE, STATUS_REQUIRES_VERIFICATION}
_PRIORITY = {
    STATUS_BLOCKED: 4,
    STATUS_INELIGIBLE: 3,
    STATUS_REQUIRES_VERIFICATION: 2,
    STATUS_POTENTIALLY_CHARGEABLE: 1,
    STATUS_ELIGIBLE: 0,
}
_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,61}[a-z0-9]$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,254}$")


@dataclass
class PolicyCheck:
    code: str
    status: str
    message: str
    blocking: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PolicyDecision:
    provider: str
    allowed: bool
    status: str
    catalog_version: str
    checks: list[PolicyCheck] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    normalized_spec: dict[str, Any] = field(default_factory=dict)
    requires_confirmation: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "allowed": self.allowed,
            "status": self.status,
            "catalog_version": self.catalog_version,
            "checks": [check.to_dict() for check in self.checks],
            "warnings": list(self.warnings),
            "normalized_spec": self.normalized_spec,
            "requires_confirmation": self.requires_confirmation,
        }


def spec_hash(normalized_spec: dict[str, Any]) -> str:
    canonical = json.dumps(normalized_spec, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_spec(raw: dict[str, Any]) -> tuple[dict[str, Any], list[PolicyCheck]]:
    checks: list[PolicyCheck] = []
    if not isinstance(raw, dict):
        checks.append(PolicyCheck("spec", STATUS_BLOCKED, "Instance specification must be an object.", True))
        raw = {}
    name = str(raw.get("name", "")).strip().lower()
    if not _NAME_RE.match(name):
        checks.append(
            PolicyCheck(
                "name",
                STATUS_BLOCKED,
                "Instance name must be 2-63 characters: lowercase letters, digits and hyphens, "
                "starting with a letter and ending with a letter or digit.",
                True,
            )
        )

    raw_disk = raw.get("disk_gb")
    disk_gb = 0
    if isinstance(raw_disk, bool) or not isinstance(raw_disk, int):
        checks.append(PolicyCheck("disk_gb", STATUS_BLOCKED, "disk_gb must be an integer.", True))
    elif raw_disk <= 0:
        checks.append(PolicyCheck("disk_gb", STATUS_BLOCKED, "disk_gb must be positive.", True))
        disk_gb = raw_disk
    else:
        disk_gb = raw_disk

    raw_public_ip = raw.get("assign_public_ip", False)
    if not isinstance(raw_public_ip, bool):
        checks.append(PolicyCheck("assign_public_ip", STATUS_BLOCKED, "assign_public_ip must be a boolean.", True))
        assign_public_ip = True  # fail closed: treat malformed value as a requested public IP
    else:
        assign_public_ip = raw_public_ip

    raw_groups = raw.get("security_group_ids")
    security_group_ids: list[str] = []
    if raw_groups is not None and not isinstance(raw_groups, list):
        checks.append(
            PolicyCheck("security_group_ids", STATUS_BLOCKED, "security_group_ids must be a list.", True)
        )
    elif isinstance(raw_groups, list):
        for item in raw_groups:
            text = str(item).strip()
            if text and not _ID_RE.match(text):
                checks.append(
                    PolicyCheck("security_group_ids", STATUS_BLOCKED, "Invalid security group identifier.", True)
                )
            elif text:
                security_group_ids.append(text)

    fields = {
        "name": name,
        "region": str(raw.get("region", "")).strip(),
        "zone": str(raw.get("zone") or "").strip() or None,
        "machine_type": str(raw.get("machine_type", "")).strip(),
        "image_id": str(raw.get("image_id", "")).strip(),
        "disk_type": str(raw.get("disk_type", "")).strip(),
        "disk_gb": disk_gb,
        "assign_public_ip": assign_public_ip,
        "subnet_id": str(raw.get("subnet_id") or "").strip() or None,
        "security_group_ids": security_group_ids,
    }
    for field_name in ("region", "machine_type", "image_id", "disk_type"):
        value = fields[field_name]
        if not value or not _ID_RE.match(value):
            checks.append(
                PolicyCheck(
                    field_name,
                    STATUS_BLOCKED,
                    f"{field_name} is required and must be a valid identifier.",
                    True,
                )
            )
    if fields["subnet_id"] and not _ID_RE.match(fields["subnet_id"]):
        checks.append(PolicyCheck("subnet_id", STATUS_BLOCKED, "Invalid subnet identifier.", True))
    return fields, checks


def _check_account(
    provider: str, eligibility: AccountEligibility | None
) -> PolicyCheck:
    if eligibility is None:
        return PolicyCheck(
            "account_eligibility",
            STATUS_REQUIRES_VERIFICATION,
            "Account free-tier eligibility could not be verified. Provisioning is blocked by default.",
            True,
        )
    if eligibility.status == "verified":
        return PolicyCheck("account_eligibility", STATUS_ELIGIBLE, eligibility.message)
    if eligibility.status == "ineligible":
        return PolicyCheck("account_eligibility", STATUS_INELIGIBLE, eligibility.message, True)
    return PolicyCheck(
        "account_eligibility",
        STATUS_REQUIRES_VERIFICATION,
        eligibility.message or "Account free-tier eligibility requires verification.",
        True,
    )


def _count_active(usage: AccountUsage) -> list:
    return [i for i in usage.instances]


def _evaluate_aws(
    spec: dict[str, Any],
    image: dict[str, Any] | None,
    usage: AccountUsage,
    settings: Settings,
    checks: list[PolicyCheck],
    warnings: list[str],
) -> None:
    if spec["region"] not in settings.aws_allowed_regions:
        checks.append(
            PolicyCheck(
                "region",
                STATUS_BLOCKED,
                f"Region '{spec['region']}' is not in the configured AWS free-tier region allowlist.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("region", STATUS_ELIGIBLE, f"Region {spec['region']} is allowlisted."))

    entry = catalog.AWS_MACHINE_TYPES.get(spec["machine_type"])
    if entry is None:
        checks.append(
            PolicyCheck(
                "machine_type",
                STATUS_BLOCKED,
                f"Machine type '{spec['machine_type']}' is not in the verified EC2 free-tier catalog.",
                True,
            )
        )
    else:
        checks.append(
            PolicyCheck(
                "machine_type",
                STATUS_ELIGIBLE,
                f"{spec['machine_type']} is listed as Free Tier eligible for the AWS Free plan "
                "(usage consumes credits).",
            )
        )
        if image is not None and image.get("architecture") and image["architecture"] != entry["architecture"]:
            checks.append(
                PolicyCheck(
                    "image_architecture",
                    STATUS_BLOCKED,
                    f"Image architecture {image['architecture']} does not match "
                    f"{spec['machine_type']} ({entry['architecture']}).",
                    True,
                )
            )

    if image is None:
        checks.append(
            PolicyCheck("image", STATUS_BLOCKED, "Selected image could not be verified with the provider.", True)
        )
    else:
        checks.append(PolicyCheck("image", STATUS_ELIGIBLE, f"Image {image.get('name') or image.get('id')} verified."))

    if spec["disk_type"] not in catalog.AWS_EBS_TYPES:
        checks.append(
            PolicyCheck(
                "disk_type",
                STATUS_BLOCKED,
                f"EBS type '{spec['disk_type']}' is not allowlisted ({', '.join(catalog.AWS_EBS_TYPES)}).",
                True,
            )
        )
    if spec["disk_gb"] > catalog.AWS_MAX_DISK_GB:
        checks.append(
            PolicyCheck(
                "disk_size",
                STATUS_BLOCKED,
                f"Disk size {spec['disk_gb']} GB exceeds the {catalog.AWS_MAX_DISK_GB} GB EBS free-tier limit.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("disk_size", STATUS_ELIGIBLE, f"{spec['disk_gb']} GB EBS disk is within 30 GB."))
    if spec["disk_type"] in catalog.AWS_EBS_TYPES and spec["disk_gb"] <= catalog.AWS_MAX_DISK_GB:
        checks.append(PolicyCheck("disk_type", STATUS_ELIGIBLE, f"EBS type {spec['disk_type']} is allowlisted."))

    active = _count_active(usage)
    if len(active) >= catalog.AWS_MAX_INSTANCES:
        checks.append(
            PolicyCheck(
                "instance_count",
                STATUS_BLOCKED,
                f"AWS policy allows at most {catalog.AWS_MAX_INSTANCES} free-tier instance per account; "
                f"{len(active)} already exist.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("instance_count", STATUS_ELIGIBLE, "Instance count is within policy."))

    if usage.total_storage_gb + spec["disk_gb"] > catalog.AWS_MAX_DISK_GB:
        checks.append(
            PolicyCheck(
                "storage_total",
                STATUS_BLOCKED,
                f"Existing EBS storage ({usage.total_storage_gb:g} GB) plus the new disk would exceed "
                f"{catalog.AWS_MAX_DISK_GB} GB.",
                True,
            )
        )
    if spec["assign_public_ip"]:
        checks.append(
            PolicyCheck(
                "public_ip",
                STATUS_POTENTIALLY_CHARGEABLE,
                "Public IPv4 was requested: AWS bills $0.005/hour per public IPv4 and it is not "
                "covered by the free plan. Provisioning of public IPv4 is blocked.",
                True,
            )
        )
        warnings.append("Public IPv4 requested and blocked: $0.005/hour is potentially chargeable.")
    else:
        checks.append(PolicyCheck("public_ip", STATUS_ELIGIBLE, "No public IP will be auto-assigned."))


def _evaluate_gcp(
    spec: dict[str, Any],
    image: dict[str, Any] | None,
    usage: AccountUsage,
    checks: list[PolicyCheck],
    warnings: list[str],
) -> None:
    if spec["region"] not in catalog.GCP_REGIONS:
        checks.append(
            PolicyCheck(
                "region",
                STATUS_INELIGIBLE,
                f"Region '{spec['region']}' is not one of the GCP Always Free regions "
                "(us-west1, us-central1, us-east1).",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("region", STATUS_ELIGIBLE, f"{spec['region']} is an Always Free region."))

    entry = catalog.GCP_MACHINE_TYPES.get(spec["machine_type"])
    if entry is None:
        checks.append(
            PolicyCheck(
                "machine_type",
                STATUS_BLOCKED,
                f"Machine type '{spec['machine_type']}' is not in the verified GCP Always Free catalog (e2-micro).",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("machine_type", STATUS_ELIGIBLE, "e2-micro is Always Free eligible."))

    if image is None:
        checks.append(
            PolicyCheck("image", STATUS_BLOCKED, "Selected image could not be verified with the provider.", True)
        )
    else:
        project = image.get("project") or ""
        if project and project not in catalog.GCP_ALLOWED_IMAGE_PROJECTS:
            checks.append(
                PolicyCheck(
                    "image",
                    STATUS_BLOCKED,
                    f"Image project '{project}' is not an allowlisted public free-tier image project.",
                    True,
                )
            )
        else:
            checks.append(PolicyCheck("image", STATUS_ELIGIBLE, f"Image {image.get('name')} is allowlisted."))
        if entry is not None and image.get("architecture") and image["architecture"] != entry["architecture"]:
            checks.append(
                PolicyCheck(
                    "image_architecture",
                    STATUS_BLOCKED,
                    f"Image architecture {image['architecture']} does not match e2-micro.",
                    True,
                )
            )

    if spec["disk_type"] not in catalog.GCP_DISK_TYPES:
        checks.append(
            PolicyCheck(
                "disk_type",
                STATUS_BLOCKED,
                f"Disk type '{spec['disk_type']}' is not Allowlisted. GCP Always Free covers only pd-standard.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("disk_type", STATUS_ELIGIBLE, "pd-standard is the only free-tier disk type."))
    if spec["disk_gb"] > catalog.GCP_MAX_DISK_GB:
        checks.append(
            PolicyCheck(
                "disk_size",
                STATUS_BLOCKED,
                f"Disk size {spec['disk_gb']} GB exceeds the 30 GB Always Free pd-standard limit.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("disk_size", STATUS_ELIGIBLE, f"{spec['disk_gb']} GB is within 30 GB."))

    relevant = [i for i in _count_active(usage) if i.machine_type == "e2-micro" and i.region in catalog.GCP_REGIONS]
    if len(relevant) >= catalog.GCP_MAX_INSTANCES:
        checks.append(
            PolicyCheck(
                "instance_count",
                STATUS_BLOCKED,
                "GCP Always Free covers only one e2-micro's monthly hours; an eligible e2-micro already exists.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("instance_count", STATUS_ELIGIBLE, "No existing eligible e2-micro consumes the quota."))

    existing_disk = sum(i.disk_gb for i in relevant)
    if existing_disk + spec["disk_gb"] > catalog.GCP_MAX_DISK_GB:
        checks.append(
            PolicyCheck(
                "storage_total",
                STATUS_BLOCKED,
                f"Existing eligible disk usage ({existing_disk} GB) plus the new disk exceeds 30 GB.",
                True,
            )
        )
    if spec["assign_public_ip"]:
        checks.append(
            PolicyCheck(
                "public_ip",
                STATUS_POTENTIALLY_CHARGEABLE,
                "External IPv4 was requested: GCP bills about $0.005/hour per external IPv4 after one free "
                "hour per account per month (roughly $3.60-$3.65/month if always on). Provisioning of an "
                "external IPv4 is blocked.",
                True,
            )
        )
        warnings.append("External IPv4 requested and blocked: approximately $3.65/month is potentially chargeable.")
    else:
        checks.append(PolicyCheck("public_ip", STATUS_ELIGIBLE, "No external IPv4 will be allocated."))


def _evaluate_oci(
    spec: dict[str, Any],
    image: dict[str, Any] | None,
    usage: AccountUsage,
    eligibility: AccountEligibility | None,
    checks: list[PolicyCheck],
    warnings: list[str],
) -> None:
    home_region = None
    if eligibility is not None:
        home_region = eligibility.details.get("home_region")
    if home_region and spec["region"] != home_region:
        checks.append(
            PolicyCheck(
                "region",
                STATUS_INELIGIBLE,
                f"OCI Always Free resources are available only in the tenancy home region "
                f"'{home_region}', not '{spec['region']}'.",
                True,
            )
        )
    elif not home_region:
        checks.append(
            PolicyCheck(
                "region",
                STATUS_REQUIRES_VERIFICATION,
                "OCI home region could not be established from the tenancy region subscriptions.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("region", STATUS_ELIGIBLE, f"{spec['region']} is the tenancy home region."))

    entry = catalog.OCI_MACHINE_TYPES.get(spec["machine_type"])
    if entry is None:
        checks.append(
            PolicyCheck(
                "machine_type",
                STATUS_BLOCKED,
                f"Shape configuration '{spec['machine_type']}' is not in the verified OCI Always Free catalog.",
                True,
            )
        )
    else:
        checks.append(
            PolicyCheck(
                "machine_type",
                STATUS_ELIGIBLE,
                f"{entry['display_name']} is in the Always Free catalog.",
            )
        )
        if image is not None and image.get("architecture") and image["architecture"] != entry["architecture"]:
            checks.append(
                PolicyCheck(
                    "image_architecture",
                    STATUS_BLOCKED,
                    f"Image architecture {image['architecture']} does not match "
                    f"{spec['machine_type']} ({entry['architecture']}).",
                    True,
                )
            )

    if image is None:
        checks.append(
            PolicyCheck("image", STATUS_BLOCKED, "Selected image could not be verified with the provider.", True)
        )
    else:
        checks.append(PolicyCheck("image", STATUS_ELIGIBLE, f"Image {image.get('name') or image.get('id')} verified."))

    if spec["disk_type"] not in catalog.OCI_DISK_TYPES:
        checks.append(
            PolicyCheck(
                "disk_type",
                STATUS_BLOCKED,
                "Only the boot volume ('boot') is allowed; extra block volumes are not created.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("disk_type", STATUS_ELIGIBLE, "Boot volume only; no extra block volumes."))
    if spec["disk_gb"] < catalog.OCI_MIN_BOOT_GB:
        checks.append(
            PolicyCheck(
                "disk_size",
                STATUS_BLOCKED,
                f"OCI boot volume must be at least {catalog.OCI_MIN_BOOT_GB} GB.",
                True,
            )
        )
    elif spec["disk_gb"] > catalog.OCI_MAX_STORAGE_GB:
        checks.append(
            PolicyCheck(
                "disk_size",
                STATUS_BLOCKED,
                f"Boot volume {spec['disk_gb']} GB exceeds the 200 GB Always Free storage pool.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("disk_size", STATUS_ELIGIBLE, f"{spec['disk_gb']} GB boot volume is within limits."))

    if usage.total_storage_gb + spec["disk_gb"] > catalog.OCI_MAX_STORAGE_GB:
        checks.append(
            PolicyCheck(
                "storage_total",
                STATUS_BLOCKED,
                f"Existing block/boot storage ({usage.total_storage_gb:g} GB) plus the new boot volume "
                f"would exceed the 200 GB Always Free pool.",
                True,
            )
        )
    else:
        checks.append(PolicyCheck("storage_total", STATUS_ELIGIBLE, "Total storage stays within 200 GB."))

    existing = _count_active(usage)
    if entry is not None and entry["shape"] == catalog.OCI_MICRO_SHAPE:
        micro_count = sum(1 for i in existing if i.machine_type == catalog.OCI_MICRO_SHAPE)
        if micro_count >= catalog.OCI_MAX_MICRO:
            checks.append(
                PolicyCheck(
                    "instance_count",
                    STATUS_BLOCKED,
                    f"Already at the Always Free limit of {catalog.OCI_MAX_MICRO} AMD micro instances.",
                    True,
                )
            )
        else:
            checks.append(PolicyCheck("instance_count", STATUS_ELIGIBLE, "Micro instance count within limit."))
    elif entry is not None and entry["shape"] == catalog.OCI_A1_SHAPE:
        a1 = [i for i in existing if i.machine_type.startswith("VM.Standard.A1.Flex")]
        used_ocpus = sum((i.ocpus or 0.0) for i in a1)
        used_memory = sum((i.memory_gb or 0.0) for i in a1)
        if used_ocpus + (entry["ocpus"] or 0) > catalog.OCI_MAX_A1_OCPUS + 1e-9:
            checks.append(
                PolicyCheck(
                    "a1_ocpus",
                    STATUS_BLOCKED,
                    f"Existing A1 usage ({used_ocpus:g} OCPUs) plus {entry['ocpus']:g} exceeds the "
                    f"{catalog.OCI_MAX_A1_OCPUS:g} OCPU Always Free limit.",
                    True,
                )
            )
        if used_memory + (entry["memory_gb"] or 0) > catalog.OCI_MAX_A1_MEMORY_GB + 1e-9:
            checks.append(
                PolicyCheck(
                    "a1_memory",
                    STATUS_BLOCKED,
                    f"Existing A1 usage ({used_memory:g} GB) plus {entry['memory_gb']:g} GB exceeds the "
                    f"{catalog.OCI_MAX_A1_MEMORY_GB:g} GB Always Free limit.",
                    True,
                )
            )
        if not any(c.code in {"a1_ocpus", "a1_memory"} for c in checks):
            checks.append(PolicyCheck("instance_count", STATUS_ELIGIBLE, "A1 OCPU/memory allocation within limit."))

    if spec["assign_public_ip"]:
        checks.append(
            PolicyCheck(
                "public_ip",
                STATUS_POTENTIALLY_CHARGEABLE,
                "Public IP requested: whether a public IP is Always Free depends on the chosen subnet "
                "and cannot be verified from this configuration. Provisioning with a public IP is blocked.",
                True,
            )
        )
        warnings.append("Public IP requested and blocked: eligibility depends on the chosen subnet.")
    elif spec["subnet_id"]:
        checks.append(
            PolicyCheck(
                "public_ip",
                STATUS_ELIGIBLE,
                "No public IP will be assigned by this app (assign_public_ip is false).",
            )
        )


def evaluate_create(
    *,
    provider: str,
    raw_spec: dict[str, Any],
    account_eligibility: AccountEligibility | None,
    usage: AccountUsage,
    settings: Settings,
    image: dict[str, Any] | None,
) -> PolicyDecision:
    """Evaluate a create request. Fails closed on any unknown or unverifiable input."""
    normalized, checks = _normalize_spec(raw_spec)
    warnings: list[str] = []

    if provider not in catalog.PROVIDER_NAMES:
        checks.append(
            PolicyCheck(
                "provider",
                STATUS_BLOCKED,
                f"Provider '{provider}' is not supported for provisioning.",
                True,
            )
        )
        return _finalize(provider, checks, warnings, normalized, settings)

    checks.append(_check_account(provider, account_eligibility))
    warnings.extend(catalog.PROVIDER_GENERAL_WARNINGS.get(provider, []))

    if not any(c.blocking and c.status == STATUS_BLOCKED for c in checks[:5]):
        # Only evaluate provider specifics if the normalized spec passed basic validation.
        if provider == "aws":
            _evaluate_aws(normalized, image, usage, settings, checks, warnings)
        elif provider == "gcp":
            _evaluate_gcp(normalized, image, usage, checks, warnings)
        elif provider == "oci":
            _evaluate_oci(normalized, image, usage, account_eligibility, checks, warnings)

    return _finalize(provider, checks, warnings, normalized, settings)


def _finalize(
    provider: str,
    checks: list[PolicyCheck],
    warnings: list[str],
    normalized: dict[str, Any],
    settings: Settings,
) -> PolicyDecision:
    blocking = [c for c in checks if c.blocking]
    if blocking:
        status = max((c.status for c in blocking), key=lambda s: _PRIORITY.get(s, 0))
    elif any(c.status == STATUS_POTENTIALLY_CHARGEABLE for c in checks):
        status = STATUS_POTENTIALLY_CHARGEABLE
    elif any(c.status == STATUS_INELIGIBLE for c in checks):
        status = STATUS_INELIGIBLE
    elif any(c.status == STATUS_REQUIRES_VERIFICATION for c in checks):
        status = STATUS_REQUIRES_VERIFICATION
    else:
        status = STATUS_ELIGIBLE
    # Deduplicate warnings preserving order.
    seen: set[str] = set()
    unique_warnings = []
    for warning in warnings:
        if warning not in seen:
            seen.add(warning)
            unique_warnings.append(warning)
    return PolicyDecision(
        provider=provider,
        allowed=not blocking,
        status=status,
        catalog_version=catalog.CATALOG_VERSION,
        checks=checks,
        warnings=unique_warnings,
        normalized_spec=normalized,
        requires_confirmation=True,
    )
