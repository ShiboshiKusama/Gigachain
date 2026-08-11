# Architecture

Gigachain is a proof-of-work blockchain designed for normal computer mining.
No specialized hardware should be required as a long-term goal.

**Status:** local multi-node prototype (v0.x). Not mainnet software.

## Transaction Model

Gigachain uses a **UTXO model** (Unspent Transaction Output), similar to Bitcoin.
Coins exist as discrete outputs, not account balances. Each transaction consumes
one or more UTXOs as inputs and creates new UTXOs as outputs.

Transactions are **ECDSA-signed** (secp256k1). All inputs in a transaction carry
the same signature over the full content (inputs, outputs, optional inscription
data). Signatures are excluded from `tx_id` computation.

Output amounts must be **strictly positive**. Fees are `sum(inputs) - sum(outputs)`
and are claimed by the miner in the coinbase.

## Components

| Component | Module | Role |
|-----------|--------|------|
| Block / Tx | `block.py` | Header, merkle root, hashing, coinbase |
| Chain | `chain.py` | Validation, UTXO set, append |
| Validation | `validation.py` | Shared tx rules (chain + mempool) |
| Miner | `miner.py` | PoW loop (SHA-256 prototype) |
| Wallet | `wallet.py` | Keys, addresses, sign/verify |
| Mempool | `mempool.py` | Pending txs, fee ordering, size cap |
| Node | `node.py` | TCP P2P, sync, broadcast |
| Serialization | `serialization.py` | JSON dicts for transport/disk |
| Storage | `storage.py` | Persist chain + wallet |
| Inscriptions | `inscription.py` | Optional hex data + indexer |
| Explorer | `explorer.py` | Local HTTP demo UI |
| CLI | `run_node.py` | Interactive node runner |

## Hashing

SHA-256 is a **learning prototype only**. The final chain hash function must be
CPU-friendly and resistant to ASIC/GPU optimization. Choice is deferred until
before any real network launch.

Block hash preimage:

```
SHA256("{index}:{timestamp}:{previous_hash}:{nonce}:{merkle_root}")
```

## Mining Difficulty

A block is valid when its hash starts with `DIFFICULTY` leading hex zeros
(currently **4**). Difficulty is a fixed global constant. Dynamic adjustment
based on target block time is planned later.

Genesis is not required to meet the difficulty target.

## Coinbase

Every block’s first transaction is a coinbase:

- Sentinel input `tx_id = 0…0`, `output_index = block height` (unique per height)
- Pays `BLOCK_REWARD + total_fees` to the miner address
- Unsigned

(SPEC Phase 1 said “no inputs”; the sentinel input is the production rule.)

## Inscriptions

Optional `data` field on transactions (hex). Included in `tx_id` and signatures.
Max raw size: **520 bytes**. Empty string = no inscription.

## Peer Network

Minimal TCP protocol, one request/response per connection:

- Framing: 4-byte big-endian length + UTF-8 JSON (`MAX_MESSAGE_SIZE` = 4 MiB)
- **Logging** via standard library (`gigachain.node` logger)
- **Rate limit** inbound messages per remote IP
- **Peer book** with optional background ping + light sync loop

### Message types

| Type | Direction | Purpose |
|------|-----------|---------|
| `GET_HEADERS` / `HEADERS` | sync | Compact tip comparison |
| `GET_BLOCKS` / `BLOCKS` | sync | Incremental blocks from height N |
| `GET_CHAIN` / `CHAIN` | sync | Full chain (reorg / fallback) |
| `NEW_BLOCK` | gossip | Broadcast mined block |
| `NEW_TRANSACTION` | gossip | Mempool gossip |
| `PING` / `PONG` | keepalive | Liveness check |

### Sync strategy

1. `GET_HEADERS` — compare lengths and tip hashes  
2. Same genesis + peer extends us → `GET_BLOCKS` from local height  
3. Longer but diverged → full `GET_CHAIN` replace if valid  
4. Different genesis → reject (separate network)

Chain selection: **strictly longer valid chain** wins (equal work per block while
difficulty is fixed).

## Persistence

Under `--data-dir` (default `./gigachain-data`):

| File | Contents |
|------|----------|
| `chain.json` | Full chain; re-validated on load |
| `wallet.json` | Unencrypted private key hex (**dev only**) |

## Resource Caps

| Constant | Default | Purpose |
|----------|---------|---------|
| `MAX_TXS_PER_BLOCK` | 100 | Non-coinbase txs per block |
| `MAX_MEMPOOL_SIZE` | 1000 | Pending txs per node |
| `MAX_INSCRIPTION_SIZE` | 520 B | Per-tx inscription |
| `MAX_MESSAGE_SIZE` | 4 MiB | Peer payload |
| `MAX_FUTURE_SKEW` | 2 h | Block timestamp ceiling |
| `RATE_LIMIT_MAX` | 60 / 10s | Inbound msgs per IP |
| `PEER_PING_INTERVAL` | 15 s | Background peer probe |

## Data Flow

```
User creates signed transaction
        |
        v
   Mempool (validate + fee sort)
        |
        v
   Miner selects ≤ MAX_TXS_PER_BLOCK, builds block + coinbase
        |
        v
   PoW loop (nonce until target met)
        |
        v
   append_block → validate → update chain → clean mempool → save disk
        |
        v
   Broadcast NEW_BLOCK to peers
```

## Key Design Decisions

| Decision | Choice |
|---|---|
| Transaction model | UTXO |
| Mining | CPU-oriented PoW; hash TBD for mainnet |
| Chain selection | Longest valid chain |
| Signatures | ECDSA secp256k1; one sig over full tx |
| Inscriptions | Hex `data` field, size-capped |
| Privacy | Future research (not implemented) |
| Persistence | JSON files, unencrypted wallet |

## Intentionally Deferred

- Dynamic difficulty adjustment
- Coinbase maturity
- Same-block transaction chaining
- Persistent peer discovery (DHT / DNS seeds)
- Encrypted / hardware wallets
- CPU-hard final hash function
- Privacy (ring signatures, stealth addresses)
- Production crypto library (`cryptography` / libsecp256k1)
