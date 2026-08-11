"""Milestone 6: cumulative work selection + stealth privacy prototype."""

import time

import pytest

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, validate_chain, Node,
    block_work, chain_work, compare_chains, is_better_chain, expected_difficulty,
    INITIAL_DIFFICULTY,
)
from gigachain.privacy_stealth import (
    create_stealth_payment, scan_stealth_payment,
    encode_ephemeral_in_data, decode_ephemeral_from_data,
)
from gigachain.block import Input, Output, Transaction, compute_block_hash, meets_target
from gigachain import sign_transaction, get_utxo_set, BLOCK_REWARD
from helpers import mature


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("", 0))
        return s.getsockname()[1]


def start_node(chain=None):
    port = free_port()
    node = Node("127.0.0.1", port, chain=chain, enable_peer_loop=False)
    node.start()
    time.sleep(0.05)
    return node


# ---------------------------------------------------------------------------
# Cumulative work
# ---------------------------------------------------------------------------

class TestChainWork:
    def test_genesis_has_zero_work(self):
        assert chain_work([new_genesis("g")]) == 0
        assert chain_work([]) == 0

    def test_work_grows_with_blocks(self):
        chain = [new_genesis("g")]
        for _ in range(3):
            b = mine_block(chain[-1], [], "m", chain=chain)
            add_block(chain, b)
        assert chain_work(chain) == 3 * block_work(INITIAL_DIFFICULTY)

    def test_block_work_scales_with_difficulty(self):
        assert block_work(2) == 16 ** 2
        assert block_work(3) == 16 ** 3
        assert block_work(4) > block_work(3)

    def test_compare_prefers_more_work_over_length(self, monkeypatch):
        """
        With a short retarget interval, a compact high-difficulty chain can
        outwork a longer low-difficulty chain.
        """
        import gigachain.difficulty as diff_mod

        monkeypatch.setattr(diff_mod, "DIFFICULTY_ADJUST_INTERVAL", 2)
        monkeypatch.setattr(diff_mod, "TARGET_BLOCK_TIME", 10)

        genesis = new_genesis("shared")
        base_ts = genesis.timestamp

        # High-work chain: 2 fast blocks (retarget +1) + 1 block at diff 5
        high = [genesis]
        for i in range(2):
            b = mine_block(high[-1], [], "high", difficulty=INITIAL_DIFFICULTY)
            b.timestamp = base_ts  # near-instant window
            b.nonce = 0
            b.hash = compute_block_hash(b)
            while not meets_target(b.hash, INITIAL_DIFFICULTY):
                b.nonce += 1
                b.hash = compute_block_hash(b)
            add_block(high, b)
        # height 3 requires elevated difficulty after fast window
        d3 = expected_difficulty(high, 3)
        assert d3 >= INITIAL_DIFFICULTY + 1
        b3 = mine_block(high[-1], [], "high", difficulty=d3)
        add_block(high, b3)

        # Low-work longer chain: slow timestamps so difficulty drops
        low = [genesis]
        for i in range(5):
            d = expected_difficulty(low, low[-1].index + 1)
            b = mine_block(low[-1], [], "low", difficulty=d)
            b.timestamp = base_ts + (i + 1) * 1000  # very slow
            b.nonce = 0
            b.hash = compute_block_hash(b)
            while not meets_target(b.hash, d):
                b.nonce += 1
                b.hash = compute_block_hash(b)
            add_block(low, b)

        assert len(low) > len(high)
        assert chain_work(high) > chain_work(low)
        assert is_better_chain(high, low)

    def test_sync_adopts_more_work_chain(self, monkeypatch):
        import gigachain.difficulty as diff_mod

        monkeypatch.setattr(diff_mod, "DIFFICULTY_ADJUST_INTERVAL", 2)
        monkeypatch.setattr(diff_mod, "TARGET_BLOCK_TIME", 10)

        genesis = new_genesis("shared")
        base_ts = genesis.timestamp

        high = [genesis]
        for _ in range(2):
            b = mine_block(high[-1], [], "high", difficulty=INITIAL_DIFFICULTY)
            b.timestamp = base_ts
            b.nonce = 0
            b.hash = compute_block_hash(b)
            while not meets_target(b.hash, INITIAL_DIFFICULTY):
                b.nonce += 1
                b.hash = compute_block_hash(b)
            add_block(high, b)
        d3 = expected_difficulty(high, 3)
        b3 = mine_block(high[-1], [], "high", difficulty=d3)
        add_block(high, b3)

        low = [genesis]
        for i in range(5):
            d = expected_difficulty(low, low[-1].index + 1)
            b = mine_block(low[-1], [], "low", difficulty=d)
            b.timestamp = base_ts + (i + 1) * 1000
            b.nonce = 0
            b.hash = compute_block_hash(b)
            while not meets_target(b.hash, d):
                b.nonce += 1
                b.hash = compute_block_hash(b)
            add_block(low, b)

        n_low = start_node(chain=low)
        n_high = start_node(chain=high)
        try:
            replaced = n_low.sync_from(n_high.host, n_high.port)
            assert replaced is True
            assert n_low.tip().hash == high[-1].hash
            assert chain_work(n_low.get_chain()) == chain_work(high)
        finally:
            n_low.stop()
            n_high.stop()

    def test_longer_same_difficulty_has_more_work(self):
        genesis = new_genesis("g")
        short = [genesis]
        long = [genesis]
        b = mine_block(short[-1], [], "m", difficulty=INITIAL_DIFFICULTY)
        add_block(short, b)
        long.append(b)
        b2 = mine_block(long[-1], [], "m", difficulty=INITIAL_DIFFICULTY)
        add_block(long, b2)
        assert chain_work(long) > chain_work(short)
        assert is_better_chain(long, short)

    def test_equal_work_same_tip_no_replace(self):
        genesis = new_genesis("g")
        chain = [genesis]
        b = mine_block(chain[-1], [], "m", chain=chain)
        add_block(chain, b)
        n1 = start_node(chain=list(chain))
        n2 = start_node(chain=list(chain))
        try:
            assert n1.sync_from(n2.host, n2.port) is False
        finally:
            n1.stop()
            n2.stop()


