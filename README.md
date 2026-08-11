# Gigachain

CPU-mineable proof-of-work blockchain prototype (UTXO model).

> SHA-256 is a **learning placeholder**. A final CPU-friendly hash function
> will be chosen before any real network launch.

## Features

- UTXO transactions with ECDSA (secp256k1) signatures
- Proof-of-work mining with fixed difficulty
- Mempool with fee prioritization
- Transaction fees paid to the miner via coinbase
- Minimal TCP peer-to-peer sync and broadcast
- On-chain inscriptions (hex data, 520-byte cap)
- Local block explorer and interactive node CLI

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run tests

```bash
pytest tests/ -v
```

## Run a node

```bash
# Terminal 1
python run_node.py --port 9333 --data-dir ./data-node1

# Terminal 2 (peer of the first)
python run_node.py --port 9334 --data-dir ./data-node2 --peers 127.0.0.1:9333
```

Chain and wallet are stored under `--data-dir` (`chain.json`, `wallet.json`).
Restarting with the same directory keeps your keys and chain.

Commands at the prompt:

| Command | Description |
|---------|-------------|
| `mine` | Mine a block from the mempool |
| `tx ADDR AMOUNT [FEE]` | Send coins (optional fee) |
| `balance` | Show address and balance |
| `chain` | Show tip height and hash |
| `peers` | List configured peers |
| `peer HOST:PORT` | Add a peer at runtime |
| `ping` | Ping all peers |
| `sync` | Pull longer chains from peers |
| `save` | Force-write chain + wallet |
| `quit` | Stop (auto-saves) |

Logging: `--log-level DEBUG|INFO|WARNING|ERROR`. Background peer loop:
disable with `--no-peer-loop`.

**Note:** `wallet.json` is **unencrypted** (local demo only). Mine a few blocks
first to fund the address before sending transactions.

## Block explorer

```bash
python explorer.py --port 8080
```

Open http://127.0.0.1:8080 — seeds a small demo chain for inspection.

## Project layout

```
gigachain/          Core library (block, chain, wallet, mempool, node, …)
tests/              pytest suite
run_node.py         Interactive multi-peer node
explorer.py         Local HTTP block explorer
ARCHITECTURE.md     Design overview
ROADMAP.md          Phased plan
SPEC.md             Early-phase protocol notes (partially superseded by code)
```

## Protocol constants

| Constant | Value |
|----------|-------|
| `BLOCK_REWARD` | 50 |
| `INITIAL_DIFFICULTY` | 4 leading hex zeros (retargets) |
| `COINBASE_MATURITY` | 5 blocks |
| `MAX_BLOCK_BYTES` | 100_000 |
| `MAX_INSCRIPTION_SIZE` | 520 bytes |
| `MAX_FUTURE_SKEW` | 2 hours |
| `MAX_MESSAGE_SIZE` | 4 MiB |
| `MAX_TXS_PER_BLOCK` | 100 |
| `MAX_MEMPOOL_SIZE` | 1000 |

## Status

Prototype / research chain. Not mainnet software. See `ARCHITECTURE.md` and
`ROADMAP.md` for design intent and remaining work (difficulty adjustment,
peer discovery, privacy research).
