"""
Shared transaction validation used by chain and mempool.

Keeps acceptance rules identical so the mempool never holds a transaction
that the chain would reject (and vice versa for non-context-specific rules).
"""

from typing import Optional, Set, Tuple

from .block import Transaction, COINBASE_TX_ID
from .inscription import MAX_INSCRIPTION_SIZE
from .wallet import verify_transaction_signature, public_key_hex_to_address


def is_coinbase(tx: Transaction) -> bool:
    """A coinbase transaction has exactly one input with the sentinel tx_id."""
    return len(tx.inputs) == 1 and tx.inputs[0].tx_id == COINBASE_TX_ID


def validate_inscription_data(data: str) -> Optional[str]:
    """
    Validate optional inscription hex payload.

    Returns an error string, or None if valid / empty.
    """
    if not data:
        return None
    try:
        raw = bytes.fromhex(data)
    except ValueError:
        return "inscription data is not valid hex"
    if len(raw) > MAX_INSCRIPTION_SIZE:
        return f"inscription data exceeds {MAX_INSCRIPTION_SIZE} bytes"
    return None


def validate_regular_transaction(
    tx: Transaction,
    utxo_set: dict,
    claimed: Optional[Set[tuple]] = None,
) -> Tuple[Optional[str], int]:
    """
    Validate a non-coinbase transaction against a UTXO set.

    Args:
        tx: Transaction to validate (must not be coinbase).
        utxo_set: Confirmed (or pre-block) UTXO map (tx_id, out_idx) -> Output.
        claimed: Optional set of UTXOs already spent in this block or mempool.

    Returns:
        (None, fee) on success, or (error_string, 0) on failure.
        Does not mutate ``claimed``; the caller adds inputs on accept.
    """
    if is_coinbase(tx):
        return "coinbase transactions are not valid as regular transactions", 0

    if not tx.inputs:
        return "transaction has no inputs", 0

    err = validate_inscription_data(tx.data)
    if err:
        return err, 0

    for out in tx.outputs:
        if out.amount <= 0:
            return f"output amount must be positive, got {out.amount}", 0

    claimed = claimed or set()
    input_total = 0

    for inp in tx.inputs:
        key = (inp.tx_id, inp.output_index)

        if key not in utxo_set:
            return f"input {key} not in UTXO set", 0

        if key in claimed:
            return f"double-spend of {key}", 0

        if not inp.signature or not inp.public_key:
            return f"input {key} is missing signature or public key", 0

        derived = public_key_hex_to_address(inp.public_key)
        if derived is None:
            return f"input {key} has invalid public key", 0

        utxo = utxo_set[key]
        if utxo.amount <= 0:
            return f"input {key} references non-positive UTXO amount", 0

        if derived != utxo.recipient:
            return f"input {key} public key does not match UTXO recipient", 0

        if not verify_transaction_signature(
            inp.signature, inp.public_key, tx.inputs, tx.outputs, tx.data
        ):
            return f"input {key} has invalid signature", 0

        input_total += utxo.amount

    output_total = sum(o.amount for o in tx.outputs)
    if input_total < output_total:
        return "outputs exceed inputs", 0

    return None, input_total - output_total
