# Roadmap

Living plan for Gigachain. Checkmarks reflect **code status**, not original phase labels.

**v1 track (current):** [docs/CONSTITUTION.md](docs/CONSTITUTION.md) · [docs/LAUNCH.md](docs/LAUNCH.md)

- [x] Draft constitution (emission, units, script policy, stealth boundary)
- [x] Rust workspace scaffold (`node/`, libsecp256k1)
- [x] CI for Python oracle + Rust tests
- [x] RandomX evaluation write-up ([docs/POW.md](docs/POW.md))
- [x] Binary block codec + P2PKH spends + in-memory UTXO apply/undo
- [x] Headers-first IBD messages (no `GET_CHAIN`)
- [x] 100-agent audit (`docs/FANOUT.md`) — 100/100; next: reorg-by-work, disk, TCP, RandomX
- [ ] Reorg-by-work (phase 2 only extends the tip)
- [ ] Crash-safe on-disk UTXO / headers / undo
- [ ] TCP listener + version handshake
- [ ] Freeze PoW in a tagged release (implement RandomX, not just evaluate)
- [ ] Public testnet (≥ 90 days)
- [ ] Independent review
- [ ] Mainnet ceremony (last)

The Python lab (milestones 1–7 below) is the oracle, not the ledger.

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

---

## Earlier milestones (complete)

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

- [x] Password-encrypted wallet files (PBKDF2 + HMAC, stdlib)
- [x] Explorer `--data-dir` live mode (reload on chain.json change)
- [x] `pyproject.toml` + `gigachain-node` / `gigachain-explorer` entry points
- [x] `PROTOCOL.md` v0.1 (SPEC.md points here)

### Tooling (also done)

- [x] Interactive `run_node.py` / `gigachain-node`
- [x] Local `explorer.py` / `gigachain-explorer`
- [x] Pytest suite (170+ tests)

---

### Milestone 6 — Work selection + privacy research

- [x] Cumulative-work chain selection (`chain_work` / `is_better_chain`)
- [x] Stealth-address library prototype (`privacy_stealth.py`)
- [x] Research note + trade-off writeup (`RESEARCH_PRIVACY.md`)

---

### Milestone 7 — Dual-key stealth + threat model

- [x] Dual-key view/spend stealth (`StealthKeys`, `create_stealth_payment_v2`)
- [x] Subaddresses (`derive_subaddress`) + shareable `ga2` encoding
- [x] Chain scanner (`scan_chain`)
- [x] Draft threat model (`THREAT_MODEL.md`)

---

## Research / post-v1

### Privacy (continued)

- [ ] Silent-payments-style scanning without `st1`/`st2` markers
- [ ] (Not recommended for Gigachain v0) rings / confidential amounts

### Milestone 8 — Seed-node peer discovery

- [x] `seeds.txt` + `peers.json` persistence
- [x] `GET_PEERS` / `PEERS` exchange
- [x] `Node.bootstrap()` / `exchange_peers()` / peer book cap
- [x] `run_node --seeds` + `discover` REPL command

---

### Mainnet blockers (explicit non-goals for v0)

- [ ] Final CPU-hard hash function evaluation
- [ ] Switch off pure-Python `ecdsa` for production crypto
- [ ] External review (threat model draft exists)
- [ ] Full DHT (seed files + gossip is enough for local nets)

---

## Definition of “v0.1 finished”

A stranger can:

1. `pip install -e ".[dev]"`
2. Run two nodes with separate `--data-dir`s (optional encrypted wallets)
3. Mine, send with a fee, restart both, and keep balances
4. Browse a live chain with `gigachain-explorer --data-dir …`
5. Read PROTOCOL.md / ARCHITECTURE.md and understand current limits

**Milestones 1–5 meet this bar** for a local multi-node prototype.
