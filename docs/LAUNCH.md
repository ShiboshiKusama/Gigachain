# Launch gates

No mainnet, no ticker, no “buy GIGA”, until every gate below is true in public.

## Gate 0 — Honesty

- README and releases say **testnet** until Gate 7.
- This repo’s Python node is labeled **spec/oracle**, not a mainnet binary.

## Gate 1 — Frozen money rules

- [CONSTITUTION.md](CONSTITUTION.md) tagged. Emission, hash, addresses, tx/block encodings have no open “TBD” that affects validation.
- Hash function chosen, implemented, and explained (RandomX evaluation complete).
- Difficulty is nBits, uncapped.

## Gate 2 — Two implementations or one plus a hostile test suite

Minimum acceptable:

- Rust reference node implementing the constitution.
- Python conformance oracle passing the same `conformance/` vectors.
- CI runs both on every commit.

## Gate 3 — Crypto and storage

- libsecp256k1 (or equivalent) only.
- Crash-safe UTXO + headers + undo. No `chain.json` on testnet/mainnet.
- Encrypted wallets by default.

## Gate 4 — Network

- Headers-first IBD.
- Seeds (DNS + hardcoded) operated by more than one person.
- Ban score, connection slots, no full-chain dump message.
- External attempt to eclipse a public testnet node is documented.

## Gate 5 — Public testnet

- Distinct genesis, announced time, no stealth premine.
- Runs **≥ 90 days** with unaffiliated miners.
- At least one attempted reorg / invalid-block / overflow / timewarp test reported.
- Explorers and `gettxoutsetinfo` match the emission schedule.

## Gate 6 — Review

- Independent review of consensus + [../THREAT_MODEL.md](../THREAT_MODEL.md) (updated for money, not “local prototype”).
- Reproducible tagged builds.

## Gate 7 — Mainnet ceremony

- Genesis string, time, and unspendable coinbase published **before** the time.
- Multiple independent operators ready at height 1.
- Emergency contact / disclosure path.

If any gate is false, it is not a launch. It is a demo with extra steps.
