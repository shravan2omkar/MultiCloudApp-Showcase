"""Google Compute Engine provider adapter."""

from __future__ import annotations

import json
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
from .util import ensure_allowed, gcp_error

logger = logging.getLogger(__name__)

_GCP_STATUS = {
    "PROVISIONING": "PENDING",
    "STAGING": "PENDING",
    "RUNNING": "RUNNING",
    "STOPPING": "STOPPING",
    "STOPPED": "STOPPED",
    "TERMINATED": "TERMINATED",
    "SUSPENDING": "STOPPING",
    "SUSPENDED": "STOPPED",
    "REPAIRING": "REBOOTING",
}

_GCP_SCOPES = [
    "https://www.googleapis.com/auth/compute",
    "https://www.googleapis.com/auth/cloud-platform",
]


def _gcp_project_from(credentials: dict[str, Any]) -> str:
    project = str(credentials.get("project_id", "") or "").strip()
    raw = credentials.get("service_account_json")
    info: dict[str, Any] = {}
    if isinstance(raw, dict):
        info = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            info = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CredentialError("GCP service account JSON is not valid JSON.") from exc
    if not project:
        project = str(info.get("project_id", "") or "")
    if not project:
        raise CredentialError("GCP project_id is required (in the credential or service account JSON).")
    return project


