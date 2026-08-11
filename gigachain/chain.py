import json
import time
from typing import Optional, Tuple

from .block import (
    Block, Transaction, Output, UTXO,
    compute_block_hash, compute_merkle_root,
    meets_target, COINBASE_TX_ID, BLOCK_REWARD,
    MAX_FUTURE_SKEW, MAX_TXS_PER_BLOCK, MAX_BLOCK_BYTES,
)
from .difficulty import expected_difficulty
from .validation import is_coinbase, validate_regular_transaction
from .serialization import block_to_dict


# ---------------------------------------------------------------------------
# UTXO set
# ---------------------------------------------------------------------------

def get_utxo_set(chain: list[Block]) -> dict[tuple[str, int], UTXO]:
    """
    Derive the UTXO set from genesis to tip.

    Each entry includes height and coinbase flag for maturity checks.
    """
    utxos: dict[tuple[str, int], UTXO] = {}
    for block in chain:
        for tx in block.transactions:
            cb = is_coinbase(tx)
            for idx, output in enumerate(tx.outputs):
                utxos[(tx.tx_id, idx)] = UTXO(
                    recipient=output.recipient,
                    amount=output.amount,
                    height=block.index,
                    is_coinbase=cb,
                )
            for inp in tx.inputs:
                if inp.tx_id != COINBASE_TX_ID:
                    utxos.pop((inp.tx_id, inp.output_index), None)
    return utxos


def block_size_bytes(block: Block) -> int:
    """JSON-serialized size of a block (transport / storage estimate)."""
    return len(json.dumps(block_to_dict(block), separators=(",", ":")).encode("utf-8"))


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def _validate_block(
    block: Block,
    previous: Optional[Block],
    utxos_before_block: dict,
    chain_before: list[Block],
) -> Optional[str]:
    """Return an error string or None if valid."""

    # Genesis rules
    if previous is None:
        if block.index != 0:
            return f"block {block.index}: genesis must have index 0"
        if block.previous_hash != "0" * 64:
            return f"block {block.index}: genesis previous_hash must be 64 zeros"
    else:
        if block.index != previous.index + 1:
            return f"block {block.index}: expected index {previous.index + 1}"
        if block.previous_hash != previous.hash:
            return f"block {block.index}: previous_hash mismatch"
        if block.timestamp < previous.timestamp:
            return f"block {block.index}: timestamp must not decrease"

    # Reject timestamps too far in the future (applies to all blocks)
    now = int(time.time())
    if block.timestamp > now + MAX_FUTURE_SKEW:
        return (
            f"block {block.index}: timestamp {block.timestamp} is more than "
            f"{MAX_FUTURE_SKEW}s ahead of local time"
        )

    # Hash integrity — always recompute, never trust stored value
    expected_hash = compute_block_hash(block)
    if block.hash != expected_hash:
        return f"block {block.index}: hash mismatch"

    # Difficulty target — enforced on all blocks except genesis
    if previous is not None:
        diff = expected_difficulty(chain_before, block.index)
        if not meets_target(block.hash, diff):
            return (
                f"block {block.index}: hash does not meet difficulty target "
                f"({diff} leading zeros)"
            )

    # Merkle root integrity
    expected_merkle = compute_merkle_root(block.transactions)
    if block.merkle_root != expected_merkle:
        return f"block {block.index}: merkle_root mismatch"

    # Serialized size cap
    size = block_size_bytes(block)
    if size > MAX_BLOCK_BYTES:
        return (
            f"block {block.index}: serialized size {size} exceeds "
            f"MAX_BLOCK_BYTES ({MAX_BLOCK_BYTES})"
        )

    # Transactions: must have at least one; first must be coinbase
    if not block.transactions:
        return f"block {block.index}: must have at least one transaction (coinbase)"
    if not is_coinbase(block.transactions[0]):
        return f"block {block.index}: first transaction must be a coinbase"

    # Coinbase input must encode this block's index
    coinbase_height = block.transactions[0].inputs[0].output_index
    if coinbase_height != block.index:
        return f"block {block.index}: coinbase input encodes wrong block height ({coinbase_height})"

    # Coinbase outputs must be positive
    coinbase = block.transactions[0]
    for out in coinbase.outputs:
        if out.amount <= 0:
            return f"block {block.index}: coinbase output amount must be positive, got {out.amount}"

    # Cap non-coinbase transactions per block
    non_coinbase = block.transactions[1:]
    if len(non_coinbase) > MAX_TXS_PER_BLOCK:
        return (
            f"block {block.index}: too many transactions "
            f"({len(non_coinbase)} > {MAX_TXS_PER_BLOCK})"
        )

    # Working UTXO set: allows same-block chaining (later txs spend earlier ones).
    # This block's coinbase is NOT added until after the block is accepted.
    working: dict = dict(utxos_before_block)
    spent_in_block: set[tuple[str, int]] = set()
    total_fees = 0

    for tx in non_coinbase:
        if is_coinbase(tx):
            return f"block {block.index}: only first transaction may be coinbase"

        error, fee = validate_regular_transaction(
            tx, working, spent_in_block, spend_height=block.index,
        )
        if error:
            return f"block {block.index} tx {tx.tx_id}: {error}"

        # Apply tx to working set
        for inp in tx.inputs:
            key = (inp.tx_id, inp.output_index)
            spent_in_block.add(key)
            working.pop(key, None)
        for idx, out in enumerate(tx.outputs):
            working[(tx.tx_id, idx)] = UTXO(
                recipient=out.recipient,
                amount=out.amount,
                height=block.index,
                is_coinbase=False,
            )
        total_fees += fee

    # Coinbase reward must equal BLOCK_REWARD + total fees collected
    coinbase_total = sum(o.amount for o in coinbase.outputs)
    expected_reward = BLOCK_REWARD + total_fees
    if coinbase_total != expected_reward:
        return (
            f"block {block.index}: coinbase pays {coinbase_total}, "
            f"expected {expected_reward} (reward {BLOCK_REWARD} + fees {total_fees})"
        )

    return None


