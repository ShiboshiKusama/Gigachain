"""
Node — peer-to-peer networking

Transport
---------
Each connection carries exactly one message, then closes.
Message framing: 4-byte big-endian length prefix + UTF-8 JSON payload.
Payload size is capped at MAX_MESSAGE_SIZE.

Message types
-------------
  GET_CHAIN                      — request the full chain (legacy / reorg)
  CHAIN            {blocks:[..]} — full chain response
  GET_HEADERS                    — request compact headers
  HEADERS          {headers:[..]}— [{index, hash, previous_hash, timestamp}, ...]
  GET_BLOCKS       {from_index:N}— request blocks from height N to tip
  BLOCKS           {blocks:[..]} — block list response
  GET_PEERS                      — request known peer addresses
  PEERS            {peers:[..]}  — [{host, port}, ...] (capped)
  NEW_BLOCK        {block, sender}
  NEW_TRANSACTION  {tx}
  PING             {nonce}
  PONG             {nonce}

Sync strategy
-------------
1. GET_HEADERS — tip / extension check
2. If peer tip extends ours — GET_BLOCKS from local height (incremental)
3. Otherwise full GET_CHAIN + replace if more cumulative work
4. Genesis mismatch — reject

Peer management
---------------
Nodes keep a peer list (capped at MAX_PEERS). Seeds and discovered peers can be
loaded from disk. Background loop: ping, light sync, and GET_PEERS exchange.
Broadcast methods default to the registered peer list.

Rate limiting
-------------
Inbound messages are limited per remote IP (RATE_LIMIT_MAX / RATE_LIMIT_WINDOW).
"""

import logging
import json
import socket
import threading
import time
import uuid
from typing import Optional, List, Tuple, Dict, Callable

from .block import (
    Block, Transaction, new_genesis, MAX_MESSAGE_SIZE,
    RATE_LIMIT_MAX, RATE_LIMIT_WINDOW, PEER_PING_INTERVAL, CONNECT_TIMEOUT,
    MAX_PEERS, MAX_PEERS_EXCHANGE,
)
from .chain import add_block, validate_chain, get_utxo_set
from .difficulty import is_better_chain, chain_work
from .mempool import Mempool
from .rate_limit import RateLimiter
from .serialization import block_to_dict, block_from_dict, tx_to_dict, tx_from_dict

logger = logging.getLogger("gigachain.node")

PeerAddr = Tuple[str, int]


# ---------------------------------------------------------------------------
# Message framing
# ---------------------------------------------------------------------------

def _send_msg(sock: socket.socket, data: dict) -> None:
    payload = json.dumps(data).encode("utf-8")
    if len(payload) > MAX_MESSAGE_SIZE:
        raise ValueError(
            f"message payload {len(payload)} bytes exceeds MAX_MESSAGE_SIZE "
            f"({MAX_MESSAGE_SIZE})"
        )
    sock.sendall(len(payload).to_bytes(4, "big") + payload)


def _recv_msg(sock: socket.socket) -> dict:
    raw_len = _recv_exact(sock, 4)
    length = int.from_bytes(raw_len, "big")
    if length > MAX_MESSAGE_SIZE:
        raise ValueError(
            f"peer announced message length {length} exceeds MAX_MESSAGE_SIZE "
            f"({MAX_MESSAGE_SIZE})"
        )
    if length == 0:
        raise ValueError("empty message payload")
    payload = _recv_exact(sock, length)
    return json.loads(payload.decode("utf-8"))


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("connection closed before all bytes received")
        buf += chunk
    return buf


def _request(host: str, port: int, msg: dict, timeout: float = CONNECT_TIMEOUT) -> Optional[dict]:
    """Send one message, read one response, close. Returns None on failure."""
    try:
        conn = socket.create_connection((host, port), timeout=timeout)
        try:
            _send_msg(conn, msg)
            return _recv_msg(conn)
        finally:
            conn.close()
    except Exception as e:
        logger.debug("request to %s:%s failed: %s", host, port, e)
        return None


def _fire_and_forget(host: str, port: int, msg: dict, timeout: float = CONNECT_TIMEOUT) -> bool:
    """Send one message (no response expected). Returns True if send succeeded."""
    try:
        conn = socket.create_connection((host, port), timeout=timeout)
        try:
            _send_msg(conn, msg)
            return True
        finally:
            conn.close()
    except Exception as e:
        logger.debug("send to %s:%s failed: %s", host, port, e)
        return False


