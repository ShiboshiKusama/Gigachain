"""
Peer book helpers: parse addresses, load/save seed and discovered peers.

Files under a data directory (optional)::

    seeds.txt   — bootstrap seeds (one host:port per line, # comments)
    peers.json  — discovered/live peers persisted by the node

Neither file is required; CLI ``--peers`` still works alone.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Set, Tuple

PeerAddr = Tuple[str, int]

SEEDS_FILENAME = "seeds.txt"
PEERS_FILENAME = "peers.json"

_ADDR_RE = re.compile(
    r"^(?P<host>"
    r"(?:\d{1,3}(?:\.\d{1,3}){3})"          # IPv4
    r"|(?:\[[0-9a-fA-F:.]+\])"              # [IPv6]
    r"|(?:[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?)"  # hostname
    r"):(?P<port>\d{1,5})$"
)


def parse_peer_addr(s: str) -> PeerAddr:
    """
    Parse ``host:port`` (IPv4, hostname, or [IPv6]:port).

    Raises ValueError on bad input.
    """
    s = s.strip()
    if not s:
        raise ValueError("empty peer address")
    m = _ADDR_RE.match(s)
    if not m:
        # Fallback: rsplit once for simple host:port
        if s.count(":") != 1:
            raise ValueError(f"invalid peer address: {s!r}")
        host, port_s = s.rsplit(":", 1)
        port = int(port_s)
    else:
        host = m.group("host")
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]
        port = int(m.group("port"))
    if not (1 <= port <= 65535):
        raise ValueError(f"invalid peer port: {port}")
    return host, port


def format_peer_addr(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def parse_peer_list(strings: Sequence[str]) -> List[PeerAddr]:
    out: List[PeerAddr] = []
    seen: Set[PeerAddr] = set()
    for s in strings:
        s = s.strip()
        if not s or s.startswith("#"):
            continue
        addr = parse_peer_addr(s)
        if addr not in seen:
            seen.add(addr)
            out.append(addr)
    return out


def load_seeds_file(path: str) -> List[PeerAddr]:
    """Load seeds.txt-style file. Missing file → empty list."""
    p = Path(path).expanduser()
    if not p.is_file():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()
    return parse_peer_list(lines)


def load_seeds_from_data_dir(data_dir: str) -> List[PeerAddr]:
    return load_seeds_file(str(Path(data_dir).expanduser() / SEEDS_FILENAME))


def peers_path(data_dir: str) -> Path:
    return Path(data_dir).expanduser().resolve() / PEERS_FILENAME


def save_peers(peers: Iterable[PeerAddr], data_dir: str) -> Path:
    """Persist peer book as JSON list of {host, port}."""
    path = peers_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "peers": [{"host": h, "port": p} for h, p in peers],
    }
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path


def load_peers(data_dir: str) -> List[PeerAddr]:
    """Load peers.json. Missing/corrupt → empty list (does not raise)."""
    path = peers_path(data_dir)
    if not path.is_file():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        raw = payload.get("peers", [])
        out: List[PeerAddr] = []
        seen: Set[PeerAddr] = set()
        for item in raw:
            host = str(item["host"])
            port = int(item["port"])
            if not (1 <= port <= 65535):
                continue
            addr = (host, port)
            if addr not in seen:
                seen.add(addr)
                out.append(addr)
        return out
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return []


def merge_peer_lists(*lists: Sequence[PeerAddr]) -> List[PeerAddr]:
    """Stable dedupe merge preserving first-seen order."""
    out: List[PeerAddr] = []
    seen: Set[PeerAddr] = set()
    for lst in lists:
        for addr in lst:
            if addr not in seen:
                seen.add(addr)
                out.append(addr)
    return out
