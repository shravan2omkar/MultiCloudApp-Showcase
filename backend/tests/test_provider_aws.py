"""Mocked AWS EC2 adapter tests. No AWS SDK network calls are made."""

from __future__ import annotations

import pytest
from botocore.exceptions import ClientError
from test_policy import AWS_IMAGE, base_aws_spec, make_settings, verified_aws

from app.config import Settings
from app.errors import PolicyBlockedError, ValidationError
from app.policies import evaluate_create
from app.providers.aws import AwsProvider
from app.providers.base import AccountUsage, InstanceCreateSpec, UsageInstance


def aws_settings(**overrides) -> Settings:
    values = dict(
        aws_allowed_regions=["us-east-1", "ap-south-1"],
        aws_verified_account_ids=[],
    )
    values.update(overrides)
    return make_settings(**values)


def client_error(code: str, message: str = "message", operation: str = "Op") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": message}}, operation)


CREDS = {"aws_access_key_id": "AKIAEXAMPLE", "aws_secret_access_key": "secret", "aws_session_token": "token-123"}


class FakeSessionFactory:
    def __init__(self, handler):
        self.handler = handler
        self.session_kwargs: list[dict] = []
        self.client_calls: list[tuple[str, str | None, object]] = []

    def __call__(self, **kwargs):
        self.session_kwargs.append(kwargs)
        outer = self

        class _Session:
            def client(self, service, region_name=None, config=None):
                outer.client_calls.append((service, region_name, config))
                return outer.handler(service, region_name, config)

        return _Session()


class FakePaginator:
    def __init__(self, pages):
        self.pages = pages

    def paginate(self, **kwargs):
        return iter(self.pages)


class FakeEc2:
    def __init__(self, *, instances=None, volumes=None, images=None, instance_types=None, regions=None, vpcs=None, subnets=None, groups=None, volumes_by_ids=None):
        self._instances = instances or []
        self._volumes = volumes or []
        self._images = images or []
        self._instance_types = instance_types or []
        self._regions = regions or []
        self._vpcs = vpcs
        self._subnets = subnets or []
        self._groups = groups or []
        self._volumes_by_ids = volumes_by_ids if volumes_by_ids is not None else {v["VolumeId"]: v for v in self._volumes}
        self.calls: list[tuple[str, dict]] = []
        self.run_response = None

    def get_paginator(self, name):
        self.calls.append((f"get_paginator:{name}", {}))
        if name == "describe_instances":
            return FakePaginator([{"Reservations": [{"Instances": self._instances[:2]}]}, {"Reservations": [{"Instances": self._instances[2:]}]}])
        if name == "describe_volumes":
            return FakePaginator([{"Volumes": self._volumes}])
        raise AssertionError(f"Unexpected paginator {name}")

    def describe_regions(self, **kwargs):
        self.calls.append(("describe_regions", kwargs))
        return {"Regions": [{"RegionName": name} for name in self._regions]}

    def describe_instance_types(self, **kwargs):
        self.calls.append(("describe_instance_types", kwargs))
        return {"InstanceTypes": [{"InstanceType": name} for name in self._instance_types]}

    def describe_images(self, **kwargs):
        self.calls.append(("describe_images", kwargs))
        owners = kwargs.get("Owners", [])
        if "ImageIds" in kwargs:
            return {"Images": [img for img in self._images if img["ImageId"] in kwargs["ImageIds"]]}
        return {"Images": [img for img in self._images if img.get("_owner") in owners]}

    def describe_instances(self, **kwargs):
        self.calls.append(("describe_instances", kwargs))
        wanted = kwargs.get("InstanceIds")
        matches = [i for i in self._instances if wanted is None or i["InstanceId"] in wanted]
        if wanted and not matches:
            raise client_error("InvalidInstanceID.NotFound", "not found", "DescribeInstances")
        return {"Reservations": [{"Instances": matches}] if matches else []}

    def describe_volumes(self, **kwargs):
        self.calls.append(("describe_volumes", kwargs))
        return {"Volumes": [self._volumes_by_ids[i] for i in kwargs.get("VolumeIds", []) if i in self._volumes_by_ids]}

    def describe_vpcs(self, **kwargs):
        self.calls.append(("describe_vpcs", kwargs))
        if self._vpcs is None:
            return {"Vpcs": [{"VpcId": "vpc-default"}]}
        return {"Vpcs": self._vpcs}

    def describe_subnets(self, **kwargs):
        self.calls.append(("describe_subnets", kwargs))
        return {"Subnets": self._subnets}

    def describe_security_groups(self, **kwargs):
        self.calls.append(("describe_security_groups", kwargs))
        return {"SecurityGroups": self._groups}

    def run_instances(self, **kwargs):
        self.calls.append(("run_instances", kwargs))
        return {
            "Instances": [
                {
                    "InstanceId": "i-new0123456789abcdef",
                    "Placement": {"AvailabilityZone": "us-east-1a"},
                    "PrivateIpAddress": "10.0.0.42",
                }
            ],
            "ResponseMetadata": {"RequestId": "req-aws-1"},
        }

    def start_instances(self, **kwargs):
        self.calls.append(("start_instances", kwargs))
        return {"ResponseMetadata": {"RequestId": "req-start"}}

    def stop_instances(self, **kwargs):
        self.calls.append(("stop_instances", kwargs))
        return {"ResponseMetadata": {"RequestId": "req-stop"}}

    def reboot_instances(self, **kwargs):
        self.calls.append(("reboot_instances", kwargs))
        return {"ResponseMetadata": {"RequestId": "req-reboot"}}

    def terminate_instances(self, **kwargs):
        self.calls.append(("terminate_instances", kwargs))
        return {"ResponseMetadata": {"RequestId": "req-term"}}


