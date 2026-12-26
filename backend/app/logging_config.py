"""Structured JSON logging with basic secret redaction."""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any

_SENSITIVE_KEYS = {
    "password",
    "secret",
    "secret_access_key",
    "session_token",
    "token",
    "private_key",
    "passphrase",
    "authorization",
    "cookie",
    "credential",
    "credentials",
    "service_account_json",
    "confirmation_token",
}


def _redact(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "<truncated>"
    if isinstance(value, dict):
        redacted = {}
        for key, item in value.items():
            key_l = str(key).lower()
            if any(sensitive in key_l for sensitive in _SENSITIVE_KEYS):
                redacted[key] = "<redacted>"
            else:
                redacted[key] = _redact(item, depth + 1)
        return redacted
    if isinstance(value, (list, tuple)):
        return [_redact(item, depth + 1) for item in value[:50]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(_redact(extra))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=True)


class BufferedLogDrainHandler(logging.Handler):
    """Optional async NDJSON log drain (for example Better Stack Logs).

    Log records pass through the same redacting JSON formatter as stdout. Lines
    are buffered in memory and shipped in small batches on a daemon thread so a
    slow or unavailable log service never blocks a request. If the buffer fills
    or an upload fails, lines are dropped rather than blocking the application.
    """

    def __init__(
        self,
        url: str,
        token: str,
        *,
        max_buffer: int = 500,
        flush_interval: float = 2.0,
        timeout: float = 3.0,
    ) -> None:
        super().__init__()
        self.url = url
        self._token = token
        self._buffer: deque[str] = deque(maxlen=max_buffer)
        self._lock = threading.Lock()
        self._flush_interval = max(0.2, float(flush_interval))
        self._timeout = max(0.5, float(timeout))
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self.dropped = 0
        self.sent_batches = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
            with self._lock:
                if len(self._buffer) == self._buffer.maxlen:
                    self.dropped += 1
                self._buffer.append(line)
            self._ensure_thread()
            self._wake.set()
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._run, name="log-drain", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self._flush_interval)
            self._wake.clear()
            if self._stop.is_set():
                break
            self.flush_once()

    def flush_once(self) -> int:
        with self._lock:
            if not self._buffer:
                return 0
            batch = list(self._buffer)
            self._buffer.clear()
        try:
            import requests

            response = requests.post(
                self.url,
                data="\n".join(batch),
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/x-ndjson",
                },
                timeout=self._timeout,
            )
            if 200 <= response.status_code < 300:
                self.sent_batches += 1
                return len(batch)
            self.dropped += len(batch)
        except Exception:  # noqa: BLE001
            # Never log the upload error details here: a log handler must not recurse.
            self.dropped += len(batch)
        return 0

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        try:
            super().close()
        except Exception:  # noqa: BLE001
            pass


def configure_logging(
    level: str = "INFO",
    *,
    log_drain_url: str = "",
    log_drain_token: str = "",
) -> None:
    formatter = JsonFormatter()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    root = logging.getLogger()
    for existing in list(root.handlers):
        try:
            existing.close()
        except Exception:  # noqa: BLE001
            pass
    root.handlers.clear()
    root.addHandler(handler)
    if log_drain_url and log_drain_token:
        drain = BufferedLogDrainHandler(log_drain_url, log_drain_token)
        drain.setFormatter(formatter)
        root.addHandler(drain)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for noisy in ("botocore", "boto3", "urllib3", "google.auth", "google.api_core"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    logger.log(level, message, extra={"extra_fields": _redact(fields)})
