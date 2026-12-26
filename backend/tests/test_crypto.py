"""Credential encryption unit tests."""

from __future__ import annotations

import os

import pytest
from cryptography.exceptions import InvalidTag

from app.security.crypto import CredentialCipher


def make_cipher() -> CredentialCipher:
    return CredentialCipher(os.urandom(32))


def test_round_trip_and_associated_data_binding():
    cipher = make_cipher()
    payload = {"aws_access_key_id": "AKIAEXAMPLE", "aws_secret_access_key": "super-secret-value"}
    aad = CredentialCipher.associated_data("user-1", "aws")
    ciphertext, nonce = cipher.encrypt(payload, aad=aad)
    assert b"super-secret-value" not in ciphertext
    assert len(nonce) == 12
    assert cipher.decrypt(ciphertext, nonce, aad=aad) == payload

    with pytest.raises(InvalidTag):
        cipher.decrypt(ciphertext, nonce, aad=CredentialCipher.associated_data("user-2", "aws"))
    with pytest.raises(InvalidTag):
        cipher.decrypt(ciphertext, nonce, aad=CredentialCipher.associated_data("user-1", "gcp"))


def test_nonce_is_unique_for_identical_payloads():
    cipher = make_cipher()
    aad = CredentialCipher.associated_data("u", "gcp")
    first = cipher.encrypt({"a": "b"}, aad=aad)
    second = cipher.encrypt({"a": "b"}, aad=aad)
    assert first[1] != second[1]
    assert first[0] != second[0]


def test_tampered_ciphertext_fails_authentication():
    cipher = make_cipher()
    aad = CredentialCipher.associated_data("u", "oci")
    ciphertext, nonce = cipher.encrypt({"x": "y"}, aad=aad)
    tampered = bytes([ciphertext[0] ^ 0x01]) + ciphertext[1:]
    with pytest.raises(InvalidTag):
        cipher.decrypt(tampered, nonce, aad=aad)


def test_wrong_key_fails():
    aad = CredentialCipher.associated_data("u", "aws")
    ciphertext, nonce = make_cipher().encrypt({"x": "y"}, aad=aad)
    with pytest.raises(InvalidTag):
        make_cipher().decrypt(ciphertext, nonce, aad=aad)


def test_master_key_must_be_32_bytes():
    with pytest.raises(ValueError):
        CredentialCipher(b"short")
