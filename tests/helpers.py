"""Shared test helpers for maturity, mining, and funding."""

from gigachain import (
    Wallet, new_genesis, mine_block, add_block, get_utxo_set,
    sign_transaction, COINBASE_MATURITY, BLOCK_REWARD,
)
from gigachain.block import Input, Output, Transaction


def mine_empty(chain, n: int = 1, miner: str = "miner") -> None:
    """Mine n empty blocks onto chain (in place), using correct difficulty."""
    for _ in range(n):
        block = mine_block(chain[-1], [], miner, chain=chain)
        add_block(chain, block)


def mature(chain, miner: str = "miner") -> None:
    """
    Mine enough empty blocks so existing coinbases are mature for the next block.

    Coinbase at height H is spendable at height >= H + COINBASE_MATURITY.
    After funding at tip H, we need tip to reach H + MATURITY - 1 so the next
    block is at H + MATURITY.
    """
    if COINBASE_MATURITY <= 1:
        return
    mine_empty(chain, COINBASE_MATURITY - 1, miner=miner)


def funded_wallet_and_chain(mature_funds: bool = True):
    """
    Return (wallet, chain) with wallet owning a coinbase UTXO.

    If mature_funds is True (default), extra empty blocks are mined so the
    coinbase can be spent in the next block.
    """
    wallet = Wallet.generate()
    chain = [new_genesis("genesis_miner")]
    block1 = mine_block(chain[-1], [], wallet.address, chain=chain)
    add_block(chain, block1)
    if mature_funds:
        mature(chain, miner="maturity_miner")
    return wallet, chain


def signed_spend(wallet, utxo_tx_id, utxo_out_idx, recipient, amount, data=""):
    inp = Input(tx_id=utxo_tx_id, output_index=utxo_out_idx)
    out = Output(recipient=recipient, amount=amount)
    sig = sign_transaction(wallet, [inp], [out], data)
    inp.signature = sig
    inp.public_key = wallet.public_key_hex()
    return Transaction(inputs=[inp], outputs=[out], data=data)


def wallet_coinbase_id(chain, wallet) -> str:
    """Return tx_id of a UTXO owned by wallet (first match)."""
    utxo_set = get_utxo_set(chain)
    for (tx_id, _idx), u in utxo_set.items():
        if u.recipient == wallet.address:
            return tx_id
    raise RuntimeError("no UTXO for wallet")
