"""Provider registry factory."""

from __future__ import annotations

from ..config import Settings
from .aws import AwsProvider
from .base import CloudProvider
from .gcp import GcpProvider
from .oci import OciProvider

PROVIDER_IDS = ("aws", "gcp", "oci")

PROVIDER_CLASSES: dict[str, type[CloudProvider]] = {
    "aws": AwsProvider,
    "gcp": GcpProvider,
    "oci": OciProvider,
}


def build_providers(settings: Settings) -> dict[str, CloudProvider]:
    return {provider_id: provider_cls(settings) for provider_id, provider_cls in PROVIDER_CLASSES.items()}


def get_provider(providers: dict[str, CloudProvider], provider_id: str) -> CloudProvider | None:
    return providers.get(provider_id)
