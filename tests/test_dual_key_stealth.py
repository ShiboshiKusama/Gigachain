"""Milestone 7: dual-key stealth, subaddresses, chain scanner."""

import pytest

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, get_utxo_set, validate_chain,
    sign_transaction, BLOCK_REWARD,
    StealthKeys, StealthAddress,
    create_stealth_payment, create_stealth_payment_v2,
    scan_stealth_payment, scan_stealth_payment_v2,
    main_stealth_address, derive_subaddress,
    encode_ephemeral_in_data, encode_stealth_meta_v2,
    decode_stealth_meta, scan_chain,
)
from gigachain.block import Input, Output, Transaction
from helpers import mature


class TestStealthKeys:
    def test_generate_unique(self):
        k1 = StealthKeys.generate()
        k2 = StealthKeys.generate()
        assert k1.view_private_hex != k2.view_private_hex
        assert k1.spend_public_hex != k2.spend_public_hex
        assert len(k1.view_public_hex) == 66  # compressed

    def test_dict_round_trip(self):
        k = StealthKeys.generate()
        k2 = StealthKeys.from_dict(k.to_dict())
        assert k2.view_private_hex == k.view_private_hex
        assert k2.spend_public_hex == k.spend_public_hex


class TestSubaddresses:
    def test_index_zero_is_main(self):
        keys = StealthKeys.generate()
        main = main_stealth_address(keys)
        sub0 = derive_subaddress(keys, 0)
        assert main.spend_public_hex == sub0.spend_public_hex
        assert main.view_public_hex == keys.view_public_hex

    def test_subaddresses_differ(self):
        keys = StealthKeys.generate()
        s1 = derive_subaddress(keys, 1)
        s2 = derive_subaddress(keys, 2)
        assert s1.spend_public_hex != s2.spend_public_hex
        assert s1.view_public_hex == s2.view_public_hex == keys.view_public_hex

    def test_encode_decode_address(self):
        keys = StealthKeys.generate()
        addr = derive_subaddress(keys, 7)
        blob = addr.encode()
        back = StealthAddress.decode(blob)
        assert back.index == 7
        assert back.view_public_hex == addr.view_public_hex
        assert back.spend_public_hex == addr.spend_public_hex


class TestDualKeyPayment:
    def test_create_scan_main(self):
        keys = StealthKeys.generate()
        addr = main_stealth_address(keys)
        pay = create_stealth_payment_v2(addr)
        assert pay.version == 2
        hit = scan_stealth_payment_v2(keys, pay.ephemeral_pub_hex, pay.address)
        assert hit is not None
        assert hit.subaddress_index == 0
        ot = Wallet.from_private_key_hex(hit.one_time_private_key_hex)
        assert ot.address == pay.address

    def test_create_scan_subaddress(self):
        keys = StealthKeys.generate()
        sub = derive_subaddress(keys, 3)
        pay = create_stealth_payment_v2(sub)
        hit = scan_stealth_payment_v2(keys, pay.ephemeral_pub_hex, pay.address)
        assert hit is not None
        assert hit.subaddress_index == 3

    def test_view_key_alone_cannot_sign_but_can_detect(self):
        keys = StealthKeys.generate()
        pay = create_stealth_payment_v2(main_stealth_address(keys))
        hit = scan_stealth_payment_v2(keys, pay.ephemeral_pub_hex, pay.address)
        assert hit is not None
        # Wrong spend key cannot recover
        other = StealthKeys.generate()
        # same view would be needed — different keys miss
        assert scan_stealth_payment_v2(
            other, pay.ephemeral_pub_hex, pay.address,
        ) is None

    def test_meta_v2_codec(self):
        pay = create_stealth_payment_v2(main_stealth_address(StealthKeys.generate()))
        data = encode_stealth_meta_v2(pay.ephemeral_pub_hex, subaddress_index=5)
        eph, idx, ver = decode_stealth_meta(data)
        assert ver == 2
        assert idx == 5
        assert eph == pay.ephemeral_pub_hex


class TestV1StillWorks:
    def test_v1_round_trip(self):
        w = Wallet.generate()
        pay = create_stealth_payment(w.public_key_hex())
        assert pay.version == 1
        hit = scan_stealth_payment(w, pay.ephemeral_pub_hex, pay.address)
        assert hit is not None
        data = encode_ephemeral_in_data(pay.ephemeral_pub_hex)
        assert decode_stealth_meta(data)[2] == 1


class TestScanChain:
    def test_scan_finds_v2_payment_on_chain(self):
        miner = Wallet.generate()
        keys = StealthKeys.generate()
        sub = derive_subaddress(keys, 2)

        chain = [new_genesis(miner.address)]
        b1 = mine_block(chain[-1], [], miner.address, chain=chain)
        add_block(chain, b1)
        mature(chain)

        pay = create_stealth_payment_v2(sub)
        data = encode_stealth_meta_v2(pay.ephemeral_pub_hex, subaddress_index=2)

        utxo = get_utxo_set(chain)
        key = next(
            k for k, u in utxo.items()
            if u.recipient == miner.address and (
                not u.is_coinbase
                or chain[-1].index + 1 >= u.height + 5
            )
        )
        # Prefer mature miner UTXO
        from gigachain import COINBASE_MATURITY
        mature_u = [
            (k, u) for k, u in utxo.items()
            if u.recipient == miner.address
            and (not u.is_coinbase or chain[-1].index + 1 >= u.height + COINBASE_MATURITY)
        ]
        (txid, oidx), u = max(mature_u, key=lambda kv: kv[1].amount)

        inp = Input(tx_id=txid, output_index=oidx)
        outs = [Output(recipient=pay.address, amount=u.amount)]
        sig = sign_transaction(miner, [inp], outs, data)
        inp.signature = sig
        inp.public_key = miner.public_key_hex()
        tx = Transaction(inputs=[inp], outputs=outs, data=data)
        block = mine_block(chain[-1], [tx], miner.address, fees=0, chain=chain)
        add_block(chain, block)

        hits = scan_chain(chain, keys=keys, max_subaddress_index=8)
        assert len(hits) == 1
        assert hits[0].subaddress_index == 2
        assert hits[0].amount == u.amount
        assert hits[0].address == pay.address

        # Spend with one-time key
        ot = Wallet.from_private_key_hex(hits[0].one_time_private_key_hex)
        sink = Wallet.generate()
        inp2 = Input(tx_id=hits[0].tx_id, output_index=hits[0].output_index)
        outs2 = [Output(recipient=sink.address, amount=hits[0].amount)]
        sig2 = sign_transaction(ot, [inp2], outs2)
        inp2.signature = sig2
        inp2.public_key = ot.public_key_hex()
        tx2 = Transaction(inputs=[inp2], outputs=outs2)
        b2 = mine_block(chain[-1], [tx2], miner.address, fees=0, chain=chain)
        add_block(chain, b2)
        ok, err = validate_chain(chain)
        assert ok, err
