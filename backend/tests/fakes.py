"""In-memory fake provider used by API tests. Never touches a real cloud API."""

from __future__ import annotations

from typing import Any

from app.errors import NotFoundError
from app.providers.base import (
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
)


class FakeProvider(CloudProvider):
    def __init__(self, provider_id: str = "aws"):
        self.provider_id = provider_id
        self.display_name = f"Fake {provider_id.upper()}"
        self.validate_result = CredentialValidationResult(True, "Credentials validated by fake provider.", {"account_id": "123456789012"})
        self.validation_error: Exception | None = None
        self.eligibility = AccountEligibility("verified", "Eligible in fake test.", "test", {})
        self.usage = AccountUsage()
        self.usage_error: Exception | None = None
        self.eligibility_error: Exception | None = None
        self.regions = [Region(id="us-east-1", display_name="us-east-1", free_tier_eligible=True, zones=["us-east-1a"])]
        self.machine_types = [
            MachineType(id="t3.micro", display_name="t3.micro", vcpus=2, memory_mb=1024, architecture="x86_64")
        ]
        self.images = [
            ImageOption(id="ami-12345678", name="Fake Linux", project="amazon", architecture="x86_64", family="fake")
        ]
        self.instances: list[Instance] = []
        self.calls: list[tuple[str, Any]] = []
        self.create_error: Exception | None = None
        self.get_error: Exception | None = None
        self.list_error: Exception | None = None
        self.action_error: Exception | None = None
        self.create_specs: list[InstanceCreateSpec] = []
        self.create_decisions: list[dict] = []
        self.action_calls: list[tuple[str, str]] = []
        self._created_counter = 0

    # --- discovery / validation
    def validate_credentials(self, credentials: dict[str, Any]) -> CredentialValidationResult:
        self.calls.append(("validate_credentials", credentials))
        if self.validation_error:
            raise self.validation_error
        return self.validate_result

    def get_account_eligibility(self, credentials: dict[str, Any], metadata: dict[str, Any] | None = None) -> AccountEligibility:
        self.calls.append(("get_account_eligibility", metadata))
        if self.eligibility_error:
            raise self.eligibility_error
        return self.eligibility

    def list_regions(self, credentials: dict[str, Any]) -> list[Region]:
        self.calls.append(("list_regions", None))
        return self.regions

    def list_machine_types(self, credentials: dict[str, Any], region: str) -> list[MachineType]:
        self.calls.append(("list_machine_types", region))
        return self.machine_types

    def list_images(self, credentials: dict[str, Any], region: str) -> list[ImageOption]:
        self.calls.append(("list_images", region))
        return self.images

    # --- inventory
    def list_instances(self, credentials: dict[str, Any]) -> list[Instance]:
        self.calls.append(("list_instances", None))
        if self.list_error:
            raise self.list_error
        return list(self.instances)

    def get_instance(self, credentials: dict[str, Any], instance_id: str) -> Instance:
        self.calls.append(("get_instance", instance_id))
        if self.get_error:
            raise self.get_error
        for instance in self.instances:
            if instance.id == instance_id:
                return instance
        raise NotFoundError(f"Instance {instance_id} was not found.")

    def get_account_usage(self, credentials: dict[str, Any]) -> AccountUsage:
        self.calls.append(("get_account_usage", None))
        if self.usage_error:
            raise self.usage_error
        return self.usage

    # --- creation
    def create_instance(
        self, credentials: dict[str, Any], spec: InstanceCreateSpec, policy_decision: dict[str, Any]
    ) -> InstanceOperation:
        self.calls.append(("create_instance", spec.to_dict()))
        self.create_specs.append(spec)
        self.create_decisions.append(policy_decision)
        if self.create_error:
            raise self.create_error
        if policy_decision.get("allowed") is not True:
            raise AssertionError("FakeProvider.create_instance must never be called with a blocked decision")
        self._created_counter += 1
        instance_id = {
            "aws": f"i-{self._created_counter:017d}",
            "gcp": f"us-east-1a/{spec.name}",
            "oci": f"us-ashburn-1/ocid1.instance.oc1..fake{self._created_counter}",
        }.get(self.provider_id, f"fake-{self._created_counter}")
        instance = Instance(
            id=instance_id,
            name=spec.name,
            provider=self.provider_id,
            region=spec.region,
            zone=spec.zone or f"{spec.region}a",
            machine_type=spec.machine_type,
            state="PENDING",
            architecture="x86_64",
            disk_type=spec.disk_type,
            disk_gb=spec.disk_gb,
            provider_metadata={"fake": True},
        )
        self.instances.append(instance)
        return InstanceOperation(
            instance_id=instance_id,
            accepted=True,
            message=f"{self.provider_id.upper()} create accepted (fake).",
            state="PENDING",
            provider_request_id="req-fake-1",
            instance=instance,
        )

    # --- lifecycle
    def _set_state(self, instance_id: str, action: str) -> InstanceOperation:
        self.calls.append((f"{action}_instance", instance_id))
        self.action_calls.append((action, instance_id))
        if self.action_error:
            raise self.action_error
        for index, instance in enumerate(self.instances):
            if instance.id == instance_id:
                states = {"start": "STARTING", "stop": "STOPPING", "reboot": "RUNNING", "terminate": "TERMINATING"}
                updated = Instance(**{**instance.to_dict(), "state": states[action]})
                self.instances[index] = updated
                return InstanceOperation(
                    instance_id=instance_id,
                    accepted=True,
                    message=f"{self.provider_id.upper()} {action} accepted (fake).",
                    state=states[action],
                    provider_request_id=f"req-{action}",
                )
        raise NotFoundError(f"Instance {instance_id} was not found.")

    def start_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._set_state(instance_id, "start")

    def stop_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._set_state(instance_id, "stop")

    def reboot_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._set_state(instance_id, "reboot")

    def terminate_instance(self, credentials: dict[str, Any], instance_id: str) -> InstanceOperation:
        return self._set_state(instance_id, "terminate")
