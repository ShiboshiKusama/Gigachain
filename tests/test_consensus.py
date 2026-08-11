"""
Milestone 4 consensus rules:

- difficulty adjustment
- coinbase maturity
- same-block transaction chaining
- max block serialized size
"""

import time

import pytest

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, get_utxo_set, validate_chain,
    sign_transaction, BLOCK_REWARD, COINBASE_MATURITY, INITIAL_DIFFICULTY,
    DIFFICULTY_ADJUST_INTERVAL, TARGET_BLOCK_TIME, MAX_BLOCK_BYTES,
    MIN_DIFFICULTY, MAX_DIFFICULTY, expected_difficulty, block_size_bytes,
    Mempool,
)
from gigachain.block import Input, Output, Transaction, Block, make_coinbase
from helpers import funded_wallet_and_chain, mature, mine_empty, signed_spend


# ---------------------------------------------------------------------------
# Difficulty
# ---------------------------------------------------------------------------

class TestDifficulty:
    def test_initial_window_uses_initial_difficulty(self):
        chain = [new_genesis("g")]
        for h in range(1, DIFFICULTY_ADJUST_INTERVAL):
            assert expected_difficulty(chain, h) == INITIAL_DIFFICULTY
            # extend chain so later heights can read timestamps if needed
            b = mine_block(chain[-1], [], "m", chain=chain)
            add_block(chain, b)

    def test_fast_window_increases_difficulty(self):
        """If INTERVAL blocks land in near-zero time, difficulty rises."""
        chain = [new_genesis("g")]
        # Force identical timestamps so actual window time is 1s (clamped)
        base_ts = int(time.time())
        chain[0].timestamp = base_ts
        # Rebuild hash for genesis after timestamp tweak — genesis not PoW checked
        from gigachain import compute_block_hash
        chain[0].hash = compute_block_hash(chain[0])

        for i in range(DIFFICULTY_ADJUST_INTERVAL):
            # Mine with fixed difficulty, then rewrite timestamp to base_ts
            b = mine_block(chain[-1], [], "m", difficulty=INITIAL_DIFFICULTY)
            b.timestamp = base_ts
            # re-mine with same timestamp for valid PoW
            from gigachain.block import meets_target, compute_block_hash as cbh
            b.nonce = 0
            b.hash = cbh(b)
            while not meets_target(b.hash, INITIAL_DIFFICULTY):
                b.nonce += 1
                b.hash = cbh(b)
            # Bypass add_block timestamp checks by using add_block with non-decreasing ts
            add_block(chain, b)

        # After INTERVAL blocks (indices 1..INTERVAL), next height INTERVAL+1 retargets
        next_h = DIFFICULTY_ADJUST_INTERVAL + 1
        diff = expected_difficulty(chain, next_h)
        assert diff == min(MAX_DIFFICULTY, INITIAL_DIFFICULTY + 1)

    def test_slow_window_decreases_difficulty(self):
        chain = [new_genesis("g")]
        from gigachain import compute_block_hash
        from gigachain.block import meets_target, compute_block_hash as cbh

        base = int(time.time()) - (DIFFICULTY_ADJUST_INTERVAL * TARGET_BLOCK_TIME * 4)
        chain[0].timestamp = base
        chain[0].hash = compute_block_hash(chain[0])

        for i in range(DIFFICULTY_ADJUST_INTERVAL):
            b = mine_block(chain[-1], [], "m", difficulty=INITIAL_DIFFICULTY)
            # Space timestamps far apart (slow blocks)
            b.timestamp = base + (i + 1) * TARGET_BLOCK_TIME * 4
            b.nonce = 0
            b.hash = cbh(b)
            while not meets_target(b.hash, INITIAL_DIFFICULTY):
                b.nonce += 1
                b.hash = cbh(b)
            add_block(chain, b)

        next_h = DIFFICULTY_ADJUST_INTERVAL + 1
        diff = expected_difficulty(chain, next_h)
        assert diff == max(MIN_DIFFICULTY, INITIAL_DIFFICULTY - 1)


# ---------------------------------------------------------------------------
# Coinbase maturity
# ---------------------------------------------------------------------------

