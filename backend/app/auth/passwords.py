"""Password hashing, password policy and single-use auth action tokens."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash, generate_password_hash

from ..config import Settings
from ..errors import ValidationError
from ..models import AuthActionToken, User, UserSession, utcnow
from ..security.tokens import generate_token, hash_token

PURPOSE_EMAIL_VERIFY = "verify_email"
PURPOSE_PASSWORD_RESET = "password_reset"

# Small deny-list of trivially guessable passwords. Length is the primary rule.
_COMMON_PASSWORDS = frozenset(
    {
        "password12",
        "password123",
        "1234567890",
        "qwertyuiop",
        "letmein123",
        "welcome123",
        "admin12345",
        "changeme123",
        "multicloud",
        "multicloud1",
    }
)


def validate_password(password: str, *, settings: Settings, email: str | None = None) -> None:
    if not isinstance(password, str) or not password:
        raise ValidationError("A password is required.", code="password_required")
    if len(password) > 256:
        raise ValidationError("Password must be at most 256 characters.", code="password_too_long")
    minimum = max(8, int(getattr(settings, "password_min_length", 10)))
    if len(password) < minimum:
        raise ValidationError(
            f"Password must be at least {minimum} characters.",
            code="password_too_short",
        )
    if not password.strip():
        raise ValidationError("Password cannot be only whitespace.", code="password_too_weak")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS:
        raise ValidationError("Choose a less common password.", code="password_too_common")
    if email and lowered == email.strip().lower():
        raise ValidationError("Password must not match your email address.", code="password_too_weak")


def hash_password(password: str) -> str:
    """Return a salted scrypt hash (Werkzeug default in supported versions)."""

    return generate_password_hash(password, method="scrypt")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return check_password_hash(password_hash, password)
    except (ValueError, TypeError):
        return False


def issue_action_token(
    db: Session,
    *,
    user: User,
    purpose: str,
    ttl: timedelta,
) -> str:
    """Create a single-use token; only its SHA-256 hash is stored."""

    now = utcnow()
    # Only the newest token for a purpose stays usable.
    db.execute(
        delete(AuthActionToken).where(
            AuthActionToken.user_id == user.id,
            AuthActionToken.purpose == purpose,
            AuthActionToken.used_at.is_(None),
        )
    )
    raw = generate_token(32)
    db.add(
        AuthActionToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            expires_at=now + ttl,
            created_at=now,
        )
    )
    return raw


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        from datetime import timezone

        return value.replace(tzinfo=timezone.utc)
    from datetime import timezone

    return value.astimezone(timezone.utc)


def consume_action_token(db: Session, *, raw_token: str, purpose: str) -> User | None:
    """Validate and mark a token used. Returns the owning user or None."""

    if not raw_token or len(raw_token) > 256:
        return None
    row = db.scalar(
        select(AuthActionToken).where(
            AuthActionToken.token_hash == hash_token(raw_token),
            AuthActionToken.purpose == purpose,
        )
    )
    if row is None or row.used_at is not None:
        return None
    expires = _as_utc(row.expires_at)
    if expires is None or expires <= utcnow():
        return None
    user = db.get(User, row.user_id)
    if user is None:
        return None
    row.used_at = utcnow()
    return user


def revoke_user_sessions(db: Session, *, user_id: str) -> int:
    """Revoke every active session for a user (used after password reset)."""

    rows = db.scalars(
        select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    ).all()
    now = utcnow()
    for row in rows:
        row.revoked_at = now
    return len(rows)
