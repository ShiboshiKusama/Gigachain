"""
Milestone 3 network tests: headers sync, ping, peers, rate limiting.
"""

import socket
import struct
import time
import threading

import pytest

from gigachain import (
    Node, new_genesis, mine_block, add_block, validate_chain,
    RateLimiter, RATE_LIMIT_MAX,
)
from gigachain.block import Block, make_coinbase
from gigachain.node import _send_msg, _recv_msg, _request


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def start_node(chain=None, **kwargs) -> Node:
    port = free_port()
    kwargs.setdefault("enable_peer_loop", False)
    node = Node("127.0.0.1", port, chain=chain, **kwargs)
    node.start()
    time.sleep(0.05)
    return node


def mine_n(chain, n, miner="miner"):
    for _ in range(n):
        b = mine_block(chain[-1], [], miner)
        add_block(chain, b)


# ---------------------------------------------------------------------------
# Rate limiter unit tests
# ---------------------------------------------------------------------------

class TestRateLimiter:
    def test_allows_under_limit(self):
        rl = RateLimiter(max_events=5, window_seconds=10.0)
        for _ in range(5):
            assert rl.allow("ip") is True
        assert rl.allow("ip") is False

    def test_keys_are_independent(self):
        rl = RateLimiter(max_events=1, window_seconds=10.0)
        assert rl.allow("a") is True
        assert rl.allow("b") is True
        assert rl.allow("a") is False

    def test_window_expiry(self):
        rl = RateLimiter(max_events=1, window_seconds=0.05)
        assert rl.allow("ip") is True
        assert rl.allow("ip") is False
        time.sleep(0.06)
        assert rl.allow("ip") is True


# ---------------------------------------------------------------------------
# PING / PONG
# ---------------------------------------------------------------------------

class TestPing:
    def test_ping_pong(self):
        node = start_node()
        try:
            assert node.ping(node.host, node.port) is True
        finally:
            node.stop()

    def test_ping_unreachable(self):
        node = start_node()
        try:
            assert node.ping("127.0.0.1", 1) is False
        finally:
            node.stop()


# ---------------------------------------------------------------------------
# Peer book
# ---------------------------------------------------------------------------

class TestPeers:
    def test_add_list_remove(self):
        node = start_node()
        try:
            node.add_peer("127.0.0.1", 9999)
            assert ("127.0.0.1", 9999) in node.list_peers()
            node.remove_peer("127.0.0.1", 9999)
            assert ("127.0.0.1", 9999) not in node.list_peers()
        finally:
            node.stop()

    def test_does_not_add_self(self):
        node = start_node()
        try:
            node.add_peer(node.host, node.port)
            assert node.list_peers() == []
        finally:
            node.stop()

    def test_broadcast_uses_registered_peers(self):
        genesis = new_genesis("m")
        n1 = start_node(chain=[genesis])
        n2 = start_node(chain=[genesis])
        try:
            n1.add_peer(n2.host, n2.port)
            block = mine_block(n1.tip(), [], "m")
            assert n1.append_block(block)[0]
            n1.broadcast_block(block)  # no explicit peer list
            time.sleep(0.15)
            assert n2.chain_length() == 2
            assert n2.tip().hash == block.hash
        finally:
            n1.stop()
            n2.stop()


# ---------------------------------------------------------------------------
# Headers + incremental sync
# ---------------------------------------------------------------------------

class TestHeaderSync:
    def test_get_headers(self):
        chain = [new_genesis("m")]
        mine_n(chain, 2)
        node = start_node(chain=chain)
        try:
            headers = node.get_headers_from  # bound method on same? need other node
            client = start_node()
            try:
                h = client.get_headers_from(node.host, node.port)
                assert h is not None
                assert len(h) == 3
                assert h[0]["index"] == 0
                assert h[-1]["hash"] == chain[-1].hash
            finally:
                client.stop()
        finally:
            node.stop()

    def test_incremental_sync_when_extending(self):
        """Peer is ahead on the same chain → GET_BLOCKS from local height."""
        genesis = new_genesis("m")
        chain1 = [genesis]
        mine_n(chain1, 3)
        chain2 = [genesis]  # same genesis only

        n1 = start_node(chain=chain1)
        n2 = start_node(chain=list(chain2))
        try:
            assert n2.chain_length() == 1
            updated = n2.sync_from(n1.host, n1.port)
            assert updated is True
            assert n2.chain_length() == 4
            assert n2.tip().hash == n1.tip().hash
            ok, err = validate_chain(n2.get_chain())
            assert ok, err
        finally:
            n1.stop()
            n2.stop()

    def test_sync_noop_when_peer_shorter(self):
        long_c = [new_genesis("m")]
        mine_n(long_c, 2)
        short_c = [new_genesis("other")]
        n_long = start_node(chain=long_c)
        n_short = start_node(chain=short_c)
        try:
            # Different genesis → reject
            assert n_long.sync_from(n_short.host, n_short.port) is False
            assert n_long.chain_length() == 3
        finally:
            n_long.stop()
            n_short.stop()

    def test_full_sync_on_divergence(self):
        """Same genesis, different branches, peer longer → full replace."""
        genesis = new_genesis("m")
        # branch A: mine 1 block
        a = [genesis]
        mine_n(a, 1, miner="a")
        # branch B: mine 3 blocks from same genesis (different tips)
        b = [genesis]
        mine_n(b, 3, miner="b")

        n_a = start_node(chain=a)
        n_b = start_node(chain=b)
        try:
            assert n_a.chain_length() == 2
            assert n_b.chain_length() == 4
            # A is not a prefix of B (different miners → different coinbases/hashes)
            updated = n_a.sync_from(n_b.host, n_b.port)
            assert updated is True
            assert n_a.chain_length() == 4
            assert n_a.tip().hash == n_b.tip().hash
        finally:
            n_a.stop()
            n_b.stop()


# ---------------------------------------------------------------------------
# Inbound rate limiting
# ---------------------------------------------------------------------------

class TestInboundRateLimit:
    def test_excess_messages_dropped(self):
        node = start_node(rate_limit_max=3, rate_limit_window=10.0)
        try:
            # 3 pings should succeed; further connections get no response
            successes = 0
            for i in range(6):
                if node.ping(node.host, node.port):
                    successes += 1
            assert successes == 3
            # Still rate-limited
            assert node.ping(node.host, node.port) is False
        finally:
            node.stop()
