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
python run_node.py --port 9333

# Terminal 2 (peer of the first)
python run_node.py --port 9334 --peers 127.0.0.1:9333
```

Commands at the prompt:

| Command | Description |
|---------|-------------|
| `mine` | Mine a block from the mempool |
| `tx ADDR AMOUNT [FEE]` | Send coins (optional fee) |
| `balance` | Show address and balance |
| `chain` | Show tip height and hash |
| `peers` | List configured peers |
| `sync` | Pull longer chains from peers |
| `quit` | Stop |

**Note:** Each run generates a fresh wallet (not persisted yet). Mine a few
blocks first to fund the address before sending transactions.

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
| `DIFFICULTY` | 4 leading hex zeros |
| `MAX_INSCRIPTION_SIZE` | 520 bytes |
| `MAX_FUTURE_SKEW` | 2 hours |
| `MAX_MESSAGE_SIZE` | 4 MiB |

## Status

Prototype / research chain. Not mainnet software. See `ARCHITECTURE.md` and
`ROADMAP.md` for design intent and remaining work (persistence, difficulty
adjustment, peer discovery, privacy research).
