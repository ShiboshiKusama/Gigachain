# Gigachain Protocol v1 (implementer view)

Normative money rules live in [CONSTITUTION.md](CONSTITUTION.md).  
This page is the **engineering checklist** for a node that implements them.

The historical prototype spec remains [../PROTOCOL.md](../PROTOCOL.md) (v0.1). It describes the Python lab. It is not mainnet.

## Status of v0.1 rules

| v0.1 | v1 |
|------|----|
| SHA-256 string preimage | CPU-hard PoW (RandomX evaluation), binary header |
| Leading hex zeros, clamp 1–6 | compact `nBits`, uncapped |
| 10 s blocks, retarget 20 | 60 s, retarget 2016 |
| Reward 50 integer coins, no cap | 50 GIGA × 1e8 base, 21M cap, 4-year halvings |
| Coinbase maturity 5 | 100 |
| Hex `SHA256(pubkey)[:40]` | bech32 `gc1…` HASH160 |
| JSON blocks / `chain.json` | binary blocks, UTXO db |
| JSON TCP, `GET_CHAIN` | binary P2P, headers-first |
| Python `ecdsa` | libsecp256k1 |
| `data` 520 B inscription | **kept** (binary field) |
| Same-block spends | **kept** |
| Fees to coinbase | **kept** |
| Positive outputs | **kept** |
| Cumulative work selection | **kept** (formula changes with target) |
| Stealth `st1`/`st2` | wallet-only, not consensus |

## Node crate map

See `node/` (Rust workspace). Python `gigachain/` remains the logical oracle for rules marked **kept**.

## Conformance

Vectors in `conformance/` must pass on both implementations. Adding a consensus rule without a vector is incomplete.

## Phase 2 (implemented in `node/`)

| Piece | Where |
|-------|--------|
| Full block `header \|\| txs` | `gigachain-protocol::Block` |
| P2PKH script_pk / script_sig | `codec/script.rs` |
| UTXO apply/undo, maturity 100, same-block spends | `gigachain-consensus` |
| libsecp256k1 verify | `gigachain-crypto` |
| Headers-first `getheaders` / `headers` / `inv` | `gigachain-p2p` |
| Length-prefixed frames + checksum | `p2p::Frame` |

Not yet: RandomX, disk, TCP, reorg-to-more-work, listen socket.
