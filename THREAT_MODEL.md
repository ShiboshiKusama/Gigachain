# Gigachain threat model (draft, v0.x)

**Scope:** local multi-node prototype, not mainnet.  
**Last updated:** with Milestone 7 (dual-key stealth research).

## Assets

| Asset | Sensitivity |
|-------|-------------|
| Wallet private keys (spend) | Critical |
| Stealth view keys | High (history privacy) |
| Chain data / balances | Public by default |
| Inscription content | Public if on-chain |
| Peer IP / network graph | Low–medium |

## Trust boundaries

1. **Local process** — `run_node` / wallet files on disk  
2. **Peer network** — untrusted TCP peers (any node may lie)  
3. **Operator** — single-user demo; no multi-tenant isolation  

## Adversaries

| Adversary | Capabilities |
|-----------|----------------|
| **Curious peer** | Connect, send invalid/valid blocks and txs, observe traffic |
| **Eclipse / Sybil** | Many peers, feed a false chain (limited by cumulative work) |
| **Disk thief** | Read `data-dir` (plaintext wallet if unencrypted) |
| **Chain observer** | Full public chain history forever |
| **Malicious miner** | Withhold txs, reorg within work budget |

Out of scope for v0: nation-state traffic analysis, side channels, supply-chain attacks on Python packages.

## Security properties (intended)

| Property | Status |
|----------|--------|
| No inflation (positive amounts, coinbase rules) | Enforced in consensus |
| No double-spend on valid chain | Enforced |
| PoW cost to rewrite history | Cumulative work selection |
| Signature integrity of spends | ECDSA secp256k1 |
| Confidential amounts | **Not provided** |
| Unlinkable receives | **Optional** via stealth library (not consensus) |
| Peer authenticity / encryption | **Not provided** (cleartext TCP) |

## Stealth privacy (optional library)

### Goals
- Chain observers cannot link a payment to a published stealth address without the view key.
- View key can detect incoming payments without spend authority (dual-key v2).

### Non-goals
- Hiding sender identity or amounts.
- Hiding that *a* stealth payment occurred if `tx.data` uses `st1`/`st2` markers.
- Protection if view key is leaked (history becomes linkable to the scanner).

### Residual risks
- Metadata markers in `tx.data` flag stealth txs.
- Scanning requires ephemeral R on-chain or side channel.
- Single-key v1: compromise of one key loses both privacy and funds.
- Subaddress index brute-force window is finite (`max_subaddress_index`).

## Wallet encryption

- v2 password files use PBKDF2 + HMAC (stdlib). Not Argon2; not audited.
- Weak passwords remain weak. No KDF memory hardness.

## Network

- No TLS; MITM can observe and inject if on path.
- Rate limits and message size caps reduce cheap DoS only.
- No peer reputation beyond optional ping.

## Recommendations before any “real” network

1. Replace pure-Python `ecdsa` with libsecp256k1 / `coincurve`.  
2. Evaluate CPU-hard PoW; freeze hash choice.  
3. TLS or Noise for peer transport.  
4. External review of consensus + crypto.  
5. Treat stealth as wallet UX only until a full privacy design is chosen.  

## Related docs

- [PROTOCOL.md](PROTOCOL.md) — consensus rules  
- [RESEARCH_PRIVACY.md](RESEARCH_PRIVACY.md) — privacy technique survey  
- [ARCHITECTURE.md](ARCHITECTURE.md) — system overview  
