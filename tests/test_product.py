"""Milestone 5: encrypted wallet, packaging surfaces, live explorer load."""

import json
from pathlib import Path

import pytest

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, save_chain, load_chain,
    save_wallet, load_wallet, load_or_create_wallet, wallet_is_encrypted,
    encrypt_private_key_hex, decrypt_private_key_hex,
)
from gigachain.storage import wallet_path
from gigachain.crypto_util import KDF_ITERATIONS


class TestWalletEncryption:
    def test_encrypt_decrypt_round_trip(self):
        w = Wallet.generate()
        blob = encrypt_private_key_hex(w.private_key_hex(), "s3cret")
        assert "ciphertext" in blob
        assert blob["iterations"] == KDF_ITERATIONS
        restored = decrypt_private_key_hex(blob, "s3cret")
        assert restored == w.private_key_hex()

    def test_wrong_password_fails(self):
        w = Wallet.generate()
        blob = encrypt_private_key_hex(w.private_key_hex(), "right")
        with pytest.raises(ValueError, match="incorrect password"):
            decrypt_private_key_hex(blob, "wrong")

    def test_save_load_encrypted(self, tmp_path):
        data_dir = str(tmp_path / "n")
        w = Wallet.generate()
        save_wallet(w, data_dir, password="hunter2")
        assert wallet_is_encrypted(data_dir)
        # No plaintext key on disk
        raw = json.loads(wallet_path(data_dir).read_text())
        assert "private_key_hex" not in raw
        assert raw["version"] == 2

        loaded = load_wallet(data_dir, password="hunter2")
        assert loaded.address == w.address

    def test_encrypted_requires_password(self, tmp_path):
        data_dir = str(tmp_path / "n")
        w = Wallet.generate()
        save_wallet(w, data_dir, password="pw")
        with pytest.raises(ValueError):
            load_wallet(data_dir, password=None)
        with pytest.raises(ValueError):
            load_wallet(data_dir, password="")

    def test_plaintext_still_works(self, tmp_path):
        data_dir = str(tmp_path / "n")
        w = Wallet.generate()
        save_wallet(w, data_dir, password=None)
        assert not wallet_is_encrypted(data_dir)
        loaded = load_wallet(data_dir)
        assert loaded.address == w.address

    def test_load_or_create_encrypted(self, tmp_path):
        data_dir = str(tmp_path / "n")
        w1, created = load_or_create_wallet(data_dir, password="abc")
        assert created
        assert wallet_is_encrypted(data_dir)
        w2, created2 = load_or_create_wallet(data_dir, password="abc")
        assert not created2
        assert w1.address == w2.address


class TestLiveExplorerLoad:
    def test_load_live_chain_from_data_dir(self, tmp_path):
        from explorer import load_live_chain

        data_dir = str(tmp_path / "node")
        chain = [new_genesis("miner")]
        b = mine_block(chain[-1], [], "miner", chain=chain)
        add_block(chain, b)
        save_chain(chain, data_dir)

        loaded, indexer, known, mtime = load_live_chain(data_dir)
        assert len(loaded) == 2
        assert loaded[-1].hash == chain[-1].hash
        assert indexer is not None
        assert mtime is not None

    def test_load_missing_chain_raises(self, tmp_path):
        from explorer import load_live_chain

        with pytest.raises(FileNotFoundError):
            load_live_chain(str(tmp_path / "empty"))


class TestPackaging:
    def test_pyproject_exists(self):
        root = Path(__file__).resolve().parents[1]
        assert (root / "pyproject.toml").exists()
        text = (root / "pyproject.toml").read_text()
        assert "gigachain-node" in text
        assert "gigachain-explorer" in text

    def test_protocol_doc_exists(self):
        root = Path(__file__).resolve().parents[1]
        assert (root / "PROTOCOL.md").exists()