def raw_instance(instance_id="i-0123456789abcdef0", instance_type="t3.micro", state="running", region_az="us-east-1a", volumes=None):
    return {
        "InstanceId": instance_id,
        "InstanceType": instance_type,
        "State": {"Name": state},
        "Placement": {"AvailabilityZone": region_az},
        "PrivateIpAddress": "10.0.0.10",
        "ImageId": "ami-123",
        "VpcId": "vpc-1",
        "SubnetId": "subnet-1",
        "Tags": [{"Key": "Name", "Value": "web-01"}],
        "BlockDeviceMappings": [{"Ebs": {"VolumeId": v["VolumeId"]}} for v in (volumes or [])],
        "LaunchTime": __import__("datetime").datetime(2026, 1, 2, 3, 4, 5),
    }


def test_validate_credentials_uses_sts_and_never_returns_secret(monkeypatch):
    sts = FakeEc2()
    sts.get_caller_identity = lambda: {"Account": "123456789012", "Arn": "arn:aws:iam::123456789012:user/test"}
    factory = FakeSessionFactory(lambda service, region, config: sts if service == "sts" else FakeEc2())
    monkeypatch.setattr("boto3.session.Session", factory)
    provider = AwsProvider(aws_settings())
    result = provider.validate_credentials(CREDS)
    assert result.valid is True
    assert result.metadata == {"account_id": "123456789012", "arn": "arn:aws:iam::123456789012:user/test"}
    assert "secret" not in str(result.metadata)
    assert factory.session_kwargs[0]["aws_access_key_id"] == "AKIAEXAMPLE"
    assert factory.session_kwargs[0]["aws_session_token"] == "token-123"
    assert factory.session_kwargs[0]["aws_secret_access_key"] == "secret"
    config = factory.client_calls[0][2]
    assert config.connect_timeout == 5
    assert config.read_timeout == 12
    assert factory.client_calls[0][0] == "sts" and factory.client_calls[0][1] == "us-east-1"


def test_validate_credentials_rejects_missing_fields_without_calling_aws():
    provider = AwsProvider(aws_settings())
    result = provider.validate_credentials({"aws_access_key_id": "AKIA"})
    assert result.valid is False
    assert "required" in result.message


