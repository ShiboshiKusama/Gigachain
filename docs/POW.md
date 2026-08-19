# Proof of work (v1)

**Status:** evaluation complete. RandomX is the chosen function for testnet and mainnet.  
**Date:** 2026-08-18  
**Depends on:** [CONSTITUTION.md](CONSTITUTION.md) §4–5, [LAUNCH.md](LAUNCH.md) Gate 1, [PROTOCOL_V1.md](PROTOCOL_V1.md).  
**Does not replace:** the constitution. If this file and the constitution disagree, the constitution wins until a tagged release freezes both.

This document is Gate 1’s “hash function chosen and explained.” Implementation in `node/` is still open; the task list is at the end.

The Python tree’s SHA-256 string hash and leading-hex-zero target are a lab oracle for *logical* rules (UTXO, fees, same-block spends). They are not a money rule.

---

## 1. What the prototype does

`gigachain/block.py` hashes a UTF-8 string:

```
SHA256("{index}:{timestamp}:{previous_hash}:{nonce}:{merkle_root}")
```

`meets_target` accepts a hash whose hex encoding starts with `N` zero characters. `N` starts at 4 and, every 20 blocks, moves by ±1 according to whether the window was faster than half or slower than double the 10-second target. `N` is clamped to `[1, 6]`.

`gigachain/difficulty.py` scores a block as `16 ** N` and selects the chain with the larger sum (then length, then tip hash).

`gigachain/miner.py` rebuilds that string, increments a Python `int` nonce, and stops when the hex prefix matches.

Genesis is not checked. There is no compact target, no extra-nonce commitment, and no domain separation by network.

---

## 2. Why that cannot be money

### 2.1 SHA-256 as the *work* function

SHA-256 is a fine merkle/txid hash. It is a failed work function for a chain whose constitution says “anyone with a general-purpose computer can mine” and “specialized hardware must not be the intended winner.”

- The function is data-in, fixed circuit. That is what Bitcoin ASICs already are. A current SHA-256 miner is on the order of 10^6–10^8 times a laptop core on the same hash. A new SHA-256 chain inherits that hardware market on day one.
- Rental markets price SHA-256 in TH/s. A low-hashrate launch is a weekend 51% using machines that already exist for another coin.
- [CONSTITUTION.md](CONSTITUTION.md) §13 forbids merge-mining with any SHA-256 or Scrypt ASIC network. Using SHA-256 as PoW makes that ban a policy wish: the same chips, same pools, same firmware.
- The prototype’s preimage is a decimal/hex string, not a fixed-width header. Field widths, separators, and UTF-8 make an unstable consensus object. Two implementations that print timestamps differently will disagree on validity.

SHA-256 remains the hash for `txid` and merkle (double-SHA-256 of *binary* encodings). Only the header work function changes.

### 2.2 Leading hex zeros as difficulty

A hex prefix of length `N` is a 4-bit step. Valid work jumps by exactly 16×. There is no value between `N=4` and `N=5`.

Consequences:

| Property | Prototype | Constitution §4 |
|----------|-----------|-----------------|
| Target | `hash_hex.startswith("0"*N)` | compact `nBits`, 256-bit integer compare |
| Retarget | ±1 hex char, every 20 blocks | ×[0.25, 4] on a 2016-block window |
| Clamp | `MIN_DIFFICULTY=1`, `MAX_DIFFICULTY=6` | none |
| Work | `16 ** N` | `2^256 / (target + 1)` |
| Block time | 10 s | 60 s |

`MAX_DIFFICULTY=6` is a hard cap on security. At `N=6` expected hashes per block are `16^6 = 16_777_216`. A single core running SHA-256 in C does that in well under a second. The clamp exists so a laptop always produces a block in the lab. Constitution §13 forbids shipping a clamp “so a laptop always wins even when an attacker has 1000× hashrate.”

`MIN_DIFFICULTY=1` plus a ±1 stepper cannot absorb a real hashrate spike. A window that is 8× too fast still only adds one hex zero. The next window, if still fast, adds one more — until it hits 6 and stops. An attacker who can outrun the clamp writes history cheaper than honest miners can extend it.