class GcpProvider(CloudProvider):
    provider_id = "gcp"
    display_name = "Google Cloud Platform"

    def __init__(self, settings: Settings):
        self.settings = settings

    # ----------------------------------------------------------------- helpers
    def _service_account_info(self, credentials: dict[str, Any]) -> dict[str, Any]:
        raw = credentials.get("service_account_json")
        if isinstance(raw, dict):
            return raw
        if not isinstance(raw, str) or not raw.strip():
            raise CredentialError("GCP service account JSON is required.")
        try:
            info = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CredentialError("GCP service account JSON is not valid JSON.") from exc
        if not isinstance(info, dict):
            raise CredentialError("GCP service account JSON must be an object.")
        if info.get("type") != "service_account" or not info.get("client_email") or not info.get("private_key"):
            raise CredentialError("GCP credential must be a service account key with client_email and private_key.")
        return info

    def _google_credentials(self, credentials: dict[str, Any]):
        try:
            from google.oauth2 import service_account
        except Exception as exc:  # pragma: no cover
            raise ProviderError("Google Cloud SDK is not installed.", code="sdk_missing", status_code=500, provider="gcp") from exc
        info = self._service_account_info(credentials)
        try:
            return service_account.Credentials.from_service_account_info(info, scopes=_GCP_SCOPES)
        except Exception as exc:  # noqa: BLE001
            raise CredentialError("GCP service account private key could not be loaded.") from exc

    def _compute_clients(self, credentials: dict[str, Any]) -> dict[str, Any]:
        try:
            from google.cloud import compute_v1
        except Exception as exc:  # pragma: no cover
            raise ProviderError("Google Cloud Compute SDK is not installed.", code="sdk_missing", status_code=500, provider="gcp") from exc
        creds = self._google_credentials(credentials)
        return {
            "creds": creds,
            "instances": compute_v1.InstancesClient(credentials=creds),
            "regions": compute_v1.RegionsClient(credentials=creds),
            "zones": compute_v1.ZonesClient(credentials=creds),
            "machine_types": compute_v1.MachineTypesClient(credentials=creds),
            "images": compute_v1.ImagesClient(credentials=creds),
        }

    @staticmethod
    def _project(credentials: dict[str, Any]) -> str:
        return _gcp_project_from(credentials)

    @staticmethod
    def _parse_external_id(instance_id: str) -> tuple[str, str]:
        if "/" not in instance_id:
            raise ValidationError("Invalid GCE instance identifier (expected zone/name).")
        zone, name = instance_id.split("/", 1)
        if not zone or not name or "/" in name:
            raise ValidationError("Invalid GCE instance identifier (expected zone/name).")
        return zone, name

    @staticmethod
    def _zone_region(zone: str) -> str:
        parts = zone.rsplit("-", 1)
        return parts[0] if len(parts) == 2 else zone

    def _zones_for_region(self, clients: dict[str, Any], project: str, region: str) -> list[str]:
        if region not in catalog.GCP_REGIONS:
            return []
        zones: list[str] = []
        try:
            for zone in clients["zones"].list(project=project, timeout=self.settings.provider_read_timeout):
                zone_name = str(zone.name)
                zone_region = str(zone.region).rsplit("/", 1)[-1]
                if zone_region == region:
                    zones.append(zone_name)
        except Exception as exc:  # noqa: BLE001
            raise gcp_error(exc) from exc
        return sorted(zones)

    def _normalize_instance(self, raw: Any, zone: str, project: str) -> Instance:
        name = str(getattr(raw, "name", ""))
        machine_type = str(getattr(raw, "machine_type", "")).rsplit("/", 1)[-1]
        status = _GCP_STATUS.get(str(getattr(raw, "status", "")).upper(), "UNKNOWN")
        private_ip = None
        public_ip = None
        interfaces = list(getattr(raw, "network_interfaces", []) or [])
        if interfaces:
            nic = interfaces[0]
            private_ip = str(getattr(nic, "network_i_p", "") or "") or None
            access = list(getattr(nic, "access_configs", []) or [])
            if access:
                public_ip = str(getattr(access[0], "nat_i_p", "") or "") or None
        disk_gb = 0
        disk_type = ""
        architecture = catalog.GCP_MACHINE_TYPES.get(machine_type, {}).get("architecture", "x86_64")
        disks = list(getattr(raw, "disks", []) or [])
        boot = next((d for d in disks if getattr(d, "boot", False)), disks[0] if disks else None)
        if boot is not None:
            disk_gb = int(getattr(boot, "disk_size_gb", 0) or 0)
            disk_type = str(getattr(boot, "disk_type", "") or "").rsplit("/", 1)[-1]
        creation = getattr(raw, "creation_timestamp", None)
        return Instance(
            id=f"{zone}/{name}",
            name=name,
            provider="gcp",
            region=self._zone_region(zone),
            zone=zone,
            machine_type=machine_type,
            state=status,
            architecture=architecture,
            private_ip=private_ip,
            public_ip=public_ip,
            disk_type=disk_type,
            disk_gb=disk_gb,
            created_at=str(creation) if creation else None,
            provider_metadata={"project_id": project, "instance_id": str(getattr(raw, "id", ""))},
        )

    # -------------------------------------------------------------- credentials
    def validate_credentials(self, credentials: dict[str, Any]) -> CredentialValidationResult:
        try:
            info = self._service_account_info(credentials)
            project = self._project(credentials)
            clients = self._compute_clients(credentials)
            # Verify project access with a bounded Compute Engine call.
            next(iter(clients["zones"].list(project=project, timeout=self.settings.provider_read_timeout)), None)
        except CredentialError as exc:
            return CredentialValidationResult(False, exc.message)
        except Exception as exc:  # noqa: BLE001
            mapped = gcp_error(exc)
            if isinstance(mapped, CredentialError):
                return CredentialValidationResult(False, mapped.message)
            return CredentialValidationResult(False, f"GCP credential validation failed: {mapped.message}")
        return CredentialValidationResult(
            True,
            "Google Cloud service account validated against Compute Engine.",
            {
                "project_id": project,
                "client_email": str(info.get("client_email", "")),
                "project_number": str(info.get("project_id", "")),
            },
        )

    def get_account_eligibility(
        self, credentials: dict[str, Any], metadata: dict[str, Any] | None = None
    ) -> AccountEligibility:
        metadata = metadata or {}
        try:
            project = self._project(credentials)
        except CredentialError as exc:
            return AccountEligibility("ineligible", exc.message, "credentials")
        if project in self.settings.gcp_verified_project_ids:
            return AccountEligibility(
                "verified",
                f"GCP project {project} is explicitly listed in GCP_VERIFIED_PROJECT_IDS by the deployment operator. "
                "Always Free limits and billable overages still apply.",
                "operator_verification",
                {"project_id": project},
            )
        try:
            from google.auth.transport.requests import AuthorizedSession

            creds = self._google_credentials(credentials)
            session = AuthorizedSession(creds)
            response = session.get(
                f"https://cloudbilling.googleapis.com/v1/projects/{project}/billingInfo",
                timeout=self.settings.provider_read_timeout,
            )
            if response.status_code == 200:
                payload = response.json()
                if payload.get("billingEnabled") is True:
                    return AccountEligibility(
                        "verified",
                        "Cloud Billing is enabled for this project and the service account can read billing info. "
                        "Always Free limits still apply and overages are billed.",
                        "cloud_billing_api",
                        {"project_id": project, "billing_enabled": True},
                    )
                return AccountEligibility(
                    "ineligible",
                    "Cloud Billing is not enabled for this project, so Compute Engine free-tier resources cannot be used.",
                    "cloud_billing_api",
                    {"project_id": project, "billing_enabled": False},
                )
            if response.status_code in {401, 403}:
                return AccountEligibility(
                    "requires_verification",
                    "The service account lacks permission to read Cloud Billing status for this project. "
                    "Grant billing read access or explicitly verify the project in GCP_VERIFIED_PROJECT_IDS. "
                    "Provisioning is blocked by default.",
                    "unverified",
                    {"project_id": project},
                )
            if response.status_code == 404:
                return AccountEligibility(
                    "requires_verification",
                    "Cloud Billing info was not found for this project. Verify billing is enabled in Google Cloud "
                    "or configure GCP_VERIFIED_PROJECT_IDS. Provisioning is blocked by default.",
                    "unverified",
                    {"project_id": project},
                )
            return AccountEligibility(
                "requires_verification",
                f"Cloud Billing verification returned HTTP {response.status_code}; provisioning is blocked by default.",
                "unverified",
                {"project_id": project},
            )
        except CredentialError as exc:
            return AccountEligibility("ineligible", exc.message, "credentials")
        except Exception as exc:  # noqa: BLE001
            logger.warning("GCP eligibility verification failed: %s", gcp_error(exc))
            return AccountEligibility(
                "requires_verification",
                "Cloud Billing eligibility could not be verified due to a provider error. Provisioning is blocked by default.",
                "unverified",
                {"project_id": project},
            )

    # ---------------------------------------------------------------- discovery
    def list_regions(self, credentials: dict[str, Any]) -> list[Region]:
        project = self._project(credentials)
        clients = self._compute_clients(credentials)
        regions: list[Region] = []
        for region_id, display in catalog.GCP_REGIONS.items():
            zones = self._zones_for_region(clients, project, region_id)
            regions.append(
                Region(
                    id=region_id,
                    display_name=f"{region_id} ({display})",
                    free_tier_eligible=True,
                    zones=zones,
                    note="GCP Always Free region for one e2-micro.",
                )
            )
        return regions

    def list_machine_types(self, credentials: dict[str, Any], region: str) -> list[MachineType]:
        if region not in catalog.GCP_REGIONS:
            raise ValidationError(f"Region '{region}' is not an eligible GCP Always Free region.")
        project = self._project(credentials)
        clients = self._compute_clients(credentials)
        zones = self._zones_for_region(clients, project, region)
        if not zones:
            return []
        try:
            available: set[str] = set()
            for mt in clients["machine_types"].list(project=project, zone=zones[0], timeout=self.settings.provider_read_timeout):
                available.add(str(mt.name))
        except Exception as exc:  # noqa: BLE001
            raise gcp_error(exc) from exc
        result: list[MachineType] = []
        for type_id, entry in catalog.GCP_MACHINE_TYPES.items():
            if type_id in available:
                result.append(
                    MachineType(
                        id=type_id,
                        display_name=type_id,
                        vcpus=float(entry["vcpus"]),
                        memory_mb=int(entry["memory_mb"]),
                        architecture=entry["architecture"],
                        free_tier_eligible=True,
                    )
                )
        return result

    def list_images(self, credentials: dict[str, Any], region: str) -> list[ImageOption]:
        if region not in catalog.GCP_REGIONS:
            raise ValidationError(f"Region '{region}' is not an eligible GCP Always Free region.")
        clients = self._compute_clients(credentials)
        families = [
            ("debian-cloud", "debian-12"),
            ("ubuntu-os-cloud", "ubuntu-2404-lts-amd64"),
        ]
        images: list[ImageOption] = []
        for project, family in families:
            try:
                image = clients["images"].get_from_family(
                    project=project, family=family, timeout=self.settings.provider_read_timeout
                )
            except Exception as exc:  # noqa: BLE001
                mapped = gcp_error(exc)
                if isinstance(mapped, NotFoundError):
                    continue
                raise mapped from exc
            arch = str(getattr(image, "architecture", "") or "X86_64").lower()
            arch = "arm64" if arch in {"arm64", "aarch64"} else "x86_64"
            images.append(
                ImageOption(
                    id=str(image.self_link),
                    name=str(image.name),
                    project=project,
                    architecture=arch,
                    family=family,
                )
            )
        return images

    # ---------------------------------------------------------------- inventory
    def list_instances(self, credentials: dict[str, Any]) -> list[Instance]:
        project = self._project(credentials)
        clients = self._compute_clients(credentials)
        results: list[Instance] = []
        try:
            for zone_key, scoped in clients["instances"].aggregated_list(
                project=project, timeout=self.settings.provider_read_timeout
            ):
                zone = str(zone_key).rsplit("/", 1)[-1]
                if zone == "global":
                    continue
                for raw in list(getattr(scoped, "instances", []) or []):
                    results.append(self._normalize_instance(raw, zone, project))
        except Exception as exc:  # noqa: BLE001
            raise gcp_error(exc) from exc
        return results

    def get_instance(self, credentials: dict[str, Any], instance_id: str) -> Instance:
        zone, name = self._parse_external_id(instance_id)
        project = self._project(credentials)
        clients = self._compute_clients(credentials)
        try:
            raw = clients["instances"].get(
                project=project, zone=zone, instance=name, timeout=self.settings.provider_read_timeout
            )
        except Exception as exc:  # noqa: BLE001
            raise gcp_error(exc) from exc
        return self._normalize_instance(raw, zone, project)

    def get_account_usage(self, credentials: dict[str, Any]) -> AccountUsage:
        instances = self.list_instances(credentials)
        usage = [
            UsageInstance(
                external_id=inst.id,
                machine_type=inst.machine_type,
                region=inst.region,
                zone=inst.zone,
                disk_gb=inst.disk_gb,
            )
            for inst in instances
        ]
        total = sum(i.disk_gb for i in instances)
        return AccountUsage(instances=usage, total_storage_gb=float(total), note="Boot disk GB across all zones.")

    # ------------------------------------------------------------------- create
    def create_instance(
        self, credentials: dict[str, Any], spec: InstanceCreateSpec, policy_decision: dict[str, Any]
    ) -> InstanceOperation:
        ensure_allowed(policy_decision)
        if spec.region not in catalog.GCP_REGIONS:
            raise ValidationError("Region is not an eligible GCP Always Free region.")
        if spec.machine_type not in catalog.GCP_MACHINE_TYPES:
            raise ValidationError("Machine type is not in the verified GCP Always Free catalog.")
        if spec.disk_type not in catalog.GCP_DISK_TYPES or spec.disk_gb > catalog.GCP_MAX_DISK_GB or spec.disk_gb <= 0:
            raise ValidationError("Disk configuration is not in the verified GCP Always Free catalog.")
        project = self._project(credentials)
        clients = self._compute_clients(credentials)
        entry = catalog.GCP_MACHINE_TYPES[spec.machine_type]
        zone = spec.zone
        if zone:
            if self._zone_region(zone) != spec.region:
                raise ValidationError("Selected zone is not in the chosen eligible region.")
        else:
            zones = self._zones_for_region(clients, project, spec.region)
            if not zones:
                raise ProviderError("No available zone found for the chosen GCP region.", code="gcp_no_zone", status_code=400, provider="gcp")
            zone = zones[0]
        image_name = spec.image_id
        if not image_name:
            raise ValidationError("Image is required.")
        try:
            from google.cloud import compute_v1

            disk = compute_v1.AttachedDisk(
                boot=True,
                auto_delete=True,
                initialize_params=compute_v1.AttachedDiskInitializeParams(
                    source_image=spec.image_id,
                    disk_type=f"projects/{project}/zones/{zone}/diskTypes/{spec.disk_type}",
                    disk_size_gb=int(spec.disk_gb),
                ),
            )
            nic = compute_v1.NetworkInterface(network="global/networks/default")
            if spec.assign_public_ip:
                nic.access_configs = [
                    compute_v1.AccessConfig(name="External NAT", type_="ONE_TO_ONE_NAT")
                ]
            instance_resource = compute_v1.Instance(
                name=spec.name,
                machine_type=f"projects/{project}/zones/{zone}/machineTypes/{spec.machine_type}",
                disks=[disk],
                network_interfaces=[nic],
                labels={"managed-by": "multicloudapp"},
            )
            operation = clients["instances"].insert(
                project=project,
                zone=zone,
                instance_resource=instance_resource,
                timeout=self.settings.provider_read_timeout,
            )
            external_id = f"{zone}/{spec.name}"
            instance = Instance(
                id=external_id,
                name=spec.name,
                provider="gcp",
                region=spec.region,
                zone=zone,
                machine_type=spec.machine_type,
                state="PENDING",
                architecture=entry["architecture"],
                disk_type=spec.disk_type,
                disk_gb=spec.disk_gb,
                provider_metadata={"project_id": project, "operation": str(getattr(operation, "name", ""))},
            )
            return InstanceOperation(
                instance_id=external_id,
                accepted=True,
                message="Compute Engine instance creation accepted by GCP.",
                state="PENDING",
                provider_request_id=str(getattr(operation, "name", "") or ""),
                instance=instance,
            )
        except (ValidationError, ProviderError, CredentialError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise gcp_error(exc) from exc

    # ---------------------------------------------------------------- lifecycle
    def _lifecycle(self, credentials: dict[str, Any], instance_id: str, action: str) -> InstanceOperation:
        zone, name = self._parse_external_id(instance_id)
        project = self._project(credentials)
        clients = self._compute_clients(credentials)
        state_map = {"start": "STARTING", "stop": "STOPPING", "reboot": "RUNNING", "terminate": "TERMINATING"}
        messages = {
            "start": "Compute Engine start request accepted.",
            "stop": "Compute Engine stop request accepted.",
            "reboot": "Compute Engine reset request accepted.",
            "terminate": "Compute Engine delete request accepted.",
        }
        try:
            if action == "start":
                op = clients["instances"].start(project=project, zone=zone, instance=name, timeout=self.settings.provider_read_timeout)
            elif action == "stop":
                op = clients["instances"].stop(project=project, zone=zone, instance=name, timeout=self.settings.provider_read_timeout)
            elif action == "reboot":
                op = clients["instances"].reset(project=project, zone=zone, instance=name, timeout=self.settings.provider_read_timeout)
            elif action == "terminate":
                op = clients["instances"].delete(project=project, zone=zone, instance=name, timeout=self.settings.provider_read_timeout)
            else:
                raise ValidationError("Unsupported lifecycle action.")
            return InstanceOperation(
                instance_id=instance_id,
                accepted=True,
                message=messages[action],
                state=state_map[action],
                provider_request_id=str(getattr(op, "name", "") or ""),
            )
        except (ValidationError, ProviderError, CredentialError, NotFoundError):
            raise
        except Exception as exc:  # noqa: BLE001
            raise gcp_error(exc) from exc

    def start_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "start")

    def stop_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "stop")

    def reboot_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "reboot")

    def terminate_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._lifecycle(credentials, instance_id, "terminate")