def test_validate_credentials_maps_invalid_key(monkeypatch):
    sts = FakeEc2()

    def fail():
        raise client_error("InvalidClientTokenId", "The security token included in the request is invalid.", "GetCallerIdentity")

    sts.get_caller_identity = fail
    factory = FakeSessionFactory(lambda service, region, config: sts)
    monkeypatch.setattr("boto3.session.Session", factory)
    result = AwsProvider(aws_settings()).validate_credentials(CREDS)
    assert result.valid is False
    assert "AWS rejected the provided credentials" in result.message


def test_eligibility_requires_operator_allowlist(monkeypatch):
    sts = FakeEc2()
    sts.get_caller_identity = lambda: {"Account": "123456789012", "Arn": "arn"}
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: sts))
    provider = AwsProvider(aws_settings())
    unverified = provider.get_account_eligibility(CREDS, {"account_id": "123456789012"})
    assert unverified.status == "requires_verification"
    assert "AWS_VERIFIED_ACCOUNT_IDS" in unverified.message

    verified_provider = AwsProvider(aws_settings(aws_verified_account_ids=["123456789012"]))
    verified = verified_provider.get_account_eligibility(CREDS, {"account_id": "123456789012"})
    assert verified.status == "verified"
    assert verified.details["account_id"] == "123456789012"
    # An account not on the list is still unverified.
    other = verified_provider.get_account_eligibility(CREDS, {"account_id": "999999999999"})
    assert other.status == "requires_verification"


def test_list_regions_filters_by_allowlist(monkeypatch):
    ec2 = FakeEc2(regions=["us-east-1", "eu-west-1"])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    regions = provider.list_regions(CREDS)
    assert [region.id for region in regions] == ["us-east-1"]
    assert regions[0].free_tier_eligible is True
    assert ec2.calls[0][0] == "describe_regions"


def test_list_regions_propagates_sanitized_errors(monkeypatch):
    ec2 = FakeEc2()
    ec2.describe_regions = lambda **kwargs: (_ for _ in ()).throw(client_error("AccessDenied", "denied", "DescribeRegions"))
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    with pytest.raises(Exception) as excinfo:
        provider.list_regions(CREDS)
    assert excinfo.value.status_code == 403
    assert excinfo.value.code == "aws_accessdenied"


def test_list_machine_types_only_catalog(monkeypatch):
    ec2 = FakeEc2(instance_types=["t3.micro", "t4g.small", "m5.large"])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    types = provider.list_machine_types(CREDS, "us-east-1")
    assert [t.id for t in types] == ["t3.micro", "t4g.small"]
    assert types[1].architecture == "arm64"
    assert types[1].memory_mb == 2048
    with pytest.raises(ValidationError):
        provider.list_machine_types(CREDS, "eu-west-1")


def test_list_images_picks_latest_per_label_and_arch(monkeypatch):
    images = [
        {"ImageId": "ami-old", "Name": "al2023-old", "CreationDate": "2025-01-01T00:00:00Z", "Architecture": "x86_64", "_owner": "amazon"},
        {"ImageId": "ami-new", "Name": "al2023-new", "CreationDate": "2026-01-01T00:00:00Z", "Architecture": "x86_64", "_owner": "amazon"},
        {"ImageId": "ami-arm", "Name": "al2023-arm", "CreationDate": "2026-02-01T00:00:00Z", "Architecture": "arm64", "_owner": "amazon"},
        {"ImageId": "ami-ubuntu", "Name": "ubuntu-noble", "CreationDate": "2026-03-01T00:00:00Z", "Architecture": "x86_64", "_owner": "099720109477"},
    ]
    ec2 = FakeEc2(images=images)
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    results = provider.list_images(CREDS, "us-east-1")
    ids = {image.id: image for image in results}
    assert set(ids) == {"ami-new", "ami-arm", "ami-ubuntu"}
    assert ids["ami-new"].architecture == "x86_64"
    assert ids["ami-arm"].architecture == "arm64"
    assert "Amazon Linux 2023" in ids["ami-new"].name
    assert ids["ami-ubuntu"].project == "Ubuntu 24.04 LTS"
    with pytest.raises(ValidationError):
        provider.list_images(CREDS, "eu-west-1")


