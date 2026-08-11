# Gigachain

CPU-mineable proof-of-work blockchain prototype (UTXO model).

> SHA-256 is a **learning placeholder**. A final CPU-friendly hash function
> will be chosen before any real network launch.

**Protocol:** see [PROTOCOL.md](PROTOCOL.md) (v0.1). Design notes in
[ARCHITECTURE.md](ARCHITECTURE.md). Privacy research in
[RESEARCH_PRIVACY.md](RESEARCH_PRIVACY.md), [THREAT_MODEL.md](THREAT_MODEL.md).
Roadmap in [ROADMAP.md](ROADMAP.md).

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

This provides console commands:

| Command | Same as |
|---------|---------|
| `gigachain-node` | `python run_node.py` |
| `gigachain-explorer` | `python explorer.py` |

Or keep using the scripts directly with `pip install -r requirements.txt`.

## Run tests

```bash
pytest tests/ -q
```

## Run a node

```bash
# Terminal 1
gigachain-node --port 9333 --data-dir ./data-node1

# Terminal 2 (CLI peer and/or seeds)
gigachain-node --port 9334 --data-dir ./data-node2 --peers 127.0.0.1:9333

# Optional: data-dir/seeds.txt  (one host:port per line)
# Discovered peers are saved to data-dir/peers.json
```

### Encrypted wallet (optional)

```bash
# Create / use password-protected wallet.json (v2)
gigachain-node --port 9333 --data-dir ./data-node1 --encrypt-wallet
# or
export GIGACHAIN_WALLET_PASSWORD='your-password'
gigachain-node --port 9333 --data-dir ./data-node1 --encrypt-wallet
```

Without a password, wallets remain plaintext v1 (local demo only).

### REPL commands

| Command | Description |
|---------|-------------|
| `mine` | Mine a block from the mempool |
| `tx ADDR AMOUNT [FEE]` | Send coins (optional fee) |
| `balance` | Show address and balance |
| `chain` | Show tip height and hash |
| `peers` | List peer book |
| `peer HOST:PORT` | Add a peer at runtime |
| `discover` | Exchange peer lists with known peers |
| `ping` | Ping all peers |
| `sync` | Pull higher-work chains from peers |
| `save` | Force-write chain + wallet + peers |
| `quit` | Stop (auto-saves) |

Logging: `--log-level DEBUG|INFO|WARNING|ERROR`.  
Background peer loop: disable with `--no-peer-loop`.

## Block explorer

```bash
# Seeded demo chain
gigachain-explorer --port 8080

# Live view of a node data directory (auto-reloads chain.json)
gigachain-explorer --port 8080 --data-dir ./data-node1
```

Open http://127.0.0.1:8080

## Project layout

```
gigachain/          Core library
tests/              pytest suite
run_node.py         Interactive multi-peer node
explorer.py         HTTP block explorer
PROTOCOL.md         Current protocol (v0.1)
ARCHITECTURE.md     Design overview
ROADMAP.md          Phased plan
pyproject.toml      Install + entry points
```

## Protocol constants (defaults)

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

Prototype / research chain. **Not mainnet software.** Privacy research and a
final CPU-hard hash remain post-v0.1 (see ROADMAP).
