"""
Disk persistence for chain and wallet (prototype-grade).

Layout under a data directory (default ``./gigachain-data``)::

    chain.json    — ordered list of blocks (JSON via serialization helpers)
    wallet.json   — plaintext (v1) or password-encrypted (v2) private key

Chain load re-validates with ``validate_chain`` before accepting data.
"""

import json
import os
from pathlib import Path
from typing import List, Optional, Tuple

from .block import Block
from .chain import validate_chain
from .crypto_util import encrypt_private_key_hex, decrypt_private_key_hex
from .serialization import block_to_dict, block_from_dict
from .wallet import Wallet

CHAIN_FILENAME = "chain.json"
WALLET_FILENAME = "wallet.json"


def ensure_data_dir(data_dir: str) -> Path:
    path = Path(data_dir).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def chain_path(data_dir: str) -> Path:
    return ensure_data_dir(data_dir) / CHAIN_FILENAME


def wallet_path(data_dir: str) -> Path:
    return ensure_data_dir(data_dir) / WALLET_FILENAME


# ---------------------------------------------------------------------------
# Chain
# ---------------------------------------------------------------------------

def save_chain(chain: List[Block], data_dir: str) -> Path:
    """Atomically write the full chain to disk. Returns the file path."""
    path = chain_path(data_dir)
    payload = {
        "version": 1,
        "blocks": [block_to_dict(b) for b in chain],
    }
    _atomic_write_json(path, payload)
    return path


def load_chain(data_dir: str) -> Optional[List[Block]]:
    """
    Load and fully validate a chain from disk.

    Returns None if the file does not exist.
    Raises ValueError if the file is corrupt or fails validation.
    """
    path = chain_path(data_dir)
    if not path.exists():
        return None

    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict) or "blocks" not in payload:
        raise ValueError(f"invalid chain file format: {path}")

    blocks = [block_from_dict(b) for b in payload["blocks"]]
    if not blocks:
        raise ValueError(f"chain file is empty: {path}")

    ok, err = validate_chain(blocks)
    if not ok:
        raise ValueError(f"chain file failed validation: {err}")

    return blocks


# ---------------------------------------------------------------------------
# Wallet
# ---------------------------------------------------------------------------

def wallet_is_encrypted(data_dir: str) -> bool:
    """Return True if wallet.json exists and is version-2 encrypted."""
    path = wallet_path(data_dir)
    if not path.exists():
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        return int(payload.get("version", 1)) >= 2 and "ciphertext" in payload
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return False


def save_wallet(
    wallet: Wallet,
    data_dir: str,
    password: Optional[str] = None,
) -> Path:
    """
    Persist wallet private key.

    If ``password`` is set, store an encrypted version-2 file.
    Otherwise store plaintext version-1 (local demo only).
    """
    path = wallet_path(data_dir)
    if password:
        enc = encrypt_private_key_hex(wallet.private_key_hex(), password)
        payload = {
            "version": 2,
            "address": wallet.address,
            **enc,
        }
    else:
        payload = {
            "version": 1,
            "private_key_hex": wallet.private_key_hex(),
            "address": wallet.address,
        }
    _atomic_write_json(path, payload)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def load_wallet(
    data_dir: str,
    password: Optional[str] = None,
) -> Optional[Wallet]:
    """
    Load a wallet from disk.

    Returns None if the file does not exist.
    Encrypted (v2) wallets require ``password``.
    """
    path = wallet_path(data_dir)
    if not path.exists():
        return None

    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict):
        raise ValueError(f"invalid wallet file format: {path}")

    version = int(payload.get("version", 1))
    if version >= 2 and "ciphertext" in payload:
        priv_hex = decrypt_private_key_hex(payload, password or "")
    elif "private_key_hex" in payload:
        if password:
            # Allow loading plaintext with a password (ignored) for CLI convenience
            pass
        priv_hex = payload["private_key_hex"]
    else:
        raise ValueError(f"invalid wallet file format: {path}")

    wallet = Wallet.from_private_key_hex(priv_hex)
    stored_addr = payload.get("address")
    if stored_addr and stored_addr != wallet.address:
        raise ValueError(
            f"wallet address mismatch: file has {stored_addr}, "
            f"key derives {wallet.address}"
        )
    return wallet


def load_or_create_wallet(
    data_dir: str,
    password: Optional[str] = None,
) -> Tuple[Wallet, bool]:
    """
    Load wallet if present, otherwise generate and save a new one.

    When creating a new wallet, ``password`` (if set) encrypts the file.
    When loading an encrypted wallet, ``password`` is required.

    Returns (wallet, created) where created is True if a new wallet was made.
    """
    path = wallet_path(data_dir)
    if path.exists():
        return load_wallet(data_dir, password=password), False
    wallet = Wallet.generate()
    save_wallet(wallet, data_dir, password=password)
    return wallet, True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _atomic_write_json(path: Path, payload: dict) -> None:
    """Write JSON via a temp file + replace to avoid partial writes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
