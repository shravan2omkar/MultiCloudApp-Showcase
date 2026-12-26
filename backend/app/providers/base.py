"""Shared value objects and provider-independent interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class CredentialValidationResult:
    valid: bool
    message: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AccountEligibility:
    """Result of checking whether the connected account can safely use free-tier resources.

    status is one of: verified, requires_verification, ineligible.
    """

    status: str
    message: str
    source: str = "provider_api"
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Region:
    id: str
    display_name: str
    free_tier_eligible: bool
    zones: list[str] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MachineType:
    id: str
    display_name: str
    vcpus: float
    memory_mb: int
    architecture: str
    free_tier_eligible: bool = True
    shape: str | None = None
    ocpus: float | None = None
    memory_gb: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ImageOption:
    id: str
    name: str
    project: str = ""
    architecture: str = ""
    family: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Instance:
    id: str
    name: str
    provider: str
    region: str
    zone: str
    machine_type: str
    state: str
    architecture: str = ""
    private_ip: str | None = None
    public_ip: str | None = None
    disk_type: str = ""
    disk_gb: int = 0
    created_at: str | None = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UsageInstance:
    external_id: str
    machine_type: str
    region: str
    zone: str = ""
    ocpus: float | None = None
    memory_gb: float | None = None
    disk_gb: int = 0


@dataclass
class AccountUsage:
    instances: list[UsageInstance] = field(default_factory=list)
    total_storage_gb: float = 0.0
    note: str = ""


@dataclass
class InstanceOperation:
    instance_id: str
    accepted: bool
    message: str
    state: str = "UNKNOWN"
    provider_request_id: str | None = None
    instance: Instance | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return payload


@dataclass
class InstanceCreateSpec:
    name: str
    region: str
    machine_type: str
    image_id: str
    disk_type: str
    disk_gb: int
    assign_public_ip: bool = False
    zone: str | None = None
    subnet_id: str | None = None
    security_group_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CloudProvider(ABC):
    provider_id: str = ""
    display_name: str = ""

    @abstractmethod
    def validate_credentials(self, credentials: dict[str, Any]) -> CredentialValidationResult: ...

    @abstractmethod
    def get_account_eligibility(
        self, credentials: dict[str, Any], metadata: dict[str, Any] | None = None
    ) -> AccountEligibility: ...

    @abstractmethod
    def list_regions(self, credentials: dict[str, Any]) -> list[Region]: ...

    @abstractmethod
    def list_machine_types(
        self, credentials: dict[str, Any], region: str
    ) -> list[MachineType]: ...

    @abstractmethod
    def list_images(
        self, credentials: dict[str, Any], region: str
    ) -> list[ImageOption]: ...

    @abstractmethod
    def list_instances(self, credentials: dict[str, Any]) -> list[Instance]: ...

    @abstractmethod
    def get_instance(self, credentials: dict[str, Any], instance_id: str) -> Instance: ...

    @abstractmethod
    def get_account_usage(self, credentials: dict[str, Any]) -> AccountUsage: ...

    @abstractmethod
    def create_instance(
        self, credentials: dict[str, Any], spec: InstanceCreateSpec, policy_decision: dict[str, Any]
    ) -> InstanceOperation: ...

    @abstractmethod
    def start_instance(
        self, credentials: dict[str, Any], instance_id: str
    ) -> InstanceOperation: ...

    @abstractmethod
    def stop_instance(
        self, credentials: dict[str, Any], instance_id: str
    ) -> InstanceOperation: ...

    @abstractmethod
    def reboot_instance(
        self, credentials: dict[str, Any], instance_id: str
    ) -> InstanceOperation: ...

    @abstractmethod
    def terminate_instance(
        self, credentials: dict[str, Any], instance_id: str
    ) -> InstanceOperation: ...
