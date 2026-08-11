"""
Mempool — Phase 4.5

Holds valid unconfirmed transactions waiting to be mined into a block.

Acceptance rules (shared with chain via validation.validate_regular_transaction):
  1. Not a coinbase transaction
  2. Not already in the mempool (duplicate)
  3. All inputs exist in the current UTXO set
  4. No input is already claimed by another mempool transaction
  5. Signature and public key present on every input
  6. Public key derives to the UTXO's recipient address
  7. Signature valid over the transaction content
  8. sum(input amounts) >= sum(output amounts)
  9. All output amounts positive; inscription data within size limit

The mempool does not persist. It is rebuilt from broadcast transactions
between restarts. After a block is accepted, mined transactions are removed.
After a chain replacement, all transactions are revalidated against the new
UTXO set and any that are no longer valid are dropped.
"""

import threading
from typing import Optional, Tuple

from .block import Transaction, MAX_MEMPOOL_SIZE
from .validation import is_coinbase, validate_regular_transaction


class Mempool:
    def __init__(self, max_size: int = MAX_MEMPOOL_SIZE):
        self._txs: dict[str, Transaction] = {}          # tx_id -> Transaction
        self._claimed: set[tuple[str, int]] = set()     # UTXOs spoken for by mempool txs
        self._fees: dict[str, int] = {}                 # tx_id -> fee (inputs - outputs)
        self._max_size = max_size
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Add
    # ------------------------------------------------------------------

    def add(
        self,
        tx: Transaction,
        utxo_set: dict,
        spend_height: Optional[int] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Validate and add a transaction.

        utxo_set is the current confirmed UTXO set (from get_utxo_set(chain)).
        spend_height is the height where the tx would confirm (tip+1); used for
        coinbase maturity. If omitted, maturity is not checked here.
        Returns (True, None) on success or (False, reason) on rejection.
        """
        with self._lock:
            if is_coinbase(tx):
                return False, "coinbase transactions are not accepted into the mempool"

            if tx.tx_id in self._txs:
                return False, "duplicate transaction"

            if len(self._txs) >= self._max_size:
                return False, f"mempool is full ({self._max_size} transactions)"

            error, fee = validate_regular_transaction(
                tx, utxo_set, self._claimed, spend_height=spend_height,
            )
            if error:
                return False, error

            # Accept
            self._txs[tx.tx_id] = tx
            self._fees[tx.tx_id] = fee
            for inp in tx.inputs:
                self._claimed.add((inp.tx_id, inp.output_index))

            return True, None

    # ------------------------------------------------------------------
    # Remove
    # ------------------------------------------------------------------

    def remove(self, tx_ids: list[str]) -> None:
        """Remove transactions by tx_id. Called after a block is accepted."""
        with self._lock:
            for tx_id in tx_ids:
                tx = self._txs.pop(tx_id, None)
                if tx:
                    self._fees.pop(tx_id, None)
                    for inp in tx.inputs:
                        self._claimed.discard((inp.tx_id, inp.output_index))

    def revalidate(self, utxo_set: dict, spend_height: Optional[int] = None) -> None:
        """
        Drop any mempool transactions that fail validation against the new UTXO set.
        Called after a chain replacement so stale transactions don't linger.
        """
        with self._lock:
            stale = []
            for tx_id, tx in self._txs.items():
                other_claimed = {
                    (i.tx_id, i.output_index)
                    for other_id, other_tx in self._txs.items()
                    if other_id != tx_id
                    for i in other_tx.inputs
                }
                error, fee = validate_regular_transaction(
                    tx, utxo_set, other_claimed, spend_height=spend_height,
                )
                if error:
                    stale.append(tx_id)
                else:
                    self._fees[tx_id] = fee

            for tx_id in stale:
                tx = self._txs.pop(tx_id)
                self._fees.pop(tx_id, None)
                for inp in tx.inputs:
                    self._claimed.discard((inp.tx_id, inp.output_index))

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    def get_transactions(self) -> list[Transaction]:
        """Return pending transactions sorted by fee descending (highest fee first)."""
        with self._lock:
            return sorted(
                self._txs.values(),
                key=lambda tx: self._fees.get(tx.tx_id, 0),
                reverse=True,
            )

    def get_fee(self, tx_id: str) -> int:
        """Return the fee for a mempool transaction, or 0 if not found."""
        with self._lock:
            return self._fees.get(tx_id, 0)

    def contains(self, tx_id: str) -> bool:
        with self._lock:
            return tx_id in self._txs

    def size(self) -> int:
        with self._lock:
            return len(self._txs)