`16 ** N` is not additive work in the Bitcoin sense. Two chains at `N=4` for 100 blocks and `N=5` for 7 blocks compare as `100·16^4` vs `7·16^5` = 6553600 vs 1835008. That is fine as a *shape*, but the underlying `N` cannot represent “this block was 1.3× harder.” After a 2016-block retarget the prototype would still only be able to say “one more hex zero” or not.

`compare_chains` still uses length as a second key. Constitution §4: most work wins; length is not a selection key; tip hash is last resort only if work is identical.

None of this is a bug in the lab. It is why the lab is labeled oracle, not ledger.

---

## 3. What mainnet needs

From the constitution, restated as engineering constraints:

1. **CPU-hard work.** A general-purpose 64-bit machine with a few GiB of RAM is the intended miner. GPUs may exist; they must not be the design point. ASICs must not be cheap relative to that CPU.
2. **Asymmetric verify.** A full node checking headers during IBD cannot spend miner-equivalent time or miner-equivalent RAM on every header.
3. **Wide target.** `nBits` compact encoding, work `2^256 / (target + 1)`, retarget every 2016 blocks, clamp the *timespan* to `[0.25×, 4×]`, no max difficulty.
4. **Binary header.**  
   `version || prev_hash || merkle_root || timestamp || nBits || nonce || extra_nonce_root`
5. **Network split.** Testnet uses the same *family* (same function, same verify path). Regtest may be cheaper. Magic, genesis, and PoW domain must not mix.
6. **No merge-mine.** Input to the work function is not a Bitcoin/Litecoin header.

RandomX is the only candidate that hits (1) and (2) with a shipped C library, four 2019 audits, and years of public hashrate.

---

## 4. RandomX

