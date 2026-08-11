"""Tests for chain/wallet disk persistence and resource caps."""

import json
import os
from pathlib import Path

import pytest

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, get_utxo_set,
    sign_transaction, BLOCK_REWARD, MAX_TXS_PER_BLOCK, MAX_MEMPOOL_SIZE,
    Mempool, validate_chain,
    save_chain, load_chain, save_wallet, load_wallet, load_or_create_wallet,
)
from gigachain.block import Input, Output, Transaction
from gigachain.storage import chain_path, wallet_path


# ---------------------------------------------------------------------------
# Wallet round-trip
# ---------------------------------------------------------------------------

class TestWalletPersistence:
    def test_generate_export_import_same_address(self):
        w1 = Wallet.generate()
        w2 = Wallet.from_private_key_hex(w1.private_key_hex())
        assert w1.address == w2.address
        assert w1.public_key_hex() == w2.public_key_hex()

    def test_save_and_load_wallet(self, tmp_path):
        data_dir = str(tmp_path / "node")
        w = Wallet.generate()
        path = save_wallet(w, data_dir)
        assert path.exists()
        loaded = load_wallet(data_dir)
        assert loaded is not None
        assert loaded.address == w.address
        # Can still sign after reload
        msg_inputs = [Input(tx_id="a" * 64, output_index=0)]
        outs = [Output(recipient="bob", amount=1)]
        sig = sign_transaction(loaded, msg_inputs, outs)
        assert len(sig) > 0

    def test_load_missing_wallet_returns_none(self, tmp_path):
        assert load_wallet(str(tmp_path / "empty")) is None

    def test_load_or_create_creates_once(self, tmp_path):
        data_dir = str(tmp_path / "node")
        w1, created1 = load_or_create_wallet(data_dir)
        assert created1 is True
        w2, created2 = load_or_create_wallet(data_dir)
        assert created2 is False
        assert w1.address == w2.address

    def test_corrupt_wallet_raises(self, tmp_path):
        data_dir = str(tmp_path / "node")
        path = wallet_path(data_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 1, "nope": True}))
        with pytest.raises(ValueError, match="invalid wallet"):
            load_wallet(data_dir)

    def test_invalid_private_key_hex(self):
        with pytest.raises(ValueError):
            Wallet.from_private_key_hex("zz")
        with pytest.raises(ValueError, match="32 bytes"):
            Wallet.from_private_key_hex("ab" * 16)  # 16 bytes


# ---------------------------------------------------------------------------
# Chain round-trip
# ---------------------------------------------------------------------------

class TestChainPersistence:
    def test_save_load_mined_chain(self, tmp_path):
        data_dir = str(tmp_path / "node")
        wallet = Wallet.generate()
        chain = [new_genesis(wallet.address)]
        for _ in range(3):
            b = mine_block(chain[-1], [], wallet.address)
            add_block(chain, b)

        save_chain(chain, data_dir)
        loaded = load_chain(data_dir)
        assert loaded is not None
        assert len(loaded) == len(chain)
        assert loaded[-1].hash == chain[-1].hash
        ok, err = validate_chain(loaded)
        assert ok, err

    def test_load_missing_chain_returns_none(self, tmp_path):
        assert load_chain(str(tmp_path / "empty")) is None

    def test_tampered_chain_file_rejected(self, tmp_path):
        data_dir = str(tmp_path / "node")
        chain = [new_genesis("miner")]
        save_chain(chain, data_dir)

        # Corrupt the stored previous_hash of a mined block after rewriting raw
        path = chain_path(data_dir)
        b = mine_block(chain[-1], [], "miner")
        add_block(chain, b)
        save_chain(chain, data_dir)

        with open(path) as f:
            payload = json.load(f)
        # Flip a character in the tip's previous_hash field
        payload["blocks"][-1]["previous_hash"] = "f" * 64
        with open(path, "w") as f:
            json.dump(payload, f)

        with pytest.raises(ValueError, match="validation"):
            load_chain(data_dir)

    def test_atomic_write_leaves_valid_json(self, tmp_path):
        data_dir = str(tmp_path / "node")
        chain = [new_genesis("g")]
        save_chain(chain, data_dir)
        path = chain_path(data_dir)
        # No .tmp leftovers
        assert not list(Path(data_dir).glob("*.tmp"))
        json.loads(path.read_text())