# ---------------------------------------------------------------------------
# Chain validation
# ---------------------------------------------------------------------------

def validate_chain(chain: list[Block]) -> Tuple[bool, Optional[str]]:
    """Validate every block from genesis to tip. Returns (ok, error_or_None)."""
    utxos: dict[tuple[str, int], UTXO] = {}
    for i, block in enumerate(chain):
        previous = chain[i - 1] if i > 0 else None
        chain_before = chain[:i]
        error = _validate_block(block, previous, utxos, chain_before)
        if error:
            return False, error
        # Advance UTXO set past this block
        for tx in block.transactions:
            cb = is_coinbase(tx)
            for idx, output in enumerate(tx.outputs):
                utxos[(tx.tx_id, idx)] = UTXO(
                    recipient=output.recipient,
                    amount=output.amount,
                    height=block.index,
                    is_coinbase=cb,
                )
            for inp in tx.inputs:
                if inp.tx_id != COINBASE_TX_ID:
                    utxos.pop((inp.tx_id, inp.output_index), None)
    return True, None


# ---------------------------------------------------------------------------
# Chain operations
# ---------------------------------------------------------------------------

def add_block(chain: list[Block], block: Block) -> None:
    """Validate and append block. Raises ValueError if invalid."""
    utxos = get_utxo_set(chain)
    previous = chain[-1] if chain else None
    error = _validate_block(block, previous, utxos, chain)
    if error:
        raise ValueError(error)
    chain.append(block)


def get_block(chain: list[Block], index: int) -> Block:
    if index < 0 or index >= len(chain):
        raise IndexError(f"no block at index {index}")
    return chain[index]


def last_block(chain: list[Block]) -> Block:
    if not chain:
        raise IndexError("chain is empty")
    return chain[-1]