Reference: [tevador/RandomX](https://github.com/tevador/RandomX). Specification `doc/specs.md`, rationale `doc/design.md`, knobs `doc/configuration.md`. C API in `src/randomx.h`. C++11 implementation.

### 4.1 What it computes

`RandomX(K, H) → 32 bytes`.

- `K` is an epoch key. It is **not** miner-chosen. It is derived from a key block already in the chain (see §6.2).
- `H` is the header preimage (the binary blob in §6.1).
- The 32-byte output is interpreted as an unsigned big-endian integer and compared to the compact target: `hash ≤ target`.

Internally: Argon2d expands `K` into a 256 MiB Cache; the Cache expands into a 2080 MiB Dataset; a VM runs 8 chained random programs of 256 instructions against a 2 MiB scratchpad that mirrors L1/L2/L3; Blake2b plus AES (hardware when present) close the hash. Programs are JIT-compiled on x86-64, ARM64, and RISCV64. Other archs use the interpreter.

Chaining 8 programs is load-bearing. A miner that filters “easy” programs or drops division/sqrt on custom silicon wastes the earlier programs in the chain. `N=8` is the audited default; do not lower it.

### 4.2 Fast vs light

| Mode | Memory | Role | Cost (order of magnitude) |
|------|--------|------|---------------------------|
| Fast (`FULL_MEM`) | 2080 MiB Dataset, shared | miners; optional IBD | ~1.6 ms / hash / core on a 2017 Ryzen 7 1700 @ 3.0 GHz (design.md Appendix C) |
| Light | 256 MiB Cache | default verify | ~14.8 ms / hash on the same core, ~13.2 ms of that in SuperscalarHash |

Both modes are specified to produce the same 32 bytes. A node that verifies in light mode and a miner that searches in fast mode cannot disagree if they share `K`, `H`, and the RandomX version.

The 8× time ratio at 1/8 the memory is deliberate. Design.md §1.4.1: area-time product of light mode is not supposed to undercut fast mode, so light mode is not a mining strategy. Empirical fast/light hashrate on the README table is roughly 4–7× on desktop parts (i9-9900K: 5770 vs 1160 H/s), not a free 8×, because light mode still burns ALU on SuperscalarHash.

Cache init is Argon2d, 3 passes, 256 MiB (`RANDOMX_ARGON_MEMORY = 262144` KiB). Dataset fill from the Cache is the slow part of an epoch change (tens of seconds on a desktop if done in fast mode). Light-mode nodes only rebuild the Cache.

### 4.3 Verify cost on Gigachain’s clock

Target spacing is 60 s, retarget 2016, so one year is 525_600 headers.

| Path | RAM | Serial time / year of headers |
|------|-----|-------------------------------|
| Light, ~15 ms | 256 MiB | ~2.2 h |
| Fast, ~1.6 ms | 2080 MiB | ~14 min |

Acceptable for a full node. Not acceptable as a per-header cost on a phone or in WASM.

IBD implication: headers-first is mandatory (already in the constitution). Verify every header except genesis. Do **not** allocate a Dataset per peer. One Cache (and optionally one Dataset) per process, keyed by epoch. Unknown peers get a header rate limit before RandomX is run; a 15 ms hash is a cheap CPU DoS if you accept unbounded `headers` messages.

Signature checks on 1 MB blocks will dominate once the header chain is caught up. PoW is the IBD-header tax, not the steady-state tax.

### 4.4 ASIC / FPGA / GPU

RandomX’s claim is **device binding**, not a proof that no ASIC can exist.

- **FPGA:** each hash is a new program. Typical bitstream load is tens of seconds. There are 2^512 program seeds; they cannot be precompiled. A soft CPU on an FPGA is a worse CPU. That argument has held.
- **GPU:** open CUDA/OpenCL kernels exist (SChernykh, shipped in XMRig). They run. They lose to a dense CPU on hashes per watt and hashes per dollar for this instruction mix (integer + FP + 2 MiB scratchpad + 64-byte Dataset loads). GPUs are not “banned”; they are a worse fit. A well-written GPU miner is still a miner. Treat that as residual, not a surprise.
- **ASIC:** a chip that *is* a CPU (wide OoO, AES, FP, large cache) is allowed by the design — that is a desktop CPU. A chip that drops the unused CPU and keeps only RandomX is the threat. SuperscalarHash, chained programs, and the 2080 MiB Dataset exist to make that chip as expensive as a CPU. 2019 audits (Trail of Bits, X41, Kudelski, QuarksLab) found no critical break. Six years of Monero hashrate without a dominant commodity RandomX ASIC is evidence, not a theorem.
- **Botnets / browsers:** efficient mining wants ≥ 2.5 GiB per NUMA node and large pages. Light mode is a bad miner. WASM/JS lack the directed rounding RandomX needs, so browser mining is out. Low-RAM IoT is out. Ordinary compromised desktops are not out. That is the residual botnet surface of any CPU PoW.

Do not call RandomX “ASIC-proof.” Call it “the function whose intended winner is a CPU, with a public track record.”

### 4.5 C library and Rust bindings

Consensus code will call the **C API of a pinned tevador/RandomX commit**. Do not reimplement the VM in Rust for mainnet.

Relevant entry points:

- `randomx_alloc_cache` / `randomx_init_cache(cache, K, K_len)`
- `randomx_alloc_dataset` / `randomx_init_dataset` (fast mode only)
- `randomx_create_vm(flags, cache, dataset)`
- `randomx_calculate_hash(vm, H, H_len, out32)`
- `randomx_destroy_vm` / `randomx_release_*`

Flags that matter: `HARD_AES`, `JIT`, `FULL_MEM`, `LARGE_PAGES`, `SECURE`. Cache is shareable. Dataset is shareable. A VM is **not** shareable across threads. One VM per mining/verify thread.

Rust crates (`randomx-rs` / Tari, `randomx-bindings`, `rust-randomx`) are FFI wrappers around that C++ library. They are a convenience, not a second specification. The node should vendor or `cc`/`cmake` the C++ sources at a git hash, compile them in-tree, and keep the Rust side thin:

- safe wrappers that cannot drop a VM while a hash is in flight
- explicit `Network` so regtest never constructs a RandomX VM
- epoch cache: `(network, key_hash) → Cache/Dataset`

JIT writes W^X pages. Packaging must document that `gigachaind` needs an executable heap (SELinux `execheap` / `execmem`, some hardened kernels). `SECURE` mode trades speed for W^X; miners will not use it; verifiers may.

Python: the oracle does **not** grow a RandomX implementation. Conformance vectors for `(K, H, out)` are generated by the C library and checked by Rust. Python continues to check UTXO/script/fee vectors and, on regtest, the mock PoW.

### 4.6 Light clients (wallets, phones, explorers)

“Light mode” is 256 MiB. That is a Raspberry Pi full node, not an SPV client.

A headers-only wallet that recomputes RandomX is still a 256 MiB, multi-hour-per-decade-of-headers client. That is not a mobile wallet.

What actually works:

| Client | PoW it runs | What it trusts |
|--------|-------------|----------------|
| Full node | light or fast RandomX on every header | nothing but the genesis and the rules |
| Pruned full node | same | same; historical block bodies droppable later |
| Wallet / explorer | none | a full node (local or remote) that already checked work |
| Assume-valid / checkpoint | none below a baked hash | the release signer, as Bitcoin Core does |

Do **not** add a second, cheap header hash “for SPV.” That hash becomes the thing an attacker forges. Flyclient / NiPoPoW / assume-valid-after-N are post-v1 research. v1 light clients are remote full nodes.

Constitution already requires a stranger with a full node to audit supply. Wallets are not that stranger.

---

## 5. Alternatives, briefly

### SHA-256 (as work)

Verify is microseconds and RAM-free. Mining is an existing ASIC market. Merge-mine and NiceHash are free attacks on a new chain. Rejected by constitution §5 and §13. Kept only for txid/merkle and for regtest mock.

### Argon2id

Password KDF. Memory-hard, data-independent then data-dependent mix. RandomX already uses Argon2d to build the Cache.

As a *block* PoW it has the wrong cost curve: verify cost equals mine cost. There is no light mode. Set memory to 2 GiB and every IBD header allocates 2 GiB and burns miner time. Set memory to 16 MiB and an ASIC/GPU pipelines a fixed permutation. No random code, no Dataset/Cache split, no public chain history as PoW. Fine for wallet encryption (the Python v2 wallet is still PBKDF2; that is unrelated). Not a header function.

### Equihash

Asymmetric by design (Wagner generalized birthday): solvers burn RAM, verifiers check a short proof. That is attractive for light clients.

Practice: Zcash `n=200, k=9` grew Bitmain/Innosilicon ASICs within two years. GPU was the honest miner for a short window, then not. Parameter tweaks (Zcash’s later “ASIC-resistant” talk, Bitcoin Gold, etc.) bought time, not a CPU-majority network. NiceHash listed Equihash. The constitution’s miner is a CPU, not a GPU farm and not an Equihash ASIC. Cheap verify is not worth losing the hardware target.

### Others not evaluated at length

ProgPoW is GPU-bound. Ethash/Etchash is GPU then ASIC. KawPow/Autolykos same class. Cuckoo/Cuckatoo is Grin’s graph PoW with its own ASIC history. None match “desktop CPU, light verify, audited C library.”

| | SHA-256 | Argon2id | Equihash | RandomX |
|--|---------|----------|----------|---------|
| Intended device | ASIC | CPU (KDF) | GPU, then ASIC | CPU |
| Verify vs mine | ~equal, both cheap | equal, both expensive if hard | cheap verify | ~8× slower verify, 1/8 RAM |
| Light clients | headers are cheap | headers are expensive | proofs are small | 256 MiB “light,” not SPV |
| Existing rental / ASIC market | yes | no (as PoW) | yes | CPU / some GPU; no dominant ASIC |
| Merge-mine risk | high | none | low | none if `K`/salt/domain are ours |
| Implementation | everywhere | libargon2 | multiple, parameter-fragile | one C++ ref + FFI |
| Fits constitution §5 | no | no (no light verify) | no (not CPU-first) | yes |

---

## 6. How RandomX attaches to Gigachain

### 6.1 Header and preimage

Header, consensus-frozen:

```
version:           u32 le
prev_hash:         32 bytes
merkle_root:       32 bytes
timestamp:         u64 le          # unix seconds
nBits:             u32 le          # Bitcoin compact
nonce:             u32 le
extra_nonce_root:  32 bytes        # commitment to coinbase extra / aux
```

`H` for RandomX is that 116-byte serialization, prefixed by the 4-byte network magic from `gigachain_protocol::Network::magic`. Magic is part of the preimage so a testnet header is not a mainnet share.

`extra_nonce_root` exists because a 32-bit nonce is not enough search space at 60 s once hashrate grows. Miners increment `nonce`, then `extra_nonce` inside the coinbase (or an extra-nonce field committed in that root), then rebuild merkle and the root. The exact extra-nonce encoding is an implementation task; the header field is not optional.

Genesis (`index = 0`) is not PoW-checked. Its header is still this layout.

### 6.2 Epoch key `K`

Follow the RandomX README recommendation, adapted to 60-second blocks:

- Epoch length `RANDOMX_EPOCH = 2048` blocks.
- Lag `RANDOMX_LAG = 64` blocks.
- Switch when `height % 2048 == 64`.
- `K` is the **block hash of the last epoch-aligned ancestor**: the header hash at height `height - (height % 2048) - 64` for `height ≥ 64`, and a fixed genesis-domain seed before that.

At 60 s: epoch ≈ 1.42 days, lag ≈ 64 minutes. That is enough wall time to build the next Dataset in the background. Do not make `K` miner-selectable. Do not use the hash of the block being mined.

Mainnet and testnet use **different** Argon2 salts (`RANDOMX_ARGON_SALT`) so a Dataset cannot be reused across networks. Proposed:

| Network | Salt (compile-time, ≥ 8 bytes) |
|---------|--------------------------------|
| mainnet | `Gigachain\x01` |
| testnet | `Gigachain\x02` |
| regtest | unused (no RandomX) |

All other RandomX parameters stay at the audited defaults (`configuration.h` as shipped for the pinned commit). Changing program size, scratchpad, or Dataset size is a new algorithm and a new audit. Unique salt is the documented way to separate coins.

### 6.3 Target and work

Reuse the compact `nBits` already sketched in `node/crates/consensus`:

```
target = compact_to_target(nBits)          # 256-bit, Bitcoin layout
valid  = hash_meets_target(randomx_out, target)   # unsigned BE compare
work   = 2^256 / (target + 1)
```

Retarget every 2016 blocks from actual timespan, clamped to `[0.25, 4] × 2016 × 60` seconds. No `MIN_DIFFICULTY` / `MAX_DIFFICULTY`. Genesis and the first 2016 mainnet/testnet blocks use a frozen initial `nBits` written into the constitution at the ceremony (easy enough to mine on a few CPUs, not so easy that a laptop stamps 10 blocks/s). That number is a launch-gate constant, not a clamp.

Chain selection: higher cumulative work. Equal work → lower tip header hash. Length is not consulted.

### 6.4 Networks

| Network | Work function | Notes |
|---------|---------------|--------|
| `mainnet` | RandomX, salt `\x01` | one genesis, one time |
| `testnet` | RandomX, salt `\x02` | distinct genesis; miners and verifiers are real |
| `regtest` | mock | `hash256(magic \|\| header) ≤ target`, or a node flag that accepts any nonce when `nBits` is the maximum target |

Regtest must compile **without** requiring 256 MiB or a C++ JIT. Tests that exercise retarget, reorg, and subsidy use the mock. A node started as `regtest` refuses RandomX headers; a node started as `testnet`/`mainnet` refuses mock hashes. Mixing is a consensus bug.

---

## 7. Recommendation

- **Mainnet:** RandomX, pinned tevador commit, unique salt, epoch/lag as §6.2, `nBits` work as §6.3, binary header as §6.1.
- **Testnet:** same binary, same flags, different salt and genesis. If it cannot run RandomX it is not testnet.
- **Regtest:** mock PoW only.
- **Not recommended:** SHA-256 work, Argon2id work, Equihash, a custom RandomX parameter set, a second “light-client hash.”

This is the Gate 1 choice. Shipping it is Gate 2.

---

## 8. Implementation tasks (Rust node)

Ownership is `node/` unless noted. Python does not grow a miner.

### 8.1 Library

1. Add `crates/randomx` (or `gigachain-randomx` under `crypto`). Vendor tevador/RandomX at a git submodule / pinned tarball. Build with CMake from `build.rs`. Fail the build if the C library is missing on `mainnet`/`testnet` features.
2. Expose `hash_light(key, input) -> [u8; 32]` and `hash_fast(...)`. Property test: light == fast on a few hundred random `(K, H)` pairs.
3. Compile-time salts from §6.2. Feature flags: `randomx` (default for the daemon), `mock-pow` (regtest / unit tests).
4. Cache/Dataset pool keyed by `(Network, key32)`. Init next epoch in a background thread after height `epoch_end`. Do not block `getheaders` on Dataset fill; light-verify from Cache if the Dataset is not ready.
5. Document huge pages, JIT/`execmem`, and `RANDOMX_FLAG_SECURE` for packagers.

### 8.2 Consensus

6. Freeze the 116-byte header + 4-byte magic preimage. Consensus test vector: one hex header → one RandomX output for a known `K`.
7. Implement epoch `K(height, ancestor_headers)` exactly. Vectors at heights `0, 63, 64, 2047, 2048, 2111, 2112`.
8. Wire `hash_meets_target` to RandomX output (already sketched). Add `header_work(nBits) -> U256` = `2^256 / (target + 1)`. Replace any leftover length-first selection.
9. Retarget: port Bitcoin’s timespan clamp to `RETARGET_INTERVAL=2016`, `TARGET_BLOCK_TIME_SECS=60`. No min/max `nBits` beyond “target must be in `(0, 2^256)`.”
10. Genesis exemption only. Every `height ≥ 1` header on testnet/mainnet runs RandomX.
11. `Network::Regtest` path: `hash256(magic || header)` vs target. Same `nBits` math, same work formula, no RandomX.

### 8.3 Node behavior

12. Verify path default = light mode. Config `full_verify=true` allocates the Dataset (operators with ≥ 3 GiB free).
13. Miner: fast mode, one VM per thread, increment `nonce` then extra-nonce, recompute merkle/`extra_nonce_root`. Do not hash the UTF-8 string. Do not call Python `mine_block` from the daemon.
14. Header DoS: cap `headers` batch size; score-ban peers whose headers fail RandomX; never take a Dataset lock per inbound message.
15. IBD: headers first, verify work before bodies. Report epoch rebuild in logs, not as a stall with no progress.
16. RPC: `getblockheader` shows `nBits`, target, RandomX hash, epoch key height. `gettxoutsetinfo` stays an emission check, not a PoW check.

### 8.4 Conformance and CI

17. `conformance/pow/` JSON or hex files: `(network, height, K, header, hash, nBits, accept)` generated by the C library. Rust must pass. Python oracle either skips these or shells out to a tiny `randomx-tool` — it must not re-derive the hash.
18. CI matrix: linux x86-64 + linux aarch64 (interpreter or JIT), with and without AES flags, asserting identical hashes.
19. A test that a mainnet-salt hash ≠ testnet-salt hash on the same `(K, H)`.
20. A test that a `regtest` node rejects a well-formed RandomX solution and a `testnet` node rejects a mock SHA-256 solution.

### 8.5 Explicitly out of this work

- Changing RandomX parameters other than salt.
- GPU miner in-tree.
- Merge-mining auxiliaries.
- Python production miner.
- Assume-valid checkpoints (policy, after testnet has a history).
- Replacing SHA-256 for txid/merkle.

---

## 9. What is frozen vs still a launch number

Frozen by this document + constitution:

- Function: RandomX (tevador reference).
- Networks: RandomX on mainnet and testnet; mock on regtest.
- Header layout and magic-prefixed preimage.
- Epoch 2048 / lag 64.
- Work formula and nBits retarget shape.
- Unique salts per public network.
- Default parameters except salt.

Not frozen here (ceremony / constitution tag):

- Exact tevador git commit (pin before testnet; do not bump without a hash-compat check).
- Initial mainnet/testnet `nBits`.
- Extra-nonce commitment encoding inside `extra_nonce_root`.
- Genesis header bytes.

Until those last items are in a tagged constitution, there is still no mainnet. There is a chosen function.