# ---------------------------------------------------------------------------
# Resource caps
# ---------------------------------------------------------------------------

class TestResourceCaps:
    def test_mempool_full_rejected(self):
        wallet = Wallet.generate()
        chain = [new_genesis("g")]
        b1 = mine_block(chain[-1], [], wallet.address)
        add_block(chain, b1)
        # Tiny mempool
        mempool = Mempool(max_size=1)
        utxo = get_utxo_set(chain)
        coinbase_tx_id = chain[1].transactions[0].tx_id

        # First tx: spend full amount as fee+send
        inp = Input(tx_id=coinbase_tx_id, output_index=0)
        out = Output(recipient="a", amount=1)
        # Need enough change structure - spend 1, change rest? only one UTXO
        # Actually only one UTXO of BLOCK_REWARD - first tx takes it.
        outs = [
            Output(recipient="alice", amount=10),
            Output(recipient=wallet.address, amount=BLOCK_REWARD - 10),
        ]
        sig = sign_transaction(wallet, [inp], outs)
        inp.signature = sig
        inp.public_key = wallet.public_key_hex()
        tx1 = Transaction(inputs=[inp], outputs=outs)
        ok, err = mempool.add(tx1, utxo)
        assert ok, err

        # Second tx tries different (would need different UTXO) — mempool full
        # even before UTXO check if we hit size. Craft a dummy-invalid that still
        # hits full check: same utxo double-spend would fail claimed first...
        # Use max_size check: add a second distinct-looking tx that fails later
        # if not full. With size=1, next add should say full only if it gets
        # past duplicate. Build another wallet-funded chain for 2 UTXOs.

        wallet2 = Wallet.generate()
        chain2 = [new_genesis("g")]
        b = mine_block(chain2[-1], [], wallet2.address)
        add_block(chain2, b)
        b = mine_block(chain2[-1], [], wallet2.address)
        add_block(chain2, b)
        utxo2 = get_utxo_set(chain2)
        owned = [(k, v) for k, v in utxo2.items() if v.recipient == wallet2.address]
        assert len(owned) >= 2

        mp = Mempool(max_size=1)
        (k1, u1), (k2, u2) = owned[0], owned[1]

        def make_tx(key, amount_owner):
            i = Input(tx_id=key[0], output_index=key[1])
            o = [Output(recipient="x", amount=1),
                 Output(recipient=wallet2.address, amount=amount_owner - 1)]
            s = sign_transaction(wallet2, [i], o)
            i.signature, i.public_key = s, wallet2.public_key_hex()
            return Transaction(inputs=[i], outputs=o)

        t1 = make_tx(k1, u1.amount)
        t2 = make_tx(k2, u2.amount)
        assert mp.add(t1, utxo2)[0]
        ok2, err2 = mp.add(t2, utxo2)
        assert not ok2
        assert "full" in err2

    def test_mine_block_truncates_to_max_txs(self):
        """mine_block includes at most MAX_TXS_PER_BLOCK non-coinbase txs."""
        # Use a tiny override via max_txs=2
        wallet = Wallet.generate()
        chain = [new_genesis("g")]
        # Fund wallet with several coinbases
        for _ in range(4):
            b = mine_block(chain[-1], [], wallet.address)
            add_block(chain, b)

        utxo = get_utxo_set(chain)
        owned = [(k, v) for k, v in utxo.items() if v.recipient == wallet.address]
        txs = []
        for key, u in owned[:4]:
            i = Input(tx_id=key[0], output_index=key[1])
            o = [Output(recipient="sink", amount=u.amount)]
            s = sign_transaction(wallet, [i], o)
            i.signature, i.public_key = s, wallet.public_key_hex()
            txs.append(Transaction(inputs=[i], outputs=o))

        block = mine_block(chain[-1], txs, "miner", fees=0, max_txs=2)
        # coinbase + 2
        assert len(block.transactions) == 3
        assert len(block.transactions) - 1 == 2

    def test_constants_exported(self):
        assert MAX_TXS_PER_BLOCK > 0
        assert MAX_MEMPOOL_SIZE > 0
