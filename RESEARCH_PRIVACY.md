# Privacy research notes (Gigachain)

**Status:** experimental. Nothing here is consensus-critical or mainnet-ready.  
**Prototype code:** `gigachain/privacy_stealth.py` (stealth one-time addresses).

## Goals

Evaluate which privacy techniques fit a UTXO + inscription + optional-indexer chain
without destroying the simplicity of the v0.1 prototype.

## Technique survey

### 1. Stealth addresses (prototyped)

**Idea:** Sender creates a one-time on-chain address for the receiver using ECDH
so observers cannot link payments to a published identity key.

| | |
|--|--|
| **Pros** | Receiver privacy against chain observers; works with existing UTXO model; small on-chain footprint (extra ephemeral pubkey in `tx.data`) |
| **Cons** | Sender still visible; amounts transparent; requires scanning all outputs; wallet UX harder; dual-key (view/spend) needed for light clients |
| **Indexer impact** | Address indexes by one-time address only; cannot resolve “payments to Alice” without Alice’s view key |
| **Gigachain fit** | Good first step. Prototype uses single-key CryptoNote-style derivation; `Transaction.data` carries ephemeral `R` (`st1` + compressed pubkey) |

**Recommendation:** Optional wallet feature, not a consensus change. Document as
best-effort privacy. Upgrade to dual-key (view/spend) before any real deployment.

### 2. Ring signatures (not implemented)

**Idea:** Spend proves membership in a set of decoy UTXOs without revealing which.

| | |
|--|--|
| **Pros** | Stronger sender privacy |
| **Cons** | Large proofs; complex verification; conflicts with transparent fee accounting; breaks simple UTXO explorers |
| **Indexer impact** | Cannot attribute spends; inscription authorship ambiguity |
| **Gigachain fit** | Poor for an educational/inscription-friendly chain without a major redesign |

**Recommendation:** Defer. Incompatible with “simple explorer” product goals unless
ring size is optional and labeled experimental sidechain-style.

### 3. Confidential transactions (Pedersen commitments)

**Idea:** Hide amounts; prove non-negative with range proofs.

| | |
|--|--|
| **Pros** | Amount privacy |
| **Cons** | Range proofs are large (Bulletproofs help); auditing supply harder; fee market design changes |
| **Indexer impact** | Balances unknown without view keys; inscription fees need separate policy |
| **Gigachain fit** | Medium—interesting research, high engineering cost |

**Recommendation:** Not for v0.x. Revisit only with a clear supply-audit story.

## Prototype results (stealth)

### v1 single-key
- Round-trip create → scan → spend works against the current chain rules.
- One key compromise loses both privacy and funds.

### v2 dual-key + subaddresses (Milestone 7)
- View key `a` scans; spend key `b` required to derive one-time private keys.
- Subaddresses `B_i = H_s(a||i)·G + B` share one view key, unlinkable spend points.
- Metadata: `st2` + subaddress index + ephemeral `R` in `tx.data`.
- `scan_chain()` walks blocks and returns hits with amounts / heights.
- Shareable encoding: `StealthAddress.encode()` (`ga2` blob) for copy/paste.

### Shared properties
- No consensus changes: output is a normal address; only the *derivation* is private.
- Metadata leak: `st1`/`st2` prefixes mark stealth payments.
- Performance: one ECDH + hash per output × subaddress window; full-chain scan is O(outputs × index window).

## Trade-off matrix (summary)

| Feature | Receiver privacy | Sender privacy | Amount privacy | Complexity | Explorer UX |
|---------|------------------|----------------|----------------|------------|-------------|
| Transparent (today) | None | None | None | Low | Excellent |
| Stealth addresses | High | None | None | Medium | Good (one-time addrs) |
| Rings | Partial | High | None | High | Poor |
| Confidential txs | None | None | High | High | Poor |
| Full stack (Monero-like) | High | High | High | Very high | Very poor |

## Recommendation for Gigachain

1. **Ship stealth as optional tooling** (v1 + v2 library done).  
2. **Do not** make privacy consensus-mandatory in v0.  
3. Prefer **v2 dual-key** for any real wallet UX (view-only watch wallets).  
4. Keep inscriptions and transparent fees first-class; privacy remains opt-in.  
5. Next spikes: silent-payments-style R without markers; never rings for core chain.

## References (conceptual)

- CryptoNote whitepaper (stealth addresses, ring signatures)
- BIP-352 silent payments (Bitcoin-oriented stealth-like scheme)
- Confidential Transactions (Maxwell) / Bulletproofs
