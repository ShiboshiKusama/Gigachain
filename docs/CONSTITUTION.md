# Gigachain Constitution (v1 draft)

**Status:** draft, not activated. No mainnet exists until every launch gate in [LAUNCH.md](LAUNCH.md) is checked in public.  
**Date:** 2026-08-18  
**Supersedes:** prototype `PROTOCOL.md` v0.1 for any network that claims to be money.  
**Python tree:** executable spec + conformance oracle. Not the process that holds value.

This document is the money. Implementation bugs that disagree with it are theft. Changing it after activation is a hard fork.

## 1. What this is

Gigachain is a **UTXO proof-of-work settlement network**.

- Anyone with a general-purpose computer can mine. Specialized hardware must not be the intended winner.
- Supply is auditable by a stranger with a full node and an explorer.
- Receive-privacy is a **wallet feature**, never a way to hide inflation.
- Arbitrary data is allowed only as a size-capped inscription. This is not a virtual machine.

Tagline remains the constraint: *even the blind can see*.

## 2. Networks

| Network | Purpose | PoW | Genesis |
|---------|---------|-----|---------|
| `regtest` | Local tests | trivial / mock | ephemeral |
| `testnet` | Public adversarial net | same *family* as mainnet, distinct genesis | announced |
| `mainnet` | Money | frozen CPU-hard function | announced, one time |

Magic bytes, ports, and address HRPs differ per network. A node must refuse to mix them.

| | mainnet | testnet | regtest |
|--|---------|---------|---------|
| Default P2P port | 9333 | 19333 | 19444 |
| Address HRP | `gc` | `tg` | `rg` |
| Genesis | frozen in this document before launch | frozen separately | not frozen |

## 3. Units and emission

- Atomic unit: **1 base unit**.
- Display unit: **1 GIGA = 100_000_000 base units**.
- Coinbase subsidy at height `h` (before fees):

  `subsidy(h) = 50 GIGA >> (h / HALVING_INTERVAL)`  
  integer shift, floor to 0 after 33 halvings.

- `HALVING_INTERVAL = 2_102_400` blocks (4 years at 60-second targets).
- No tail emission in v1. Security after the last halving is a fee market plus a later, explicit fork if needed.
- Theoretical max supply: **21_000_000 GIGA** (same shape as Bitcoin, different clock).
- Fees: `sum(inputs) - sum(outputs)`, claimed only in that block’s coinbase. No inflation via fees.
- The Python prototype’s `BLOCK_REWARD = 50` is the **display** number, not the base-unit number. Mainnet coinbase pays `5_000_000_000` base units before the first halving.

There is no premine. Block 0 coinbase is unspendable or paid to a provably unspendable script, documented in the genesis ceremony. Mining starts at block 1.

## 4. Time and difficulty

- Target spacing: **60 seconds**.
- Retarget: every **2016** blocks, using the actual timespan of the window, clamped to `[0.25×, 4×]` expected, Bitcoin-style `nBits` compact target.
- **No maximum difficulty / no leading-hex-zero toy target.** Work is `2^256 / (target + 1)`.
- Most cumulative work wins. Length is not a selection key. Tip-hash is a deterministic last resort only if work is identical (should not happen with a wide target).
- Timestamps: median-time-past of last 11; not more than 2 hours ahead of local time.
- The prototype’s `MIN_DIFFICULTY=1`, `MAX_DIFFICULTY=6`, 10-second blocks, and ±1 hex-zero retarget **do not ship**.

## 5. Proof of work

- **Mainnet hash function is not SHA-256.** SHA-256 is the v0.1 learning placeholder only.
- Evaluation target for mainnet: **RandomX** (CPU-hard, light verification). Final choice is a launch gate, not a vibe. Write-up: [POW.md](POW.md).
- Block hash commits to a **binary header**. Until RandomX is frozen (Gate 1), the reference codec is the 80-byte layout `version || prev_hash || merkle_root || timestamp || nBits || nonce`.
- The money header (POW.md) adds `extra_nonce_root` (32 bytes) and prefixes network magic in the RandomX preimage (116 + 4 bytes). That extension lands with the PoW freeze, not as a silent resize.
- Extra nonce also lives in the coinbase so merkle updates when the 32-bit header nonce wraps.
- The UTF-8 string hash in `compute_block_hash` does not ship.
- A separate, faster PoW may exist **only** on `regtest`. Testnet uses the same function as mainnet so miners and verifiers are real.

Until the hash is frozen in a tagged release, there is no mainnet.

## 6. Transactions

Binary, not JSON.

### 6.1 Regular tx

- Version (u32)
- Inputs: `prev_txid (32) || vout (u32) || script_sig || sequence`
- Outputs: `value (u64) || script_pk`
- `data`: 0–520 bytes, committed in `txid`
- Locktime

`txid` is the double-SHA-256 of the signing-relevant serialization **excluding signatures** (same *idea* as v0.1, different encoding). Signatures never affect txid. Coinbase `script_sig` is not a signature — it carries the BIP34 height and **is** committed in the coinbase txid so two heights cannot collide.

