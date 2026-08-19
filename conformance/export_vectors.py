#!/usr/bin/env python3
"""Export named conformance vectors from the Python oracle.

Re-run:

    python3 conformance/export_vectors.py

Writes ``conformance/vectors/catalog.json`` and one JSON file per invariant.
Does not change consensus code. Signatures use RFC 6979 so a re-run is
byte-stable given the same gigachain package.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Iterable

from ecdsa.util import sigencode_der

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gigachain import (  # noqa: E402
    BLOCK_REWARD,
    COINBASE_MATURITY,
    COINBASE_TX_ID,
    DIFFICULTY_ADJUST_INTERVAL,
    INITIAL_DIFFICULTY,
    MAX_DIFFICULTY,
    MAX_INSCRIPTION_SIZE,
    MIN_DIFFICULTY,
    TARGET_BLOCK_TIME,
    Input,
    Output,
    Transaction,
    UTXO,
    Wallet,
    block_work,
    chain_work,
    compute_tx_id,
    expected_difficulty,
    is_better_chain,
    make_coinbase,
    make_inscription_tx,
    validate_inscription_data,
    validate_regular_transaction,
)
from gigachain.block import Block  # noqa: E402
from gigachain.serialization import tx_to_dict  # noqa: E402
from gigachain.wallet import _tx_signing_message, verify_transaction_signature  # noqa: E402

SCHEMA = "gigachain.conformance.vector/v0.1"
OUT_DIR = Path(__file__).resolve().parent / "vectors"

# Fixed test keys — not secret, labeled as such in every vector.
_PRIV = {
    "alice": "11" * 32,
    "bob": "22" * 32,
    "eve": "33" * 32,
    "miner": "44" * 32,
}

GENESIS_TS = 1_700_000_000


def _wallets() -> dict[str, Wallet]:
    return {name: Wallet.from_private_key_hex(priv) for name, priv in _PRIV.items()}


def dump_wallet(name: str, wallet: Wallet) -> dict[str, str]:
    return {
        "label": name,
        "note": "deterministic test key; not a secret",
        "private_key_hex": wallet.private_key_hex(),
        "public_key_hex": wallet.public_key_hex(),
        "address": wallet.address,
    }


def signing_preimage(inputs: list[Input], outputs: list[Output], data: str = "") -> dict[str, str]:
    msg = _tx_signing_message(inputs, outputs, data)
    return {
        "utf8": msg,
        "hex": msg.encode("utf-8").hex(),
    }


def sign_deterministic(wallet: Wallet, inputs: list[Input], outputs: list[Output], data: str = "") -> str:
    """RFC 6979 DER signature over the oracle signing preimage."""
    message = _tx_signing_message(inputs, outputs, data)
    sig = wallet._signing_key.sign_deterministic(
        message.encode("utf-8"),
        hashfunc=hashlib.sha256,
        sigencode=sigencode_der,
    )
    return sig.hex()


def attach_sig(wallet: Wallet, inputs: list[Input], outputs: list[Output], data: str = "") -> str:
    sig = sign_deterministic(wallet, inputs, outputs, data)
    pub = wallet.public_key_hex()
    for inp in inputs:
        inp.signature = sig
        inp.public_key = pub
    return sig


def dump_tx(tx: Transaction) -> dict[str, Any]:
    body = tx_to_dict(tx)
    body["tx_id"] = tx.tx_id
    body["signing_preimage"] = signing_preimage(tx.inputs, tx.outputs, tx.data)
    if tx.data:
        body["data_bytes"] = len(bytes.fromhex(tx.data))
    return body


def dump_utxo_set(utxos: dict) -> list[dict[str, Any]]:
    rows = []
    for (txid, vout), u in utxos.items():
        row = {
            "prev_txid": txid,
            "vout": vout,
            "recipient": u.recipient,
            "amount": u.amount,
        }
        if isinstance(u, UTXO):
            row["height"] = u.height
            row["is_coinbase"] = u.is_coinbase
        rows.append(row)
    return rows


def funding_utxo(wallet: Wallet, *, height: int = 1, amount: int = BLOCK_REWARD) -> tuple[str, dict]:
    """Synthetic mature-looking coinbase UTXO owned by ``wallet``."""
    cb = make_coinbase(wallet.address, height)
    key = (cb.tx_id, 0)
    utxos = {
        key: UTXO(
            recipient=wallet.address,
            amount=amount,
            height=height,
            is_coinbase=True,
        )
    }
    return cb.tx_id, utxos


def signed_spend(
    wallet: Wallet,
    prev_txid: str,
    vout: int,
    recipient: str,
    amount: int,
    data: str = "",
) -> Transaction:
    inp = Input(tx_id=prev_txid, output_index=vout)
    out = Output(recipient=recipient, amount=amount)
    attach_sig(wallet, [inp], [out], data)
    return Transaction(inputs=[inp], outputs=[out], data=data)


def oracle_check_tx(tx: Transaction, utxos: dict, spend_height: int) -> dict[str, Any]:
    err, fee = validate_regular_transaction(tx, utxos, spend_height=spend_height)
    return {"error": err, "fee": fee, "accepted": err is None}


def vector(
    *,
    id: str,
    rule: str,
    should_accept: bool,
    comment: str,
    source: str,
    fixtures: dict[str, Any],
    v1_notes: str,
) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "id": id,
        "rule": rule,
        "should_accept": should_accept,
        "comment": comment,
        "source": source,
        "v1_notes": v1_notes,
        "oracle_constants": {
            "BLOCK_REWARD": BLOCK_REWARD,
            "COINBASE_MATURITY": COINBASE_MATURITY,
            "MAX_INSCRIPTION_SIZE": MAX_INSCRIPTION_SIZE,
            "COINBASE_TX_ID": COINBASE_TX_ID,
            "INITIAL_DIFFICULTY": INITIAL_DIFFICULTY,
            "MIN_DIFFICULTY": MIN_DIFFICULTY,
            "MAX_DIFFICULTY": MAX_DIFFICULTY,
            "DIFFICULTY_ADJUST_INTERVAL": DIFFICULTY_ADJUST_INTERVAL,
            "TARGET_BLOCK_TIME": TARGET_BLOCK_TIME,
            "encoding": "python-v0.1-json",
        },
        "fixtures": fixtures,
    }


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise RuntimeError(f"oracle disagreed while exporting: {msg}")


# ---------------------------------------------------------------------------
# Per-invariant builders
# ---------------------------------------------------------------------------


def build_reject_negative_or_zero_output(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    prev, utxos = funding_utxo(alice)
    spend_height = 1 + COINBASE_MATURITY

    neg_outs = [
        Output(recipient="victim", amount=100),
        Output(recipient=alice.address, amount=-50),
    ]
    neg_inp = Input(tx_id=prev, output_index=0)
    attach_sig(alice, [neg_inp], neg_outs)
    neg_tx = Transaction(inputs=[neg_inp], outputs=neg_outs)
    neg_check = oracle_check_tx(neg_tx, utxos, spend_height)
    require(not neg_check["accepted"] and "positive" in (neg_check["error"] or ""), "negative output")

    zero_outs = [
        Output(recipient="x", amount=0),
        Output(recipient=alice.address, amount=BLOCK_REWARD),
    ]
    zero_inp = Input(tx_id=prev, output_index=0)
    attach_sig(alice, [zero_inp], zero_outs)
    zero_tx = Transaction(inputs=[zero_inp], outputs=zero_outs)
    zero_check = oracle_check_tx(zero_tx, utxos, spend_height)
    require(not zero_check["accepted"] and "positive" in (zero_check["error"] or ""), "zero output")

    return vector(
        id="reject-negative-or-zero-output",
        rule="CONSTITUTION.md §6.2",
        should_accept=False,
        comment="output amounts must be strictly positive; negative or zero is inflation / invalid",
        source="tests/test_hardening.py::TestPositiveAmounts",
        v1_notes="v1 also rejects outputs below dust (546 base units). Prototype has no dust floor.",
        fixtures={
            "wallets": [dump_wallet("alice", alice)],
            "utxo_set": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "cases": [
                {
                    "name": "negative_output",
                    "should_accept": False,
                    "expected_error_contains": "positive",
                    "tx": dump_tx(neg_tx),
                    "oracle": neg_check,
                },
                {
                    "name": "zero_output",
                    "should_accept": False,
                    "expected_error_contains": "positive",
                    "tx": dump_tx(zero_tx),
                    "oracle": zero_check,
                },
            ],
        },
    )


def build_reject_overspend(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    prev, utxos = funding_utxo(alice)
    spend_height = 1 + COINBASE_MATURITY
    tx = signed_spend(alice, prev, 0, "bob", BLOCK_REWARD + 1)
    check = oracle_check_tx(tx, utxos, spend_height)
    require(not check["accepted"] and "outputs exceed inputs" in (check["error"] or ""), "overspend")
    return vector(
        id="reject-overspend",
        rule="CONSTITUTION.md §3 / §6.2",
        should_accept=False,
        comment="sum(outputs) must not exceed sum(inputs); fee is inputs - outputs and cannot be negative",
        source="tests/test_chain.py::test_outputs_exceed_inputs_rejected",
        v1_notes="Amounts become base units (1 GIGA = 1e8). The inequality is unchanged.",
        fixtures={
            "wallets": [dump_wallet("alice", alice)],
            "utxo_set": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "input_sum": BLOCK_REWARD,
            "output_sum": BLOCK_REWARD + 1,
            "tx": dump_tx(tx),
            "oracle": check,
            "expected_error_contains": "outputs exceed inputs",
        },
    )


def build_coinbase_unique_per_height(w: dict[str, Wallet]) -> dict[str, Any]:
    miner = w["miner"]
    cb0 = make_coinbase(miner.address, 0)
    cb1 = make_coinbase(miner.address, 1)
    same_height = make_coinbase(miner.address, 0)
    require(cb0.tx_id != cb1.tx_id, "coinbase tx_id must differ by height")
    require(cb0.tx_id == same_height.tx_id, "same height + recipient must be stable")
    return vector(
        id="coinbase-unique-per-height",
        rule="CONSTITUTION.md §6.3",
        should_accept=True,
        comment="coinbase txid is unique per height because the dummy input encodes the block height",
        source="tests/test_chain.py::test_coinbase_tx_id_unique_per_block",
        v1_notes="v1 encodes height in the coinbase field (BIP34-equivalent). Prototype uses sentinel tx_id + output_index=height.",
        fixtures={
            "wallets": [dump_wallet("miner", miner)],
            "sentinel_prev_txid": COINBASE_TX_ID,
            "cases": [
                {"name": "height_0", "height": 0, "tx": dump_tx(cb0)},
                {"name": "height_1", "height": 1, "tx": dump_tx(cb1)},
            ],
            "same_height_same_txid": cb0.tx_id == same_height.tx_id,
            "distinct_heights_distinct_txid": cb0.tx_id != cb1.tx_id,
        },
    )


def build_coinbase_claims_fees_exactly(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    miner = w["miner"]
    prev, utxos = funding_utxo(alice)
    spend_height = 1 + COINBASE_MATURITY
    fee = 7
    spend = signed_spend(alice, prev, 0, "recipient", BLOCK_REWARD - fee)
    spend_check = oracle_check_tx(spend, utxos, spend_height)
    require(spend_check["accepted"] and spend_check["fee"] == fee, "fee-paying spend")

    exact = make_coinbase(miner.address, spend_height, fees=fee)
    under = make_coinbase(miner.address, spend_height, fees=0)
    over = make_coinbase(miner.address, spend_height, fees=fee + 3)
    expected = BLOCK_REWARD + fee
    require(exact.outputs[0].amount == expected, "exact coinbase")
    require(under.outputs[0].amount != expected, "understated")
    require(over.outputs[0].amount != expected, "overstated")

    return vector(
        id="coinbase-claims-fees-exactly",
        rule="CONSTITUTION.md §3 / §6.3",
        should_accept=True,
        comment="coinbase value must equal subsidy(height) + fees exactly; overpay or underpay is invalid",
        source="tests/test_fees.py::TestCoinbaseReward",
        v1_notes="Prototype subsidy is BLOCK_REWARD=50 display units. v1 subsidy is 5_000_000_000 base units before the first halving.",
        fixtures={
            "wallets": [dump_wallet("alice", alice), dump_wallet("miner", miner)],
            "utxo_set": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "subsidy": BLOCK_REWARD,
            "fee_paying_tx": dump_tx(spend),
            "oracle_fee": spend_check,
            "expected_coinbase_value": expected,
            "cases": [
                {
                    "name": "exact",
                    "should_accept": True,
                    "declared_fees": fee,
                    "coinbase": dump_tx(exact),
                },
                {
                    "name": "understated",
                    "should_accept": False,
                    "declared_fees": 0,
                    "expected_error_contains": "coinbase pays",
                    "coinbase": dump_tx(under),
                },
                {
                    "name": "overstated",
                    "should_accept": False,
                    "declared_fees": fee + 3,
                    "expected_error_contains": "coinbase pays",
                    "coinbase": dump_tx(over),
                },
            ],
        },
    )


def build_same_block_spend_ok(w: dict[str, Wallet]) -> dict[str, Any]:
    funded = w["miner"]
    alice = w["alice"]
    bob = w["bob"]
    prev, utxos = funding_utxo(funded)
    spend_height = 1 + COINBASE_MATURITY

    tx1 = signed_spend(funded, prev, 0, alice.address, BLOCK_REWARD)
    err1, fee1 = validate_regular_transaction(tx1, utxos, spend_height=spend_height)
    require(err1 is None, f"tx1: {err1}")

    working = dict(utxos)
    working.pop((prev, 0))
    working[(tx1.tx_id, 0)] = UTXO(
        recipient=alice.address,
        amount=BLOCK_REWARD,
        height=spend_height,
        is_coinbase=False,
    )
    claimed = {(prev, 0)}
    tx2 = signed_spend(alice, tx1.tx_id, 0, bob.address, BLOCK_REWARD)
    err2, fee2 = validate_regular_transaction(tx2, working, claimed, spend_height=spend_height)
    require(err2 is None, f"tx2 same-block: {err2}")

    return vector(
        id="same-block-spend-ok",
        rule="CONSTITUTION.md §6.2",
        should_accept=True,
        comment="later tx in the same block may spend an earlier tx's output; order of application is block order",
        source="tests/test_consensus.py::TestSameBlockChaining",
        v1_notes="Kept in v1. Coinbase still cannot be spent in its own block.",
        fixtures={
            "wallets": [
                dump_wallet("funded", funded),
                dump_wallet("alice", alice),
                dump_wallet("bob", bob),
            ],
            "utxo_set_before_block": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "txs_in_block_order": [dump_tx(tx1), dump_tx(tx2)],
            "oracle": {
                "tx1": {"error": err1, "fee": fee1, "accepted": True},
                "tx2": {"error": err2, "fee": fee2, "accepted": True},
            },
            "expected_final_output": {
                "prev_txid": tx2.tx_id,
                "vout": 0,
                "recipient": bob.address,
                "amount": BLOCK_REWARD,
            },
        },
    )


def build_coinbase_immature_reject(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    create_height = 1
    prev, utxos = funding_utxo(alice, height=create_height)
    immature_height = create_height + 1
    mature_at = create_height + COINBASE_MATURITY
    tx = signed_spend(alice, prev, 0, "bob", BLOCK_REWARD)

    bad = oracle_check_tx(tx, utxos, immature_height)
    good = oracle_check_tx(tx, utxos, mature_at)
    require(not bad["accepted"] and "immature" in (bad["error"] or ""), "immature")
    require(good["accepted"], "mature spend must pass the same tx")

    return vector(
        id="coinbase-immature-reject",
        rule="CONSTITUTION.md §6.3",
        should_accept=False,
        comment="coinbase outputs cannot be spent until creation_height + COINBASE_MATURITY",
        source="tests/test_consensus.py::TestCoinbaseMaturity",
        v1_notes="Prototype COINBASE_MATURITY=5. v1 maturity is 100. Replay must use the constant in this file, then retarget to 100 for mainnet.",
        fixtures={
            "wallets": [dump_wallet("alice", alice)],
            "coinbase_maturity": COINBASE_MATURITY,
            "utxo_set": dump_utxo_set(utxos),
            "tx": dump_tx(tx),
            "cases": [
                {
                    "name": "immature",
                    "should_accept": False,
                    "spend_height": immature_height,
                    "mature_at": mature_at,
                    "expected_error_contains": "immature",
                    "oracle": bad,
                },
                {
                    "name": "mature",
                    "should_accept": True,
                    "spend_height": mature_at,
                    "oracle": good,
                },
            ],
        },
    )


def build_txid_excludes_signatures(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    inp = Input(tx_id="aa" * 32, output_index=0)
    out = Output(recipient="bob", amount=10)
    unsigned = Transaction(inputs=[inp], outputs=[out])
    txid_before = unsigned.tx_id

    attach_sig(alice, [inp], [out])
    signed = Transaction(inputs=[inp], outputs=[out])
    garbage = Input(tx_id="aa" * 32, output_index=0, signature="deadsig", public_key="deadkey")
    with_garbage = Transaction(inputs=[garbage], outputs=[out])

    require(signed.tx_id == txid_before, "txid must ignore real signatures")
    require(with_garbage.tx_id == txid_before, "txid must ignore garbage signature fields")
    require(compute_tx_id(signed) == signed.tx_id, "recompute")

    return vector(
        id="txid-excludes-signatures",
        rule="CONSTITUTION.md §6.1",
        should_accept=True,
        comment="txid is the hash of the signing-relevant serialization excluding signatures",
        source="tests/test_wallet.py::test_signatures_excluded_from_tx_id",
        v1_notes="Prototype hashes a UTF-8 preimage with SHA-256. v1 is double-SHA-256 of a binary encoding. Signatures still never enter the preimage.",
        fixtures={
            "wallets": [dump_wallet("alice", alice)],
            "unsigned": dump_tx(unsigned),
            "signed": dump_tx(signed),
            "garbage_sig_fields": dump_tx(with_garbage),
            "txid": txid_before,
            "all_three_txid_equal": True,
        },
    )


def build_inscription_max_520(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    prev, utxos = funding_utxo(alice)
    spend_height = 1 + COINBASE_MATURITY
    at_limit = b"x" * MAX_INSCRIPTION_SIZE
    over = b"x" * (MAX_INSCRIPTION_SIZE + 1)

    inp_ok = Input(tx_id=prev, output_index=0)
    out_ok = Output(recipient=alice.address, amount=BLOCK_REWARD)
    tx_ok = make_inscription_tx([inp_ok], [out_ok], at_limit)
    attach_sig(alice, tx_ok.inputs, tx_ok.outputs, tx_ok.data)
    # Re-wrap so signature fields are on the stored object
    tx_ok = Transaction(inputs=tx_ok.inputs, outputs=tx_ok.outputs, data=tx_ok.data)
    ok_check = oracle_check_tx(tx_ok, utxos, spend_height)
    require(ok_check["accepted"], f"520-byte inscription: {ok_check['error']}")
    require(validate_inscription_data(tx_ok.data) is None, "inscription helper")

    over_hex = over.hex()
    over_err = validate_inscription_data(over_hex)
    require(over_err is not None and "exceeds" in over_err, "521-byte inscription")

    ctor_err = None
    try:
        make_inscription_tx([Input(tx_id=prev, output_index=0)], [out_ok], over)
    except ValueError as e:
        ctor_err = str(e)
    require(ctor_err is not None and "maximum is" in ctor_err, "constructor cap")

    return vector(
        id="inscription-max-520",
        rule="CONSTITUTION.md §6.4",
        should_accept=True,
        comment="inscription payload is 0–520 bytes; 520 is accepted, 521 is rejected",
        source="tests/test_inscriptions.py::TestMakeInscriptionTx / TestInscriptionInBlock",
        v1_notes="520-byte cap is kept in v1.",
        fixtures={
            "wallets": [dump_wallet("alice", alice)],
            "max_bytes": MAX_INSCRIPTION_SIZE,
            "utxo_set": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "cases": [
                {
                    "name": "at_limit_520",
                    "should_accept": True,
                    "data_hex": tx_ok.data,
                    "data_len_bytes": MAX_INSCRIPTION_SIZE,
                    "tx": dump_tx(tx_ok),
                    "oracle": ok_check,
                },
                {
                    "name": "over_limit_521",
                    "should_accept": False,
                    "data_hex": over_hex,
                    "data_len_bytes": MAX_INSCRIPTION_SIZE + 1,
                    "expected_error_contains": "exceeds",
                    "validate_inscription_data": over_err,
                    "make_inscription_tx_error": ctor_err,
                },
            ],
        },
    )


def build_inscription_in_txid(w: dict[str, Wallet]) -> dict[str, Any]:
    inp = Input(tx_id="aa" * 32, output_index=0)
    out = Output(recipient="alice", amount=10)
    hello = make_inscription_tx([inp], [out], b"hello")
    hello2 = make_inscription_tx([inp], [out], b"hello")
    world = make_inscription_tx([inp], [out], b"world")
    empty = make_inscription_tx([inp], [out], b"")
    plain = Transaction(inputs=[inp], outputs=[out])

    require(hello.tx_id == hello2.tx_id, "same data")
    require(hello.tx_id != world.tx_id, "different data")
    require(plain.tx_id != hello.tx_id, "empty vs data")
    require(empty.tx_id == plain.tx_id, "empty inscription == no data field")
    require(hello.tx_id == compute_tx_id(hello), "stable recompute")

    return vector(
        id="inscription-in-txid",
        rule="CONSTITUTION.md §6.1 / §6.4",
        should_accept=True,
        comment="optional data is committed in txid and in the signature preimage",
        source="tests/test_inscriptions.py::TestTxIdWithData",
        v1_notes="Kept. Encoding of the data field becomes binary; the commitment remains.",
        fixtures={
            "same_data_same_txid": hello.tx_id == hello2.tx_id,
            "different_data_different_txid": hello.tx_id != world.tx_id,
            "empty_equals_plain": empty.tx_id == plain.tx_id,
            "cases": [
                {"name": "hello", "data_utf8": "hello", "tx": dump_tx(hello)},
                {"name": "hello_again", "data_utf8": "hello", "tx": dump_tx(hello2)},
                {"name": "world", "data_utf8": "world", "tx": dump_tx(world)},
                {"name": "empty_inscription", "data_utf8": "", "tx": dump_tx(empty)},
                {"name": "plain", "data_utf8": "", "tx": dump_tx(plain)},
            ],
        },
    )


def _header(block: Block, chain_prefix: list[Block]) -> dict[str, Any]:
    height = block.index
    diff = 0 if height == 0 else expected_difficulty(chain_prefix, height)
    work = 0 if height == 0 else block_work(diff)
    return {
        "index": block.index,
        "timestamp": block.timestamp,
        "previous_hash": block.previous_hash,
        "nonce": block.nonce,
        "merkle_root": block.merkle_root,
        "hash": block.hash,
        "difficulty": diff,
        "work": work,
        "coinbase_tx_id": block.transactions[0].tx_id,
    }


def _coinbase_block(index: int, timestamp: int, previous_hash: str, miner: str) -> Block:
    return Block(
        index=index,
        timestamp=timestamp,
        previous_hash=previous_hash,
        transactions=[make_coinbase(miner, index)],
        nonce=0,
    )


def build_better_chain_is_more_work(w: dict[str, Wallet]) -> dict[str, Any]:
    miner = w["miner"].address
    genesis = _coinbase_block(0, GENESIS_TS, "0" * 64, miner)

    high = [genesis]
    for i in range(1, DIFFICULTY_ADJUST_INTERVAL + 2):
        high.append(_coinbase_block(i, GENESIS_TS, high[-1].hash, miner))

    low = [genesis]
    for i in range(1, DIFFICULTY_ADJUST_INTERVAL + 6):
        low.append(_coinbase_block(i, GENESIS_TS + i * 1000, low[-1].hash, miner))

    high_work = chain_work(high)
    low_work = chain_work(low)
    require(len(low) > len(high), "low chain is longer")
    require(high_work > low_work, "high chain has more work")
    require(is_better_chain(high, low), "more work wins")
    require(not is_better_chain(low, high), "less work loses")

    return vector(
        id="better-chain-is-more-work",
        rule="CONSTITUTION.md §4",
        should_accept=True,
        comment="most cumulative work wins; a shorter high-work chain beats a longer low-work chain",
        source="tests/test_work_privacy.py::TestChainWork",
        v1_notes=(
            "Prototype work is 16**leading_hex_zeros from timestamp windows. "
            "v1 work is 2**256/(target+1) with nBits and no difficulty clamp. "
            "The selection key (work, not length) is unchanged."
        ),
        fixtures={
            "work_formula_prototype": "block_work(d) = 16 ** d; genesis work = 0",
            "work_formula_v1": "2**256 / (target + 1)",
            "high_work_chain": {
                "length": len(high),
                "total_work": high_work,
                "headers": [_header(b, high[:i]) for i, b in enumerate(high)],
            },
            "low_work_chain": {
                "length": len(low),
                "total_work": low_work,
                "headers": [_header(b, low[:i]) for i, b in enumerate(low)],
            },
            "oracle": {
                "high_work": high_work,
                "low_work": low_work,
                "high_is_better": True,
                "length_low_greater": True,
            },
        },
    )


def build_reject_bad_sig(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    prev, utxos = funding_utxo(alice)
    spend_height = 1 + COINBASE_MATURITY
    inp = Input(
        tx_id=prev,
        output_index=0,
        signature="00" * 71,
        public_key=alice.public_key_hex(),
    )
    out = Output(recipient="bob", amount=BLOCK_REWARD)
    tx = Transaction(inputs=[inp], outputs=[out])
    check = oracle_check_tx(tx, utxos, spend_height)
    require(not check["accepted"] and "invalid signature" in (check["error"] or ""), "bad sig")
    require(
        not verify_transaction_signature(
            inp.signature, inp.public_key, tx.inputs, tx.outputs, tx.data
        ),
        "verify helper",
    )
    return vector(
        id="reject-bad-sig",
        rule="CONSTITUTION.md §6.2",
        should_accept=False,
        comment="spend must carry a valid secp256k1 ECDSA signature over the signing preimage",
        source="tests/test_wallet.py::test_invalid_signature_rejected",
        v1_notes="Prototype uses pure-Python ecdsa. v1 requires libsecp256k1. The accept/reject invariant is the same.",
        fixtures={
            "wallets": [dump_wallet("alice", alice)],
            "utxo_set": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "tx": dump_tx(tx),
            "oracle": check,
            "expected_error_contains": "invalid signature",
        },
    )


def build_reject_wrong_pubkey(w: dict[str, Wallet]) -> dict[str, Any]:
    alice = w["alice"]
    eve = w["eve"]
    bob = w["bob"]
    prev, utxos = funding_utxo(alice)
    spend_height = 1 + COINBASE_MATURITY
    tx = signed_spend(eve, prev, 0, bob.address, BLOCK_REWARD)
    check = oracle_check_tx(tx, utxos, spend_height)
    require(
        not check["accepted"] and "does not match UTXO recipient" in (check["error"] or ""),
        "wrong pubkey",
    )
    return vector(
        id="reject-wrong-pubkey",
        rule="CONSTITUTION.md §6.2",
        should_accept=False,
        comment="provided pubkey must hash to the UTXO address; a valid signature from a different key is not a spend",
        source="tests/test_wallet.py::test_wrong_key_tx_rejected",
        v1_notes="Prototype address is SHA256(compressed_pubkey)[:40]. v1 is bech32 HASH160. Matching rule is unchanged.",
        fixtures={
            "wallets": [
                dump_wallet("alice", alice),
                dump_wallet("eve", eve),
                dump_wallet("bob", bob),
            ],
            "utxo_set": dump_utxo_set(utxos),
            "spend_height": spend_height,
            "tx": dump_tx(tx),
            "oracle": check,
            "expected_error_contains": "does not match UTXO recipient",
            "utxo_address": alice.address,
            "provided_pubkey_address": eve.address,
        },
    )


BUILDERS = [
    build_reject_negative_or_zero_output,
    build_reject_overspend,
    build_coinbase_unique_per_height,
    build_coinbase_claims_fees_exactly,
    build_same_block_spend_ok,
    build_coinbase_immature_reject,
    build_txid_excludes_signatures,
    build_inscription_max_520,
    build_inscription_in_txid,
    build_better_chain_is_more_work,
    build_reject_bad_sig,
    build_reject_wrong_pubkey,
]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")


def catalog_entry(vec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": vec["id"],
        "file": f"{vec['id']}.json",
        "rule": vec["rule"],
        "should_accept": vec["should_accept"],
        "comment": vec["comment"],
        "source": vec["source"],
    }


def export(out_dir: Path = OUT_DIR) -> list[Path]:
    wallets = _wallets()
    vectors = [builder(wallets) for builder in BUILDERS]
    seen: set[str] = set()
    written: list[Path] = []
    for vec in vectors:
        if vec["id"] in seen:
            raise RuntimeError(f"duplicate vector id {vec['id']}")
        seen.add(vec["id"])
        path = out_dir / f"{vec['id']}.json"
        write_json(path, vec)
        written.append(path)

    catalog = {
        "schema": SCHEMA,
        "constitution": "docs/CONSTITUTION.md",
        "oracle": "gigachain/ (Python v0.1)",
        "regenerate": "python3 conformance/export_vectors.py",
        "note": (
            "Logical rules shared with the Python oracle. Encoding, PoW, "
            "maturity (5→100), and address format change for v1; see each "
            "vector's v1_notes. Stealth stays wallet-only and is not listed."
        ),
        "count": len(vectors),
        "vectors": [catalog_entry(v) for v in vectors],
    }
    catalog_path = out_dir / "catalog.json"
    write_json(catalog_path, catalog)
    written.append(catalog_path)
    return written


def main(argv: Iterable[str] | None = None) -> int:
    del argv
    paths = export()
    print(f"wrote {len(paths)} files under {OUT_DIR}")
    for p in paths:
        print(f"  {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
