"""Unit tests for the server-side free-tier policy engine (no cloud access)."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.policies import (
    STATUS_BLOCKED,
    STATUS_ELIGIBLE,
    STATUS_INELIGIBLE,
    STATUS_POTENTIALLY_CHARGEABLE,
    STATUS_REQUIRES_VERIFICATION,
    catalog,
    evaluate_create,
)
from app.providers.base import AccountEligibility, AccountUsage, UsageInstance


def make_settings(**overrides) -> Settings:
    defaults = dict(
        testing=True,
        environment="testing",
        secret_key="x",
        credential_master_key="x",
        database_url="sqlite+pysqlite:///:memory:",
        aws_allowed_regions=["us-east-1", "ap-south-1"],
    )
    defaults.update(overrides)
    return Settings(**defaults)


def verified_aws():
    return AccountEligibility("verified", "Verified for tests", "test", {"account_id": "123456789012"})


def base_aws_spec(**overrides):
    spec = {
        "name": "web-01",
        "region": "us-east-1",
        "machine_type": "t3.micro",
        "image_id": "ami-123",
        "disk_type": "gp3",
        "disk_gb": 8,
        "assign_public_ip": False,
    }
    spec.update(overrides)
    return spec


AWS_IMAGE = {"id": "ami-123", "name": "Amazon Linux 2023", "architecture": "x86_64", "project": "amazon"}


def test_aws_valid_free_tier_config_is_allowed():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is True
    assert decision.status == STATUS_ELIGIBLE
    assert decision.requires_confirmation is True
    assert decision.catalog_version == catalog.CATALOG_VERSION
    assert decision.normalized_spec["name"] == "web-01"
    assert decision.normalized_spec["assign_public_ip"] is False


def test_aws_unverified_account_is_blocked_by_default():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(),
        account_eligibility=AccountEligibility("requires_verification", "Cannot verify plan", "unverified"),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    assert decision.status == STATUS_REQUIRES_VERIFICATION
    code = next(c for c in decision.checks if c.code == "account_eligibility")
    assert code.blocking is True


def test_aws_missing_eligibility_blocks():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(),
        account_eligibility=None,
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    assert decision.status == STATUS_REQUIRES_VERIFICATION


@pytest.mark.parametrize(
    "machine_type",
    ["t3.micro", "t3.small", "t4g.micro", "t4g.small"],
)
def test_aws_catalog_machine_types_allowed_with_matching_image(machine_type):
    arch = catalog.AWS_MACHINE_TYPES[machine_type]["architecture"]
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(machine_type=machine_type),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image={"id": "ami-123", "name": "img", "architecture": arch},
    )
    assert decision.allowed is True


@pytest.mark.parametrize("machine_type", ["c5.large", "m5.large", "t3.large", "t2.micro", "g4dn.xlarge"])
def test_aws_unknown_or_paid_machine_types_are_blocked(machine_type):
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(machine_type=machine_type),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    assert decision.status == STATUS_BLOCKED


def test_aws_region_not_in_allowlist_blocked():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(region="eu-west-1"),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    assert any(c.code == "region" and c.blocking for c in decision.checks)


def test_aws_architecture_mismatch_blocked():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(machine_type="t4g.micro"),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,  # x86_64
    )
    assert decision.allowed is False
    assert any(c.code == "image_architecture" and c.blocking for c in decision.checks)


def test_aws_disk_limits_and_types():
    settings = make_settings()
    too_big = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(disk_gb=31),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=settings,
        image=AWS_IMAGE,
    )
    assert too_big.allowed is False
    at_limit = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(disk_gb=30),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=settings,
        image=AWS_IMAGE,
    )
    assert at_limit.allowed is True
    io2 = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(disk_type="io2"),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=settings,
        image=AWS_IMAGE,
    )
    assert io2.allowed is False


def test_aws_existing_instance_and_storage_block_new_creation():
    usage = AccountUsage(
        instances=[UsageInstance(external_id="i-1", machine_type="t3.micro", region="us-east-1", disk_gb=8)],
        total_storage_gb=25,
    )
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(disk_gb=8),
        account_eligibility=verified_aws(),
        usage=usage,
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    codes = {c.code for c in decision.checks if c.blocking}
    assert "instance_count" in codes
    assert "storage_total" in codes


def test_aws_public_ip_is_blocked_as_potentially_chargeable():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(assign_public_ip=True),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    assert decision.status == STATUS_POTENTIALLY_CHARGEABLE
    assert any(c.code == "public_ip" and c.blocking for c in decision.checks)
    assert any("Public IPv4" in w for w in decision.warnings)


def test_aws_unverified_image_blocks():
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=None,
    )
    assert decision.allowed is False


# ------------------------------------------------------------------------------ GCP
def gcp_spec(**overrides):
    spec = {
        "name": "gcp-01",
        "region": "us-central1",
        "zone": "us-central1-a",
        "machine_type": "e2-micro",
        "image_id": "projects/debian-cloud/global/images/debian-12",
        "disk_type": "pd-standard",
        "disk_gb": 30,
        "assign_public_ip": False,
    }
    spec.update(overrides)
    return spec


GCP_IMAGE = {
    "id": "projects/debian-cloud/global/images/debian-12",
    "name": "debian-12",
    "project": "debian-cloud",
    "architecture": "x86_64",
}


def test_gcp_valid_config_allowed():
    decision = evaluate_create(
        provider="gcp",
        raw_spec=gcp_spec(),
        account_eligibility=AccountEligibility("verified", "Billing enabled"),
        usage=AccountUsage(),
        settings=make_settings(),
        image=GCP_IMAGE,
    )
    assert decision.allowed is True
    assert decision.status == STATUS_ELIGIBLE


@pytest.mark.parametrize("region", ["us-west1", "us-central1", "us-east1"])
def test_gcp_always_free_regions(region):
    decision = evaluate_create(
        provider="gcp",
        raw_spec=gcp_spec(region=region, zone=f"{region}-a"),
        account_eligibility=AccountEligibility("verified", "ok"),
        usage=AccountUsage(),
        settings=make_settings(),
        image=GCP_IMAGE,
    )
    assert decision.allowed is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"region": "europe-west1", "zone": "europe-west1-b"},
        {"machine_type": "e2-small"},
        {"disk_type": "pd-balanced"},
        {"disk_gb": 31},
        {"assign_public_ip": True},
    ],
)
def test_gcp_non_free_tier_choices_blocked(overrides):
    decision = evaluate_create(
        provider="gcp",
        raw_spec=gcp_spec(**overrides),
        account_eligibility=AccountEligibility("verified", "ok"),
        usage=AccountUsage(),
        settings=make_settings(),
        image=GCP_IMAGE,
    )
    assert decision.allowed is False


def test_gcp_image_project_must_be_allowlisted():
    decision = evaluate_create(
        provider="gcp",
        raw_spec=gcp_spec(),
        account_eligibility=AccountEligibility("verified", "ok"),
        usage=AccountUsage(),
        settings=make_settings(),
        image={"id": "x", "name": "custom", "project": "my-paid-project", "architecture": "x86_64"},
    )
    assert decision.allowed is False
    assert any(c.code == "image" and c.blocking for c in decision.checks)


def test_gcp_second_e2_micro_blocked():
    usage = AccountUsage(
        instances=[UsageInstance(external_id="us-central1-a/one", machine_type="e2-micro", region="us-central1", disk_gb=10)]
    )
    decision = evaluate_create(
        provider="gcp",
        raw_spec=gcp_spec(disk_gb=10),
        account_eligibility=AccountEligibility("verified", "ok"),
        usage=usage,
        settings=make_settings(),
        image=GCP_IMAGE,
    )
    assert decision.allowed is False
    codes = {c.code for c in decision.checks if c.blocking}
    assert "instance_count" in codes
    # 10 + 10 is within 30 GB, so storage is not the blocker here.
    assert "storage_total" not in codes


# ------------------------------------------------------------------------------ OCI
def oci_spec(**overrides):
    spec = {
        "name": "oci-01",
        "region": "ap-mumbai-1",
        "zone": "AD-1",
        "machine_type": "VM.Standard.E2.1.Micro",
        "image_id": "ocid1.image.oc1..abc",
        "disk_type": "boot",
        "disk_gb": 50,
        "assign_public_ip": False,
    }
    spec.update(overrides)
    return spec


def oci_eligibility(home_region="ap-mumbai-1"):
    return AccountEligibility("verified", "home region", "oci_identity", {"home_region": home_region})


OCI_IMAGE = {"id": "ocid1.image.oc1..abc", "name": "Oracle Linux 8", "architecture": "x86_64"}


def test_oci_micro_valid_allowed():
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert decision.allowed is True


def test_oci_non_home_region_blocked():
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(region="us-ashburn-1"),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert decision.allowed is False
    assert decision.status == STATUS_INELIGIBLE


def test_oci_unknown_home_region_blocks():
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(),
        account_eligibility=oci_eligibility(home_region=None),
        usage=AccountUsage(),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert decision.allowed is False


def test_oci_boot_volume_minimum_and_total():
    too_small = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(disk_gb=49),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert too_small.allowed is False
    over_total = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(disk_gb=60),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(total_storage_gb=150),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert over_total.allowed is False
    assert any(c.code == "storage_total" for c in over_total.checks if c.blocking)


def test_oci_micro_limit_two():
    usage = AccountUsage(
        instances=[
            UsageInstance(external_id="a", machine_type="VM.Standard.E2.1.Micro", region="ap-mumbai-1", disk_gb=50),
            UsageInstance(external_id="b", machine_type="VM.Standard.E2.1.Micro", region="ap-mumbai-1", disk_gb=50),
        ],
        total_storage_gb=100,
    )
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(),
        account_eligibility=oci_eligibility(),
        usage=usage,
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert decision.allowed is False
    assert any(c.code == "instance_count" and c.blocking for c in decision.checks)


def test_oci_a1_catalog_and_quota():
    a1_small = oci_spec(machine_type="VM.Standard.A1.Flex:1:6")
    a1_image = {"id": "img-arm", "name": "Oracle Linux aarch64", "architecture": "arm64"}
    decision = evaluate_create(
        provider="oci",
        raw_spec=a1_small,
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=a1_image,
    )
    assert decision.allowed is True

    usage = AccountUsage(
        instances=[
            UsageInstance(
                external_id="a1-existing",
                machine_type="VM.Standard.A1.Flex:2:12",
                region="ap-mumbai-1",
                ocpus=2.0,
                memory_gb=12.0,
                disk_gb=50,
            )
        ],
        total_storage_gb=200,
    )
    exhausted = evaluate_create(
        provider="oci",
        raw_spec=a1_small,
        account_eligibility=oci_eligibility(),
        usage=usage,
        settings=make_settings(),
        image=a1_image,
    )
    assert exhausted.allowed is False
    codes = {c.code for c in exhausted.checks if c.blocking}
    assert "a1_ocpus" in codes and "a1_memory" in codes
    assert "storage_total" in codes

    arch_mismatch = evaluate_create(
        provider="oci",
        raw_spec=a1_small,
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image={"id": "img-x86", "name": "Oracle Linux x86_64", "architecture": "x86_64"},
    )
    assert arch_mismatch.allowed is False


def test_oci_extra_block_disk_or_public_ip_blocked():
    extra = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(disk_type="block"),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert extra.allowed is False
    public = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(assign_public_ip=True),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=OCI_IMAGE,
    )
    assert public.allowed is False


# ----------------------------------------------------------------------- generic
@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "Bad Name!"),
        ("name", "-leading"),
        ("name", "a"),
        ("region", ""),
        ("machine_type", "x" * 300),
        ("image_id", ""),
    ],
)
def test_invalid_spec_fields_blocked(field, value):
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(**{field: value}),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False


@pytest.mark.parametrize("disk_gb", [0, -5, "ten", None])
def test_invalid_disk_size_blocked(disk_gb):
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(disk_gb=disk_gb),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False


def test_unknown_provider_blocked():
    decision = evaluate_create(
        provider="azure",
        raw_spec=base_aws_spec(),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert decision.allowed is False
    assert decision.status == STATUS_BLOCKED


def test_normalization_is_deterministic_for_spec_hash():
    from app.policies import spec_hash

    first = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(name="  WEB-01 "),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    second = evaluate_create(
        provider="aws",
        raw_spec={
            "name": "web-01",
            "region": "us-east-1",
            "machine_type": "t3.micro",
            "image_id": "ami-123",
            "disk_type": "gp3",
            "disk_gb": 8,
            "assign_public_ip": False,
            "zone": None,
            "subnet_id": "",
            "security_group_ids": [],
        },
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=make_settings(),
        image=AWS_IMAGE,
    )
    assert first.allowed and second.allowed
    assert spec_hash(first.normalized_spec) == spec_hash(second.normalized_spec)