### 6.2 Spend rule (v1 script)

v1 has **no general script VM**.

Every spendable output is **P2PKH-equivalent**:

- Address is a versioned hash of a compressed secp256k1 pubkey.
- Spend: provide compressed pubkey + ECDSA DER signature over the signing preimage.
- Pubkey must hash to the output’s keyhash.
- Signature algorithm: **secp256k1 ECDSA**, verified with libsecp256k1 (or a formally bound equivalent). Pure-Python `ecdsa` is forbidden in any node that peers with testnet or mainnet.

Same-block spends are **allowed**. A later transaction in the same block may spend an earlier transaction’s output. Order in the block is the order of application. Coinbase cannot be spent in its own block.

Amounts are strictly positive. Outputs below **dust** (546 base units, retunable as *policy* not consensus if we later separate them — v1 consensus dust = 546) are invalid.

### 6.3 Coinbase

- First transaction in every block.
- Single dummy input; height encoded in the coinbase field (BIP34-equivalent).
- Value = `subsidy(height) + fees` exactly. Overpay or underpay is invalid.
- Maturity: **100 blocks** (prototype’s 5 does not ship).

### 6.4 Inscriptions

- Optional `data` 0–520 bytes.
- Empty = no inscription.
- Committed in txid and in the signature preimage.
- Not a token standard. Not executable.
- The payload is committed in `txid`. It is **not prunable** in v1. A later version that commits `H(data)` instead may store payloads out of line; do not claim both.

## 7. Blocks

- First tx is coinbase. At most **one** coinbase.
- Merkle root over txids; odd duplicate-last (Bitcoin). The *idea* matches `compute_merkle_root`; the hash is binary, not UTF-8 hex concat.
- Max block weight: **1_000_000** bytes serialized.
- Max non-coinbase txs is not a consensus constant; size is the cap. (Prototype `MAX_TXS_PER_BLOCK=100` becomes mempool/miner policy.)

Genesis (`index = 0`) is fully specified, including timestamp and a human-readable commitment string. Genesis is **not** exempt from header serialization; it is exempt from PoW.

## 8. Addresses

- Bech32 (or bech32m if we commit to a witness-like program later). v1: **bech32** HRP `gc` / `tg` / `rg`, payload = version `0x00` + 20-byte `HASH160(compressed_pubkey)`.
- Prototype `SHA256(compressed_pubkey)[:40]` hex **does not ship**. Conformance tests will carry a mapping so old Python wallets are not accidentally reused on mainnet.

## 9. Privacy (non-consensus)

Dual-key stealth and `ga2` encodings remain a **wallet library**.

- Consensus sees ordinary P2PKH-equivalent outputs.
- `st1` / `st2` markers are **not** required and must not become a fingerprint we freeze.
- Silent-payments-style scanning is the research path after testnet.
- Rings and confidential amounts are **out of v1**. Supply must stay publicly summable.

## 10. Peer protocol

- Length-prefixed **binary** messages. 4 MiB max.
- Required: `version/verack`, `ping/pong`, `getheaders/headers`, `getdata/block/tx`, `inv`, `addr`.
- `GET_CHAIN` dumping the entire chain as one JSON blob is **forbidden**.
- Headers-first IBD. Incremental blocks. Reorg by work, never by “peer sent a longer JSON array”.
- Per-IP rate limits, max inbound, feeler connections, ban score. Seeds: `seeds.txt` / DNS seeds / hardcoded mainnet seeds.
- Cleartext TCP is acceptable for v1 with the same honesty Bitcoin started with. Transport encryption is not a launch blocker. Peer *authentication* of chain work is the blocker.

PR #20 (seeds, `peers.json`, `GET_PEERS`) is the right *shape* for local bootstrap. It is not the finished network.

## 11. Storage

A mainnet node stores at least:

- Block files + undo
- Header index
- UTXO set (crash-safe)
- Peers and banlist
- Encrypted wallet by default

`chain.json` is a **regtest/dev** convenience, not a production backend.

## 12. Python tree vs reference node

| Layer | Role |
|-------|------|
| This constitution + `PROTOCOL.md` v1 | Rules |
| `gigachain/` + `tests/` | Oracle for *logical* rules that still apply (UTXO, fees, same-block, inscriptions, work comparison *shape*) |
| `conformance/` | Frozen hex/JSON vectors both implementations must pass |
| `node/` (Rust) | What operators run |

If Rust and Python disagree on a v1 rule, **stop** and fix. Do not “prefer the faster one”.

## 13. What we will not do in v1

- Smart contracts, WASM, or a general script VM
- Merge-mining with Litecoin/Dogecoin or any Scrypt/SHA-256 ASIC network
- Premine, founder reward, or hidden allocation
- Mandatory privacy that breaks supply audit
- Launching a ticker on the current Python node
- Difficulty clamps so a laptop always wins even when an attacker has 1000× hashrate

## 14. Activation

This constitution activates on a **tagged release** after [LAUNCH.md](LAUNCH.md) gates pass. Until then it is a draft that implementers build toward.

Changes after activation require a version-bumped document and a coordinated hard fork.
