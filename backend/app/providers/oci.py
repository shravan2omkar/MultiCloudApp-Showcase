"""Oracle Cloud Infrastructure Compute provider adapter (official OCI Python SDK)."""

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
from .util import ensure_allowed, oci_error

logger = logging.getLogger(__name__)

_OCI_STATE_MAP = {
    "PROVISIONING": "PENDING",
    "RUNNING": "RUNNING",
    "STARTING": "STARTING",
    "STOPPING": "STOPPING",
    "STOPPED": "STOPPED",
    "TERMINATING": "TERMINATING",
    "TERMINATED": "TERMINATED",
    "CREATING_IMAGE": "UNKNOWN",
    "MOVING": "UNKNOWN",
}


class OciProvider(CloudProvider):
    provider_id = "oci"
    display_name = "Oracle Cloud Infrastructure"

    def __init__(self, settings: Settings):
        self.settings = settings

    # ----------------------------------------------------------------- helpers
    def _oci_config(self, credentials: dict[str, Any], region: str | None = None) -> dict[str, Any]:
        tenancy = str(credentials.get("tenancy_ocid", "") or "").strip()
        user = str(credentials.get("user_ocid", "") or "").strip()
        fingerprint = str(credentials.get("fingerprint", "") or "").strip()
        private_key = str(credentials.get("private_key", "") or "").strip()
        region_value = (region or str(credentials.get("region", "") or "")).strip()
        if not all([tenancy, user, fingerprint, private_key, region_value]):
            raise CredentialError("OCI tenancy OCID, user OCID, fingerprint, private key and region are required.")
        if "BEGIN" not in private_key:
            raise CredentialError("OCI private key must be a PEM formatted key.")
        config: dict[str, Any] = {
            "user": user,
            "fingerprint": fingerprint,
            "tenancy": tenancy,
            "region": region_value,
            "key_content": private_key,
        }
        passphrase = credentials.get("passphrase")
        if passphrase:
            config["pass_phrase"] = str(passphrase)
        return config

    def _compartment(self, credentials: dict[str, Any]) -> str:
        return str(credentials.get("compartment_ocid", "") or "").strip() or str(credentials.get("tenancy_ocid", "")).strip()

    def _identity(self, credentials: dict[str, Any], region: str | None = None):
        try:
            import oci
        except Exception as exc:  # pragma: no cover
            raise ProviderError("OCI SDK is not installed.", code="sdk_missing", status_code=500, provider="oci") from exc
        config = self._oci_config(credentials, region)
        try:
            return oci.identity.IdentityClient(config)
        except Exception as exc:  # noqa: BLE001
            raise CredentialError("OCI SDK rejected the credential configuration.") from exc

    def _compute(self, credentials: dict[str, Any], region: str | None = None):
        try:
            import oci
        except Exception as exc:  # pragma: no cover
            raise ProviderError("OCI SDK is not installed.", code="sdk_missing", status_code=500, provider="oci") from exc
        config = self._oci_config(credentials, region)
        return oci.core.ComputeClient(config)

    def _vnet(self, credentials: dict[str, Any], region: str):
        try:
            import oci
        except Exception as exc:  # pragma: no cover
            raise ProviderError("OCI SDK is not installed.", code="sdk_missing", status_code=500, provider="oci") from exc
        return oci.core.VirtualNetworkClient(self._oci_config(credentials, region))

    def _blockstorage(self, credentials: dict[str, Any], region: str):
        try:
            import oci
        except Exception as exc:  # pragma: no cover
            raise ProviderError("OCI SDK is not installed.", code="sdk_missing", status_code=500, provider="oci") from exc
        return oci.core.BlockstorageClient(self._oci_config(credentials, region))

    def _region_subscriptions(self, credentials: dict[str, Any]) -> list[Any]:
        try:
            identity = self._identity(credentials)
            response = identity.list_region_subscriptions(
                tenancy_id=str(credentials.get("tenancy_ocid", "") or "").strip()
            )
            return list(response.data)
        except (CredentialError, ProviderError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    def _home_region(self, credentials: dict[str, Any]) -> str | None:
        subscriptions = self._region_subscriptions(credentials)
        for sub in subscriptions:
            if bool(getattr(sub, "is_home_region", False)):
                return str(getattr(sub, "region_name", "") or "")
        return None

    @staticmethod
    def _parse_external_id(instance_id: str) -> tuple[str, str]:
        if "/" in instance_id:
            region, ocid = instance_id.split("/", 1)
            if region and ocid:
                return region, ocid
        if instance_id.startswith("ocid1.instance."):
            raise ValidationError("OCI instance identifier is missing its region prefix.")
        raise ValidationError("Invalid OCI instance identifier.")

    @staticmethod
    def _machine_type_from_raw(raw: Any) -> str:
        shape = str(getattr(raw, "shape", "") or "")
        if shape == catalog.OCI_A1_SHAPE:
            config = getattr(raw, "shape_config", None)
            if config is not None:
                ocpus = float(getattr(config, "ocpus", 0) or 0)
                memory = float(getattr(config, "memory_in_gbs", 0) or 0)
                if ocpus > 0 and memory > 0:
                    return f"{shape}:{ocpus:g}:{memory:g}"
        return shape

    def _boot_volume_sizes(self, credentials: dict[str, Any], region: str, compartment_id: str) -> dict[str, int]:
        sizes: dict[str, int] = {}
        try:
            blockstorage = self._blockstorage(credentials, region)
            for volume in blockstorage.list_boot_volumes(compartment_id=compartment_id).data:
                state = str(getattr(volume, "lifecycle_state", "") or "")
                if state in {"TERMINATED", "TERMINATING"}:
                    continue
                instance_id = getattr(volume, "instance_id", None)
                if instance_id:
                    sizes[str(instance_id)] = int(getattr(volume, "size_in_gbs", 0) or 0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("OCI boot volume lookup failed: %s", oci_error(exc))
        return sizes

    def _normalize_instance(
        self,
        raw: Any,
        region: str,
        boot_sizes: dict[str, int] | None = None,
        vnet: Any | None = None,
        compartment_id: str | None = None,
    ) -> Instance:
        ocid = str(getattr(raw, "id", "") or "")
        machine_type = self._machine_type_from_raw(raw)
        entry = catalog.OCI_MACHINE_TYPES.get(machine_type, {})
        architecture = entry.get("architecture", "")
        if not architecture:
            if getattr(raw, "shape", "") == catalog.OCI_A1_SHAPE:
                architecture = "arm64"
            elif getattr(raw, "shape", "") == catalog.OCI_MICRO_SHAPE:
                architecture = "x86_64"
        private_ip = None
        public_ip = None
        if vnet is not None and compartment_id:
            try:
                attachments = vnet.list_vnic_attachments(
                    compartment_id=compartment_id,
                    instance_id=ocid,
                ).data
                for attachment in attachments:
                    vnic_id = getattr(attachment, "vnic_id", None)
                    if not vnic_id:
                        continue
                    vnic = vnet.get_vnic(vnic_id=vnic_id).data
                    private_ip = str(getattr(vnic, "private_ip", "") or "") or private_ip
                    public_ip = str(getattr(vnic, "public_ip", "") or "") or public_ip
                    break
            except Exception as exc:  # noqa: BLE001
                logger.info("OCI VNIC lookup failed for %s: %s", ocid[:40], oci_error(exc))
        boot_sizes = boot_sizes or {}
        return Instance(
            id=f"{region}/{ocid}",
            name=str(getattr(raw, "display_name", "") or ocid),
            provider="oci",
            region=region,
            zone=str(getattr(raw, "availability_domain", "") or ""),
            machine_type=machine_type,
            state=_OCI_STATE_MAP.get(str(getattr(raw, "lifecycle_state", "") or "").upper(), "UNKNOWN"),
            architecture=architecture,
            private_ip=private_ip,
            public_ip=public_ip,
            disk_type="boot",
            disk_gb=int(boot_sizes.get(ocid, 0) or 0),
            created_at=str(getattr(raw, "time_created", "") or "") or None,
            provider_metadata={
                "shape": str(getattr(raw, "shape", "") or ""),
                "availability_domain": str(getattr(raw, "availability_domain", "") or ""),
                "image_id": str(getattr(raw, "image_id", "") or ""),
            },
        )

    # -------------------------------------------------------------- credentials
    def validate_credentials(self, credentials: dict[str, Any]) -> CredentialValidationResult:
        try:
            if not self._compartment(credentials):
                raise CredentialError("OCI tenancy or compartment OCID is required.")
            identity = self._identity(credentials)
            user_ocid = str(credentials.get("user_ocid", "") or "").strip()
            tenancy_ocid = str(credentials.get("tenancy_ocid", "") or "").strip()
            user = identity.get_user(user_id=user_ocid).data
            subscriptions = self._region_subscriptions(credentials)
            home_region = None
            region_names: list[str] = []
            for sub in subscriptions:
                region_names.append(str(getattr(sub, "region_name", "") or ""))
                if bool(getattr(sub, "is_home_region", False)):
                    home_region = str(getattr(sub, "region_name", "") or "")
            if not home_region:
                return CredentialValidationResult(False, "Could not determine the OCI tenancy home region.")
            # Verify compute access in the home region and compartment.
            self._compute(credentials, region=home_region).list_instances(
                compartment_id=self._compartment(credentials), limit=1
            )
        except CredentialError as exc:
            return CredentialValidationResult(False, exc.message)
        except Exception as exc:  # noqa: BLE001
            mapped = oci_error(exc)
            if isinstance(mapped, CredentialError):
                return CredentialValidationResult(False, mapped.message)
            return CredentialValidationResult(False, f"OCI credential validation failed: {mapped.message}")
        return CredentialValidationResult(
            True,
            "Oracle Cloud API key validated; home region resolved.",
            {
                "tenancy_ocid": tenancy_ocid,
                "user_ocid": user_ocid,
                "user_name": str(getattr(user, "name", "") or ""),
                "fingerprint": str(credentials.get("fingerprint", "") or ""),
                "home_region": home_region,
                "regions": region_names,
                "compartment_ocid": self._compartment(credentials),
            },
        )

    def get_account_eligibility(
        self, credentials: dict[str, Any], metadata: dict[str, Any] | None = None
    ) -> AccountEligibility:
        metadata = metadata or {}
        home_region = metadata.get("home_region")
        if not isinstance(home_region, str) or not home_region:
            validation = self.validate_credentials(credentials)
            if not validation.valid:
                return AccountEligibility("ineligible", validation.message, "oci_identity")
            home_region = str(validation.metadata.get("home_region", ""))
        return AccountEligibility(
            "verified",
            f"OCI Always Free resources are available in the tenancy home region '{home_region}'. "
            "Capacity can be unavailable and Always Free limits still apply.",
            "oci_identity",
            {"home_region": home_region},
        )

    # ---------------------------------------------------------------- discovery
    def list_regions(self, credentials: dict[str, Any]) -> list[Region]:
        home_region = self._home_region(credentials)
        regions: list[Region] = []
        for sub in self._region_subscriptions(credentials):
            region_name = str(getattr(sub, "region_name", "") or "")
            is_home = bool(getattr(sub, "is_home_region", False))
            regions.append(
                Region(
                    id=region_name,
                    display_name=f"{str(getattr(sub, 'region_key', '') or region_name)} ({region_name})",
                    free_tier_eligible=is_home or region_name == home_region,
                    note="Tenancy home region - Always Free eligible." if is_home else "Not eligible for Always Free resources.",
                )
            )
        return regions

    def list_machine_types(self, credentials: dict[str, Any], region: str) -> list[MachineType]:
        home_region = self._home_region(credentials)
        if region != home_region:
            return []
        compartment_id = self._compartment(credentials)
        try:
            compute = self._compute(credentials, region=region)
            available: set[str] = set()
            response = compute.list_shapes(compartment_id=compartment_id)
            for shape in response.data:
                name = str(getattr(shape, "name", "") or "")
                if name:
                    available.add(name)
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc
        results: list[MachineType] = []
        for type_id, entry in catalog.OCI_MACHINE_TYPES.items():
            if entry["shape"] in available:
                results.append(
                    MachineType(
                        id=type_id,
                        display_name=entry["display_name"],
                        vcpus=float(entry["vcpus"]),
                        memory_mb=int(entry["memory_mb"]),
                        architecture=entry["architecture"],
                        free_tier_eligible=True,
                        shape=entry["shape"],
                        ocpus=entry["ocpus"],
                        memory_gb=entry["memory_gb"],
                    )
                )
        return results

    def list_images(self, credentials: dict[str, Any], region: str) -> list[ImageOption]:
        home_region = self._home_region(credentials)
        if region != home_region:
            return []
        compartment_id = self._compartment(credentials)
        try:
            compute = self._compute(credentials, region=region)
            images: list[ImageOption] = []
            for operating_system in ("Oracle Linux", "Ubuntu"):
                response = compute.list_images(
                    compartment_id=compartment_id,
                    operating_system=operating_system,
                    limit=100,
                )
                for image in response.data:
                    if str(getattr(image, "lifecycle_state", "") or "").upper() != "AVAILABLE":
                        continue
                    display_name = str(getattr(image, "display_name", "") or "")
                    lowered = display_name.lower()
                    if "aarch64" in lowered or "arm64" in lowered:
                        arch = "arm64"
                    elif "x86_64" in lowered or "amd64" in lowered:
                        arch = "x86_64"
                    else:
                        arch = "x86_64"
                    images.append(
                        ImageOption(
                            id=str(getattr(image, "id", "") or ""),
                            name=display_name,
                            project=str(operating_system),
                            architecture=arch,
                            family=str(getattr(image, "operating_system_version", "") or ""),
                        )
                    )
            # De-duplicate by id and keep list bounded.
            seen: set[str] = set()
            unique: list[ImageOption] = []
            for image in images:
                if image.id and image.id not in seen:
                    seen.add(image.id)
                    unique.append(image)
            return unique[:60]
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    # ---------------------------------------------------------------- inventory
    def list_instances(self, credentials: dict[str, Any]) -> list[Instance]:
        home_region = self._home_region(credentials)
        if not home_region:
            raise ProviderError("OCI tenancy home region could not be determined.", code="oci_home_region_unknown", provider="oci")
        compartment_id = self._compartment(credentials)
        try:
            compute = self._compute(credentials, region=home_region)
            vnet = self._vnet(credentials, home_region)
            boot_sizes = self._boot_volume_sizes(credentials, home_region, compartment_id)
            instances: list[Instance] = []
            for raw in compute.list_instances(compartment_id=compartment_id).data:
                state = str(getattr(raw, "lifecycle_state", "") or "").upper()
                if state in {"TERMINATED", "TERMINATING"}:
                    continue
                instances.append(
                    self._normalize_instance(raw, home_region, boot_sizes, vnet, compartment_id)
                )
            return instances
        except (CredentialError, ProviderError, NotFoundError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    def get_instance(self, credentials: dict[str, Any], instance_id: str) -> Instance:
        region, ocid = self._parse_external_id(instance_id)
        compartment_id = self._compartment(credentials)
        try:
            compute = self._compute(credentials, region=region)
            raw = compute.get_instance(instance_id=ocid).data
            boot_sizes = self._boot_volume_sizes(credentials, region, compartment_id)
            vnet = self._vnet(credentials, region)
            return self._normalize_instance(raw, region, boot_sizes, vnet, compartment_id)
        except (CredentialError, ProviderError, NotFoundError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    def get_account_usage(self, credentials: dict[str, Any]) -> AccountUsage:
        home_region = self._home_region(credentials) or str(credentials.get("region", "") or "")
        compartment_id = self._compartment(credentials)
        if not home_region:
            raise ProviderError("OCI tenancy home region could not be determined.", code="oci_home_region_unknown", provider="oci")
        try:
            compute = self._compute(credentials, region=home_region)
            boot_sizes = self._boot_volume_sizes(credentials, home_region, compartment_id)
            usage_instances: list[UsageInstance] = []
            for raw in compute.list_instances(compartment_id=compartment_id).data:
                state = str(getattr(raw, "lifecycle_state", "") or "").upper()
                if state in {"TERMINATED", "TERMINATING"}:
                    continue
                ocid = str(getattr(raw, "id", "") or "")
                machine_type = self._machine_type_from_raw(raw)
                cfg = getattr(raw, "shape_config", None)
                ocpus = float(getattr(cfg, "ocpus", 0) or 0) if cfg is not None else None
                memory = float(getattr(cfg, "memory_in_gbs", 0) or 0) if cfg is not None else None
                usage_instances.append(
                    UsageInstance(
                        external_id=f"{home_region}/{ocid}",
                        machine_type=machine_type,
                        region=home_region,
                        zone=str(getattr(raw, "availability_domain", "") or ""),
                        ocpus=ocpus,
                        memory_gb=memory,
                        disk_gb=int(boot_sizes.get(ocid, 0) or 0),
                    )
                )
            total_storage = float(sum(boot_sizes.values()))
            try:
                blockstorage = self._blockstorage(credentials, home_region)
                for volume in blockstorage.list_volumes(compartment_id=compartment_id).data:
                    if str(getattr(volume, "lifecycle_state", "") or "").upper() not in {"TERMINATED", "TERMINATING"}:
                        total_storage += float(getattr(volume, "size_in_gbs", 0) or 0)
            except Exception as exc:  # noqa: BLE001
                logger.warning("OCI block volume usage lookup failed: %s", oci_error(exc))
            return AccountUsage(
                instances=usage_instances,
                total_storage_gb=total_storage,
                note="Boot and block volumes in the home region.",
            )
        except (CredentialError, ProviderError, NotFoundError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    # ------------------------------------------------------------------- create
    def create_instance(
        self, credentials: dict[str, Any], spec: InstanceCreateSpec, policy_decision: dict[str, Any]
    ) -> InstanceOperation:
        ensure_allowed(policy_decision)
        entry = catalog.OCI_MACHINE_TYPES.get(spec.machine_type)
        if entry is None:
            raise ValidationError("Shape configuration is not in the verified OCI Always Free catalog.")
        if spec.disk_type not in catalog.OCI_DISK_TYPES:
            raise ValidationError("Only an Always Free boot volume is allowed.")
        if spec.disk_gb < catalog.OCI_MIN_BOOT_GB or spec.disk_gb > catalog.OCI_MAX_STORAGE_GB:
            raise ValidationError("Boot volume size is outside the Always Free catalog range.")
        home_region = self._home_region(credentials)
        if not home_region or spec.region != home_region:
            raise ValidationError("OCI Always Free instances must be created in the tenancy home region.")
        compartment_id = self._compartment(credentials)
        region = home_region
        try:
            import oci

            compute = self._compute(credentials, region=region)
            vnet = self._vnet(credentials, region)
            ads = compute.list_availability_domains(compartment_id=compartment_id).data
            availability_domain = spec.zone
            if availability_domain:
                if availability_domain not in {str(getattr(ad, "name", "")) for ad in ads}:
                    raise ValidationError("Selected availability domain is not valid for the home region.")
            else:
                names = [str(getattr(ad, "name", "") or "") for ad in ads if getattr(ad, "name", None)]
                if not names:
                    raise ProviderError("No availability domain found in the OCI home region.", code="oci_no_ad", status_code=400, provider="oci")
                availability_domain = names[0]

            subnet_id = spec.subnet_id
            if not subnet_id:
                subnets = vnet.list_subnets(compartment_id=compartment_id, limit=1).data
                if not subnets:
                    raise ValidationError(
                        "No existing subnet was found in the compartment. Create a VCN/subnet in OCI first; "
                        "the app will not create networking resources automatically."
                    )
                subnet_id = str(getattr(subnets[0], "id", ""))

            image_id = spec.image_id
            if not image_id:
                raise ValidationError("Image is required.")
            shape_details = oci.core.models.LaunchInstanceDetails(
                availability_domain=availability_domain,
                compartment_id=compartment_id,
                display_name=spec.name,
                shape=entry["shape"],
                source_details=oci.core.models.InstanceSourceViaImageDetails(
                    image_id=image_id,
                    boot_volume_size_in_gbs=int(spec.disk_gb),
                ),
                create_vnic_details=oci.core.models.CreateVnicDetails(
                    subnet_id=subnet_id,
                    assign_public_ip=bool(spec.assign_public_ip),
                ),
                metadata={"managed_by": "MultiCloudApp"},
            )
            if entry.get("shape_config"):
                shape_cfg = entry["shape_config"]
                shape_details.shape_config = oci.core.models.LaunchInstanceShapeConfigDetails(
                    ocpus=float(shape_cfg["ocpus"]),
                    memory_in_gbs=float(shape_cfg["memory_gb"]),
                )
            response = compute.launch_instance(launch_instance_details=shape_details)
            raw = response.data
            ocid = str(getattr(raw, "id", "") or "")
            external_id = f"{region}/{ocid}"
            instance = Instance(
                id=external_id,
                name=spec.name,
                provider="oci",
                region=region,
                zone=availability_domain,
                machine_type=spec.machine_type,
                state="PENDING",
                architecture=entry["architecture"],
                disk_type="boot",
                disk_gb=spec.disk_gb,
                provider_metadata={"shape": entry["shape"], "image_id": image_id, "subnet_id": subnet_id},
            )
            request_id = ""
            headers = getattr(response, "headers", None) or {}
            if hasattr(headers, "get"):
                request_id = str(headers.get("opc-request-id", "") or "")
            return InstanceOperation(
                instance_id=external_id,
                accepted=True,
                message="OCI instance launch request accepted.",
                state="PENDING",
                provider_request_id=request_id,
                instance=instance,
            )
        except (ValidationError, ProviderError, CredentialError, NotFoundError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    # ---------------------------------------------------------------- lifecycle
    def _lifecycle(self, credentials: dict[str, Any], instance_id: str, action: str) -> InstanceOperation:
        region, ocid = self._parse_external_id(instance_id)
        action_map = {"start": ("START", "STARTING"), "stop": ("STOP", "STOPPING"), "reboot": ("SOFTRESET", "RUNNING"), "terminate": ("TERMINATE", "TERMINATING")}
        if action not in action_map:
            raise ValidationError("Unsupported lifecycle action.")
        oci_action, state = action_map[action]
        messages = {
            "start": "OCI instance start request accepted.",
            "stop": "OCI instance stop request accepted.",
            "reboot": "OCI instance soft reset request accepted.",
            "terminate": "OCI instance termination request accepted.",
        }
        try:
            compute = self._compute(credentials, region=region)
            response = compute.instance_action(instance_id=ocid, action=oci_action)
            headers = getattr(response, "headers", None) or {}
            request_id = str(headers.get("opc-request-id", "") or "") if hasattr(headers, "get") else ""
            return InstanceOperation(
                instance_id=instance_id,
                accepted=True,
                message=messages[action],
                state=state,
                provider_request_id=request_id,
            )
        except (ValidationError, ProviderError, CredentialError, NotFoundError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise oci_error(exc) from exc

    def start_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "start")

    def stop_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "stop")

    def reboot_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "reboot")

    def terminate_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "terminate")
