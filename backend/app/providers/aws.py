"""AWS EC2 provider adapter (boto3)."""

from __future__ import annotations

import logging
from typing import Any

from ..config import Settings
from ..errors import CredentialError, NotFoundError, ProviderError, ValidationError
from ..policies import catalog
from .base import (
    AccountEligibility,
    AccountUsage,
    CloudProvider,
    CredentialValidationResult,
    ImageOption,
    Instance,
    InstanceCreateSpec,
    InstanceOperation,
    MachineType,
    Region,
    UsageInstance,
)
from .util import aws_error, ensure_allowed

logger = logging.getLogger(__name__)

_AWS_INSTANCE_STATES = {
    "pending": "PENDING",
    "running": "RUNNING",
    "stopping": "STOPPING",
    "stopped": "STOPPED",
    "shutting-down": "TERMINATING",
    "terminated": "TERMINATED",
}


def _architecture_for_instance_type(instance_type: str) -> str:
    if instance_type in catalog.AWS_MACHINE_TYPES:
        return catalog.AWS_MACHINE_TYPES[instance_type]["architecture"]
    if instance_type.startswith("t4g") or instance_type.endswith("g"):
        return "arm64"
    return "x86_64"


class AwsProvider(CloudProvider):
    provider_id = "aws"
    display_name = "Amazon Web Services"

    def __init__(self, settings: Settings):
        self.settings = settings

    # ------------------------------------------------------------------ clients
    def _client(self, credentials: dict[str, Any], service: str, region: str):
        try:
            import boto3
            from botocore.config import Config
        except Exception as exc:  # pragma: no cover
            raise ProviderError("AWS SDK is not installed.", code="sdk_missing", status_code=500, provider="aws") from exc
        access_key = str(credentials.get("aws_access_key_id", "")).strip()
        secret_key = str(credentials.get("aws_secret_access_key", "")).strip()
        session_token = str(credentials.get("aws_session_token", "") or "").strip() or None
        if not access_key or not secret_key:
            raise CredentialError("AWS access key ID and secret access key are required.")
        config = Config(
            connect_timeout=self.settings.provider_connect_timeout,
            read_timeout=self.settings.provider_read_timeout,
            retries={"max_attempts": 2, "mode": "standard"},
        )
        session = boto3.session.Session(
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            aws_session_token=session_token,
        )
        return session.client(service, region_name=region, config=config)

    def _sts(self, credentials: dict[str, Any]):
        return self._client(credentials, "sts", "us-east-1")

    # -------------------------------------------------------------- credentials
    def validate_credentials(self, credentials: dict[str, Any]) -> CredentialValidationResult:
        if not str(credentials.get("aws_access_key_id", "")).strip() or not str(credentials.get("aws_secret_access_key", "")).strip():
            return CredentialValidationResult(False, "AWS access key ID and secret access key are required.")
        try:
            identity = self._sts(credentials).get_caller_identity()
        except CredentialError as exc:
            return CredentialValidationResult(False, exc.message)
        except Exception as exc:  # noqa: BLE001
            mapped = aws_error(exc)
            if isinstance(mapped, CredentialError):
                return CredentialValidationResult(False, mapped.message)
            return CredentialValidationResult(False, f"AWS STS validation failed: {mapped.message}")
        account_id = str(identity.get("Account", ""))
        arn = str(identity.get("Arn", ""))
        return CredentialValidationResult(
            True,
            "AWS credentials validated with STS GetCallerIdentity.",
            {"account_id": account_id, "arn": arn},
        )

    def get_account_eligibility(
        self, credentials: dict[str, Any], metadata: dict[str, Any] | None = None
    ) -> AccountEligibility:
        metadata = metadata or {}
        account_id = str(metadata.get("account_id") or "")
        if not account_id:
            validation = self.validate_credentials(credentials)
            if not validation.valid:
                return AccountEligibility("ineligible", validation.message, "sts")
            account_id = str(validation.metadata.get("account_id", ""))
        if account_id and account_id in self.settings.aws_verified_account_ids:
            return AccountEligibility(
                "verified",
                f"AWS account {account_id} is explicitly listed in AWS_VERIFIED_ACCOUNT_IDS by the deployment "
                "operator. Free plan credits/limits still apply and can be exhausted.",
                "operator_verification",
                {"account_id": account_id},
            )
        return AccountEligibility(
            "requires_verification",
            "AWS account Free plan / credit eligibility cannot be confirmed with EC2 and STS permissions. "
            "An operator must verify the account in AWS Billing and add its account ID to "
            "AWS_VERIFIED_ACCOUNT_IDS. Provisioning is blocked by default.",
            "unverified",
            {"account_id": account_id},
        )

    # ---------------------------------------------------------------- discovery
    def list_regions(self, credentials: dict[str, Any]) -> list[Region]:
        allowed = list(dict.fromkeys(self.settings.aws_allowed_regions))
        if not allowed:
            return []
        try:
            ec2 = self._client(credentials, "ec2", allowed[0])
            response = ec2.describe_regions(AllRegions=False)
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc
        available = {r.get("RegionName") for r in response.get("Regions", [])}
        return [
            Region(
                id=region,
                display_name=region,
                free_tier_eligible=True,
                note="Configured AWS free-tier allowlist region.",
            )
            for region in allowed
            if region in available
        ]

    def list_machine_types(self, credentials: dict[str, Any], region: str) -> list[MachineType]:
        if region not in self.settings.aws_allowed_regions:
            raise ValidationError(f"Region '{region}' is not in the AWS allowlist.")
        wanted = list(catalog.AWS_MACHINE_TYPES.keys())
        try:
            ec2 = self._client(credentials, "ec2", region)
            response = ec2.describe_instance_types(InstanceTypes=wanted)
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc
        found: list[MachineType] = []
        for item in response.get("InstanceTypes", []):
            name = str(item.get("InstanceType", ""))
            entry = catalog.AWS_MACHINE_TYPES.get(name)
            if not entry:
                continue
            found.append(
                MachineType(
                    id=name,
                    display_name=name,
                    vcpus=float(entry["vcpus"]),
                    memory_mb=int(entry["memory_mb"]),
                    architecture=entry["architecture"],
                    free_tier_eligible=True,
                )
            )
        order = {name: idx for idx, name in enumerate(wanted)}
        return sorted(found, key=lambda mt: order.get(mt.id, 999))

    def list_images(self, credentials: dict[str, Any], region: str) -> list[ImageOption]:
        if region not in self.settings.aws_allowed_regions:
            raise ValidationError(f"Region '{region}' is not in the AWS allowlist.")
        queries = [
            ("amazon", ["al2023-ami-2023.*-kernel-6.1-*"], "Amazon Linux 2023"),
            ("099720109477", ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-*-server-*"], "Ubuntu 24.04 LTS"),
        ]
        try:
            ec2 = self._client(credentials, "ec2", region)
            collected: list[dict[str, Any]] = []
            for owner, patterns, label in queries:
                response = ec2.describe_images(
                    Owners=[owner],
                    Filters=[
                        {"Name": "state", "Values": ["available"]},
                        {"Name": "name", "Values": patterns},
                    ],
                )
                for image in response.get("Images", []):
                    image["_label"] = label
                    collected.append(image)
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc

        # Latest image per (label, architecture)
        best: dict[tuple[str, str], dict[str, Any]] = {}
        for image in collected:
            arch = str(image.get("Architecture", "x86_64"))
            key = (image.get("_label", ""), arch)
            current = best.get(key)
            if current is None or str(image.get("CreationDate", "")) > str(current.get("CreationDate", "")):
                best[key] = image
        results: list[ImageOption] = []
        for (label, arch), image in sorted(best.items()):
            name = str(image.get("Name", ""))
            results.append(
                ImageOption(
                    id=str(image.get("ImageId", "")),
                    name=f"{label} ({arch}) - {name}",
                    project=label,
                    architecture="arm64" if arch == "arm64" else "x86_64",
                    family=label,
                )
            )
        return results

    # ----------------------------------------------------------------- instances
    def _volume_info(self, ec2, instance_ids: list[str]) -> dict[str, dict[str, Any]]:
        info: dict[str, dict[str, Any]] = {}
        for mapping in []:  # pragma: no cover - placeholder for type checkers
            _ = mapping
        return info

    def _fetch_volumes(self, ec2, volume_ids: list[str]) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for start in range(0, len(volume_ids), 200):
            chunk = volume_ids[start : start + 200]
            if not chunk:
                continue
            try:
                response = ec2.describe_volumes(VolumeIds=chunk)
            except Exception:  # noqa: BLE001
                continue
            for volume in response.get("Volumes", []):
                result[str(volume.get("VolumeId"))] = volume
        return result

    def _normalize_instance(self, raw: dict[str, Any], region: str, volumes: dict[str, dict[str, Any]] | None = None) -> Instance:
        instance_id = str(raw.get("InstanceId", ""))
        tags = {str(t.get("Key")): str(t.get("Value")) for t in raw.get("Tags", []) or []}
        name = tags.get("Name") or instance_id
        state = _AWS_INSTANCE_STATES.get(str(raw.get("State", {}).get("Name", "")).lower(), "UNKNOWN")
        bdm = raw.get("BlockDeviceMappings", []) or []
        volume_ids = [str(m.get("Ebs", {}).get("VolumeId")) for m in bdm if m.get("Ebs", {}).get("VolumeId")]
        disk_gb = 0
        disk_type = ""
        if volumes is None:
            volumes = {}
        for vid in volume_ids:
            vol = volumes.get(vid)
            if vol:
                disk_gb += int(vol.get("Size", 0) or 0)
                disk_type = disk_type or str(vol.get("VolumeType", ""))
        return Instance(
            id=instance_id,
            name=name,
            provider="aws",
            region=region,
            zone=str(raw.get("Placement", {}).get("AvailabilityZone", "")),
            machine_type=str(raw.get("InstanceType", "")),
            state=state,
            architecture=_architecture_for_instance_type(str(raw.get("InstanceType", ""))),
            private_ip=raw.get("PrivateIpAddress"),
            public_ip=raw.get("PublicIpAddress"),
            disk_type=disk_type,
            disk_gb=disk_gb,
            created_at=raw.get("LaunchTime").isoformat() if hasattr(raw.get("LaunchTime"), "isoformat") else None,
            provider_metadata={"image_id": raw.get("ImageId", ""), "vpc_id": raw.get("VpcId", ""), "subnet_id": raw.get("SubnetId", "")},
        )

    def _describe_region_instances(self, credentials: dict[str, Any], region: str) -> list[Instance]:
        try:
            ec2 = self._client(credentials, "ec2", region)
            paginator = ec2.get_paginator("describe_instances")
            raw_instances: list[dict[str, Any]] = []
            for page in paginator.paginate():
                for reservation in page.get("Reservations", []):
                    for inst in reservation.get("Instances", []):
                        if str(inst.get("State", {}).get("Name", "")) in {"terminated", "shutting-down"}:
                            continue
                        raw_instances.append(inst)
            volume_ids = [
                str(m.get("Ebs", {}).get("VolumeId"))
                for inst in raw_instances
                for m in (inst.get("BlockDeviceMappings") or [])
                if m.get("Ebs", {}).get("VolumeId")
            ]
            volumes = self._fetch_volumes(ec2, volume_ids)
            return [self._normalize_instance(inst, region, volumes) for inst in raw_instances]
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc

    def list_instances(self, credentials: dict[str, Any]) -> list[Instance]:
        instances: list[Instance] = []
        for region in self.settings.aws_allowed_regions:
            instances.extend(self._describe_region_instances(credentials, region))
        return instances

    def _find_instance_region(self, credentials: dict[str, Any], instance_id: str) -> tuple[str, dict[str, Any]]:
        if not instance_id or not instance_id.startswith("i-"):
            raise ValidationError("Invalid EC2 instance ID.")
        last_error: Exception | None = None
        for region in self.settings.aws_allowed_regions:
            try:
                ec2 = self._client(credentials, "ec2", region)
                response = ec2.describe_instances(InstanceIds=[instance_id])
                for reservation in response.get("Reservations", []):
                    for inst in reservation.get("Instances", []):
                        return region, inst
            except Exception as exc:  # noqa: BLE001
                mapped = aws_error(exc)
                if isinstance(mapped, NotFoundError):
                    continue
                last_error = mapped
                continue
        if last_error:
            raise last_error
        raise NotFoundError("EC2 instance was not found in the configured AWS allowlist regions.", code="aws_instance_not_found")

    def get_instance(self, credentials: dict[str, Any], instance_id: str) -> Instance:
        region, raw = self._find_instance_region(credentials, instance_id)
        try:
            ec2 = self._client(credentials, "ec2", region)
            volume_ids = [
                str(m.get("Ebs", {}).get("VolumeId"))
                for m in (raw.get("BlockDeviceMappings") or [])
                if m.get("Ebs", {}).get("VolumeId")
            ]
            volumes = self._fetch_volumes(ec2, volume_ids)
            return self._normalize_instance(raw, region, volumes)
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc

    def get_account_usage(self, credentials: dict[str, Any]) -> AccountUsage:
        usage_instances: list[UsageInstance] = []
        total_storage = 0.0
        for region in self.settings.aws_allowed_regions:
            instances = self._describe_region_instances(credentials, region)
            for inst in instances:
                usage_instances.append(
                    UsageInstance(
                        external_id=inst.id,
                        machine_type=inst.machine_type,
                        region=region,
                        zone=inst.zone,
                        disk_gb=inst.disk_gb,
                    )
                )
            # Count every non-deleted EBS volume, including unattached volumes.
            try:
                ec2 = self._client(credentials, "ec2", region)
                paginator = ec2.get_paginator("describe_volumes")
                for page in paginator.paginate():
                    for volume in page.get("Volumes", []):
                        if str(volume.get("State", "")) != "deleted":
                            total_storage += float(volume.get("Size", 0) or 0)
            except Exception:  # noqa: BLE001
                total_storage += sum(inst.disk_gb for inst in instances)
        return AccountUsage(instances=usage_instances, total_storage_gb=total_storage, note="EBS volumes across allowlisted regions.")

    # ------------------------------------------------------------------- create
    def create_instance(
        self, credentials: dict[str, Any], spec: InstanceCreateSpec, policy_decision: dict[str, Any]
    ) -> InstanceOperation:
        ensure_allowed(policy_decision)
        region = spec.region
        if region not in self.settings.aws_allowed_regions:
            raise ValidationError(f"Region '{region}' is not in the AWS allowlist.")
        if spec.machine_type not in catalog.AWS_MACHINE_TYPES:
            raise ValidationError("Machine type is not in the verified AWS free-tier catalog.")
        if spec.disk_type not in catalog.AWS_EBS_TYPES or spec.disk_gb > catalog.AWS_MAX_DISK_GB or spec.disk_gb <= 0:
            raise ValidationError("Disk configuration is not in the verified AWS free-tier catalog.")
        try:
            ec2 = self._client(credentials, "ec2", region)
            image_resp = ec2.describe_images(ImageIds=[spec.image_id])
            images = image_resp.get("Images", [])
            if not images:
                raise NotFoundError("Selected AMI was not found in the chosen region.", code="aws_image_not_found")
            image = images[0]
            expected_arch = catalog.AWS_MACHINE_TYPES[spec.machine_type]["architecture"]
            if str(image.get("Architecture", "")) != expected_arch:
                raise ValidationError("Selected AMI architecture does not match the chosen machine type.")
            root_device = str(image.get("RootDeviceName", "/dev/xvda"))

            if spec.subnet_id:
                subnet_id = spec.subnet_id
                sg_ids = list(spec.security_group_ids)
                if not sg_ids:
                    subnet_info = ec2.describe_subnets(SubnetIds=[subnet_id])["Subnets"][0]
                    vpc_id = subnet_info["VpcId"]
                    sg_ids = self._default_security_group(ec2, vpc_id)
            else:
                vpcs = ec2.describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}]).get("Vpcs", [])
                if not vpcs:
                    raise ValidationError(
                        "No default VPC was found. Provide an existing subnet_id (and optionally security_group_ids); "
                        "the app will not create networking resources automatically."
                    )
                vpc_id = vpcs[0]["VpcId"]
                subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}]).get("Subnets", [])
                if not subnets:
                    raise ValidationError("No subnet exists in the default VPC; provide an existing subnet_id.")
                default_subnets = [s for s in subnets if s.get("DefaultForAz")]
                subnet_id = (default_subnets or subnets)[0]["SubnetId"]
                sg_ids = list(spec.security_group_ids) or self._default_security_group(ec2, vpc_id)

            response = ec2.run_instances(
                ImageId=spec.image_id,
                InstanceType=spec.machine_type,
                MinCount=1,
                MaxCount=1,
                NetworkInterfaces=[
                    {
                        "DeviceIndex": 0,
                        "SubnetId": subnet_id,
                        "Groups": sg_ids,
                        "AssociatePublicIpAddress": bool(spec.assign_public_ip),
                    }
                ],
                BlockDeviceMappings=[
                    {
                        "DeviceName": root_device,
                        "Ebs": {
                            "VolumeSize": int(spec.disk_gb),
                            "VolumeType": spec.disk_type,
                            "DeleteOnTermination": True,
                        },
                    }
                ],
                MetadataOptions={"HttpTokens": "required", "HttpEndpoint": "enabled", "HttpPutResponseHopLimit": 1},
                TagSpecifications=[
                    {
                        "ResourceType": "instance",
                        "Tags": [
                            {"Key": "Name", "Value": spec.name},
                            {"Key": "ManagedBy", "Value": "MultiCloudApp"},
                        ],
                    }
                ],
            )
            raw = response["Instances"][0]
            instance = Instance(
                id=str(raw.get("InstanceId")),
                name=spec.name,
                provider="aws",
                region=region,
                zone=str(raw.get("Placement", {}).get("AvailabilityZone", "")),
                machine_type=spec.machine_type,
                state="PENDING",
                architecture=expected_arch,
                private_ip=raw.get("PrivateIpAddress"),
                public_ip=raw.get("PublicIpAddress"),
                disk_type=spec.disk_type,
                disk_gb=spec.disk_gb,
                provider_metadata={"image_id": spec.image_id, "subnet_id": subnet_id, "assign_public_ip": spec.assign_public_ip},
            )
            return InstanceOperation(
                instance_id=instance.id,
                accepted=True,
                message="EC2 instance creation accepted by AWS.",
                state="PENDING",
                provider_request_id=str(response.get("ResponseMetadata", {}).get("RequestId", "")),
                instance=instance,
            )
        except (ValidationError, NotFoundError, ProviderError, CredentialError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc

    @staticmethod
    def _default_security_group(ec2, vpc_id: str) -> list[str]:
        response = ec2.describe_security_groups(
            Filters=[
                {"Name": "vpc-id", "Values": [vpc_id]},
                {"Name": "group-name", "Values": ["default"]},
            ]
        )
        groups = response.get("SecurityGroups", [])
        if not groups:
            raise ValidationError("No default security group exists in the VPC; provide an existing security_group_ids list.")
        return [groups[0]["GroupId"]]

    # ---------------------------------------------------------------- lifecycle
    def _lifecycle(self, credentials: dict[str, Any], instance_id: str, action: str) -> InstanceOperation:
        region, raw = self._find_instance_region(credentials, instance_id)
        try:
            ec2 = self._client(credentials, "ec2", region)
            if action == "start":
                response = ec2.start_instances(InstanceIds=[instance_id])
                state = "STARTING"
                message = "EC2 start request accepted."
            elif action == "stop":
                response = ec2.stop_instances(InstanceIds=[instance_id])
                state = "STOPPING"
                message = "EC2 stop request accepted."
            elif action == "reboot":
                response = ec2.reboot_instances(InstanceIds=[instance_id])
                state = "RUNNING"
                message = "EC2 reboot request accepted."
            elif action == "terminate":
                response = ec2.terminate_instances(InstanceIds=[instance_id])
                state = "TERMINATING"
                message = "EC2 termination request accepted."
            else:
                raise ValidationError("Unsupported lifecycle action.")
            request_id = str(response.get("ResponseMetadata", {}).get("RequestId", ""))
            return InstanceOperation(
                instance_id=instance_id,
                accepted=True,
                message=message,
                state=state,
                provider_request_id=request_id,
            )
        except (ValidationError, NotFoundError, ProviderError, CredentialError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise aws_error(exc) from exc

    def start_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "start")

    def stop_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "stop")

    def reboot_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "reboot")

    def terminate_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "terminate")
