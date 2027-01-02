"""Read-only public showcase tenant helpers.

When ``SHOWCASE_MODE_ENABLED=true`` a deployment without OAuth credentials can
offer a shared, read-only demo workspace so visitors can explore the interface.
The workspace is an ordinary non-admin user with no provider credentials; the
auth layer rejects every mutation for this user (except signing out) and the
seeded inventory consists only of clearly labelled demo records.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import InstanceCache, User, utcnow

SHOWCASE_USER_EMAIL = "showcase@demo.invalid"
SHOWCASE_USER_NAME = "Showcase Guest (read-only demo)"

SHOWCASE_DEMO_PROVIDERS: tuple[dict[str, Any], ...] = (
    {
        "provider": "aws",
        "region": "ap-south-1",
        "zone": "ap-south-1a",
        "machine_type": "t3.micro",
        "architecture": "x86_64",
        "disk_type": "gp3",
        "disk_gb": 8,
        "private_ip": "10.0.0.10",
    },
    {
        "provider": "gcp",
        "region": "us-central1",
        "zone": "us-central1-a",
        "machine_type": "e2-micro",
        "architecture": "x86_64",
        "disk_type": "pd-standard",
        "disk_gb": 10,
        "private_ip": "10.128.0.2",
    },
    {
        "provider": "oci",
        "region": "ap-mumbai-1",
        "zone": "AD-1",
        "machine_type": "VM.Standard.E2.1.Micro",
        "architecture": "x86_64",
        "disk_type": "boot",
        "disk_gb": 50,
        "private_ip": "10.0.0.20",
    },
)

DEMO_METADATA = {
    "demo": True,
    "note": "DEMO DATA only - simulated showcase record. Not a real cloud resource; no cloud API was called.",
}


def is_showcase_user(user: User) -> bool:
    """Return True for the dedicated read-only showcase tenant."""

    return (user.email or "").strip().lower() == SHOWCASE_USER_EMAIL


def _ensure_demo_instances(db: Session, user_id: str) -> None:
    existing = set(
        db.scalars(
            select(InstanceCache.external_id).where(
                InstanceCache.user_id == user_id,
                InstanceCache.is_demo.is_(True),
            )
        ).all()
    )
    now = utcnow()
    for spec in SHOWCASE_DEMO_PROVIDERS:
        provider_id = str(spec["provider"])
        external_id = f"demo-showcase-{provider_id}"
        if external_id in existing:
            continue
        db.add(
            InstanceCache(
                user_id=user_id,
                provider=provider_id,
                external_id=external_id,
                name=f"demo-{provider_id}-showcase",
                state="RUNNING",
                region=str(spec["region"]),
                zone=str(spec["zone"]),
                machine_type=str(spec["machine_type"]),
                architecture=str(spec["architecture"]),
                private_ip=str(spec["private_ip"]),
                public_ip=None,
                disk_type=str(spec["disk_type"]),
                disk_gb=int(spec["disk_gb"]),
                provider_metadata=dict(DEMO_METADATA),
                is_demo=True,
                created_at=now,
                last_synced_at=now,
            )
        )


def ensure_showcase_user(db: Session) -> User:
    """Return (creating if needed) the showcase tenant with demo inventory."""

    user = db.scalar(select(User).where(User.email == SHOWCASE_USER_EMAIL))
    if user is None:
        user = User(
            email=SHOWCASE_USER_EMAIL,
            name=SHOWCASE_USER_NAME,
            is_admin=False,
        )
        db.add(user)
        db.flush()
    else:
        # The showcase tenant must never hold administrative privileges.
        user.is_admin = False
        if not user.name:
            user.name = SHOWCASE_USER_NAME
    _ensure_demo_instances(db, user.id)
    return user
