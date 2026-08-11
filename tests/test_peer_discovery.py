"""Milestone 8: seed peers, peers.json, GET_PEERS exchange."""

import time
from pathlib import Path

import pytest

from gigachain import (
    Node, new_genesis, mine_block, add_block,
    parse_peer_addr, parse_peer_list, format_peer_addr,
    load_seeds_file, load_peers, save_peers, merge_peer_lists,
    MAX_PEERS,
)
from gigachain.peers import SEEDS_FILENAME, PEERS_FILENAME


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def start_node(chain=None, peers=None, max_peers=MAX_PEERS, **kwargs):
    port = free_port()
    kwargs.setdefault("enable_peer_loop", False)
    node = Node(
        "127.0.0.1", port, chain=chain, peers=peers,
        max_peers=max_peers, **kwargs,
    )
    node.start()
    time.sleep(0.05)
    return node


# ---------------------------------------------------------------------------
# Parsing / files
# ---------------------------------------------------------------------------

class TestPeerParsing:
    def test_parse_ipv4(self):
        assert parse_peer_addr("127.0.0.1:9333") == ("127.0.0.1", 9333)

    def test_parse_hostname(self):
        assert parse_peer_addr("localhost:8080") == ("localhost", 8080)

    def test_parse_list_skips_comments(self):
        lines = [
            "# seed network",
            "127.0.0.1:1",
            "",
            "127.0.0.1:1",  # dup
            "10.0.0.2:2",
        ]
        assert parse_peer_list(lines) == [("127.0.0.1", 1), ("10.0.0.2", 2)]

    def test_invalid_addr(self):
        with pytest.raises(ValueError):
            parse_peer_addr("not-an-address")
        with pytest.raises(ValueError):
            parse_peer_addr("host:99999")

    def test_format_peer(self):
        assert format_peer_addr("127.0.0.1", 9) == "127.0.0.1:9"


class TestPeerPersistence:
    def test_save_load_peers(self, tmp_path):
        data_dir = str(tmp_path / "d")
        peers = [("127.0.0.1", 1111), ("10.0.0.2", 2222)]
        path = save_peers(peers, data_dir)
        assert path.name == PEERS_FILENAME
        loaded = load_peers(data_dir)
        assert loaded == peers

    def test_load_missing_empty(self, tmp_path):
        assert load_peers(str(tmp_path / "empty")) == []

    def test_seeds_file(self, tmp_path):
        p = tmp_path / "seeds.txt"
        p.write_text("# comment\n127.0.0.1:9333\n\n10.0.0.5:1\n")
        assert load_seeds_file(str(p)) == [("127.0.0.1", 9333), ("10.0.0.5", 1)]

    def test_merge_peer_lists(self):
        a = [("a", 1), ("b", 2)]
        b = [("b", 2), ("c", 3)]
        assert merge_peer_lists(a, b) == [("a", 1), ("b", 2), ("c", 3)]


# ---------------------------------------------------------------------------
# Protocol exchange
# ---------------------------------------------------------------------------

class TestPeerExchange:
    def test_get_peers_round_trip(self):
        n1 = start_node()
        n2 = start_node()
        try:
            n1.add_peer("10.0.0.9", 9999)
            n2.add_peer(n1.host, n1.port)
            added = n2.exchange_peers(n1.host, n1.port)
            assert added >= 1
            assert ("10.0.0.9", 9999) in n2.list_peers()
        finally:
            n1.stop()
            n2.stop()

    def test_bootstrap_learns_peers(self):
        # n_seed knows n_hidden; n_client only knows n_seed
        n_hidden = start_node()
        n_seed = start_node(peers=[(n_hidden.host, n_hidden.port)])
        n_client = start_node(peers=[(n_seed.host, n_seed.port)])
        try:
            # seed should list hidden after add
            assert (n_hidden.host, n_hidden.port) in n_seed.list_peers()
            n_client.bootstrap()
            assert (n_hidden.host, n_hidden.port) in n_client.list_peers()
        finally:
            n_hidden.stop()
            n_seed.stop()
            n_client.stop()

    def test_max_peers_cap(self):
        n = start_node(max_peers=2)
        try:
            assert n.add_peer("10.0.0.1", 1) is True
            assert n.add_peer("10.0.0.2", 2) is True
            assert n.add_peer("10.0.0.3", 3) is False
            assert n.peer_count() == 2
        finally:
            n.stop()

    def test_does_not_add_self(self):
        n = start_node()
        try:
            assert n.add_peer(n.host, n.port) is False
            assert n.list_peers() == []
        finally:
            n.stop()

    def test_on_peers_changed_callback(self):
        seen = []
        n = start_node(on_peers_changed=lambda ps: seen.append(list(ps)))
        try:
            n.add_peer("10.0.0.1", 1)
            assert len(seen) == 1
            assert ("10.0.0.1", 1) in seen[0]
        finally:
            n.stop()

    def test_bootstrap_syncs_chain(self):
        genesis = new_genesis("g")
        chain = [genesis]
        for _ in range(2):
            b = mine_block(chain[-1], [], "m", chain=chain)
            add_block(chain, b)
        n1 = start_node(chain=chain)
        n2 = start_node(chain=[genesis], peers=[(n1.host, n1.port)])
        try:
            n2.bootstrap()
            assert n2.chain_length() == 3
        finally:
            n1.stop()
            n2.stop()
