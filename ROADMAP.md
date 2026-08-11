# Roadmap

Living plan for Gigachain. Checkmarks reflect **code status**, not original phase labels.

## Done

### Core chain (originally Phases 1–2)

- [x] Block / merkle / SHA-256 prototype hashing
- [x] In-memory chain validation (linkage, timestamps, difficulty)
- [x] PoW mining loop + fixed difficulty
- [x] Coinbase + block reward

### Wallets & UTXO (Phase 3)

- [x] ECDSA secp256k1 keypairs and addresses
- [x] Signed spends; reject bad sigs / wrong owner / double-spends
- [x] Positive output amounts (inflation fix)

### Networking & mempool (Phase 4 / 4.5)

- [x] TCP peer sync and block/tx broadcast
- [x] Mempool with fee prioritization
- [x] Message size cap; shared validation with chain

### Fees & inscriptions (later work, mislabeled Phase 6 fees)

- [x] Fees to miner via coinbase
- [x] Inscription `data` field + indexer + size limit

### Hardening & usability (Milestones 1–2)

- [x] Shared `validation.py`
- [x] Timestamp future-skew check
- [x] Thread-safe `Node.append_block`
- [x] `requirements.txt` + real README
- [x] Disk persistence for chain + wallet
- [x] Mempool / txs-per-block caps
- [x] CLI: fees, data-dir, save on exit

### Tooling

- [x] Interactive `run_node.py`
- [x] Local `explorer.py`
- [x] Pytest suite (100+ tests)

---

## Next up

### Milestone 3 — Network quality

- [x] Peer book + background ping / light sync loop
- [x] Structured logging (`logging` module; no silent swallow)
- [x] Headers + incremental `GET_BLOCKS` sync (full chain on reorg)
- [x] Inbound rate limiting per IP
- [x] `PING` / `PONG` keepalive

### Milestone 4 — Consensus polish

- [x] Difficulty adjustment (target block time, ±1 leading zeros)
- [x] Coinbase maturity (`COINBASE_MATURITY = 5`)
- [x] Same-block UTXO chaining
- [x] Explicit max block serialized size (`MAX_BLOCK_BYTES`)

### Milestone 5 — Product polish

- [ ] Encrypted wallet or OS keychain integration
- [ ] Explorer wired to live node data dir (not only demo seed)
- [ ] Simple install entry points (`pip install -e .`)
- [ ] Keep SPEC.md aligned or replace with versioned protocol doc

---

## Research / post-v1

### Privacy (original Phase 6)

- [ ] Research note: ring signatures, stealth addresses, confidential txs
- [ ] Prototype one technique on a test branch
- [ ] Trade-off writeup (perf, complexity, indexer impact)

### Mainnet blockers (explicit non-goals for v0)

- [ ] Final CPU-hard hash function evaluation
- [ ] Switch off pure-Python `ecdsa` for production crypto
- [ ] Formal threat model and external review

---

## Definition of “v0.1 finished”

A stranger can:

1. `pip install -r requirements.txt`
2. Run two nodes with separate `--data-dir`s
3. Mine, send with a fee, restart both, and keep balances
4. Browse a chain in the explorer
5. Read ARCHITECTURE.md and understand current limits

Persistence + hardening + docs bring us close; Milestone 3–4 tighten the network story.
