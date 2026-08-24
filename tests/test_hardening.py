"""
Regression tests for Milestone 1 hardening:

- positive output amounts (no inflation via negative amounts)
- shared validation (mempool + chain agree)
- inscription size enforced in mempool
- timestamp future-skew rejection
- TCP max message size
- Node.append_block thread-safe path
"""

import socket
import struct
import time

import pytest

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, get_utxo_set,
    sign_transaction, BLOCK_REWARD, MAX_FUTURE_SKEW, MAX_MESSAGE_SIZE,
    MAX_INSCRIPTION_SIZE, Node, Mempool,
    validate_regular_transaction, validate_inscription_data,
)
from gigachain.block import (
    Input, Output, Transaction, Block, make_coinbase,
    compute_block_hash, meets_target, DIFFICULTY,
)
from gigachain.node import _recv_msg, _send_msg


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def funded_wallet_and_chain():
    from helpers import funded_wallet_and_chain as _fw
    return _fw()


def signed_outputs(wallet, utxo_tx_id, utxo_out_idx, outputs, data=""):
    inp = Input(tx_id=utxo_tx_id, output_index=utxo_out_idx)
    sig = sign_transaction(wallet, [inp], outputs, data)
    inp.signature = sig
    inp.public_key = wallet.public_key_hex()
    return Transaction(inputs=[inp], outputs=outputs, data=data)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------
# Amount validation
# ---------------------------------------------------------------------------

class TestPositiveAmounts:
    def test_negative_output_rejected_by_mempool(self):
        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        # Classic inflation trick: +100 and -50 from a 50 input
        outs = [
            Output(recipient="victim", amount=100),
            Output(recipient=wallet.address, amount=-50),
        ]
        tx = signed_outputs(wallet, coinbase_tx_id, 0, outs)
        ok, err = Mempool().add(tx, get_utxo_set(chain))
        assert not ok
        assert "positive" in err

    def test_negative_output_rejected_by_chain(self):
        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        outs = [
            Output(recipient="victim", amount=100),
            Output(recipient=wallet.address, amount=-50),
        ]
        tx = signed_outputs(wallet, coinbase_tx_id, 0, outs)
        block = mine_block(chain[-1], [tx], "miner", fees=0)
        with pytest.raises(ValueError, match="positive"):
            add_block(chain, block)

    def test_zero_output_rejected(self):
        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        outs = [
            Output(recipient="x", amount=0),
            Output(recipient=wallet.address, amount=BLOCK_REWARD),
        ]
        tx = signed_outputs(wallet, coinbase_tx_id, 0, outs)
        ok, err = Mempool().add(tx, get_utxo_set(chain))
        assert not ok
        assert "positive" in err

    def test_empty_inputs_rejected(self):
        tx = Transaction(inputs=[], outputs=[Output(recipient="x", amount=1)])
        err, fee = validate_regular_transaction(tx, {})
        assert err is not None
        assert "no inputs" in err
        assert fee == 0

    def test_duplicate_outpoint_in_same_tx_rejected(self):
        """Same input listed twice must not double-count the UTXO (inflation)."""
        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        inp1 = Input(tx_id=coinbase_tx_id, output_index=0)
        inp2 = Input(tx_id=coinbase_tx_id, output_index=0)
        out = Output(recipient="attacker", amount=BLOCK_REWARD * 2)
        sig = sign_transaction(wallet, [inp1, inp2], [out])
        inp1.signature = sig
        inp2.signature = sig
        inp1.public_key = wallet.public_key_hex()
        inp2.public_key = wallet.public_key_hex()
        tx = Transaction(inputs=[inp1, inp2], outputs=[out])

        utxo_set = get_utxo_set(chain)
        err, fee = validate_regular_transaction(tx, utxo_set)
        assert err is not None
        assert "double-spend" in err
        assert fee == 0

        ok, mem_err = Mempool().add(tx, utxo_set)
        assert not ok
        assert "double-spend" in mem_err

        block = mine_block(chain[-1], [tx], "miner", fees=0, chain=chain)
        with pytest.raises(ValueError, match="double-spend"):
            add_block(chain, block)


# ---------------------------------------------------------------------------
# Inscription size in mempool
# ---------------------------------------------------------------------------

class TestInscriptionMempool:
    def test_oversized_inscription_rejected_by_mempool(self):
        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        data_hex = ("ab" * (MAX_INSCRIPTION_SIZE + 1))
        outs = [Output(recipient=wallet.address, amount=BLOCK_REWARD)]
        tx = signed_outputs(wallet, coinbase_tx_id, 0, outs, data=data_hex)
        ok, err = Mempool().add(tx, get_utxo_set(chain))
        assert not ok
        assert "exceeds" in err

    def test_invalid_hex_inscription_rejected(self):
        assert validate_inscription_data("zz") is not None
        assert validate_inscription_data("") is None
        assert validate_inscription_data("abcd") is None