def test_list_instances_normalizes_state_disks_and_skips_terminated(monkeypatch):
    volume = {"VolumeId": "vol-1", "Size": 8, "VolumeType": "gp3", "State": "in-use"}
    raw_terminated = raw_instance(instance_id="i-terminated00000000", state="terminated")
    ec2 = FakeEc2(
        instances=[
            raw_instance(volumes=[volume]),
            raw_instance(instance_id="i-pending0000000000", state="pending", instance_type="t4g.micro"),
            raw_terminated,
        ],
        volumes=[volume],
    )
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings(aws_allowed_regions=["us-east-1"]))
    instances = provider.list_instances(CREDS)
    assert len(instances) == 2
    first = instances[0]
    assert first.id == "i-0123456789abcdef0"
    assert first.name == "web-01"
    assert first.state == "RUNNING"
    assert first.architecture == "x86_64"
    assert first.disk_type == "gp3" and first.disk_gb == 8
    assert first.zone == "us-east-1a"
    second = instances[1]
    assert second.state == "PENDING"
    assert second.architecture == "arm64"


def test_get_instance_searches_allowed_regions(monkeypatch):
    raw = raw_instance(volumes=[{"VolumeId": "vol-1", "Size": 8, "VolumeType": "gp3"}])
    us = FakeEc2(instances=[])  # raises not found for this AMI id
    ap = FakeEc2(instances=[raw], volumes=[{"VolumeId": "vol-1", "Size": 8, "VolumeType": "gp3"}])

    def handler(service, region, config):
        return us if region == "us-east-1" else ap

    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(handler))
    provider = AwsProvider(aws_settings())
    instance = provider.get_instance(CREDS, "i-0123456789abcdef0")
    assert instance.region == "ap-south-1"
    assert instance.disk_gb == 8
    with pytest.raises(ValidationError):
        provider.get_instance(CREDS, "not-an-instance-id")


def test_get_account_usage_counts_all_ebs_volumes(monkeypatch):
    attached = {"VolumeId": "vol-1", "Size": 8, "VolumeType": "gp3", "State": "in-use"}
    unattached = {"VolumeId": "vol-2", "Size": 12, "VolumeType": "gp3", "State": "available"}
    deleted = {"VolumeId": "vol-3", "Size": 50, "VolumeType": "gp3", "State": "deleted"}
    ec2 = FakeEc2(instances=[raw_instance(volumes=[attached])], volumes=[attached, unattached, deleted])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings(aws_allowed_regions=["us-east-1"]))
    usage = provider.get_account_usage(CREDS)
    assert usage.total_storage_gb == 20
    assert len(usage.instances) == 1
    assert isinstance(usage.instances[0], UsageInstance)
    assert usage.instances[0].disk_gb == 8


def make_ami():
    return {
        "ImageId": "ami-123",
        "Architecture": "x86_64",
        "RootDeviceName": "/dev/xvda",
    }


def test_create_instance_builds_hardened_request(monkeypatch):
    ec2 = FakeEc2(
        images=[make_ami()],
        subnets=[{"SubnetId": "subnet-default", "DefaultForAz": True, "VpcId": "vpc-default"}],
        groups=[{"GroupId": "sg-default", "GroupName": "default"}],
    )
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=provider.settings,
        image=AWS_IMAGE,
    ).to_dict()
    assert decision["allowed"] is True
    spec = InstanceCreateSpec(
        name="web-01",
        region="us-east-1",
        machine_type="t3.micro",
        image_id="ami-123",
        disk_type="gp3",
        disk_gb=8,
        assign_public_ip=False,
    )
    result = provider.create_instance(CREDS, spec, decision)
    assert result.accepted is True
    assert result.instance_id == "i-new0123456789abcdef"
    assert result.state == "PENDING"
    assert result.provider_request_id == "req-aws-1"
    run_kwargs = next(kwargs for name, kwargs in ec2.calls if name == "run_instances")
    assert run_kwargs["InstanceType"] == "t3.micro"
    assert run_kwargs["MinCount"] == 1 and run_kwargs["MaxCount"] == 1
    assert run_kwargs["MetadataOptions"] == {"HttpTokens": "required", "HttpEndpoint": "enabled", "HttpPutResponseHopLimit": 1}
    nic = run_kwargs["NetworkInterfaces"][0]
    assert nic["AssociatePublicIpAddress"] is False
    assert nic["SubnetId"] == "subnet-default"
    assert nic["Groups"] == ["sg-default"]
    mapping = run_kwargs["BlockDeviceMappings"][0]
    assert mapping["DeviceName"] == "/dev/xvda"
    assert mapping["Ebs"] == {"VolumeSize": 8, "VolumeType": "gp3", "DeleteOnTermination": True}
    tags = {tag["Key"]: tag["Value"] for tag in run_kwargs["TagSpecifications"][0]["Tags"]}
    assert tags["Name"] == "web-01"
    assert tags["ManagedBy"] == "MultiCloudApp"