def _header_dict(block: Block) -> dict:
    return {
        "index": block.index,
        "hash": block.hash,
        "previous_hash": block.previous_hash,
        "timestamp": block.timestamp,
    }


# ---------------------------------------------------------------------------
# Node
# ---------------------------------------------------------------------------

class Node:
    """
    A single Gigachain node with peer list, light sync, and rate limiting.
    """

    def __init__(
        self,
        host: str,
        port: int,
        chain: Optional[List[Block]] = None,
        peers: Optional[List[PeerAddr]] = None,
        enable_peer_loop: bool = True,
        rate_limit_max: int = RATE_LIMIT_MAX,
        rate_limit_window: float = RATE_LIMIT_WINDOW,
        peer_ping_interval: float = PEER_PING_INTERVAL,
        max_peers: int = MAX_PEERS,
        on_peers_changed: Optional[Callable[[List[PeerAddr]], None]] = None,
    ):
        self.host = host
        self.port = port
        self.chain: list[Block] = chain if chain is not None else [new_genesis(host)]
        self.mempool: Mempool = Mempool()
        self._lock = threading.Lock()
        self._server_sock: Optional[socket.socket] = None
        self._running = False

        # Peer book: (host, port) -> last successful contact (monotonic) or 0
        self._peers: Dict[PeerAddr, float] = {}
        self._peers_lock = threading.Lock()
        self._max_peers = max(1, max_peers)
        self._on_peers_changed = on_peers_changed
        if peers:
            for p in peers:
                self.add_peer(p[0], p[1])

        self._rate_limiter = RateLimiter(rate_limit_max, rate_limit_window)
        self._peer_ping_interval = peer_ping_interval
        self._enable_peer_loop = enable_peer_loop
        self._peer_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    # ------------------------------------------------------------------
    # Peer book
    # ------------------------------------------------------------------

    def add_peer(self, host: str, port: int) -> bool:
        """
        Register a peer (no-op if self or invalid).

        Returns True if the peer was newly added.
        """
        if not host or not (1 <= int(port) <= 65535):
            return False
        port = int(port)
        if host == self.host and port == self.port:
            return False
        added = False
        with self._peers_lock:
            key = (host, port)
            if key in self._peers:
                return False
            if len(self._peers) >= self._max_peers:
                logger.debug("peer book full, rejecting %s:%s", host, port)
                return False
            self._peers[key] = 0.0
            added = True
        if added:
            logger.info("peer added %s:%s", host, port)
            self._notify_peers_changed()
        return added

    def remove_peer(self, host: str, port: int) -> None:
        with self._peers_lock:
            removed = self._peers.pop((host, port), None) is not None
        if removed:
            self._notify_peers_changed()

    def list_peers(self) -> List[PeerAddr]:
        with self._peers_lock:
            return list(self._peers.keys())

    def peer_count(self) -> int:
        with self._peers_lock:
            return len(self._peers)

    def _notify_peers_changed(self) -> None:
        cb = self._on_peers_changed
        if cb:
            try:
                cb(self.list_peers())
            except Exception as e:
                logger.debug("on_peers_changed failed: %s", e)

    def _mark_peer_ok(self, host: str, port: int) -> None:
        with self._peers_lock:
            if (host, port) in self._peers:
                self._peers[(host, port)] = time.monotonic()

    def _peer_targets(self, peers: Optional[List[PeerAddr]]) -> List[PeerAddr]:
        if peers is not None:
            return list(peers)
        return self.list_peers()

    def _peers_payload(self) -> list:
        """Serialize peer book for PEERS messages (excludes self, capped)."""
        peers = self.list_peers()[:MAX_PEERS_EXCHANGE]
        return [{"host": h, "port": p} for h, p in peers]

    def ingest_peer_list(self, peers: list) -> int:
        """
        Add peers from a PEERS payload. Returns number newly added.
        """
        added = 0
        for item in peers:
            try:
                host = str(item["host"])
                port = int(item["port"])
            except (KeyError, TypeError, ValueError):
                continue
            if self.add_peer(host, port):
                added += 1
        return added

    # ------------------------------------------------------------------
    # Server lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the TCP listener and optional peer keepalive loop."""
        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(16)
        self._running = True
        self._stop_event.clear()
        t = threading.Thread(target=self._accept_loop, daemon=True, name="gigachain-accept")
        t.start()
        if self._enable_peer_loop:
            self._peer_thread = threading.Thread(
                target=self._peer_loop, daemon=True, name="gigachain-peers"
            )
            self._peer_thread.start()
        logger.info("node listening on %s:%s", self.host, self.port)

    def stop(self) -> None:
        """Stop the TCP listener and peer loop."""
        self._running = False
        self._stop_event.set()
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
        logger.info("node stopped %s:%s", self.host, self.port)

    def _accept_loop(self) -> None:
        while self._running:
            try:
                conn, addr = self._server_sock.accept()
                t = threading.Thread(
                    target=self._handle_conn,
                    args=(conn, addr),
                    daemon=True,
                )
                t.start()
            except OSError:
                break

    def _peer_loop(self) -> None:
        """Periodically ping peers, exchange peer lists, and light-sync."""
        while not self._stop_event.wait(self._peer_ping_interval):
            if not self._running:
                break
            for host, port in self.list_peers():
                if self.ping(host, port):
                    try:
                        self.exchange_peers(host, port)
                    except Exception as e:
                        logger.debug("peer exchange %s:%s failed: %s", host, port, e)
                    try:
                        self.sync_from(host, port)
                    except Exception as e:
                        logger.warning("background sync %s:%s failed: %s", host, port, e)

    def _handle_conn(self, conn: socket.socket, addr: tuple) -> None:
        peer_ip = addr[0] if addr else "unknown"
        try:
            if not self._rate_limiter.allow(peer_ip):
                logger.warning("rate limit exceeded for %s", peer_ip)
                return

            msg = _recv_msg(conn)
            msg_type = msg.get("type")
            logger.debug("inbound %s from %s", msg_type, peer_ip)

            if msg_type == "GET_CHAIN":
                with self._lock:
                    chain_data = [block_to_dict(b) for b in self.chain]
                _send_msg(conn, {"type": "CHAIN", "blocks": chain_data})

            elif msg_type == "GET_HEADERS":
                with self._lock:
                    headers = [_header_dict(b) for b in self.chain]
                _send_msg(conn, {"type": "HEADERS", "headers": headers})

            elif msg_type == "GET_BLOCKS":
                from_index = int(msg.get("from_index", 0))
                if from_index < 0:
                    from_index = 0
                with self._lock:
                    blocks = [block_to_dict(b) for b in self.chain[from_index:]]
                _send_msg(conn, {"type": "BLOCKS", "blocks": blocks})

            elif msg_type == "PING":
                _send_msg(conn, {"type": "PONG", "nonce": msg.get("nonce")})

            elif msg_type == "GET_PEERS":
                _send_msg(conn, {"type": "PEERS", "peers": self._peers_payload()})

            elif msg_type == "NEW_BLOCK":
                block = block_from_dict(msg["block"])
                peer_addr = msg.get("sender")
                self._handle_new_block(block, peer_addr)

            elif msg_type == "NEW_TRANSACTION":
                tx = tx_from_dict(msg["tx"])
                chain = self.get_chain()
                utxo_set = get_utxo_set(chain)
                spend_height = chain[-1].index + 1
                ok, err = self.mempool.add(tx, utxo_set, spend_height=spend_height)
                if not ok:
                    logger.debug("rejected tx from %s: %s", peer_ip, err)

            else:
                logger.debug("unknown message type %r from %s", msg_type, peer_ip)

        except Exception as e:
            logger.warning("connection error from %s: %s", peer_ip, e)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    # ------------------------------------------------------------------
    # Block handling
    # ------------------------------------------------------------------

    def append_block(self, block: Block) -> Tuple[bool, Optional[str]]:
        """
        Thread-safe validate-and-append for a locally mined or verified block.

        On success, removes confirmed transactions from the mempool.
        Returns (True, None) or (False, error_reason).
        """
        with self._lock:
            try:
                add_block(self.chain, block)
            except ValueError as e:
                return False, str(e)
        self._clean_mempool_after_block(block)
        return True, None

    def _handle_new_block(self, block: Block, sender: Optional[str]) -> None:
        """
        Handle a broadcast NEW_BLOCK message.

        If the block connects cleanly to the current tip, append it.
        Otherwise trigger sync from the sender (may use headers + incremental).
        """
        with self._lock:
            tip = self.chain[-1]
            connects = (
                block.index == tip.index + 1
                and block.previous_hash == tip.hash
            )

        if connects:
            ok, err = self.append_block(block)
            if ok:
                logger.info("accepted block %s from network", block.index)
            else:
                logger.debug("rejected connecting block %s: %s", block.index, err)
        elif sender:
            try:
                host, port_s = sender.rsplit(":", 1)
                port = int(port_s)
                self.add_peer(host, port)
                if self.sync_from(host, port):
                    logger.info("synced from %s after non-connecting block", sender)
            except Exception as e:
                logger.warning("sync after NEW_BLOCK from %s failed: %s", sender, e)

    def _clean_mempool_after_block(self, block: Block) -> None:
        tx_ids = [tx.tx_id for tx in block.transactions]
        self.mempool.remove(tx_ids)

    # ------------------------------------------------------------------
    # Keepalive
    # ------------------------------------------------------------------

    def ping(self, host: str, port: int) -> bool:
        """Send PING; return True if PONG received with matching nonce."""
        nonce = uuid.uuid4().hex
        resp = _request(host, port, {"type": "PING", "nonce": nonce})
        if resp and resp.get("type") == "PONG" and resp.get("nonce") == nonce:
            self.add_peer(host, port)  # ensure book entry
            self._mark_peer_ok(host, port)
            return True
        return False

    def exchange_peers(self, host: str, port: int) -> int:
        """
        Request peer list from a remote node and ingest it.

        Returns number of newly added peers.
        """
        resp = _request(host, port, {"type": "GET_PEERS"})
        if not resp or resp.get("type") != "PEERS":
            return 0
        peers = resp.get("peers") or []
        if not isinstance(peers, list):
            return 0
        # Always remember the peer we talked to
        self.add_peer(host, port)
        self._mark_peer_ok(host, port)
        n = self.ingest_peer_list(peers)
        if n:
            logger.info("learned %s peer(s) from %s:%s", n, host, port)
        return n

    def bootstrap(self, seeds: Optional[List[PeerAddr]] = None) -> int:
        """
        Contact seed/known peers: ping, exchange peer lists, attempt sync.

        Returns number of peers successfully contacted.
        """
        contacted = 0
        if seeds:
            for h, p in seeds:
                self.add_peer(h, p)
        for host, port in list(self.list_peers()):
            if self.ping(host, port):
                contacted += 1
                self.exchange_peers(host, port)
                try:
                    self.sync_from(host, port)
                except Exception as e:
                    logger.debug("bootstrap sync %s:%s: %s", host, port, e)
        return contacted

    # ------------------------------------------------------------------
    # Sync
    # ------------------------------------------------------------------

    def get_headers_from(self, host: str, port: int) -> Optional[List[dict]]:
        """Fetch compact headers from a peer. None on failure."""
        resp = _request(host, port, {"type": "GET_HEADERS"})
        if not resp or resp.get("type") != "HEADERS":
            return None
        headers = resp.get("headers")
        if not isinstance(headers, list):
            return None
        self._mark_peer_ok(host, port)
        return headers

    def sync_from(self, host: str, port: int) -> bool:
        """
        Sync from a peer using headers first, then incremental blocks when
        possible; fall back to full chain for reorgs / more-work peers.

        Returns True if the local chain was extended or replaced.
        """
        headers = self.get_headers_from(host, port)
        if headers is None:
            # Fall back to full chain pull
            return self._sync_full_chain(host, port)

        if not headers:
            return False

        local = self.get_chain()
        # Genesis must match
        if headers[0].get("hash") != local[0].hash:
            logger.warning("peer %s:%s has different genesis — rejecting", host, port)
            return False

        peer_len = len(headers)
        local_len = len(local)

        # Check whether our tip is on the peer's chain (peer extends us)
        our_tip_on_peer = (
            local_len <= peer_len
            and headers[local_len - 1].get("hash") == local[-1].hash
        )

        if our_tip_on_peer and peer_len > local_len:
            return self._sync_incremental(host, port, from_index=local_len)

        if peer_len == local_len and headers[-1].get("hash") == local[-1].hash:
            return False  # same tip

        # Diverged, or peer shorter/equal length but may have more work —
        # pull full chain and compare cumulative work.
        logger.info(
            "chain compare with %s:%s (local_len=%s peer_len=%s) — full sync",
            host, port, local_len, peer_len,
        )
        return self._sync_full_chain(host, port)

    def _sync_incremental(self, host: str, port: int, from_index: int) -> bool:
        resp = _request(host, port, {"type": "GET_BLOCKS", "from_index": from_index})
        if not resp or resp.get("type") != "BLOCKS":
            return False
        try:
            new_blocks = [block_from_dict(b) for b in resp["blocks"]]
        except Exception as e:
            logger.warning("bad BLOCKS payload from %s:%s: %s", host, port, e)
            return False

        if not new_blocks:
            return False

        applied = 0
        for block in new_blocks:
            ok, err = self.append_block(block)
            if not ok:
                logger.warning(
                    "incremental sync stopped at block %s: %s",
                    getattr(block, "index", "?"), err,
                )
                break
            applied += 1

        if applied:
            self._mark_peer_ok(host, port)
            logger.info("incremental sync +%s blocks from %s:%s", applied, host, port)
        return applied > 0

    def _sync_full_chain(self, host: str, port: int) -> bool:
        """Full-chain pull; replace local if peer is valid and has more work."""
        resp = _request(host, port, {"type": "GET_CHAIN"})
        if not resp or resp.get("type") != "CHAIN":
            return False

        try:
            peer_chain = [block_from_dict(b) for b in resp["blocks"]]
        except Exception as e:
            logger.warning("bad CHAIN payload from %s:%s: %s", host, port, e)
            return False

        ok, err = validate_chain(peer_chain)
        if not ok:
            logger.warning("invalid peer chain from %s:%s: %s", host, port, err)
            return False

        replaced = False
        with self._lock:
            if is_better_chain(peer_chain, self.chain):
                self.chain = peer_chain
                replaced = True

        if replaced:
            chain = self.get_chain()
            new_utxo_set = get_utxo_set(chain)
            spend_height = chain[-1].index + 1
            self.mempool.revalidate(new_utxo_set, spend_height=spend_height)
            self._mark_peer_ok(host, port)
            logger.info(
                "replaced chain with peer %s:%s (len=%s work=%s)",
                host, port, len(peer_chain), chain_work(peer_chain),
            )

        return replaced

    # ------------------------------------------------------------------
    # Outbound: broadcast
    # ------------------------------------------------------------------

    def broadcast_block(
        self,
        block: Block,
        peers: Optional[List[PeerAddr]] = None,
    ) -> None:
        """Send NEW_BLOCK to each peer (registered list if peers is None)."""
        block_data = block_to_dict(block)
        sender_addr = f"{self.host}:{self.port}"
        msg = {
            "type": "NEW_BLOCK",
            "block": block_data,
            "sender": sender_addr,
        }
        for host, port in self._peer_targets(peers):
            if _fire_and_forget(host, port, msg):
                self._mark_peer_ok(host, port)

    def broadcast_transaction(
        self,
        tx: Transaction,
        peers: Optional[List[PeerAddr]] = None,
    ) -> None:
        """Send NEW_TRANSACTION to each peer."""
        msg = {"type": "NEW_TRANSACTION", "tx": tx_to_dict(tx)}
        for host, port in self._peer_targets(peers):
            if _fire_and_forget(host, port, msg):
                self._mark_peer_ok(host, port)

    # ------------------------------------------------------------------
    # Mempool interface
    # ------------------------------------------------------------------

    def add_transaction(self, tx: Transaction) -> Tuple[bool, Optional[str]]:
        chain = self.get_chain()
        utxo_set = get_utxo_set(chain)
        spend_height = chain[-1].index + 1
        return self.mempool.add(tx, utxo_set, spend_height=spend_height)

    # ------------------------------------------------------------------
    # Chain accessors (thread-safe)
    # ------------------------------------------------------------------

    def chain_length(self) -> int:
        with self._lock:
            return len(self.chain)

    def get_chain(self) -> list[Block]:
        with self._lock:
            return list(self.chain)

    def tip(self) -> Block:
        with self._lock:
            return self.chain[-1]