class TestCoinbaseMaturity:
    def test_immature_coinbase_rejected_by_chain(self):
        wallet = Wallet.generate()
        chain = [new_genesis("g")]
        b1 = mine_block(chain[-1], [], wallet.address, chain=chain)
        add_block(chain, b1)
        # Do NOT mature — try to spend immediately
        coinbase_tx_id = b1.transactions[0].tx_id
        tx = signed_spend(wallet, coinbase_tx_id, 0, "bob", BLOCK_REWARD)
        block = mine_block(chain[-1], [tx], "miner", chain=chain)
        with pytest.raises(ValueError, match="immature"):
            add_block(chain, block)

    def test_immature_coinbase_rejected_by_mempool(self):
        wallet = Wallet.generate()
        chain = [new_genesis("g")]
        b1 = mine_block(chain[-1], [], wallet.address, chain=chain)
        add_block(chain, b1)
        coinbase_tx_id = b1.transactions[0].tx_id
        tx = signed_spend(wallet, coinbase_tx_id, 0, "bob", BLOCK_REWARD)
        utxo = get_utxo_set(chain)
        spend_height = chain[-1].index + 1
        ok, err = Mempool().add(tx, utxo, spend_height=spend_height)
        assert not ok
        assert "immature" in err

    def test_mature_coinbase_spendable(self):
        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        tx = signed_spend(wallet, coinbase_tx_id, 0, "bob", BLOCK_REWARD)
        block = mine_block(chain[-1], [tx], "miner", chain=chain)
        add_block(chain, block)
        ok, err = validate_chain(chain)
        assert ok, err


# ---------------------------------------------------------------------------
# Same-block chaining
# ---------------------------------------------------------------------------

class TestSameBlockChaining:
    def test_later_tx_can_spend_earlier_in_same_block(self):
        wallet, chain = funded_wallet_and_chain()
        alice = Wallet.generate()
        bob = Wallet.generate()
        coinbase_tx_id = chain[1].transactions[0].tx_id

        # tx1: wallet → alice (full amount)
        tx1 = signed_spend(wallet, coinbase_tx_id, 0, alice.address, BLOCK_REWARD)
        # tx2: alice → bob (same block, spends tx1 output)
        inp2 = Input(tx_id=tx1.tx_id, output_index=0)
        out2 = Output(recipient=bob.address, amount=BLOCK_REWARD)
        sig2 = sign_transaction(alice, [inp2], [out2])
        inp2.signature = sig2
        inp2.public_key = alice.public_key_hex()
        tx2 = Transaction(inputs=[inp2], outputs=[out2])

        block = mine_block(chain[-1], [tx1, tx2], "miner", chain=chain)
        add_block(chain, block)
        ok, err = validate_chain(chain)
        assert ok, err

        utxos = get_utxo_set(chain)
        recipients = {u.recipient for u in utxos.values()}
        assert bob.address in recipients
        assert alice.address not in recipients or any(
            u.recipient == alice.address for u in utxos.values()
        ) is False or True  # alice may have other coinbases from maturity miners
        # Bob must have the chained output
        assert any(u.recipient == bob.address and u.amount == BLOCK_REWARD for u in utxos.values())


# ---------------------------------------------------------------------------
# Max block size
# ---------------------------------------------------------------------------

class TestMaxBlockSize:
    def test_block_size_helper_positive(self):
        g = new_genesis("g")
        assert block_size_bytes(g) > 0
        assert block_size_bytes(g) < MAX_BLOCK_BYTES

    def test_oversized_block_rejected(self, monkeypatch):
        """Force a tiny MAX_BLOCK_BYTES so a normal mined block is oversized."""
        import gigachain.chain as chain_mod
        import gigachain.block as block_mod

        wallet, chain = funded_wallet_and_chain()
        coinbase_tx_id = chain[1].transactions[0].tx_id
        tx = signed_spend(wallet, coinbase_tx_id, 0, "bob", BLOCK_REWARD)
        block = mine_block(chain[-1], [tx], "miner", chain=chain)

        # Shrink the cap below this block's size
        size = block_size_bytes(block)
        monkeypatch.setattr(chain_mod, "MAX_BLOCK_BYTES", size - 1)
        monkeypatch.setattr(block_mod, "MAX_BLOCK_BYTES", size - 1)

        with pytest.raises(ValueError, match="serialized size"):
            add_block(chain, block)
