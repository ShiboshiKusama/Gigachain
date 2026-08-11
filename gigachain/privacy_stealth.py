"""
Experimental stealth-address library (research / not consensus).

Versions
--------
**v1 (single-key)** — original prototype: one private key acts as both view and spend.

**v2 (dual-key)** — CryptoNote-style:
  - view key ``a`` / ``A = a·G``  (scan chain, cannot spend)
  - spend key ``b`` / ``B = b·G`` (combined with view to spend)
  - one-time output: ``P = H_s(r·A)·G + B``, ephemeral ``R = r·G``
  - receiver: ``s = H_s(a·R)``, one-time priv ``x = s + b``, check addr(P)

**Subaddresses** — deterministic spend points ``B_i = H_s("sub"||a||i)·G + B``
  so a receiver can hand out unlinkable receive addresses that still scan
  with the same view key.

On-chain, the output ``recipient`` is a normal Gigachain address of ``P``.
Ephemeral metadata lives in ``Transaction.data`` (prefixes ``st1`` / ``st2``).

See RESEARCH_PRIVACY.md and THREAT_MODEL.md.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from ecdsa import SECP256k1, SigningKey, VerifyingKey
from ecdsa.ellipticcurve import Point
from ecdsa.util import number_to_string, string_to_number

from .block import Block
from .wallet import (
    Wallet,
    _compress_public_key,
    _derive_address,
    _decompress_public_key,
)

_ORDER = SECP256k1.order
_CURVE = SECP256k1.curve
_G = SECP256k1.generator

_TAG_V1 = b"gigachain-stealth-v1"
_TAG_V2 = b"gigachain-stealth-v2"
_TAG_SUB = b"gigachain-subaddr-v1"


# ---------------------------------------------------------------------------
# Curve helpers
# ---------------------------------------------------------------------------

def _hash_to_scalar(*parts: bytes) -> int:
    h = hashlib.sha256(b"|".join(parts)).digest()
    return string_to_number(h) % _ORDER


def _point_to_compressed(point: Point) -> str:
    x = point.x()
    y = point.y()
    prefix = "02" if y % 2 == 0 else "03"
    return prefix + format(x, "064x")


def _point_from_compressed(pub_hex: str) -> Point:
    raw = bytes.fromhex(pub_hex)
    uncompressed = _decompress_public_key(raw)
    x = string_to_number(uncompressed[:32])
    y = string_to_number(uncompressed[32:])
    return Point(_CURVE, x, y, _ORDER)


def _point_to_verifying_key(point: Point) -> VerifyingKey:
    x_bytes = number_to_string(point.x(), _ORDER)
    y_bytes = number_to_string(point.y(), _ORDER)
    return VerifyingKey.from_string(x_bytes + y_bytes, curve=SECP256k1)


def _scalar_to_priv_hex(scalar: int) -> str:
    return number_to_string(scalar % _ORDER, _ORDER).hex()


def _priv_hex_to_scalar(priv_hex: str) -> int:
    return string_to_number(bytes.fromhex(priv_hex))


def _sk_from_scalar(scalar: int) -> SigningKey:
    return SigningKey.from_string(number_to_string(scalar % _ORDER, _ORDER), curve=SECP256k1)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class StealthKeys:
    """Dual-key stealth identity (view + spend)."""
    view_private_hex: str
    spend_private_hex: str

    @property
    def view_public_hex(self) -> str:
        a = _priv_hex_to_scalar(self.view_private_hex)
        return _point_to_compressed(a * _G)

    @property
    def spend_public_hex(self) -> str:
        b = _priv_hex_to_scalar(self.spend_private_hex)
        return _point_to_compressed(b * _G)

    def to_dict(self) -> dict:
        return {
            "view_private_hex": self.view_private_hex,
            "spend_private_hex": self.spend_private_hex,
            "view_public_hex": self.view_public_hex,
            "spend_public_hex": self.spend_public_hex,
        }

    @staticmethod
    def generate() -> "StealthKeys":
        view = SigningKey.generate(curve=SECP256k1)
        spend = SigningKey.generate(curve=SECP256k1)
        return StealthKeys(
            view_private_hex=view.to_string().hex(),
            spend_private_hex=spend.to_string().hex(),
        )

    @staticmethod
    def from_dict(d: dict) -> "StealthKeys":
        return StealthKeys(
            view_private_hex=d["view_private_hex"],
            spend_private_hex=d["spend_private_hex"],
        )


@dataclass
class StealthAddress:
    """
    Shareable dual-key receive address.

    ``index`` 0 is the main address (spend point = base B).
    ``index`` > 0 is a subaddress spend point derived from the view key.
    """
    view_public_hex: str
    spend_public_hex: str
    index: int = 0

    def encode(self) -> str:
        """Compact bech-like hex blob for copy/paste (not a blockchain address)."""
        # ga2 | index u32be | view_pub 33 | spend_pub 33
        raw = (
            b"ga2"
            + self.index.to_bytes(4, "big")
            + bytes.fromhex(self.view_public_hex)
            + bytes.fromhex(self.spend_public_hex)
        )
        return raw.hex()

    @staticmethod
    def decode(blob_hex: str) -> "StealthAddress":
        raw = bytes.fromhex(blob_hex.strip())
        if len(raw) != 3 + 4 + 33 + 33 or raw[:3] != b"ga2":
            raise ValueError("invalid stealth address encoding")
        index = int.from_bytes(raw[3:7], "big")
        view = raw[7:40].hex()
        spend = raw[40:73].hex()
        return StealthAddress(view_public_hex=view, spend_public_hex=spend, index=index)


@dataclass
class StealthPayment:
    """Result of creating a stealth payment output."""
    address: str              # on-chain recipient (one-time address)
    ephemeral_pub_hex: str    # R
    one_time_pub_hex: str     # P compressed
    version: int = 1          # 1 = single-key, 2 = dual-key
    subaddress_index: int = 0


@dataclass
class StealthScanHit:
    """Receiver recovered a payment addressed to them."""
    address: str
    one_time_private_key_hex: str
    ephemeral_pub_hex: str
    version: int = 1
    subaddress_index: int = 0
    tx_id: str = ""
    output_index: int = 0
    amount: int = 0
    block_height: int = 0


# ---------------------------------------------------------------------------
# Subaddresses
# ---------------------------------------------------------------------------

def main_stealth_address(keys: StealthKeys) -> StealthAddress:
    """Primary dual-key address (index 0)."""
    return StealthAddress(
        view_public_hex=keys.view_public_hex,
        spend_public_hex=keys.spend_public_hex,
        index=0,
    )


def derive_subaddress(keys: StealthKeys, index: int) -> StealthAddress:
    """
    Derive subaddress index ``i >= 0``.

    Spend point: ``B_i = H_s("sub" || a || i)·G + B``
    View public remains ``A`` so one view key scans all subaddresses.
    """
    if index < 0:
        raise ValueError("subaddress index must be >= 0")
    if index == 0:
        return main_stealth_address(keys)
    a = _priv_hex_to_scalar(keys.view_private_hex)
    B = _point_from_compressed(keys.spend_public_hex)
    h = _hash_to_scalar(_TAG_SUB, number_to_string(a, _ORDER), index.to_bytes(4, "big"))
    B_i = h * _G + B
    return StealthAddress(
        view_public_hex=keys.view_public_hex,
        spend_public_hex=_point_to_compressed(B_i),
        index=index,
    )


def subaddress_spend_scalar(keys: StealthKeys, index: int) -> int:
    """Private spend scalar for subaddress index (b_i = H_s(...) + b)."""
    b = _priv_hex_to_scalar(keys.spend_private_hex)
    if index == 0:
        return b
    a = _priv_hex_to_scalar(keys.view_private_hex)
    h = _hash_to_scalar(_TAG_SUB, number_to_string(a, _ORDER), index.to_bytes(4, "big"))
    return (h + b) % _ORDER


# ---------------------------------------------------------------------------
# v2 dual-key payment / scan
# ---------------------------------------------------------------------------

def create_stealth_payment_v2(address: StealthAddress) -> StealthPayment:
    """
    Sender-side dual-key payment to a stealth address (main or sub).
    """
    A = _point_from_compressed(address.view_public_hex)
    B = _point_from_compressed(address.spend_public_hex)
    r_sk = SigningKey.generate(curve=SECP256k1)
    r = r_sk.privkey.secret_multiplier
    R_point = r * _G
    shared = r * A
    s = _hash_to_scalar(_TAG_V2, number_to_string(shared.x(), _ORDER))
    P_point = s * _G + B
    P_vk = _point_to_verifying_key(P_point)
    return StealthPayment(
        address=_derive_address(P_vk),
        ephemeral_pub_hex=_point_to_compressed(R_point),
        one_time_pub_hex=_compress_public_key(P_vk),
        version=2,
        subaddress_index=address.index,
    )


def scan_stealth_payment_v2(
    keys: StealthKeys,
    ephemeral_pub_hex: str,
    output_address: str,
    max_subaddress_index: int = 16,
) -> Optional[StealthScanHit]:
    """
    Scan one output with the dual-key identity.

    Tries main address and subaddress indices ``0 .. max_subaddress_index``.
    """
    a = _priv_hex_to_scalar(keys.view_private_hex)
    R = _point_from_compressed(ephemeral_pub_hex)
    shared = a * R
    s = _hash_to_scalar(_TAG_V2, number_to_string(shared.x(), _ORDER))

    for index in range(0, max_subaddress_index + 1):
        b_i = subaddress_spend_scalar(keys, index)
        x = (s + b_i) % _ORDER
        ot_sk = _sk_from_scalar(x)
        if _derive_address(ot_sk.get_verifying_key()) == output_address:
            return StealthScanHit(
                address=output_address,
                one_time_private_key_hex=_scalar_to_priv_hex(x),
                ephemeral_pub_hex=ephemeral_pub_hex,
                version=2,
                subaddress_index=index,
            )
    return None


# ---------------------------------------------------------------------------
# v1 single-key (backward compatible)
# ---------------------------------------------------------------------------

def create_stealth_payment(receiver_public_key_hex: str) -> StealthPayment:
    """
    v1 sender-side: single-key one-time address for ``receiver_public_key_hex``.
    """
    A = _point_from_compressed(receiver_public_key_hex)
    r_sk = SigningKey.generate(curve=SECP256k1)
    r = r_sk.privkey.secret_multiplier
    R_point = r * _G
    shared_point = r * A
    s = _hash_to_scalar(_TAG_V1, number_to_string(shared_point.x(), _ORDER))
    X_point = s * _G + A
    X_vk = _point_to_verifying_key(X_point)
    return StealthPayment(
        address=_derive_address(X_vk),
        ephemeral_pub_hex=_point_to_compressed(R_point),
        one_time_pub_hex=_compress_public_key(X_vk),
        version=1,
        subaddress_index=0,
    )


def scan_stealth_payment(
    receiver: Wallet,
    ephemeral_pub_hex: str,
    output_address: str,
) -> Optional[StealthScanHit]:
    """v1 receiver-side scan with a normal Wallet private key."""
    a = receiver._signing_key.privkey.secret_multiplier
    R = _point_from_compressed(ephemeral_pub_hex)
    shared_point = a * R
    s = _hash_to_scalar(_TAG_V1, number_to_string(shared_point.x(), _ORDER))
    x = (s + a) % _ORDER
    ot_sk = _sk_from_scalar(x)
    ot_addr = _derive_address(ot_sk.get_verifying_key())
    if ot_addr != output_address:
        return None
    return StealthScanHit(
        address=ot_addr,
        one_time_private_key_hex=_scalar_to_priv_hex(x),
        ephemeral_pub_hex=ephemeral_pub_hex,
        version=1,
        subaddress_index=0,
    )


# ---------------------------------------------------------------------------
# Metadata in Transaction.data
# ---------------------------------------------------------------------------

def encode_ephemeral_in_data(ephemeral_pub_hex: str) -> str:
    """v1: ASCII ``st1`` + compressed R."""
    return (b"st1" + bytes.fromhex(ephemeral_pub_hex)).hex()


def encode_stealth_meta_v2(ephemeral_pub_hex: str, subaddress_index: int = 0) -> str:
    """v2: ASCII ``st2`` + u32 index + compressed R."""
    raw = (
        b"st2"
        + int(subaddress_index).to_bytes(4, "big")
        + bytes.fromhex(ephemeral_pub_hex)
    )
    return raw.hex()


def decode_ephemeral_from_data(data_hex: str) -> Optional[str]:
    """Decode R from st1 or st2 payload. Returns compressed R hex or None."""
    meta = decode_stealth_meta(data_hex)
    return meta[0] if meta else None


def decode_stealth_meta(data_hex: str) -> Optional[Tuple[str, int, int]]:
    """
    Parse stealth metadata from tx.data.

    Returns (ephemeral_pub_hex, subaddress_index, version) or None.
    """
    if not data_hex:
        return None
    try:
        raw = bytes.fromhex(data_hex)
    except ValueError:
        return None
    if len(raw) >= 3 + 33 and raw[:3] == b"st1":
        return raw[3:36].hex(), 0, 1
    if len(raw) >= 3 + 4 + 33 and raw[:3] == b"st2":
        index = int.from_bytes(raw[3:7], "big")
        return raw[7:40].hex(), index, 2
    return None


# ---------------------------------------------------------------------------
# Chain scanner
# ---------------------------------------------------------------------------

def scan_chain(
    chain: Sequence[Block],
    *,
    keys: Optional[StealthKeys] = None,
    v1_wallet: Optional[Wallet] = None,
    max_subaddress_index: int = 16,
) -> List[StealthScanHit]:
    """
    Scan a chain for stealth outputs owned by ``keys`` (v2) and/or ``v1_wallet``.

    Returns hits enriched with tx_id, output index, amount, and height.
    """
    hits: List[StealthScanHit] = []
    for block in chain:
        for tx in block.transactions:
            meta = decode_stealth_meta(tx.data)
            if not meta:
                continue
            eph, _hint_index, version = meta
            for out_idx, out in enumerate(tx.outputs):
                hit: Optional[StealthScanHit] = None
                if version == 2 and keys is not None:
                    hit = scan_stealth_payment_v2(
                        keys, eph, out.recipient,
                        max_subaddress_index=max_subaddress_index,
                    )
                elif version == 1 and v1_wallet is not None:
                    hit = scan_stealth_payment(v1_wallet, eph, out.recipient)
                if hit:
                    hit.tx_id = tx.tx_id
                    hit.output_index = out_idx
                    hit.amount = out.amount
                    hit.block_height = block.index
                    hits.append(hit)
    return hits