def test_create_instance_requires_allowed_policy_decision(monkeypatch):
    ec2 = FakeEc2(images=[make_ami()])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    spec = InstanceCreateSpec(name="web", region="us-east-1", machine_type="t3.micro", image_id="ami-123", disk_type="gp3", disk_gb=8)
    with pytest.raises(PolicyBlockedError):
        provider.create_instance(CREDS, spec, {"allowed": False})
    assert not any(name == "run_instances" for name, _ in ec2.calls)


def test_create_instance_validates_ami_arch_and_default_network(monkeypatch):
    ec2 = FakeEc2(images=[{**make_ami(), "Architecture": "arm64"}])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings())
    decision = evaluate_create(
        provider="aws",
        raw_spec=base_aws_spec(),
        account_eligibility=verified_aws(),
        usage=AccountUsage(),
        settings=provider.settings,
        image=AWS_IMAGE,
    ).to_dict()
    spec = InstanceCreateSpec(name="web", region="us-east-1", machine_type="t3.micro", image_id="ami-123", disk_type="gp3", disk_gb=8)
    with pytest.raises(ValidationError) as exc:
        provider.create_instance(CREDS, spec, decision)
    assert "architecture" in str(exc.value)

    no_vpc_ec2 = FakeEc2(images=[make_ami()], vpcs=[])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: no_vpc_ec2))
    with pytest.raises(ValidationError) as exc2:
        provider.create_instance(CREDS, spec, decision)
    assert "default VPC" in str(exc2.value)
    assert not any(name == "run_instances" for name, _ in no_vpc_ec2.calls)


@pytest.mark.parametrize(
    "action,method,expected_state,message_part",
    [
        ("start", "start_instances", "STARTING", "start request"),
        ("stop", "stop_instances", "STOPPING", "stop request"),
        ("reboot", "reboot_instances", "RUNNING", "reboot request"),
        ("terminate", "terminate_instances", "TERMINATING", "termination request"),
    ],
)
def test_lifecycle_actions_call_ec2(monkeypatch, action, method, expected_state, message_part):
    ec2 = FakeEc2(instances=[raw_instance()])
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings(aws_allowed_regions=["us-east-1"]))
    result = getattr(provider, f"{action}_instance")(CREDS, "i-0123456789abcdef0")
    assert result.accepted is True
    assert result.state == expected_state
    assert message_part in result.message
    assert any(name == method for name, _ in ec2.calls)
    call = next(kwargs for name, kwargs in ec2.calls if name == method)
    assert call["InstanceIds"] == ["i-0123456789abcdef0"]


def test_lifecycle_maps_provider_error(monkeypatch):
    ec2 = FakeEc2(instances=[raw_instance()])

    def fail(**kwargs):
        raise client_error("IncorrectInstanceState", "not in state", "StopInstances")

    ec2.stop_instances = fail
    monkeypatch.setattr("boto3.session.Session", FakeSessionFactory(lambda s, r, c: ec2))
    provider = AwsProvider(aws_settings(aws_allowed_regions=["us-east-1"]))
    with pytest.raises(Exception) as excinfo:
        provider.stop_instance(CREDS, "i-0123456789abcdef0")
    assert excinfo.value.code == "aws_incorrectinstancestate"
    assert excinfo.value.status_code == 502