# ---------------------------------------------------------------------------
# Stealth addresses (experimental)
# ---------------------------------------------------------------------------

class TestStealth:
    def test_create_and_scan_round_trip(self):
        receiver = Wallet.generate()
        payment = create_stealth_payment(receiver.public_key_hex())
        assert len(payment.address) == 40
        hit = scan_stealth_payment(
            receiver, payment.ephemeral_pub_hex, payment.address,
        )
        assert hit is not None
        assert hit.address == payment.address
        # Recovered key controls the address
        ot = Wallet.from_private_key_hex(hit.one_time_private_key_hex)
        assert ot.address == payment.address

    def test_wrong_receiver_cannot_scan(self):
        receiver = Wallet.generate()
        other = Wallet.generate()
        payment = create_stealth_payment(receiver.public_key_hex())
        assert scan_stealth_payment(
            other, payment.ephemeral_pub_hex, payment.address,
        ) is None

    def test_ephemeral_data_codec(self):
        payment = create_stealth_payment(Wallet.generate().public_key_hex())
        data = encode_ephemeral_in_data(payment.ephemeral_pub_hex)
        assert decode_ephemeral_from_data(data) == payment.ephemeral_pub_hex
        assert decode_ephemeral_from_data("") is None
        assert decode_ephemeral_from_data("abcd") is None

    def test_stealth_output_on_chain_spendable_after_scan(self):
        """
        End-to-end: fund receiver via stealth address on-chain, scan, spend.
        Ephemeral R is carried in tx.data (does not affect consensus rules).
        """
        miner = Wallet.generate()
        receiver = Wallet.generate()
        chain = [new_genesis(miner.address)]
        b1 = mine_block(chain[-1], [], miner.address, chain=chain)
        add_block(chain, b1)
        mature(chain)

        payment = create_stealth_payment(receiver.public_key_hex())
        data = encode_ephemeral_in_data(payment.ephemeral_pub_hex)

        # Miner pays to stealth address
        utxo = get_utxo_set(chain)
        key = next(k for k, u in utxo.items() if u.recipient == miner.address)
        inp = Input(tx_id=key[0], output_index=key[1])
        outs = [Output(recipient=payment.address, amount=BLOCK_REWARD)]
        # Spend full coinbase amount from mature UTXO — may be larger than BR
        amt = utxo[key].amount
        outs = [Output(recipient=payment.address, amount=amt)]
        sig = sign_transaction(miner, [inp], outs, data)
        inp.signature = sig
        inp.public_key = miner.public_key_hex()
        tx = Transaction(inputs=[inp], outputs=outs, data=data)
        block = mine_block(chain[-1], [tx], miner.address, fees=0, chain=chain)
        add_block(chain, block)

        # Receiver scans chain for stealth outputs
        hit = None
        for blk in chain:
            for t in blk.transactions:
                eph = decode_ephemeral_from_data(t.data)
                if not eph:
                    continue
                for out in t.outputs:
                    hit = scan_stealth_payment(receiver, eph, out.recipient)
                    if hit:
                        break
                if hit:
                    break
            if hit:
                break
        assert hit is not None

        # Spend with one-time key (non-coinbase → immediately spendable)
        ot_wallet = Wallet.from_private_key_hex(hit.one_time_private_key_hex)
        sink = Wallet.generate()
        utxo2 = get_utxo_set(chain)
        ot_key = next(k for k, u in utxo2.items() if u.recipient == payment.address)
        inp2 = Input(tx_id=ot_key[0], output_index=ot_key[1])
        outs2 = [Output(recipient=sink.address, amount=amt)]
        sig2 = sign_transaction(ot_wallet, [inp2], outs2)
        inp2.signature = sig2
        inp2.public_key = ot_wallet.public_key_hex()
        tx2 = Transaction(inputs=[inp2], outputs=outs2)
        block2 = mine_block(chain[-1], [tx2], miner.address, fees=0, chain=chain)
        add_block(chain, block2)
        ok, err = validate_chain(chain)
        assert ok, err
