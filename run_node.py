#!/usr/bin/env python3
"""
run_node.py — Gigachain node runner with disk persistence

Usage:
    python run_node.py --port PORT [--peers host:port ...] [--data-dir DIR]

Commands (typed at the prompt):
    mine                 Mine a new block from the mempool
    tx ADDR AMOUNT [FEE] Submit a transaction (optional fee, default 0)
    balance              Show wallet address and UTXO balance
    chain                Print chain length and tip hash
    peers                List configured peers
    peer HOST:PORT       Add a peer at runtime
    ping                 Ping all peers
    sync                 Sync chain from all peers
    save                 Force-save chain and wallet to disk
    quit                 Stop the node (auto-saves)
"""

import argparse
import getpass
import logging
import os
import sys
from typing import Optional

from gigachain import (
    Node, Wallet, mine_block, get_utxo_set,
    sign_transaction, BLOCK_REWARD,
    save_chain, load_chain, save_wallet, load_or_create_wallet,
    new_genesis,
)
from gigachain.block import Input, Output, Transaction
from gigachain.storage import wallet_is_encrypted, wallet_path


def parse_args():
    p = argparse.ArgumentParser(description="Run a Gigachain node")
    p.add_argument("--port", type=int, required=True, help="TCP port to listen on")
    p.add_argument(
        "--peers", nargs="*", default=[],
        metavar="host:port",
        help="Peer addresses to connect to on startup",
    )
    p.add_argument(
        "--data-dir",
        default="./gigachain-data",
        help="Directory for chain.json and wallet.json (default: ./gigachain-data)",
    )
    p.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind address (default: 127.0.0.1)",
    )
    p.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)",
    )
    p.add_argument(
        "--no-peer-loop",
        action="store_true",
        help="Disable background peer ping/sync loop",
    )
    p.add_argument(
        "--password",
        default=None,
        help="Wallet password (or set GIGACHAIN_WALLET_PASSWORD). "
             "Encrypts new wallets; required for encrypted wallets.",
    )
    p.add_argument(
        "--encrypt-wallet",
        action="store_true",
        help="Encrypt the wallet file (prompts for password if not given)",
    )
    return p.parse_args()


def resolve_password(args) -> Optional[str]:
    """Password from CLI, env, or interactive prompt when needed."""
    pw = args.password or os.environ.get("GIGACHAIN_WALLET_PASSWORD")
    if pw:
        return pw
    data_dir = args.data_dir
    needs = args.encrypt_wallet or wallet_is_encrypted(data_dir)
    if not needs:
        # Creating first wallet without encryption
        if not wallet_path(data_dir).exists() and args.encrypt_wallet:
            needs = True
    if wallet_is_encrypted(data_dir):
        return getpass.getpass("Wallet password: ")
    if args.encrypt_wallet and not wallet_path(data_dir).exists():
        pw1 = getpass.getpass("New wallet password: ")
        pw2 = getpass.getpass("Confirm password: ")
        if pw1 != pw2:
            print("Passwords do not match", file=sys.stderr)
            sys.exit(1)
        if not pw1:
            print("Password cannot be empty", file=sys.stderr)
            sys.exit(1)
        return pw1
    return None


def parse_peers(peer_strings: list[str]) -> list[tuple[str, int]]:
    peers = []
    for s in peer_strings:
        host, port = s.rsplit(":", 1)
        peers.append((host, int(port)))
    return peers


def get_balance(wallet: Wallet, chain) -> tuple[int, list]:
    """Return (total_balance, list_of_utxos) owned by wallet."""
    utxo_set = get_utxo_set(chain)
    owned = [
        (key, utxo) for key, utxo in utxo_set.items()
        if utxo.recipient == wallet.address
    ]
    total = sum(u.amount for _, u in owned)
    return total, owned


def persist(
    node: Node,
    wallet: Wallet,
    data_dir: str,
    password: Optional[str] = None,
) -> None:
    """Write chain and wallet to data_dir. Pass password to keep v2 encryption."""
    save_chain(node.get_chain(), data_dir)
    save_wallet(wallet, data_dir, password=password)


def do_mine(
    node: Node,
    wallet: Wallet,
    data_dir: str,
    password: Optional[str] = None,
) -> None:
    all_txs = node.mempool.get_transactions()
    tx_fees = {tx.tx_id: node.mempool.get_fee(tx.tx_id) for tx in all_txs}
    tip = node.tip()
    chain = node.get_chain()
    block = mine_block(
        tip, all_txs, wallet.address, chain=chain, tx_fees=tx_fees,
    )
    ok, err = node.append_block(block)
    if not ok:
        print(f"Block rejected: {err}")
        return
    node.broadcast_block(block)  # registered peers
    persist(node, wallet, data_dir, password=password)
    included = len(block.transactions) - 1
    total_fees = block.transactions[0].outputs[0].amount - BLOCK_REWARD
    print(
        f"Mined block {block.index} hash={block.hash[:12]}... "
        f"reward={BLOCK_REWARD + total_fees} fees={total_fees} "
        f"txs={included}"
    )


