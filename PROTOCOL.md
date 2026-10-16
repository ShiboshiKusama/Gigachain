# Gigachain Protocol (v0.1)

> **Lab spec.** Money rules for a future mainnet are in
> [docs/CONSTITUTION.md](docs/CONSTITUTION.md) and
> [docs/PROTOCOL_V1.md](docs/PROTOCOL_V1.md). This file describes the Python
> prototype only.

This document is the **current lab** protocol description. Older `SPEC.md` text
described Phase 1 only and is superseded here.

## Overview

Gigachain is a UTXO proof-of-work chain for local multi-node demos.

| Item | Value |
|------|--------|
| Hash (block / merkle / tx_id) | SHA-256 (prototype placeholder) |
| Signatures | ECDSA secp256k1 (DER) |
| Addresses | `SHA256(compressed_pubkey)[:40]` hex |
| Chain selection | Most cumulative work (then length, then tip hash) |
| Storage | JSON files under `--data-dir` |

## Constants

| Name | Default |
|------|---------|
| `BLOCK_REWARD` | 50 |
| `INITIAL_DIFFICULTY` | 4 leading hex zeros |
| `MIN_DIFFICULTY` / `MAX_DIFFICULTY` | 1 / 6 |
| `DIFFICULTY_ADJUST_INTERVAL` | 20 blocks |
| `TARGET_BLOCK_TIME` | 10 seconds |
| `COINBASE_MATURITY` | 5 blocks |
| `MAX_TXS_PER_BLOCK` | 100 |
| `MAX_MEMPOOL_SIZE` | 1000 |
| `MAX_BLOCK_BYTES` | 100_000 |
| `MAX_INSCRIPTION_SIZE` | 520 bytes |
| `MAX_MESSAGE_SIZE` | 4 MiB |
| `MAX_FUTURE_SKEW` | 2 hours |

## Block

Fields: `index`, `timestamp`, `previous_hash`, `nonce`, `transactions`,
`merkle_root` (computed), `hash` (computed).

```
block_hash = SHA256("{index}:{timestamp}:{previous_hash}:{nonce}:{merkle_root}")
```

Genesis: `index = 0`, `previous_hash = 64 zeros`. Genesis is not PoW-checked.
Non-genesis blocks must meet `expected_difficulty(chain, height)` leading zeros.

Timestamps must be non-decreasing and not more than `MAX_FUTURE_SKEW` ahead of
local time.

JSON serialization of a block must not exceed `MAX_BLOCK_BYTES`.

## Transactions

### Structure

- `inputs[]`: `{tx_id, output_index, signature, public_key}`
- `outputs[]`: `{recipient, amount}` with `amount > 0`
- `data`: optional inscription hex (empty = none)
- `tx_id = SHA256(inputs|outputs|data)` — **signatures excluded**

### Coinbase

First tx in every block:

- One input: `tx_id = 0…0`, `output_index = block height`
- Pays `BLOCK_REWARD + total_fees`
- Unsigned
- Outputs mature at `height + COINBASE_MATURITY`

### Regular spends

- Every input must reference an unspent output (including outputs created
  earlier in the **same block**)
- Public key must derive to the UTXO recipient
- Signature covers the full signing message (inputs, outputs, data)
- `sum(inputs) >= sum(outputs)`; difference is the fee

## Difficulty adjustment

After every `DIFFICULTY_ADJUST_INTERVAL` blocks, compare actual window time to
`INTERVAL * TARGET_BLOCK_TIME`:

- faster than half → difficulty +1  
- slower than double → difficulty −1  
- clamped to `[MIN, MAX]`

## Peer protocol (TCP)

One JSON message per connection. Framing: 4-byte big-endian length + UTF-8 body.

| Type | Role |
|------|------|
| `GET_HEADERS` / `HEADERS` | Compact chain tips |
| `GET_BLOCKS` / `BLOCKS` | Incremental blocks from height |
| `GET_CHAIN` / `CHAIN` | Full chain (reorg) |
| `NEW_BLOCK` | Block gossip |
| `NEW_TRANSACTION` | Mempool gossip |
| `PING` / `PONG` | Keepalive |
| `GET_PEERS` / `PEERS` | Peer discovery (host/port list, capped) |

Sync: headers first; incremental if peer extends tip; full chain on fork or
when work may differ; adopt peer only if `is_better_chain` (more cumulative
work). Reject different genesis. Inbound rate limit per IP.

### Peer discovery

- Bootstrap from CLI `--peers`, `seeds.txt`, and persisted `peers.json`
- `GET_PEERS` returns up to `MAX_PEERS_EXCHANGE` known peers
- Peer book hard-capped at `MAX_PEERS`
- Background loop: ping → exchange peers → light sync

### Cumulative work

```
work(block at height h) = 16 ** expected_difficulty(prefix, h)   # h > 0
chain_work = sum of work over non-genesis blocks
```

Genesis contributes 0 work.

## Wallet files

| Version | Format |
|---------|--------|
| 1 | `{private_key_hex, address}` plaintext |
| 2 | PBKDF2 + keystream + HMAC encrypted private key |

## Privacy (experimental, non-consensus)

Optional stealth one-time addresses: `gigachain.privacy_stealth`

| Version | Keys | `tx.data` prefix |
|---------|------|------------------|
| v1 | Single wallet key | `st1` + R |
| v2 | View + spend (`StealthKeys`) | `st2` + index + R |

Subaddresses share one view key with distinct spend points.  
Scanner: `scan_chain(chain, keys=...)`.  
Research: [RESEARCH_PRIVACY.md](RESEARCH_PRIVACY.md) · Threats: [THREAT_MODEL.md](THREAT_MODEL.md)

## Explicit non-goals (v0.1)

- Mainnet security / ASIC-resistant final hash
- Mandatory privacy (rings / confidential amounts in consensus)
- DHT peer discovery
