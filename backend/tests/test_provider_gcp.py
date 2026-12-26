"""Mocked GCP Compute Engine adapter tests. No Google Cloud network calls are made."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from test_policy import GCP_IMAGE, gcp_spec, make_settings

from app.errors import NotFoundError, PolicyBlockedError, ProviderError, ValidationError
from app.policies import evaluate_create
from app.providers.base import AccountUsage, InstanceCreateSpec
from app.providers.gcp import GcpProvider


def gcp_credentials() -> dict:
    return {
        "service_account_json": json.dumps(
            {
                "type": "service_account",
                "project_id": "demo-project",
                "client_email": "deployer@demo-project.iam.gserviceaccount.com",
                "private_key": "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----\n",
            }
        ),
        "project_id": "demo-project",
    }


class FakeZones:
    def __init__(self):
        self.items = [
            SimpleNamespace(name="us-central1-a", region="https://x/regions/us-central1"),
            SimpleNamespace(name="us-central1-b", region="https://x/regions/us-central1"),
            SimpleNamespace(name="us-east1-b", region="https://x/regions/us-east1"),
        ]

    def list(self, **kwargs):
        assert kwargs["project"] == "demo-project"
        return iter(self.items)


class FakeMachineTypes:
    def __init__(self, names=None):
        self.names = names or ["e2-micro", "e2-small"]

    def list(self, **kwargs):
        return [SimpleNamespace(name=n) for n in self.names]


class FakeImages:
    def __init__(self, fail_project=None):
        self.fail_project = fail_project
        self.calls = []

    def get_from_family(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs["project"] == self.fail_project:
            raise NotFoundError("no such family")
        return SimpleNamespace(
            self_link=f"projects/{kwargs['project']}/global/images/{kwargs['family']}",
            name=kwargs["family"] + "-v1",
            architecture="X86_64",
        )


def raw_gce(name="gcp-01", status="RUNNING", zone="us-central1-a"):
    return SimpleNamespace(
        name=name,
        machine_type=f"https://x/zones/{zone}/machineTypes/e2-micro",
        status=status,
        network_interfaces=[
            SimpleNamespace(
                network_i_p="10.128.0.2",
                access_configs=[],
            )
        ],
        disks=[
            SimpleNamespace(
                boot=True,
                disk_size_gb=10,
                disk_type=f"https://x/zones/{zone}/diskTypes/pd-standard",
            )
        ],
        creation_timestamp="2026-01-01T00:00:00Z",
        id="1234",
    )


class FakeInstances:
    def __init__(self, raws=None):
        self.raws = raws or []
        self.calls = []
        self.fail_get = False
        self.operation = SimpleNamespace(name="operation-123")

    def aggregated_list(self, **kwargs):
        self.calls.append(("aggregated_list", kwargs))
        yield "zones/us-central1-a", SimpleNamespace(instances=self.raws)
        yield "global", SimpleNamespace(instances=[])

    def get(self, **kwargs):
        self.calls.append(("get", kwargs))
        if self.fail_get:
            raise ProviderError("GCP instance missing", code="gcp_not_found", status_code=404, provider="gcp")
        return self.raws[0]

    def insert(self, **kwargs):
        self.calls.append(("insert", kwargs))
        return self.operation

    def start(self, **kwargs):
        self.calls.append(("start", kwargs))
        return self.operation

    def stop(self, **kwargs):
        self.calls.append(("stop", kwargs))
        return self.operation

    def reset(self, **kwargs):
        self.calls.append(("reset", kwargs))
        return self.operation

    def delete(self, **kwargs):
        self.calls.append(("delete", kwargs))
        return self.operation


def make_provider(monkeypatch, *, instances=None, images_fail=None, machine_names=None, **settings_overrides):
    settings = make_settings(**settings_overrides)
    provider = GcpProvider(settings)
    clients = {
        "instances": instances or FakeInstances(),
        "zones": FakeZones(),
        "machine_types": FakeMachineTypes(machine_names),
        "images": FakeImages(images_fail),
    }
    provider._compute_clients = lambda credentials: clients  # type: ignore[method-assign]
    return provider, clients


def test_gcp_credentials_validation_rejects_missing_fields_without_calls():
    provider = GcpProvider(make_settings())
    result = provider.validate_credentials({"service_account_json": "{}"})
    assert result.valid is False
    assert "service account" in result.message.lower()


def test_gcp_validate_credentials_and_sanitized_metadata(monkeypatch):
    provider, _clients = make_provider(monkeypatch)
    result = provider.validate_credentials(gcp_credentials())
    assert result.valid is True
    assert result.metadata["project_id"] == "demo-project"
    assert result.metadata["client_email"].endswith(".gserviceaccount.com")
    assert "FAKE" not in str(result.metadata)
    assert "PRIVATE KEY" not in str(result.metadata)


def test_gcp_validate_credentials_maps_sdk_failure(monkeypatch):
    provider, _clients = make_provider(monkeypatch)
    provider._compute_clients = lambda credentials: (_ for _ in ()).throw(ProviderError("denied", code="gcp_permission_denied", status_code=403, provider="gcp"))  # type: ignore[method-assign]
    result = provider.validate_credentials(gcp_credentials())
    assert result.valid is False
    assert "validation failed" in result.message.lower()


def test_gcp_eligibility_uses_operator_allowlist_or_fails_closed(monkeypatch):
    provider, _clients = make_provider(monkeypatch)
    metadata = {"project_id": "demo-project"}
    # Without allowlist, billing lookup is attempted via SDK; simulate error -> requires_verification.
    provider._google_credentials = lambda credentials: object()  # type: ignore[method-assign]

    def fail_billing(*args, **kwargs):
        raise RuntimeError("network disabled in tests")

    monkeypatch.setattr("google.auth.transport.requests.AuthorizedSession", fail_billing)
    unverified = provider.get_account_eligibility(gcp_credentials(), metadata)
    assert unverified.status == "requires_verification"
    assert "blocked" in unverified.message.lower()

    listed = GcpProvider(make_settings(gcp_verified_project_ids=["demo-project"]))
    listed._compute_clients = provider._compute_clients  # type: ignore[method-assign]
    verified = listed.get_account_eligibility(gcp_credentials(), metadata)
    assert verified.status == "verified"
    assert verified.details["project_id"] == "demo-project"


def test_gcp_discovery_regions_machine_types_images(monkeypatch):
    provider, clients = make_provider(monkeypatch)
    regions = provider.list_regions(gcp_credentials())
    assert [r.id for r in regions] == ["us-west1", "us-central1", "us-east1"]
    central = next(r for r in regions if r.id == "us-central1")
    assert central.zones == ["us-central1-a", "us-central1-b"]
    assert all(r.free_tier_eligible for r in regions)

    machine_types = provider.list_machine_types(gcp_credentials(), "us-central1")
    assert [m.id for m in machine_types] == ["e2-micro"]
    assert machine_types[0].architecture == "x86_64"
    with pytest.raises(ValidationError):
        provider.list_machine_types(gcp_credentials(), "europe-west1")

    images = provider.list_images(gcp_credentials(), "us-central1")
    assert [i.project for i in images] == ["debian-cloud", "ubuntu-os-cloud"]
    assert all(i.architecture == "x86_64" for i in images)
    with pytest.raises(ValidationError):
        provider.list_images(gcp_credentials(), "europe-west1")


def test_gcp_list_instances_normalizes_usage_and_get(monkeypatch):
    raw = raw_gce()
    instances = FakeInstances([raw])
    provider, _clients = make_provider(monkeypatch, instances=instances)
    listed = provider.list_instances(gcp_credentials())
    assert len(listed) == 1
    inst = listed[0]
    assert inst.id == "us-central1-a/gcp-01"
    assert inst.region == "us-central1"
    assert inst.machine_type == "e2-micro"
    assert inst.state == "RUNNING"
    assert inst.private_ip == "10.128.0.2"
    assert inst.disk_type == "pd-standard" and inst.disk_gb == 10
    assert inst.architecture == "x86_64"

    usage = provider.get_account_usage(gcp_credentials())
    assert isinstance(usage, AccountUsage)
    assert usage.total_storage_gb == 10.0
    assert usage.instances[0].external_id == "us-central1-a/gcp-01"

    fetched = provider.get_instance(gcp_credentials(), "us-central1-a/gcp-01")
    assert fetched.name == "gcp-01"
    with pytest.raises(ValidationError):
        provider.get_instance(gcp_credentials(), "no-slash")
    instances.fail_get = True
    with pytest.raises(ProviderError):
        provider.get_instance(gcp_credentials(), "us-central1-a/gcp-01")


def test_gcp_create_instance_requires_allowed_decision_and_builds_free_tier_request(monkeypatch):
    instances = FakeInstances()
    provider, _clients = make_provider(monkeypatch, instances=instances)
    decision = evaluate_create(
        provider="gcp",
        raw_spec=gcp_spec(),
        account_eligibility=__import__("app.providers.base", fromlist=["AccountEligibility"]).AccountEligibility("verified", "ok"),
        usage=AccountUsage(),
        settings=provider.settings,
        image=GCP_IMAGE,
    ).to_dict()
    assert decision["allowed"] is True
    spec = InstanceCreateSpec(
        name="gcp-01",
        region="us-central1",
        zone="us-central1-a",
        machine_type="e2-micro",
        image_id="projects/debian-cloud/global/images/debian-12",
        disk_type="pd-standard",
        disk_gb=30,
        assign_public_ip=False,
    )
    with pytest.raises(PolicyBlockedError):
        provider.create_instance(gcp_credentials(), spec, {"allowed": False})
    assert not instances.calls

    result = provider.create_instance(gcp_credentials(), spec, decision)
    assert result.accepted is True
    assert result.instance_id == "us-central1-a/gcp-01"
    assert result.state == "PENDING"
    assert result.provider_request_id == "operation-123"
    call_name, kwargs = instances.calls[-1]
    assert call_name == "insert"
    resource = kwargs["instance_resource"]
    assert resource.machine_type.endswith("/machineTypes/e2-micro")
    assert resource.disks[0].initialize_params.disk_size_gb == 30
    assert resource.disks[0].initialize_params.disk_type.endswith("/diskTypes/pd-standard")
    # Public IP must never be requested because the policy blocks it.
    assert not getattr(resource.network_interfaces[0], "access_configs", None)

    bad_region = InstanceCreateSpec(
        name="gcp-02",
        region="europe-west1",
        zone="europe-west1-b",
        machine_type="e2-micro",
        image_id="img",
        disk_type="pd-standard",
        disk_gb=10,
    )
    with pytest.raises(ValidationError):
        provider.create_instance(gcp_credentials(), bad_region, decision)


@pytest.mark.parametrize(
    "action,method,expected_state",
    [("start", "start", "STARTING"), ("stop", "stop", "STOPPING"), ("reboot", "reset", "RUNNING"), ("terminate", "delete", "TERMINATING")],
)
def test_gcp_lifecycle_actions(monkeypatch, action, method, expected_state):
    instances = FakeInstances()
    provider, _clients = make_provider(monkeypatch, instances=instances)
    result = getattr(provider, f"{action}_instance")(gcp_credentials(), "us-central1-a/gcp-01")
    assert result.accepted is True
    assert result.state == expected_state
    assert result.provider_request_id == "operation-123"
    name, kwargs = instances.calls[-1]
    assert name == method
    assert kwargs["instance"] == "gcp-01"
    assert kwargs["zone"] == "us-central1-a"
