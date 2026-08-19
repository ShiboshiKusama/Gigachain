# gigachaind (reference node)

Rust workspace. Implements [docs/CONSTITUTION.md](../docs/CONSTITUTION.md) as it is filled in.

```
crates/protocol    constants, subsidy, network magics, binary tx/header codec
crates/crypto      libsecp256k1, hash160, hash256
crates/consensus   nBits target, work, acceptance hooks
crates/storage     UTXO/header traits (memory stub)
crates/p2p         command IDs, magic, size caps
crates/node        gigachaind binary
```

```bash
cargo test --workspace
cargo run -p gigachain-node
```

Phase 2: in-memory chain can connect genesis, mature coinbases, apply signed spends (including same-block), disconnect tip, and serve headers-first locators.

```text
cargo test --workspace
```

Not mainnet software. No TCP listen yet. Reorgs only via disconnect+extend, not automatic most-work switch.
