"""AES-256-GCM credential encryption with associated data binding."""

from __future__ import annotations

import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CredentialCipher:
    KEY_VERSION = "v1"

    def __init__(self, master_key: bytes):
        if len(master_key) != 32:
            raise ValueError("master key must be 32 bytes")
        self._aead = AESGCM(master_key)

    @staticmethod
    def associated_data(user_id: str, provider: str) -> bytes:
        return f"multicloudapp:credential:{user_id}:{provider}".encode()

    def encrypt(self, payload: dict[str, Any], *, aad: bytes) -> tuple[bytes, bytes]:
        plaintext = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        nonce = os.urandom(12)
        ciphertext = self._aead.encrypt(nonce, plaintext, aad)
        return ciphertext, nonce

    def decrypt(self, ciphertext: bytes, nonce: bytes, *, aad: bytes) -> dict[str, Any]:
        plaintext = self._aead.decrypt(nonce, ciphertext, aad)
        data = json.loads(plaintext.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("credential payload is not an object")
        return data
