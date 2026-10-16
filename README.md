# Gigachain

UTXO proof-of-work settlement. CPU-fair issuance. Auditable supply.

**There is no mainnet yet.** The Python tree is the v0.1 lab and conformance oracle. The money rules are the v1 constitution. The Rust tree is the reference node under construction.

| Track | Where | Status |
|-------|--------|--------|
| Money rules | [docs/CONSTITUTION.md](docs/CONSTITUTION.md) | Draft |
| Emission | [docs/EMISSION.md](docs/EMISSION.md) | Draft, 21M GIGA |
| Launch gates | [docs/LAUNCH.md](docs/LAUNCH.md) | Not passed |
| Implementer spec | [docs/PROTOCOL_V1.md](docs/PROTOCOL_V1.md) | Draft |
| Python oracle | `gigachain/`, [PROTOCOL.md](PROTOCOL.md) v0.1 | Lab only |
| Reference node | `node/` (`gigachaind`) | Scaffold |
| Conformance | `conformance/` | Named vectors |

Do not buy, list, or promote a ticker against this repository until every gate in `docs/LAUNCH.md` is true.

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

## Reference node (Rust)

```bash
cd node
cargo test --workspace
cargo run -p gigachain-node
```

This binary is a scaffold. It does not peer, mine, or activate mainnet.

## Project layout

```
docs/               Constitution, emission, launch gates, protocol v1
node/               Rust reference node workspace
conformance/        Cross-implementation vectors
gigachain/          Python v0.1 oracle
tests/              pytest suite (lab rules)
run_node.py         Interactive Python lab node
explorer.py         HTTP explorer (lab)
PROTOCOL.md         Lab protocol (v0.1)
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

Building toward a real settlement network. **Not money until launch gates pass.**
SHA-256 in the Python lab is not the mainnet hash. See [docs/LAUNCH.md](docs/LAUNCH.md).