def do_tx(
    node: Node,
    wallet: Wallet,
    addr: str,
    amount: int,
    fee: int = 0,
) -> None:
    if amount <= 0:
        print("Amount must be positive")
        return
    if fee < 0:
        print("Fee cannot be negative")
        return

    chain = node.get_chain()
    balance, owned_utxos = get_balance(wallet, chain)
    need = amount + fee
    if balance < need:
        print(f"Insufficient balance: have {balance}, need {need} (amount+fee)")
        return

    inputs = []
    collected = 0
    for (tx_id, out_idx), utxo in owned_utxos:
        inp = Input(tx_id=tx_id, output_index=out_idx)
        inputs.append(inp)
        collected += utxo.amount
        if collected >= need:
            break

    outputs = [Output(recipient=addr, amount=amount)]
    change = collected - need
    if change > 0:
        outputs.append(Output(recipient=wallet.address, amount=change))

    sig = sign_transaction(wallet, inputs, outputs)
    for inp in inputs:
        inp.signature = sig
        inp.public_key = wallet.public_key_hex()

    tx = Transaction(inputs=inputs, outputs=outputs)
    ok, err = node.add_transaction(tx)
    if ok:
        actual_fee = collected - sum(o.amount for o in outputs)
        print(f"Transaction {tx.tx_id[:12]}... added to mempool (fee={actual_fee})")
        node.broadcast_transaction(tx)
    else:
        print(f"Transaction rejected: {err}")


def repl(
    node: Node,
    wallet: Wallet,
    data_dir: str,
    password: Optional[str] = None,
) -> None:
    print(f"Node running on {node.host}:{node.port}")
    print(f"Data dir: {data_dir}")
    print(f"Wallet address: {wallet.address}")
    print(f"Wallet encryption: {'on' if password else 'off (plaintext)'}")
    print(f"Chain length: {node.chain_length()}")
    print(f"Peers: {node.list_peers() or '(none)'}")
    print(
        "Commands: mine | tx ADDR AMOUNT [FEE] | balance | chain | "
        "peers | peer HOST:PORT | ping | sync | save | quit"
    )

    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not line:
            continue

        parts = line.split()
        cmd = parts[0].lower()

        if cmd == "quit":
            break

        elif cmd == "mine":
            do_mine(node, wallet, data_dir, password=password)

        elif cmd == "tx" and len(parts) in (3, 4):
            try:
                amount = int(parts[2])
                fee = int(parts[3]) if len(parts) == 4 else 0
            except ValueError:
                print("Usage: tx ADDR AMOUNT [FEE]")
                continue
            do_tx(node, wallet, parts[1], amount, fee=fee)

        elif cmd == "balance":
            chain = node.get_chain()
            balance, _ = get_balance(wallet, chain)
            print(f"Address: {wallet.address}  Balance: {balance}")

        elif cmd == "chain":
            tip = node.tip()
            print(
                f"Length: {node.chain_length()}  "
                f"Tip: block {tip.index} hash={tip.hash[:16]}..."
            )

        elif cmd == "peers":
            print(node.list_peers() or "(none)")

        elif cmd == "peer" and len(parts) == 2:
            try:
                host, port_s = parts[1].rsplit(":", 1)
                node.add_peer(host, int(port_s))
                print(f"Added peer {host}:{port_s}")
            except ValueError:
                print("Usage: peer HOST:PORT")

        elif cmd == "ping":
            peers = node.list_peers()
            if not peers:
                print("(no peers)")
            for host, port in peers:
                ok = node.ping(host, port)
                print(f"  {host}:{port} → {'pong' if ok else 'unreachable'}")

        elif cmd == "sync":
            peers = node.list_peers()
            if not peers:
                print("(no peers)")
            for host, port in peers:
                replaced = node.sync_from(host, port)
                print(
                    f"  {host}:{port} → "
                    f"{'updated chain' if replaced else 'no change'}"
                )
            if peers:
                persist(node, wallet, data_dir, password=password)

        elif cmd == "save":
            persist(node, wallet, data_dir, password=password)
            print(f"Saved chain + wallet to {data_dir}")

        else:
            print(
                "Unknown command. Try: mine | tx ADDR AMOUNT [FEE] | balance | "
                "chain | peers | peer HOST:PORT | ping | sync | save | quit"
            )


def main():
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    peers = parse_peers(args.peers)
    data_dir = args.data_dir
    password = resolve_password(args)

    try:
        wallet, created = load_or_create_wallet(data_dir, password=password)
    except ValueError as e:
        print(f"Wallet error: {e}", file=sys.stderr)
        sys.exit(1)

    if created:
        mode = "encrypted" if password else "plaintext"
        print(f"Created new wallet ({mode}) → {wallet.address}")
        print(f"  (saved under {data_dir}/wallet.json — keep this private)")
    else:
        print(f"Loaded wallet → {wallet.address}")

    try:
        chain = load_chain(data_dir)
    except ValueError as e:
        print(f"Failed to load chain: {e}", file=sys.stderr)
        sys.exit(1)

    if chain is None:
        chain = [new_genesis(wallet.address)]
        save_chain(chain, data_dir)
        print(f"Initialized new chain (genesis) in {data_dir}")
    else:
        print(f"Loaded chain length {len(chain)} from {data_dir}")

    node = Node(
        host=args.host,
        port=args.port,
        chain=chain,
        peers=peers,
        enable_peer_loop=not args.no_peer_loop,
    )
    node.start()

    # Sync from first available peer on startup
    for host, port in peers:
        if node.sync_from(host, port):
            print(f"Synced chain from {host}:{port} (length {node.chain_length()})")
            persist(node, wallet, data_dir, password=password)
            break

    try:
        repl(node, wallet, data_dir, password=password)
    finally:
        persist(node, wallet, data_dir, password=password)
        node.stop()
        print(f"Saved state to {data_dir}")
        print("Node stopped.")


if __name__ == "__main__":
    main()
