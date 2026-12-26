"""Versioned, server-side free-tier catalog.

Every entry here is an explicit allowlist. Anything absent from the catalog is blocked by the
policy engine; nothing is discovered dynamically and automatically trusted.
"""

from __future__ import annotations

from typing import Any

CATALOG_VERSION = "2026-12-26.1"
CATALOG_LAST_REVIEWED = "2026-12-26"

PROVIDER_NAMES = {
    "aws": "Amazon Web Services",
    "gcp": "Google Cloud Platform",
    "oci": "Oracle Cloud Infrastructure",
}

# AWS: only EC2 instance types listed as Free Tier eligible for the credits-based Free plan
# that launched on 15 July 2025. Legacy 12-month t2.micro offers have expired.
AWS_MACHINE_TYPES: dict[str, dict[str, Any]] = {
    "t3.micro": {"vcpus": 2, "memory_mb": 1024, "architecture": "x86_64"},
    "t3.small": {"vcpus": 2, "memory_mb": 2048, "architecture": "x86_64"},
    "t4g.micro": {"vcpus": 2, "memory_mb": 1024, "architecture": "arm64"},
    "t4g.small": {"vcpus": 2, "memory_mb": 2048, "architecture": "arm64"},
}
AWS_EBS_TYPES = ["gp3", "gp2", "standard"]
AWS_MAX_DISK_GB = 30
AWS_MAX_INSTANCES = 1

# GCP Compute Engine Always Free.
GCP_REGIONS: dict[str, str] = {
    "us-west1": "Oregon, USA",
    "us-central1": "Iowa, USA",
    "us-east1": "South Carolina, USA",
}
GCP_MACHINE_TYPES: dict[str, dict[str, Any]] = {
    "e2-micro": {"vcpus": 2, "memory_mb": 1024, "architecture": "x86_64"},
}
GCP_DISK_TYPES = ["pd-standard"]
GCP_MAX_DISK_GB = 30
GCP_MAX_INSTANCES = 1
GCP_ALLOWED_IMAGE_PROJECTS = ["debian-cloud", "ubuntu-os-cloud"]

# OCI Always Free (catalog reviewed 26 Dec 2026: A1 allocation is 2 OCPU / 12 GB total).
OCI_MICRO_SHAPE = "VM.Standard.E2.1.Micro"
OCI_A1_SHAPE = "VM.Standard.A1.Flex"
OCI_MACHINE_TYPES: dict[str, dict[str, Any]] = {
    "VM.Standard.E2.1.Micro": {
        "display_name": "OCI AMD Micro (1/8 OCPU, 1 GB)",
        "shape": OCI_MICRO_SHAPE,
        "shape_config": None,
        "vcpus": 0.125,
        "memory_mb": 1024,
        "memory_gb": 1.0,
        "ocpus": None,
        "architecture": "x86_64",
    },
    "VM.Standard.A1.Flex:1:6": {
        "display_name": "OCI Ampere A1 (1 OCPU, 6 GB)",
        "shape": OCI_A1_SHAPE,
        "shape_config": {"ocpus": 1.0, "memory_gb": 6.0},
        "vcpus": 1,
        "memory_mb": 6144,
        "memory_gb": 6.0,
        "ocpus": 1.0,
        "architecture": "arm64",
    },
    "VM.Standard.A1.Flex:2:12": {
        "display_name": "OCI Ampere A1 (2 OCPU, 12 GB)",
        "shape": OCI_A1_SHAPE,
        "shape_config": {"ocpus": 2.0, "memory_gb": 12.0},
        "vcpus": 2,
        "memory_mb": 12288,
        "memory_gb": 12.0,
        "ocpus": 2.0,
        "architecture": "arm64",
    },
}
OCI_DISK_TYPES = ["boot"]
OCI_MIN_BOOT_GB = 50
OCI_MAX_STORAGE_GB = 200
OCI_MAX_MICRO = 2
OCI_MAX_A1_OCPUS = 2.0
OCI_MAX_A1_MEMORY_GB = 12.0

