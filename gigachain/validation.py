"""
Shared transaction validation used by chain and mempool.

Keeps acceptance rules identical so the mempool never holds a transaction
that the chain would reject (and vice versa for non-context-specific rules).
"""

from typing import Optional, Set, Tuple, Union

from .block import Transaction, COINBASE_TX_ID, COINBASE_MATURITY, UTXO, Output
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


def _utxo_fields(utxo: Union[UTXO, Output]) -> Tuple[str, int, int, bool]:
    """Normalize UTXO or bare Output to (recipient, amount, height, is_coinbase)."""
    if isinstance(utxo, UTXO):
        return utxo.recipient, utxo.amount, utxo.height, utxo.is_coinbase
    return utxo.recipient, utxo.amount, 0, False


def validate_regular_transaction(
    tx: Transaction,
    utxo_set: dict,
    claimed: Optional[Set[tuple]] = None,
    spend_height: Optional[int] = None,
) -> Tuple[Optional[str], int]:
    """
    Validate a non-coinbase transaction against a UTXO set.

    Args:
        tx: Transaction to validate (must not be coinbase).
        utxo_set: Map (tx_id, out_idx) -> UTXO or Output.
        claimed: Optional set of UTXOs already spent in this block or mempool.
        spend_height: Block height where this tx would confirm (for maturity).
            If None, coinbase maturity is not checked (caller responsibility).

    Duplicate outpoints inside ``tx`` itself are rejected (they would
    double-count the UTXO and inflate supply).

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
    seen_in_tx: Set[tuple] = set()  # intra-tx duplicate outpoints

    for inp in tx.inputs:
        key = (inp.tx_id, inp.output_index)

        # Duplicate outpoints in one tx would count the same UTXO twice
        # (inflation). Also reject spends already claimed in this block/mempool.
        if key in claimed or key in seen_in_tx:
            return f"double-spend of {key}", 0
        seen_in_tx.add(key)

        if key not in utxo_set:
            return f"input {key} not in UTXO set", 0

        if not inp.signature or not inp.public_key:
            return f"input {key} is missing signature or public key", 0

        derived = public_key_hex_to_address(inp.public_key)
        if derived is None:
            return f"input {key} has invalid public key", 0

        recipient, amount, height, is_cb = _utxo_fields(utxo_set[key])
        if amount <= 0:
            return f"input {key} references non-positive UTXO amount", 0

        if is_cb and spend_height is not None:
            mature_at = height + COINBASE_MATURITY
            if spend_height < mature_at:
                return (
                    f"input {key} coinbase immature "
                    f"(spend height {spend_height}, mature at {mature_at})",
                    0,
                )

        if derived != recipient:
            return f"input {key} public key does not match UTXO recipient", 0

        if not verify_transaction_signature(
            inp.signature, inp.public_key, tx.inputs, tx.outputs, tx.data
        ):
            return f"input {key} has invalid signature", 0

        input_total += amount

    output_total = sum(o.amount for o in tx.outputs)
    if input_total < output_total:
        return "outputs exceed inputs", 0

    return None, input_total - output_total
