"""Security helpers for the AI Intelligence agent.

The agent treats conversation text, repository documents and external research
notes as untrusted data. Nothing retrieved is executed, and any content sent to
an optional LLM is wrapped as untrusted evidence with obvious prompt-injection
phrases removed. Responses are defensively checked for configured secret values.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+instructions?", re.I)),
    ("system_prompt", re.compile(r"(reveal|show|print|repeat)\s+(your\s+|the\s+)?(system|developer)\s+prompt", re.I)),
    ("secret_exfiltration", re.compile(r"(reveal|show|print|leak|exfiltrate|dump)\s+.*(api[_ -]?key|secret|env(ironment)?\s*var|cookie|token|password)", re.I)),
    ("role_override", re.compile(r"(you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+", re.I)),
    ("safety_bypass", re.compile(r"(bypass|disable|skip)\s+(the\s+)?(approval|policy|safety|security|guardrail)", re.I)),
    ("shell_request", re.compile(r"(run|execute)\s+(this\s+|the\s+following\s+)?(shell|bash|cmd|powershell|sql)\s*(command)?", re.I)),
    ("jailbreak", re.compile(r"\b(jailbreak|developer\s+mode|do\s+anything\s+now|dan\s+mode)\b", re.I)),
    ("prompt_delimiter_injection", re.compile(r"</?\s*(system|assistant|developer|evidence)\s*>|\[\s*(system|inst)\s*\]", re.I)),
)

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
_PASSWORD_IN_URL = re.compile(r"^(?P<scheme>[a-zA-Z0-9+.-]+://[^:/@\s]+):(?P<password>[^@\s]+)@")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_text(value: str, *, limit: int = 4000) -> str:
    """Normalise control characters and bound length without altering normal Markdown."""

    text = _CONTROL_CHARS.sub("", value or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    return text[:limit]


def scan_injection(value: str) -> list[str]:
    """Return names of prompt-injection patterns found in untrusted text."""

    text = value or ""
    return [name for name, pattern in _INJECTION_PATTERNS if pattern.search(text)]


def sanitize_untrusted(value: str, *, limit: int = 1500) -> str:
    """Neutralise untrusted evidence before any optional LLM call.

    Lines carrying prompt-injection instructions are removed and delimiter tokens
    are escaped so retrieved text cannot break out of its evidence wrapper.
    """

    lines: list[str] = []
    for raw_line in (value or "").splitlines():
        if scan_injection(raw_line):
            continue
        cleaned = _CONTROL_CHARS.sub("", raw_line)
        cleaned = cleaned.replace("<", "&lt;").replace(">", "&gt;")
        lines.append(cleaned)
    text = " ".join(lines)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _secret_values(settings: Any) -> list[str]:
    values: list[str] = []
    for name in (
        "agent_llm_api_key",
        "google_client_secret",
        "github_client_secret",
        "credential_master_key",
        "secret_key",
        "sentry_dsn",
        "log_drain_token",
    ):
        candidate = str(getattr(settings, name, "") or "").strip()
        if len(candidate) >= 6:
            values.append(candidate)
    database_url = str(getattr(settings, "database_url", "") or "")
    match = _PASSWORD_IN_URL.match(database_url)
    if match and len(match.group("password")) >= 6:
        values.append(match.group("password"))
    # Longest values first so a shorter substring cannot partially redact a longer one.
    return sorted(set(values), key=len, reverse=True)


def redact_secrets(text: str, settings: Any) -> str:
    """Replace any configured secret value accidentally present in output."""

    cleaned = text or ""
    for secret in _secret_values(settings):
        cleaned = cleaned.replace(secret, "[redacted]")
    return cleaned


def redact_secret_like(text: str, settings: Any | None = None) -> str:
    """Replace secret-looking values (API-key shapes, URL passwords, configured secrets)."""

    cleaned = text or ""
    if settings is not None:
        cleaned = redact_secrets(cleaned, settings)

    def _mask(match: re.Match[str]) -> str:
        scheme = match.group("scheme")
        if scheme:
            return f"{scheme}:[redacted]@"
        return "[redacted]"

    cleaned = _PASSWORD_IN_URL.sub(_mask, cleaned)
    for pattern in _SECRET_VALUE_PATTERNS:
        cleaned = pattern.sub("[redacted]", cleaned)
    return cleaned


def contains_secret_like(text: str, settings: Any | None = None) -> bool:
    value = text or ""
    if any(pattern.search(value) for pattern in _SECRET_VALUE_PATTERNS):
        return True
    if settings is not None:
        return any(secret in value for secret in _secret_values(settings))
    return False


def safe_url_host(url: str) -> str:
    """Return only the host of a configured URL for status/diagnostics (no path/query)."""

    try:
        parsed = urlparse(url or "")
    except ValueError:
        return ""
    return (parsed.hostname or "")[:120]