PROVIDER_GENERAL_WARNINGS = {
    "aws": [
        "AWS Free plan eligibility depends on your account creation date and remaining credits; "
        "EC2 usage consumes credits and paid billing starts if you convert or exceed the plan.",
        "EBS volumes beyond 30 GB, snapshots, public IPv4 addresses, Elastic IPs and data transfer "
        "outside free allowances can be billed.",
    ],
    "gcp": [
        "Only one non-preemptible e2-micro in us-west1/us-central1/us-east1, 30 GB of pd-standard "
        "disk and 1 GB of North America egress are in the Always Free tier.",
        "External IPv4 addresses are billed at about $0.005/hour after one free hour per month.",
        "Balanced/SSD disks, other machine types, other regions, GPUs and extra egress are billable.",
    ],
    "oci": [
        "Always Free compute and block storage are available only in your tenancy home region.",
        "Always Free instances can be reclaimed if idle for 7 days below 20% CPU/network/memory.",
        "Ampere A1 capacity can be unavailable ('out of host capacity'); outbound data above "
        "10 TB/month can be billed.",
    ],
}


def catalog_snapshot() -> dict[str, Any]:
    """Sanitized public catalog for the frontend policy dashboard."""
    return {
        "version": CATALOG_VERSION,
        "last_reviewed": CATALOG_LAST_REVIEWED,
        "providers": {
            "aws": {
                "display_name": PROVIDER_NAMES["aws"],
                "region_source": "Configured AWS_ALLOWED_REGIONS allowlist",
                "machine_types": {
                    key: {
                        "display_name": key,
                        "vcpus": value["vcpus"],
                        "memory_mb": value["memory_mb"],
                        "architecture": value["architecture"],
                    }
                    for key, value in AWS_MACHINE_TYPES.items()
                },
                "disk_types": AWS_EBS_TYPES,
                "max_disk_gb": AWS_MAX_DISK_GB,
                "max_instances": AWS_MAX_INSTANCES,
                "verification": "Requires Free plan/credits eligibility to be verified "
                "(see AWS_SETUP.md for AWS_VERIFIED_ACCOUNT_IDS).",
                "warnings": PROVIDER_GENERAL_WARNINGS["aws"],
            },
            "gcp": {
                "display_name": PROVIDER_NAMES["gcp"],
                "regions": [
                    {"id": key, "display_name": value} for key, value in GCP_REGIONS.items()
                ],
                "machine_types": {
                    key: {
                        "display_name": key,
                        "vcpus": value["vcpus"],
                        "memory_mb": value["memory_mb"],
                        "architecture": value["architecture"],
                    }
                    for key, value in GCP_MACHINE_TYPES.items()
                },
                "disk_types": GCP_DISK_TYPES,
                "max_disk_gb": GCP_MAX_DISK_GB,
                "max_instances": GCP_MAX_INSTANCES,
                "allowed_image_projects": GCP_ALLOWED_IMAGE_PROJECTS,
                "verification": "Requires the Cloud Billing API to confirm billing is enabled "
                "or explicit project verification in GCP_VERIFIED_PROJECT_IDS.",
                "warnings": PROVIDER_GENERAL_WARNINGS["gcp"],
            },
            "oci": {
                "display_name": PROVIDER_NAMES["oci"],
                "regions": "Home region only (resolved from tenancy region subscriptions)",
                "machine_types": {
                    key: {
                        "display_name": value["display_name"],
                        "shape": value["shape"],
                        "vcpus": value["vcpus"],
                        "memory_mb": value["memory_mb"],
                        "ocpus": value["ocpus"],
                        "architecture": value["architecture"],
                    }
                    for key, value in OCI_MACHINE_TYPES.items()
                },
                "disk_types": OCI_DISK_TYPES,
                "min_boot_gb": OCI_MIN_BOOT_GB,
                "max_storage_gb": OCI_MAX_STORAGE_GB,
                "max_micro_instances": OCI_MAX_MICRO,
                "max_a1_ocpus": OCI_MAX_A1_OCPUS,
                "max_a1_memory_gb": OCI_MAX_A1_MEMORY_GB,
                "verification": "Verified from the tenancy home region; Always Free applies only there.",
                "warnings": PROVIDER_GENERAL_WARNINGS["oci"],
            },
        },
    }
