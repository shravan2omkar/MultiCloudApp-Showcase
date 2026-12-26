"""Mocked OCI Compute adapter tests. No Oracle Cloud network calls are made."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_policy import OCI_IMAGE, make_settings, oci_eligibility, oci_spec

from app.errors import NotFoundError, PolicyBlockedError, ProviderError, ValidationError
from app.policies import evaluate_create
from app.providers.base import AccountUsage, InstanceCreateSpec
from app.providers.oci import OciProvider


def oci_credentials(region="ap-mumbai-1") -> dict:
    return {
        "tenancy_ocid": "ocid1.tenancy.oc1..tenancy",
        "user_ocid": "ocid1.user.oc1..user",
        "fingerprint": "aa:bb:cc:dd",
        "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n",
        "region": region,
        "compartment_ocid": "ocid1.compartment.oc1..compartment",
    }


SUBSCRIPTIONS = [
    SimpleNamespace(region_name="ap-mumbai-1", region_key="BOM", is_home_region=True),
    SimpleNamespace(region_name="us-ashburn-1", region_key="IAD", is_home_region=False),
]


def raw_oci(ocid="ocid1.instance.oc1..abc", state="RUNNING", shape="VM.Standard.E2.1.Micro", ocpus=None, memory=None):
    cfg = SimpleNamespace(ocpus=ocpus, memory_in_gbs=memory) if ocpus is not None else None
    return SimpleNamespace(
        id=ocid,
        display_name="oci-01",
        shape=shape,
        shape_config=cfg,
        availability_domain="AD-1",
        lifecycle_state=state,
        image_id="ocid1.image.oc1..img",
        time_created="2026-01-01T00:00:00Z",
    )


class FakeIdentity:
    def __init__(self, subscriptions=None):
        self.subscriptions = subscriptions if subscriptions is not None else SUBSCRIPTIONS
        self.region_calls = []

    def list_region_subscriptions(self, tenancy_id):
        self.region_calls.append(("identity", tenancy_id))
        return SimpleNamespace(data=self.subscriptions)

    def get_user(self, user_id):
        return SimpleNamespace(data=SimpleNamespace(name="deployer"))


class FakeCompute:
    def __init__(self, raws=None, regions=None):
        self.raws = raws or []
        self.calls = []
        self.fail_get = False
        self.launch_error = None
        self.regions = regions or {}

    def list_instances(self, compartment_id, limit=None):
        self.calls.append(("list_instances", {"compartment_id": compartment_id, "limit": limit, "region": self.regions.get("current")}))
        return SimpleNamespace(data=self.raws)

    def get_instance(self, instance_id):
        self.calls.append(("get_instance", {"instance_id": instance_id}))
        if self.fail_get:
            raise NotFoundError("missing instance")
        return SimpleNamespace(data=self.raws[0])

    def list_shapes(self, compartment_id):
        self.calls.append(("list_shapes", {"compartment_id": compartment_id}))
        return SimpleNamespace(
            data=[SimpleNamespace(name="VM.Standard.E2.1.Micro"), SimpleNamespace(name="VM.Standard.A1.Flex"), SimpleNamespace(name="VM.Standard.E4.Flex")]
        )

    def list_availability_domains(self, compartment_id):
        return SimpleNamespace(data=[SimpleNamespace(name="AD-1"), SimpleNamespace(name="AD-2")])

    def list_images(self, compartment_id, operating_system, limit):
        self.calls.append(("list_images", {"operating_system": operating_system}))
        return SimpleNamespace(
            data=[
                SimpleNamespace(
                    id=f"ocid1.image.{operating_system}",
                    display_name=f"{operating_system} 8 (x86_64)",
                    lifecycle_state="AVAILABLE",
                    operating_system_version="8",
                ),
                SimpleNamespace(id="ocid1.image.unavailable", display_name="x", lifecycle_state="DELETED"),
            ]
        )

    def launch_instance(self, launch_instance_details):
        self.calls.append(("launch_instance", {"details": launch_instance_details}))
        if self.launch_error:
            raise self.launch_error
        return SimpleNamespace(
            data=SimpleNamespace(id="ocid1.instance.oc1..new"),
            headers={"opc-request-id": "oci-req-1"},
        )

    def instance_action(self, instance_id, action):
        self.calls.append(("instance_action", {"instance_id": instance_id, "action": action}))
        return SimpleNamespace(data=SimpleNamespace(), headers={"opc-request-id": f"oci-{action}"})


class FakeVnet:
    def __init__(self, subnets=None):
        self.subnets = subnets if subnets is not None else [SimpleNamespace(id="ocid1.subnet.oc1..sub")]
        self.calls = []

    def list_subnets(self, compartment_id, limit=None):
        self.calls.append(("list_subnets", compartment_id))
        return SimpleNamespace(data=self.subnets)

    def list_vnic_attachments(self, compartment_id, instance_id):
        return SimpleNamespace(data=[SimpleNamespace(vnic_id="ocid1.vnic.oc1..v")])

    def get_vnic(self, vnic_id):
        return SimpleNamespace(data=SimpleNamespace(private_ip="10.0.0.20", public_ip="203.0.113.5"))


class FakeBlockstorage:
    def __init__(self, boot_volumes=None, volumes=None, error=None):
        self.boot_volumes = boot_volumes or []
        self.volumes = volumes or []
        self.error = error

    def list_boot_volumes(self, compartment_id):
        if self.error:
            raise self.error
        return SimpleNamespace(data=self.boot_volumes)

    def list_volumes(self, compartment_id):
        if self.error:
            raise self.error
        return SimpleNamespace(data=self.volumes)


def make_provider(monkeypatch, *, raws=None, identity=None, vnet=None, storage=None, **settings_overrides):
    provider = OciProvider(make_settings(**settings_overrides))
    identity = identity or FakeIdentity()
    compute = FakeCompute(raws)
    vnet = vnet or FakeVnet()
    storage = storage or FakeBlockstorage(
        boot_volumes=[SimpleNamespace(lifecycle_state="AVAILABLE", instance_id="ocid1.instance.oc1..abc", size_in_gbs=50)],
        volumes=[SimpleNamespace(lifecycle_state="AVAILABLE", size_in_gbs=10)],
    )
    provider._identity = lambda credentials, region=None: identity  # type: ignore[method-assign]
    provider._compute = lambda credentials, region=None: compute  # type: ignore[method-assign]
    provider._vnet = lambda credentials, region: vnet  # type: ignore[method-assign]
    provider._blockstorage = lambda credentials, region: storage  # type: ignore[method-assign]
    return provider, {"identity": identity, "compute": compute, "vnet": vnet, "storage": storage}


def test_oci_validate_credentials_resolves_home_region_and_sanitizes(monkeypatch):
    provider, clients = make_provider(monkeypatch)
    result = provider.validate_credentials(oci_credentials())
    assert result.valid is True
    assert result.metadata["home_region"] == "ap-mumbai-1"
    assert result.metadata["user_name"] == "deployer"
    assert set(result.metadata["regions"]) == {"ap-mumbai-1", "us-ashburn-1"}
    assert "FAKE" not in str(result.metadata) and "PRIVATE KEY" not in str(result.metadata)
    assert clients["compute"].calls[-1][0] == "list_instances"
    assert clients["compute"].calls[-1][1]["limit"] == 1


def test_oci_validate_credentials_rejects_bad_config():
    provider = OciProvider(make_settings())
    result = provider.validate_credentials({"tenancy_ocid": "x"})
    assert result.valid is False
    with pytest.raises(Exception) as exc:
        provider._oci_config({"tenancy_ocid": "t", "user_ocid": "u", "fingerprint": "f", "private_key": "not-pem", "region": "r"})
    assert "PEM" in str(exc.value)


def test_oci_validate_credentials_no_home_region(monkeypatch):
    provider, _clients = make_provider(
        monkeypatch,
        identity=FakeIdentity([SimpleNamespace(region_name="ap-mumbai-1", region_key="BOM", is_home_region=False)]),
    )
    result = provider.validate_credentials(oci_credentials())
    assert result.valid is False
    assert "home region" in result.message.lower()


def test_oci_eligibility_branches(monkeypatch):
    provider, _clients = make_provider(monkeypatch)
    verified = provider.get_account_eligibility(oci_credentials(), {"home_region": "ap-mumbai-1"})
    assert verified.status == "verified"
    assert verified.details["home_region"] == "ap-mumbai-1"
    resolved = provider.get_account_eligibility(oci_credentials(), {})
    assert resolved.status == "verified"
    assert resolved.details["home_region"] == "ap-mumbai-1"


def test_oci_discovery_only_home_region_is_eligible(monkeypatch):
    provider, clients = make_provider(monkeypatch)
    regions = provider.list_regions(oci_credentials())
    assert [r.id for r in regions] == ["ap-mumbai-1", "us-ashburn-1"]
    assert [r.free_tier_eligible for r in regions] == [True, False]

    shapes = provider.list_machine_types(oci_credentials(), "ap-mumbai-1")
    assert "VM.Standard.E2.1.Micro" in [s.id for s in shapes]
    assert "VM.Standard.A1.Flex:1:6" in [s.id for s in shapes]
    assert all(s.free_tier_eligible for s in shapes)
    assert provider.list_machine_types(oci_credentials(), "us-ashburn-1") == []

    images = provider.list_images(oci_credentials(), "ap-mumbai-1")
    assert len(images) == 2
    assert all(i.id != "ocid1.image.unavailable" for i in images)
    assert provider.list_images(oci_credentials(), "us-ashburn-1") == []
    assert clients["compute"].calls


def test_oci_list_instances_usage_and_get(monkeypatch):
    raw = raw_oci()
    provider, clients = make_provider(monkeypatch, raws=[raw, raw_oci(ocid="ocid1.instance.oc1..terminated", state="TERMINATED")])
    listed = provider.list_instances(oci_credentials())
    assert len(listed) == 1
    inst = listed[0]
    assert inst.id == "ap-mumbai-1/ocid1.instance.oc1..abc"
    assert inst.region == "ap-mumbai-1"
    assert inst.machine_type == "VM.Standard.E2.1.Micro"
    assert inst.state == "RUNNING"
    assert inst.private_ip == "10.0.0.20"
    assert inst.public_ip == "203.0.113.5"
    assert inst.disk_gb == 50
    assert inst.architecture == "x86_64"

    usage = provider.get_account_usage(oci_credentials())
    assert isinstance(usage, AccountUsage)
    assert usage.total_storage_gb == 60.0
    assert usage.instances[0].disk_gb == 50

    fetched = provider.get_instance(oci_credentials(), "ap-mumbai-1/ocid1.instance.oc1..abc")
    assert fetched.name == "oci-01"
    with pytest.raises(ValidationError):
        provider.get_instance(oci_credentials(), "ocid1.instance.oc1..noslash")
    clients["compute"].fail_get = True
    with pytest.raises(NotFoundError):
        provider.get_instance(oci_credentials(), "ap-mumbai-1/ocid1.instance.oc1..abc")


def test_oci_create_instance_home_region_and_launch_details(monkeypatch):
    provider, clients = make_provider(monkeypatch)
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=provider.settings,
        image=OCI_IMAGE,
    ).to_dict()
    spec = InstanceCreateSpec(
        name="oci-01",
        region="ap-mumbai-1",
        zone="AD-1",
        machine_type="VM.Standard.E2.1.Micro",
        image_id="ocid1.image.oc1..abc",
        disk_type="boot",
        disk_gb=50,
        assign_public_ip=False,
    )
    with pytest.raises(PolicyBlockedError):
        provider.create_instance(oci_credentials(), spec, {"allowed": False})
    assert not clients["compute"].calls

    result = provider.create_instance(oci_credentials(), spec, decision)
    assert result.accepted is True
    assert result.instance_id == "ap-mumbai-1/ocid1.instance.oc1..new"
    assert result.provider_request_id == "oci-req-1"
    details = clients["compute"].calls[-1][1]["details"]
    assert details.shape == "VM.Standard.E2.1.Micro"
    assert details.create_vnic_details.subnet_id == "ocid1.subnet.oc1..sub"
    assert details.create_vnic_details.assign_public_ip is False
    assert details.source_details.boot_volume_size_in_gbs == 50

    non_home = InstanceCreateSpec(
        name="oci-02",
        region="us-ashburn-1",
        zone="AD-1",
        machine_type="VM.Standard.E2.1.Micro",
        image_id="ocid1.image.oc1..abc",
        disk_type="boot",
        disk_gb=50,
    )
    with pytest.raises(ValidationError):
        provider.create_instance(oci_credentials(), non_home, decision)


def test_oci_create_instance_does_not_create_networking(monkeypatch):
    provider, _clients = make_provider(monkeypatch, vnet=FakeVnet(subnets=[]))
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=provider.settings,
        image=OCI_IMAGE,
    ).to_dict()
    spec = InstanceCreateSpec(
        name="oci-01",
        region="ap-mumbai-1",
        zone="AD-1",
        machine_type="VM.Standard.E2.1.Micro",
        image_id="ocid1.image.oc1..abc",
        disk_type="boot",
        disk_gb=50,
    )
    with pytest.raises(ValidationError) as exc:
        provider.create_instance(oci_credentials(), spec, decision)
    assert "subnet" in str(exc.value).lower()


def test_oci_out_of_capacity_maps_without_paid_fallback(monkeypatch):
    provider, clients = make_provider(monkeypatch)

    class CapacityError(Exception):
        status = 500
        code = "InternalError"
        message = "Out of host capacity."

    clients["compute"].launch_error = CapacityError()
    decision = evaluate_create(
        provider="oci",
        raw_spec=oci_spec(),
        account_eligibility=oci_eligibility(),
        usage=AccountUsage(),
        settings=provider.settings,
        image=OCI_IMAGE,
    ).to_dict()
    spec = InstanceCreateSpec(
        name="oci-01",
        region="ap-mumbai-1",
        zone="AD-1",
        machine_type="VM.Standard.E2.1.Micro",
        image_id="ocid1.image.oc1..abc",
        disk_type="boot",
        disk_gb=50,
    )
    with pytest.raises(ProviderError) as exc:
        provider.create_instance(oci_credentials(), spec, decision)
    assert exc.value.code == "out_of_capacity"
    assert exc.value.status_code == 409
    assert "will not upgrade" in exc.value.message
    assert len([c for c in clients["compute"].calls if c[0] == "launch_instance"]) == 1


def test_oci_lifecycle_actions(monkeypatch):
    provider, clients = make_provider(monkeypatch)
    for action, expected_action, state in (
        ("start", "START", "STARTING"),
        ("stop", "STOP", "STOPPING"),
        ("reboot", "SOFTRESET", "RUNNING"),
        ("terminate", "TERMINATE", "TERMINATING"),
    ):
        result = getattr(provider, f"{action}_instance")(oci_credentials(), "ap-mumbai-1/ocid1.instance.oc1..abc")
        assert result.accepted is True
        assert result.state == state
        assert result.provider_request_id == f"oci-{expected_action}"
    calls = [c for c in clients["compute"].calls if c[0] == "instance_action"]
    assert [c[1]["action"] for c in calls] == ["START", "STOP", "SOFTRESET", "TERMINATE"]
    assert all(c[1]["instance_id"] == "ocid1.instance.oc1..abc" for c in calls)
