"""Optional transactional email delivery for verification and password reset.

Delivery is intentionally optional and costs nothing when unconfigured. The
application never claims an email was sent unless a configured provider
accepted it. Supported providers:

- Resend HTTP API (``RESEND_API_KEY`` + ``EMAIL_FROM``)
- SMTP with STARTTLS or implicit TLS (``SMTP_HOST`` + ``EMAIL_FROM``)

Secrets are never logged or returned in API responses.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from typing import Any

import requests

from ..config import Settings

logger = logging.getLogger(__name__)

RESEND_ENDPOINT = "https://api.resend.com/emails"


def email_status(settings: Settings) -> dict[str, Any]:
    """Describe the configured delivery method without exposing credentials."""

    from_address = (getattr(settings, "email_from", "") or "").strip()
    if getattr(settings, "resend_api_key", "") and from_address:
        provider = "resend"
    elif getattr(settings, "smtp_host", "") and from_address:
        provider = "smtp"
    else:
        provider = None
    return {
        "configured": provider is not None,
        "provider": provider,
        "from_address": from_address or None,
        "reason": "configured" if provider else "not_configured",
        "note": (
            "Verification and password-reset emails can be delivered."
            if provider
            else "Email delivery is not configured. Registration works, but addresses stay unverified and password reset by email is unavailable."
        ),
    }


def send_email(settings: Settings, *, to: str, subject: str, text: str, html: str | None = None) -> dict[str, Any]:
    """Attempt to deliver a single plain/HTML email. Never raises."""

    status = email_status(settings)
    provider = status["provider"]
    if provider is None:
        return {
            "delivered": False,
            "status": "not_configured",
            "provider": None,
            "detail": "Email delivery is not configured on this server.",
        }
    try:
        if provider == "resend":
            payload: dict[str, Any] = {
                "from": settings.email_from,
                "to": [to],
                "subject": subject[:200],
                "text": text,
            }
            if html:
                payload["html"] = html
            response = requests.post(
                RESEND_ENDPOINT,
                json=payload,
                headers={
                    "Authorization": f"Bearer {settings.resend_api_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                timeout=10,
            )
            if 200 <= response.status_code < 300:
                return {"delivered": True, "status": "sent", "provider": "resend", "detail": "Accepted by email provider."}
            logger.warning("Email delivery via Resend failed with HTTP %s", response.status_code)
            return {
                "delivered": False,
                "status": "delivery_failed",
                "provider": "resend",
                "detail": f"Email provider rejected the request (HTTP {response.status_code}).",
            }
        # SMTP path
        message = EmailMessage()
        message["Subject"] = subject[:200]
        message["From"] = settings.email_from
        message["To"] = to
        message.set_content(text)
        if html:
            message.add_alternative(html, subtype="html")
        if getattr(settings, "smtp_ssl", False):
            client: smtplib.SMTP = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10)
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
        try:
            client.ehlo()
            if not getattr(settings, "smtp_ssl", False) and getattr(settings, "smtp_starttls", True):
                client.starttls()
                client.ehlo()
            if getattr(settings, "smtp_username", ""):
                client.login(settings.smtp_username, getattr(settings, "smtp_password", ""))
            client.send_message(message)
        finally:
            try:
                client.quit()
            except Exception:  # noqa: BLE001
                pass
        return {"delivered": True, "status": "sent", "provider": "smtp", "detail": "Accepted by SMTP server."}
    except Exception as exc:  # noqa: BLE001
        # Log only the exception class so provider URLs/credentials cannot leak.
        logger.warning("Email delivery via %s failed (%s)", provider, type(exc).__name__)
        return {
            "delivered": False,
            "status": "delivery_failed",
            "provider": provider,
            "detail": f"Email delivery failed ({type(exc).__name__}).",
        }
