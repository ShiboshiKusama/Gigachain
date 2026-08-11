"""
Experimental stealth-address prototype (research / not consensus).

Simplified CryptoNote-style one-time addresses on secp256k1:

- Receiver publishes a single view/spend public key A (we use one key for demo).
- Sender picks ephemeral scalar r, publishes R = r·G with the payment.
- Shared secret s = H(r·A)  (receiver computes H(a·R) with private a).
- One-time private key x = s + a  (mod n); public X = x·G = s·G + A.
- On-chain output ``recipient`` is the normal Gigachain address of X.

This module does **not** change chain validation. It is a library for exploring
privacy UX trade-offs (see RESEARCH_PRIVACY.md).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Optional, Tuple

from ecdsa import SECP256k1, SigningKey, VerifyingKey
from ecdsa.ellipticcurve import Point
from ecdsa.util import number_to_string, string_to_number

from .wallet import Wallet, _compress_public_key, _derive_address, _decompress_public_key

_ORDER = SECP256k1.order
_CURVE = SECP256k1.curve
_G = SECP256k1.generator


def _hash_to_scalar(*parts: bytes) -> int:
    h = hashlib.sha256(b"|".join(parts)).digest()
    return string_to_number(h) % _ORDER


def _point_to_compressed(point: Point) -> str:
    """Compress an ecdsa ellipticcurve Point to 33-byte hex."""
    x = point.x()
    y = point.y()
    prefix = "02" if y % 2 == 0 else "03"
    return prefix + format(x, "064x")


def _point_from_compressed(pub_hex: str) -> Point:
    raw = bytes.fromhex(pub_hex)
    uncompressed = _decompress_public_key(raw)  # 64 bytes x||y
    x = string_to_number(uncompressed[:32])
    y = string_to_number(uncompressed[32:])
    return Point(_CURVE, x, y, _ORDER)


def _point_to_verifying_key(point: Point) -> VerifyingKey:
    x_bytes = number_to_string(point.x(), _ORDER)
    y_bytes = number_to_string(point.y(), _ORDER)
    return VerifyingKey.from_string(x_bytes + y_bytes, curve=SECP256k1)


@dataclass
class StealthPayment:
    """Result of creating a stealth payment output."""
    address: str              # on-chain recipient (one-time address)
    ephemeral_pub_hex: str    # R — must be attached out-of-band or in tx data
    one_time_pub_hex: str     # X compressed


@dataclass
class StealthScanHit:
    """Receiver recovered a payment addressed to them."""
    address: str
    one_time_private_key_hex: str
    ephemeral_pub_hex: str


def create_stealth_payment(receiver_public_key_hex: str) -> StealthPayment:
    """
    Sender-side: create a one-time address for ``receiver_public_key_hex``.

    Returns the address to put in ``Output.recipient`` and the ephemeral
    public key R (store in ``Transaction.data`` as hex, or elsewhere).
    """
    A = _point_from_compressed(receiver_public_key_hex)
    r_sk = SigningKey.generate(curve=SECP256k1)
    r = r_sk.privkey.secret_multiplier
    R_point = r * _G
    shared_point = r * A
    shared_bytes = number_to_string(shared_point.x(), _ORDER)
    s = _hash_to_scalar(b"gigachain-stealth-v1", shared_bytes)
    X_point = s * _G + A
    X_vk = _point_to_verifying_key(X_point)
    address = _derive_address(X_vk)
    return StealthPayment(
        address=address,
        ephemeral_pub_hex=_point_to_compressed(R_point),
        one_time_pub_hex=_compress_public_key(X_vk),
    )


def scan_stealth_payment(
    receiver: Wallet,
    ephemeral_pub_hex: str,
    output_address: str,
) -> Optional[StealthScanHit]:
    """
    Receiver-side: test whether ``output_address`` was paid to this wallet
    using ephemeral public key R. If yes, return the one-time private key.
    """
    a = receiver._signing_key.privkey.secret_multiplier
    R = _point_from_compressed(ephemeral_pub_hex)
    shared_point = a * R
    shared_bytes = number_to_string(shared_point.x(), _ORDER)
    s = _hash_to_scalar(b"gigachain-stealth-v1", shared_bytes)
    x = (s + a) % _ORDER
    x_bytes = number_to_string(x, _ORDER)
    ot_sk = SigningKey.from_string(x_bytes, curve=SECP256k1)
    ot_addr = _derive_address(ot_sk.get_verifying_key())
    if ot_addr != output_address:
        return None
    return StealthScanHit(
        address=ot_addr,
        one_time_private_key_hex=x_bytes.hex(),
        ephemeral_pub_hex=ephemeral_pub_hex,
    )


def encode_ephemeral_in_data(ephemeral_pub_hex: str) -> str:
    """
    Pack ephemeral pubkey into Transaction.data hex.

    Format: ASCII prefix ``st1`` then compressed pubkey bytes (all as hex).
    """
    prefix = b"st1"
    return (prefix + bytes.fromhex(ephemeral_pub_hex)).hex()


def decode_ephemeral_from_data(data_hex: str) -> Optional[str]:
    """Inverse of encode_ephemeral_in_data. Returns compressed R hex or None."""
    if not data_hex:
        return None
    try:
        raw = bytes.fromhex(data_hex)
    except ValueError:
        return None
    if len(raw) < 3 + 33:
        return None
    if raw[:3] != b"st1":
        return None
    return raw[3:36].hex()
