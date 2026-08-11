"""
Password-based private key protection (stdlib only).

Uses PBKDF2-HMAC-SHA256 to derive keys, a SHA-256 keystream for confidentiality,
and HMAC-SHA256 for integrity. Suitable for local demo wallets — not a
substitute for audited production keystore formats.
"""

import hashlib
import hmac
import os
from typing import Tuple

KDF_ITERATIONS = 200_000
SALT_LEN = 16
MAC_LEN = 32


def _derive(password: str, salt: bytes, iterations: int = KDF_ITERATIONS) -> Tuple[bytes, bytes]:
    material = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
        dklen=64,
    )
    return material[:32], material[32:]


def _keystream(enc_key: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hashlib.sha256(enc_key + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:length])


def encrypt_private_key_hex(priv_hex: str, password: str) -> dict:
    """
    Encrypt a 32-byte private key hex string with a password.

    Returns a JSON-serializable dict (wallet file ``version: 2`` payload fields).
    """
    if not password:
        raise ValueError("password must be non-empty for encryption")
    try:
        raw = bytes.fromhex(priv_hex.strip())
    except ValueError as e:
        raise ValueError("private key is not valid hex") from e
    if len(raw) != 32:
        raise ValueError(f"private key must be 32 bytes, got {len(raw)}")

    salt = os.urandom(SALT_LEN)
    enc_key, mac_key = _derive(password, salt)
    ct = bytes(a ^ b for a, b in zip(raw, _keystream(enc_key, len(raw))))
    tag = hmac.new(mac_key, salt + ct, hashlib.sha256).digest()
    return {
        "kdf": "pbkdf2-sha256",
        "iterations": KDF_ITERATIONS,
        "salt": salt.hex(),
        "ciphertext": ct.hex(),
        "mac": tag.hex(),
    }


def decrypt_private_key_hex(payload: dict, password: str) -> str:
    """
    Decrypt a version-2 encrypted key payload. Returns private key hex.

    Raises ValueError on wrong password or corrupt data.
    """
    if not password:
        raise ValueError("password required to decrypt wallet")
    try:
        salt = bytes.fromhex(payload["salt"])
        ct = bytes.fromhex(payload["ciphertext"])
        tag = bytes.fromhex(payload["mac"])
        iterations = int(payload.get("iterations", KDF_ITERATIONS))
    except (KeyError, ValueError, TypeError) as e:
        raise ValueError("invalid encrypted wallet payload") from e

    if len(ct) != 32:
        raise ValueError("invalid ciphertext length")

    enc_key, mac_key = _derive(password, salt, iterations=iterations)
    expected = hmac.new(mac_key, salt + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("incorrect password or corrupted wallet file")

    raw = bytes(a ^ b for a, b in zip(ct, _keystream(enc_key, len(ct))))
    return raw.hex()
