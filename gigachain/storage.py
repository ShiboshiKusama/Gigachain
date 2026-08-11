"""
Disk persistence for chain and wallet (prototype-grade).

Layout under a data directory (default ``./gigachain-data``)::

    chain.json    — ordered list of blocks (JSON via serialization helpers)
    wallet.json   — {"private_key_hex": "...", "address": "..."}

Wallet files are **unencrypted**. Suitable for local demos only.
Chain load re-validates with ``validate_chain`` before accepting data.
"""

import json
import os
from pathlib import Path
from typing import List, Optional, Tuple

from .block import Block
from .chain import validate_chain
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

def save_wallet(wallet: Wallet, data_dir: str) -> Path:
    """
    Persist wallet private key (unencrypted). Returns the file path.

    WARNING: anyone with this file can spend the wallet's funds.
    """
    path = wallet_path(data_dir)
    payload = {
        "version": 1,
        "private_key_hex": wallet.private_key_hex(),
        "address": wallet.address,
    }
    _atomic_write_json(path, payload)
    # Restrict permissions on POSIX (best-effort)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def load_wallet(data_dir: str) -> Optional[Wallet]:
    """
    Load a wallet from disk.

    Returns None if the file does not exist.
    Raises ValueError if the file is corrupt or the address mismatches the key.
    """
    path = wallet_path(data_dir)
    if not path.exists():
        return None

    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict) or "private_key_hex" not in payload:
        raise ValueError(f"invalid wallet file format: {path}")

    wallet = Wallet.from_private_key_hex(payload["private_key_hex"])
    stored_addr = payload.get("address")
    if stored_addr and stored_addr != wallet.address:
        raise ValueError(
            f"wallet address mismatch: file has {stored_addr}, "
            f"key derives {wallet.address}"
        )
    return wallet


def load_or_create_wallet(data_dir: str) -> Tuple[Wallet, bool]:
    """
    Load wallet if present, otherwise generate and save a new one.

    Returns (wallet, created) where created is True if a new wallet was made.
    """
    existing = load_wallet(data_dir)
    if existing is not None:
        return existing, False
    wallet = Wallet.generate()
    save_wallet(wallet, data_dir)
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
