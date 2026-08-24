import time
from typing import Dict, List, Optional

from .block import (
    Block, Transaction, make_coinbase, compute_block_hash, meets_target,
    MAX_TXS_PER_BLOCK, MAX_BLOCK_BYTES, INITIAL_DIFFICULTY,
)
from .chain import block_size_bytes
from .difficulty import expected_difficulty


def mine_block(
    previous: Block,
    transactions: List[Transaction],
    miner_address: str,
    fees: int = 0,
    max_txs: int = MAX_TXS_PER_BLOCK,
    difficulty: Optional[int] = None,
    chain: Optional[List[Block]] = None,
    tx_fees: Optional[Dict[str, int]] = None,
) -> Block:
    """
    Mine a new block on top of `previous`.

    Builds a block candidate with a coinbase transaction prepended,
    then increments nonce until the block hash meets the difficulty target.

    Difficulty defaults to ``expected_difficulty(chain, next_height)`` when
    ``chain`` is provided; otherwise ``INITIAL_DIFFICULTY``.

    Transactions are included in order until MAX_TXS_PER_BLOCK or
    MAX_BLOCK_BYTES would be exceeded. A tx that does not fit is skipped so
    later smaller txs can still be included.

    If ``tx_fees`` is provided (tx_id → fee), the coinbase claims the sum of
    fees for the *included* set. Otherwise ``fees`` is used as-is; callers
    must then pass a list that already fits the caps.
    """
    index = previous.index + 1
    timestamp = int(time.time())

    if difficulty is None:
        if chain is not None:
            difficulty = expected_difficulty(chain, index)
        else:
            difficulty = INITIAL_DIFFICULTY

    def _fees_for(txs: List[Transaction]) -> int:
        if tx_fees is not None:
            return sum(int(tx_fees.get(tx.tx_id, 0)) for tx in txs)
        return 0

    # Select txs under count + size caps. Size is checked with a coinbase that
    # pays the fees of the trial set so the final block cannot overshoot.
    selected: List[Transaction] = []
    for tx in list(transactions)[:max_txs]:
        trial = selected + [tx]
        trial_fees = _fees_for(trial)
        coinbase = make_coinbase(miner_address, index, fees=trial_fees)
        provisional = Block(
            index=index,
            timestamp=timestamp,
            previous_hash=previous.hash,
            transactions=[coinbase] + trial,
            nonce=0,
        )
        if block_size_bytes(provisional) > MAX_BLOCK_BYTES:
            continue
        selected.append(tx)

    if tx_fees is not None:
        fees = _fees_for(selected)

    coinbase = make_coinbase(miner_address, index, fees)
    all_txs = [coinbase] + selected

    block = Block(
        index=index,
        timestamp=timestamp,
        previous_hash=previous.hash,
        transactions=all_txs,
        nonce=0,
    )

    # Mining loop: increment nonce until hash meets target.
    while not meets_target(block.hash, difficulty):
        block.nonce += 1
        block.hash = compute_block_hash(block)

    return block