# ---------------------------------------------------------------------------
# Timestamp skew
# ---------------------------------------------------------------------------

class TestTimestampSkew:
    def test_far_future_timestamp_rejected(self):
        chain = [new_genesis("g")]
        # Build a mined block, then force a far-future timestamp and re-hash
        block = mine_block(chain[-1], [], "miner")
        block.timestamp = int(time.time()) + MAX_FUTURE_SKEW + 3600
        # Recompute hash for the new timestamp; re-mine nonce to meet difficulty
        block.nonce = 0
        block.hash = compute_block_hash(block)
        while not meets_target(block.hash, DIFFICULTY):
            block.nonce += 1
            block.hash = compute_block_hash(block)
        with pytest.raises(ValueError, match="ahead of local time"):
            add_block(chain, block)

    def test_normal_timestamp_accepted(self):
        chain = [new_genesis("g")]
        block = mine_block(chain[-1], [], "miner")
        add_block(chain, block)
        assert len(chain) == 2


# ---------------------------------------------------------------------------
# Message size cap
# ---------------------------------------------------------------------------

class TestMessageSize:
    def test_recv_rejects_oversized_announcement(self):
        """Peer announces length > MAX_MESSAGE_SIZE → ValueError before body read."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def peer():
            conn, _ = server.accept()
            # Announce a huge length, send nothing else
            conn.sendall(struct.pack(">I", MAX_MESSAGE_SIZE + 1))
            conn.close()

        import threading
        t = threading.Thread(target=peer)
        t.start()
        client = socket.create_connection(("127.0.0.1", port), timeout=2)
        with pytest.raises(ValueError, match="MAX_MESSAGE_SIZE"):
            _recv_msg(client)
        client.close()
        t.join(timeout=2)
        server.close()

    def test_send_rejects_oversized_payload(self):
        # Build a dict that json-encodes larger than the cap is impractical in unit
        # tests; instead call _send_msg with a monkeypatched large payload path
        # by checking the guard directly via a tiny socket pair mock.
        # We unit-test the length check by crafting a large dict if feasible,
        # or skip if memory-heavy. Use a stub socket that records sendall.
        class Stub:
            def sendall(self, data):
                self.data = data

        # Directly test the guard by importing and simulating
        # A payload just over limit: construct bytes check in node._send_msg
        import gigachain.node as node_mod
        original = node_mod.json.dumps

        def huge_dumps(data):
            return "x" * (MAX_MESSAGE_SIZE + 10)

        node_mod.json.dumps = huge_dumps
        try:
            with pytest.raises(ValueError, match="MAX_MESSAGE_SIZE"):
                _send_msg(Stub(), {"type": "GET_CHAIN"})
        finally:
            node_mod.json.dumps = original


# ---------------------------------------------------------------------------
# Node.append_block
# ---------------------------------------------------------------------------

class TestAppendBlock:
    def test_append_block_accepts_valid(self):
        port = free_port()
        node = Node("127.0.0.1", port)
        node.start()
        try:
            tip = node.tip()
            block = mine_block(tip, [], "miner")
            ok, err = node.append_block(block)
            assert ok, err
            assert node.chain_length() == 2
        finally:
            node.stop()

    def test_append_block_rejects_invalid(self):
        port = free_port()
        node = Node("127.0.0.1", port)
        node.start()
        try:
            tip = node.tip()
            # Unmined block (nonce 0 almost certainly fails difficulty)
            block = Block(
                index=tip.index + 1,
                timestamp=int(time.time()),
                previous_hash=tip.hash,
                transactions=[make_coinbase("miner", tip.index + 1)],
                nonce=0,
            )
            # If by chance it meets difficulty, bump until it doesn't... unlikely at d=4
            if meets_target(block.hash, DIFFICULTY):
                # Force a bad previous_hash instead
                block = Block(
                    index=tip.index + 1,
                    timestamp=int(time.time()),
                    previous_hash="1" * 64,
                    transactions=[make_coinbase("miner", tip.index + 1)],
                    nonce=0,
                )
                while not meets_target(block.hash, DIFFICULTY):
                    block.nonce += 1
                    block.hash = compute_block_hash(block)
            ok, err = node.append_block(block)
            assert not ok
            assert err
            assert node.chain_length() == 1
        finally:
            node.stop()
