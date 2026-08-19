# Gigachain mainnet fan-out

**Run:** `gigachain-mainnet-fanout` · 2026-08-18 · **100/100 ok**, 0 fail.  
Raw per-task lines: [FANOUT_DIGEST.txt](FANOUT_DIGEST.txt). This file is the four synthesizers.

Agents ok: 100 fail: 0

## CONSTITUTION: money rules (emission, hash, difficulty, addresses, tx/block, coinbase, inscriptions, stealth boundary)

# Constitution: money rules

Normative source: `docs/CONSTITUTION.md` (draft, not activated). Lab numbers in `PROTOCOL.md` v0.1 do not ship. Until a tagged release freezes hash + genesis, there is no mainnet.

## Emission

| Item | Rule |
|------|------|
| 1 GIGA | `100_000_000` base units |
| Subsidy | `5_000_000_000 >> (h / 2_102_400)` base units (integer shift) |
| Halvings | 33, then 0. No tail emission in v1 |
| Cap | `21_000_000` GIGA. Fees do not add supply |
| Premine | none. Height-0 coinbase unspendable. Mining starts at 1 |

`BLOCK_REWARD = 50` is display only. Consensus amounts are `u64` base units. Fee = `sum(inputs) − sum(outputs)`, claimed only in that block’s coinbase. Overpay or underpay is invalid.

## Hash (PoW)

Work function is **not** SHA-256. SHA-256 remains txid/merkle only (double-SHA-256 of binary encodings).

Header (binary; still serialized for genesis):

```
version || prev_hash || merkle_root || timestamp || nBits || nonce || extra_nonce_root
```

Accept iff `RandomX(K, H) ≤ target` as uint256. Testnet uses the same function; regtest may mock. UTF-8 `index:timestamp:prev:nonce:merkle` preimage is forbidden.

Always recompute block hash, merkle, and txid on receipt. Never trust stored digests.

Gate 1: RandomX is the chosen family (`docs/POW.md`). Not money until a tagged commit, initial `nBits`, extra-nonce encoding, and genesis header bytes are frozen.

## Difficulty and time

- Spacing 60 s. Retarget every 2016 blocks.
- `new_target = old × timespan / expected`; timespan clamped to `[0.25×, 4×]`.
- Compact `nBits`; reject overflow, negative, zero, oversize.
- Work = `2^256 / (target + 1)`. Selection is work-only; length is not a key; tip hash last resort on equal work.
- Genesis: not PoW-checked, contributes 0 work.
- Timestamps: MTP of last 11; not more than 2 h ahead of local wall clock. Drop non-decreasing-only and hex-zero `MIN/MAX_DIFFICULTY` (1–6).

## Addresses and spend

- Bech32 HRP `gc` / `tg` / `rg`, payload `0x00 || HASH160(33-byte compressed pubkey)`.
- libsecp256k1, RFC 6979, strict DER, low-S. Compressed `02`/`03` on-curve only.
- Spend: pubkey HASH160 must match UTXO `script_pk`. Per-input `script_sig` (pubkey + sig). Coinbase remains unsigned.
- Prototype `SHA256(pubkey)[:40]` hex never decodes on mainnet. Wrong-HRP / mixed-network addresses are invalid.
- v1 has no script VM. All spendable outputs are P2PKH-equivalent.

## Transaction and block

Binary codec. JSON is explorer/regtest only.

Regular tx: version (`u32`), inputs `prev_txid(32) || vout(u32) || script_sig || sequence`, outputs `value(u64) || script_pk`, `data` 0–520 B, locktime.

- `txid` = hash256 of signing serialization **excluding** `script_sig`. Coinbase dummy/`script_sig` (BIP34 height) **is** in the coinbase txid.
- Sighash covers version, prevouts, outputs, inscription, locktime — the same bytes the signature is over.
- Merkle over 32-byte txids; odd last-leaf duplicate.
- Consensus size = binary weight, cap **1_000_000** bytes. `MAX_TXS_PER_BLOCK` is policy.
- Dust **546** (consensus). Outputs strictly positive. Reject non-integer / bool / float amounts on decode.
- Reject intra-tx duplicate outpoints and duplicate txids (double-count is inflation).
- Same-block: later tx may spend an earlier **non-coinbase** output. Apply order = block order. Coinbase omitted from the working set until after the block.
- Exactly one coinbase, first. Header still serialized at height 0; `prev_hash` is 32 zero bytes.

## Coinbase

- Unsigned. Dummy input encodes height (BIP34).
- Value = `subsidy(height) + fees` exactly.
- Maturity **100** (lab 5 does not ship). Height-0 coinbase never spendable.
- Inscription/`data` on coinbase is also capped at 520 B (lab skips this today).

## Inscriptions

- Optional raw bytes; empty = none. Consensus type is 0–520 canonical bytes, not hex/`0x` mutation.
- Committed in txid and sighash so it cannot be stripped silently.
- No UTXO, balance, or ownership effect. Not a VM or token standard.
- 520 is consensus; relay/feerate/indexing/historical prune are policy.
- **Open contradiction:** §6.4 says nodes may prune payloads if a committed hash remains, but raw `data` in txid is not prunable. Either commit `H(data)` and store payload out-of-line, or delete the prune sentence. Do not ship both.

## Stealth boundary

Wallet library only. Consensus still sees ordinary P2PKH-equivalent outputs.

- Dual-key: scan `a`/`A`, spend `b`/`B`. One-time `P = Hs(shared)·G + B`. Subaddresses share one view key, distinct `B_i`.
- Do **not** freeze `st1`/`st2` as protocol. Do **not** write subaddress index or ephemeral `R` into `tx.data`.
- Amounts stay transparent. No rings, no confidential amounts in v1.
- After testnet: unmarked BIP-352-style silent payments. Do not consensus-encode `R`.
- `ga2` needs checksum + network HRP if it remains a wallet encoding; raw hex is not a money address. Drop v1 single-key from any mainnet wallet API.

## P2P_AND_STORAGE: IBD, messages, eclipse, UTXO db, seeds, ban score

## P2P and storage (mainnet)

Money-layer nodes authenticate **work**, not people. Cleartext TCP is an accepted v1 residual. `GET_CHAIN`, `chain.json`, one-shot JSON sockets, and an in-RAM UTXO rebuild are lab-only. Gate 4 is closed only after a documented eclipse attempt on public testnet.

### Status vs gates

| Piece | Lab (`gigachain/`) | Rust now | Ship |
|---|---|---|---|
| Framing | 4-byte BE + JSON, one msg then close | `magic\|\|cmd\|\|len\|\|hash256[0:4]\|\|payload` | Persistent sockets, same 4 MiB cap |
| Sync | Headers, then full `GET_CHAIN` on fork | Locator `getheaders` / `headers` / `getdata` (no TCP) | Headers-first, incremental bodies, no dump |
| Reorg | Wholesale `self.chain = peer_chain` if more work | `connect` extends tip only; `disconnect_tip` exists | Disconnect to ancestor + connect by **work** |
| UTXO | `get_utxo_set` full rescan, create-then-spend | In-memory apply/undo | Crash-safe incremental set + undo |
| Store | `chain.json` rewrite | `MemoryStore` alias | Block files + header index + undo |
| Eclipse | Unbounded inbound threads; trust `NEW_BLOCK.sender` | No listener | Seeds, slots, feelers, ban score |

Roadmap still open: reorg-by-work, on-disk UTXO/headers/undo, TCP + `version`/`verack`.

### Messages

Frozen command ids (`node/crates/p2p`): `version=1`, `verack=2`, `ping=3`, `pong=4`, `getheaders=5`, `headers=6`, `getdata=7`, `block=8`, `tx=9`, `inv=10`, `addr=11`, `getaddr=12`. Unknown `command` is a frame error. There is no `GET_CHAIN` / `CHAIN` / `GET_BLOCKS` / `NEW_BLOCK.sender`.

Frame: `magic[4] || command_u32_le || length_u32_le || checksum[4] || payload`. Checksum is `hash256(payload)[0..4]`. Reject: wrong magic, `len > 4 MiB`, truncated, extra bytes, unknown command. Magic and default ports isolate nets; mixed-net frames fail closed.

| | mainnet | testnet | regtest |
|--|---------|---------|---------|
| Port | 9333 | 19333 | 19444 |
| Magic | `47 49 47 41` (`GIGA`) | `54 47 49 47` (`TGIG`) | `52 47 49 47` (`RGIG`) |
| HRP | `gc` | `tg` | `rg` |

Handshake: `version` then `verack` before any other command. `ping`/`pong` must echo the same nonce. After handshake, only locators + `inv`/`getdata` move objects.

Caps (already in `msg.rs`): `MAX_HEADERS = 2000`, `MAX_INV = 50_000`. Locator is Bitcoin-shaped: tip, then exponential backoff, genesis last. Serve headers **after** the first known locator hash, stop at `stop` or the cap. Never dump tip-to-genesis. Empty locator from a fresh node is the only path that starts at height 0, and still only 2000 headers per reply.

`getdata` returns one `block` or `tx` per requested hash the node has. Recompute header hash, merkle (odd-duplicate-last over 32-byte txids), and txids on decode. Never trust a stored or advertised digest.

Gossip is `inv` then fetch. Do not adopt a block because a peer attached a `sender` host:port (lab `NEW_BLOCK` does this and will add that address as a peer — an eclipse inject).

Per-command cost: `getheaders` / `getdata` / `addr` are expensive; `ping` is cheap. They must not share one 60/10s token bucket. Charge **before** reading the payload. On exceed: increment ban score and disconnect. Do not hang the socket the way the Python limiter does.

### IBD

State machine (`IbdState`): `WaitHeaders` → `WaitBlocks { needed }` → `WaitHeaders` (or `Synced` if the header batch added nothing new).

1. Send `getheaders` with local locator, `stop = 0x00…00`.
2. On `headers`: check magic/network, batch size ≤ 2000, each header prev-links, `nBits` matches the 2016/60s retarget, MTP-11 + ≤2h future skew, hash ≤ target. Genesis is PoW-exempt and contributes 0 work. Height ≥ 1 is RandomX (regtest may use `hash256` vs the same `nBits` math). Score-ban headers that fail PoW. Never take a RandomX Dataset lock per inbound message; light-verify from Cache if the Dataset is not ready.
3. Compare **cumulative work** `2^256 / (target + 1)` on the header index. Length is not a key. Tip hash is last resort only if work ties.
4. If the peer’s header chain is not more work, ignore it. Do not fall back to a full dump (lab `_sync_full_chain`).
5. If it is more work, `getdata` only missing **bodies** on that header path, in height order, windowed (do not pipeline the whole chain).
6. Connect: header checks already done; UTXO apply is a separate step. Adopt the peer’s tip only after validate + more work.
7. Foreign genesis: disconnect and score.

`Ibd::on_headers` today only schedules fetches; it does not connect headers or compare work. That must move into the header index before bodies are requested. Phase-2 `MemoryChain::connect` rejecting non-tip parents is not IBD.

Reorg: walk the header index to the common ancestor, `disconnect_tip` applying undo at each step, then connect the new branch. Mempool re-admits txs from disconnected blocks and revalidates against the new UTXO set. Never replace an in-memory block list because a peer sent a longer array.

Reject a different genesis. A node whose data-dir network (magic, port, HRP, genesis) disagrees with `--network` exits; it does not mix.

### Eclipse, seeds, slots

Gate 4: DNS seeds + hardcoded seeds operated by **more than one person**. `seeds.txt` / DNS / compiled-in mainnet seeds. PR #20 (`peers.json`, `GET_PEERS`) is local bootstrap shape only — not the finished book.

Outbound: fixed outbound slots plus reserved **feeler** slots that try unused addresses and disconnect. Inbound: hard cap; refuse **before** accept-thread spawn (lab `_accept_loop` is thread-per-conn with `listen(16)` and no inbound budget).

Address keys: normalize IPv4-mapped IPv6; aggregate IPv6 `/64`; optional CGNAT `/24` policy so one prefix cannot fill inbound. Cap the peer book. Persist `peers.json` and `banlist` (constitution §11). Evict idle rate-limit keys; the Python `defaultdict(deque)` is a unique-IP memory DoS if copied.

Ignore unauthenticated self-reported listen addresses as a connection target. `addr`/`getaddr` are gossip, not trust.

Cleartext MITM can observe. It cannot park a node on a minority fork if IBD compares work and never dumps the chain.

### Ban score

Persistent, per-address-key. Increment and disconnect; do not silent-drop and keep the socket.

| Event | Direction |
|---|---|
| Wrong magic / mixed net | Immediate disconnect; high score |
| Oversized frame, bad checksum, unknown command, trailing bytes | +score |
| `headers` over cap, inv over cap | +score |
| Header fails prev / `nBits` / MTP / PoW | +score; RandomX fail is explicitly scored (POW.md §8.3) |
| Block/tx fails consensus after `getdata` | +score; invalid-block is not “maybe later” |
| Rate-limit / cost budget exceeded | +score + disconnect |
| Foreign genesis | Ban |

Threshold → write banlist (same atomic temp/fsync/replace as other stores), refuse reconnects until expiry. Same manager in Rust `p2p`; Python stays oracle.

### UTXO db and disk

Constitution §11: block files + undo, header index, crash-safe UTXO, peers, banlist, encrypted wallet. `chain.json` is regtest/dev only.

**Layout (operator data-dir, versioned):**

- `blocks/blkNNNNN.dat` — append-only binary blocks (`header || txs`).
- `blocks/revNNNNN.dat` — per-block undo, same height order.
- Header index: hash → `{header, height, cumulative_work, file, offset}`. IBD and work comparison read this, not bodies.
- UTXO set: `OutPoint → {value u64, script_pk, height, is_coinbase}`. Maturity 100 uses those two flags. Genesis coinbase is unspendable and must not appear as a spendable coin.
- `peers.json`, `banlist`, encrypted wallet. Refuse plaintext v1 keystores on testnet/mainnet.
- Network/genesis cookie in the data-dir; refuse mixed nets.

**Apply.** Split header accept from UTXO connect. Regular txs: **spend then create** so an intra-tx duplicate outpoint cannot inflate or double-count fees (Python `get_utxo_set` adds all outputs then pops inputs; a duplicated input can miss a spend). Reject duplicate outpoints inside one tx and duplicate txids in one block. Same-block: later non-coinbase may spend an earlier output in block order. Coinbase outputs stay out of the spendable working set for that block (maturity 100 anyway; height-0 coinbase never spendable). Coinbase value = `subsidy(h) + fees` exactly.

**Undo.** `BlockUndo` already records spent `(OutPoint, Coin)` in input order. Disconnect: remove created outputs (block tx order reversed), restore spent coins. Do not rescan from genesis.

**Crash safety.** Append; do not rewrite the chain on every block. Commit order: block bytes → undo → UTXO batch → header-index tip. Each step: temp file, `fsync`, `os.replace` (lab `_atomic_write_json` shape, binary payloads). Missing store → `None` (fresh node). Corrupt or empty-but-present store → hard fail, do not treat as genesis. Never load persisted blocks without validation.

`node/crates/storage` is the operator backend. `MemoryStore` is a test alias, not a money-net process. Explorer and RPC consume the node’s accepted tip/UTXO (`gettxoutsetinfo`); they do not re-derive settlement from `chain.json`.

### Must not ship

- `GET_CHAIN` / tip-to-genesis header or block dump.
- Reorg by length or by replacing an in-memory list.
- Trusting `NEW_BLOCK.sender` or any peer-supplied listen address for sync.
- `chain.json` on testnet/mainnet; full UTXO rescan on `add_block`.
- Thread-per-accept, one token bucket for all commands, unbounded limiter map.
- Single-operator seeds as the only bootstrap.


## CONFORMANCE: list named test vectors to extract from tests/ into conformance/

## Conformance

`conformance/` is the Gate 2 contract (CONSTITUTION §12, PROTOCOL_V1, LAUNCH Gate 2). Extract means a frozen `{id, rule, should_accept, fixtures}` JSON that both the Python oracle and the Rust node replay. Fixtures must be **binary hex** (header, txid, merkle, sighash, nBits), not the v0.1 UTF-8/JSON preimages currently written by `conformance/export_vectors.py`.

`tests/` is the source of **kept logical rules**. It is not a dump target. Prototype constants (`BLOCK_REWARD=50`, maturity 5, hex-zero difficulty, `SHA256[:40]`, `GET_CHAIN`, hex inscription strings) stay in pytest as the lab oracle and must not become mainnet vector bytes.

### Already in `conformance/vectors/` (keep ids; rewrite fixtures)

| Vector id | Source | Action |
|-----------|--------|--------|
| `reject-negative-or-zero-output` | `tests/test_hardening.py::TestPositiveAmounts` | keep; add dust-546 case |
| `reject-overspend` | `tests/test_chain.py::test_outputs_exceed_inputs_rejected` | keep; amounts → u64 base units |
| `coinbase-unique-per-height` | `tests/test_chain.py::test_coinbase_tx_id_unique_per_block` | keep; BIP34 height in coinbase `script_sig` |
| `coinbase-claims-fees-exactly` | `tests/test_fees.py::TestCoinbaseReward` | keep; subsidy `5e9 >> (h/2102400)` |
| `same-block-spend-ok` | `tests/test_consensus.py::TestSameBlockChaining` | keep as-is logically |
| `coinbase-immature-reject` | `tests/test_consensus.py::TestCoinbaseMaturity` | keep; retarget maturity 5 → **100** |
| `txid-excludes-signatures` | `tests/test_wallet.py::test_signatures_excluded_from_tx_id` | keep; dSHA256 of binary sighash bytes |
| `inscription-max-520` | `tests/test_inscriptions.py::TestMakeInscriptionTx` / `TestInscriptionInBlock` | keep; raw 0–520 bytes, not hex |
| `inscription-in-txid` | `tests/test_inscriptions.py::TestTxIdWithData` | keep |
| `better-chain-is-more-work` | `tests/test_work_privacy.py::TestChainWork` | keep selection key; work = `2^256/(target+1)` |
| `reject-bad-sig` | `tests/test_wallet.py::test_invalid_signature_rejected` | keep; libsecp256k1 / strict DER / low-S |
| `reject-wrong-pubkey` | `tests/test_wallet.py::test_wrong_key_tx_rejected` | keep; HASH160 match, not SHA256[:40] |

### Extract next (named, from `tests/`)

**Header / linkage / merkle** — CONSTITUTION §5, §7

| Vector id | Source | Expect |
|-----------|--------|--------|
| `genesis-index-0-prev-zeros` | `test_chain.py::test_genesis_structure` | index 0, prev 32 zero bytes, header still serialized, PoW-exempt |
| `recompute-block-hash` | `test_chain.py::test_tampered_block_hash_rejected`, `test_mining.py::test_mined_block_hash_is_correct` | stored hash ignored; recompute over binary header |
| `reject-prev-hash-mismatch` | `test_chain.py::test_tampered_previous_hash_rejected`, `test_mining.py::test_mined_block_previous_hash` | `prev == parent header id` |
| `reject-wrong-index` | `test_chain.py::test_wrong_index_rejected` | height = parent + 1 |
| `merkle-single-txid` | `test_chain.py::test_merkle_single_tx` | one leaf = that 32-byte txid |
| `merkle-two-txids` | `test_chain.py::test_merkle_two_txs` | `hash256(txidA\|txidB)` |
| `merkle-odd-duplicate-last` | `test_chain.py::test_merkle_odd_count` | last leaf duplicated |

**Coinbase / UTXO** — §3, §6.2–6.3

| Vector id | Source | Expect |
|-----------|--------|--------|
| `coinbase-is-first` | `test_mining.py::test_mined_block_coinbase_is_first` | exactly one coinbase, index 0 |
| `coinbase-encodes-height` | `test_mining.py::test_mined_block_coinbase_encodes_height` | dummy input / BIP34 height = block height |
| `reject-wrong-coinbase-height` | `test_chain.py::test_wrong_coinbase_height_rejected` | reject; must fail as coinbase, not as a PoW miss |
| `coinbase-remains-unsigned` | `test_wallet.py::test_coinbase_remains_unsigned` | no ECDSA required |
| `coinbase-mature-ok` | `test_consensus.py::TestCoinbaseMaturity::test_mature_coinbase_spendable` | spendable at `create+100` |
| `reject-double-spend` | `test_chain.py::test_double_spend_rejected` | claimed-set / UTXO |
| `reject-missing-utxo` | `test_chain.py::test_spend_nonexistent_utxo_rejected` | unknown outpoint |
| `fee-is-inputs-minus-outputs` | `test_fees.py::TestFeeCalculation::test_fee_stored_as_inputs_minus_outputs` | fee ≥ 0; remainder only in that coinbase |
| `coinbase-multi-fee-sum` | `test_fees.py::TestCoinbaseReward::test_coinbase_with_multiple_fee_txs` | sum of block fees |

**Script / sighash** — §6.1–6.2

| Vector id | Source | Expect |
|-----------|--------|--------|
| `reject-unsigned-regular-tx` | `test_wallet.py::test_unsigned_tx_rejected` | regular tx missing `script_sig` |
| `reject-empty-inputs` | `test_hardening.py::TestPositiveAmounts::test_empty_inputs_rejected` | no inputs |
| `sighash-covers-outputs` | `test_wallet.py::test_tampered_output_fails_verification` | dest change invalidates |
| `sighash-covers-amount` | `test_wallet.py::test_tampered_amount_fails_verification` | value change invalidates |
| `inscription-in-sighash` | `test_inscriptions.py::TestSignaturesWithData` | data / empty-vs-present |
| `empty-inscription-equals-none` | `test_inscriptions.py::test_empty_bytes_stored_as_empty_string`, `TestNonInscriptionUnchanged` | `data=[]` ≡ no inscription |
| `restore-from-32-byte-key` | `test_storage.py::TestWalletPersistence::test_generate_export_import_same_address` | same compressed pubkey / address |

**Mempool (policy, same validator)** — §6, mempool digest KEEP

| Vector id | Source | Expect |
|-----------|--------|--------|
| `mempool-reject-coinbase` | `test_mempool.py::test_reject_coinbase` | coinbase never in pool |
| `mempool-reject-duplicate-txid` | `test_mempool.py::test_reject_duplicate` | |
| `mempool-reject-claimed-utxo` | `test_mempool.py::test_reject_double_spend_in_mempool` | one claimant |
| `mempool-drop-confirmed` | `test_mempool.py::test_mined_txs_removed_from_node_mempool` | |
| `mempool-revalidate-after-reorg` | `test_mempool.py::test_revalidate_drops_stale_txs` | re-admit disconnected txs that still pass |

**Time / work / P2P shape**

| Vector id | Source | Expect |
|-----------|--------|--------|
| `timestamp-max-2h-future` | `test_hardening.py::TestTimestampSkew::test_far_future_timestamp_rejected` | wall clock only for future-skew |
| `genesis-work-is-zero` | `test_work_privacy.py::TestChainWork::test_genesis_has_zero_work` | |
| `equal-work-same-tip-no-replace` | `test_work_privacy.py::test_equal_work_same_tip_no_replace` | tip-hash last resort |
| `reject-foreign-genesis` | `test_network_m3.py::TestHeaderSync::test_sync_noop_when_peer_shorter` | different genesis refused |
| `headers-first-incremental` | `test_network_m3.py::test_incremental_sync_when_extending` | locator window, no tip-to-genesis dump |
| `ping-pong-nonce-match` | `test_network_m3.py::TestPing::test_ping_pong` | |
| `p2p-max-payload-4mib` | `test_hardening.py::TestMessageSize` | length prefix; reject oversize |
| `rate-limit-independent-keys` | `test_network_m3.py::TestRateLimiter` | per-key sliding window |

**Storage (operator, not money rules)**

| Vector id | Source | Expect |
|-----------|--------|--------|
| `missing-store-returns-none` | `test_storage.py` missing wallet/chain | |
| `corrupt-store-hard-fail` | `test_storage.py::test_corrupt_wallet_raises`, `test_tampered_chain_file_rejected` | |
| `wallet-mac-before-plaintext` | `test_product.py::TestWalletEncryption::test_wrong_password_fails` | integrity tag first |

### Do not extract (leave in `tests/`)

| Source | Why |
|--------|-----|
| `test_mining.py::test_meets_target_*` | leading-hex-zero target is deleted |
| `test_consensus.py::TestDifficulty` (`±1` window, `[1,6]` clamp) | replaced by nBits / 2016 / 60s |
| `test_chain.py::test_decreasing_timestamp_rejected` | non-decreasing-only is deleted; replace with MTP-11 |
| `test_chain.py::test_genesis_structure` coinbase → `"alice"` + 50 | genesis coinbase is unspendable; no `new_genesis(host)` |
| `test_chain.py::test_utxo_set_after_genesis` / spend of height-0 coinbase | height-0 unspendable |
| `test_chain.py::test_get_block*` / `test_last_block_empty_raises` | API, not consensus |
| `test_fees.py::test_zero_fee_allowed_in_mempool` | min-relay-feerate; zero-fee filler is not a money vector |
| `test_fees.py::TestMiningPrioritization` raw-fee sort | rank by ancestor feerate / vbyte |
| `test_storage.py::test_mine_block_truncates_to_max_txs` | `MAX_TXS_PER_BLOCK` is policy |
| `test_storage.py::test_mempool_full_rejected` (count=1000) | weight budget + feerate eviction |
| `test_network.py::test_sync_adopts_longer_chain` / `test_network_m3.py::test_full_sync_on_divergence` | length + `GET_CHAIN` wholesale replace banned |
| `test_inscriptions.py::TestIndexer` | indexer is optional / bounded, not an oracle |
| `test_inscriptions.py::test_data_stored_as_hex` / `test_invalid_hex_data_rejected_*` | wire type is raw bytes, not hex |
| `test_product.py::test_plaintext_still_works` | refuse v1 plaintext on testnet/mainnet |
| `test_work_privacy.py::TestStealth`, all of `test_dual_key_stealth.py` | wallet-only; do not freeze `st1`/`st2` |
| `test_product.py::TestLiveExplorerLoad`, packaging tests | explorer is a view, not consensus |
| `test_block_work_scales_with_difficulty` (`16**d`) | work formula changes |

### Cannot extract — tests do not exist (author new vectors)

`tests/` has no dust, nBits, halving, bech32, intra-tx duplicate outpoint, or binary codec cases. Add these as new files, not as copies:

| Vector id | Rule |
|-----------|------|
| `genesis-coinbase-unspendable` | §3 / §6.3; mining starts at 1 |
| `genesis-frozen-commitment` | timestamp + commitment string; no `time.time()` |
| `subsidy-halving-schedule` | `5_000_000_000 >> (h/2_102_400)`, 33 then 0; table in `docs/EMISSION.md` |
| `dust-546-reject` | consensus dust; outputs in `(0, 546)` invalid |
| `amounts-u64-only` | reject bool/float/oversize vs `21e6*1e8` |
| `intra-tx-duplicate-outpoint` | same input twice is inflation |
| `duplicate-txid-in-block` | reject |
| `coinbase-data-cap-520` | coinbase `data` currently unchecked |
| `header-binary-80-plus-extranonce` | `version\|prev\|merkle\|time\|nBits\|nonce\|extra_nonce_root` |
| `nbits-hash-leq-target` | accept iff hash ≤ target as uint256 |
| `nbits-reject-overflow-negative-zero` | compact decode |
| `retarget-2016-clamp-025-4x` | timespan clamp; 60 s |
| `work-2pow256-over-target-plus-one` | replaces `16**zeros` |
| `mtp-11-timestamp` | median of last 11; not non-decreasing-only |
| `max-block-1_000_000-binary` | serialized weight; drop JSON 100k |
| `bech32-gc-tg-rg-hash160` | ver `0x00` + HASH160(33B compressed) |
| `prototype-hex-address-never-decodes` | one-way map; SHA256[:40] must fail on `gc` |
| `compressed-pubkey-02-03-only` | reject uncompressed / off-curve |
| `libsecp256k1-strict-der-low-s` | |
| `per-input-script-sig` | stop copying one sig onto every input |
| `binary-sighash-preimage` | version / prevouts / outputs / data / locktime / sighash type |
| `network-magic-hrp-isolation` | refuse mixed nets |

Format: one JSON file per id under `conformance/vectors/`, listed in `catalog.json`. Stealth stays out of that catalog. Adding a consensus rule without a vector is incomplete.


## LAUNCH_GATES: ordered blockers before any public mainnet, and testnet-first comms

# Launch gates

No public mainnet, ticker, listing, or “buy GIGA” until Gates 0–7 are true **in public**. The constitution is a draft until a tagged activation ([CONSTITUTION.md](docs/CONSTITUTION.md) §14). Changing it after activation is a hard fork. The Python tree is the logical oracle, not the process that holds value.

A false gate is not a soft delay. It is a demo.

**Now (2026-08-18):** Gate 0 wording exists in the README. Gates 1–7 are not passed. RandomX is chosen and written up ([POW.md](docs/POW.md)); it is not implemented or pinned. Roadmap still open before any public money net: reorg-by-work, crash-safe UTXO/headers/undo, TCP `version`/`verack`, tagged PoW freeze, ≥90-day testnet, independent review, ceremony last.

Order is load-bearing. Do not skip ahead. Do not “soft-launch” mainnet to get a ticker.

---

## Gate 0 — Honesty (comms, every artifact)

Binds from this commit until Gate 7. Failure here voids later gates.

- README, git tags, release notes, social posts, explorer chrome, and RPC banners say **testnet** or **lab/regtest**. They do not say mainnet is live.
- `gigachain/` + `run_node.py` are labeled **spec/oracle**. They must not be shipped as a money binary. Operators run `gigachaind` only after Gates 2–4 exist.
- No ticker promotion, no “buy GIGA”, no exchange listing against this repository.
- Explorer is a read-only view of **one** node tip (network, height, tip hash). It must not sign, mine, mint genesis, or present its snapshot as consensus.
- `--network {mainnet,testnet,regtest}` with ports `9333` / `19333` / `19444`, distinct magic and HRP `gc` / `tg` / `rg`. Refuse a mixed data-dir. A node that will peer both nets is a consensus bug.
- Never mint genesis into a local wallet. Load the frozen unspendable genesis or exit.
- Prototype hex addresses (`SHA256(pubkey)[:40]`) and `st1`/`st2` markers are not money-layer identifiers. Do not publish them as receive addresses.

## Gate 1 — Frozen money rules

A **tagged** constitution with no open TBD that changes validation. Evaluation write-ups are not a freeze.

Must be in the tag, with conformance vectors:

| Object | Frozen value | Lab leftover that must not ship |
|--------|----------------|----------------------------------|
| Header | `version \|\| prev \|\| merkle \|\| time \|\| nBits \|\| nonce \|\| extra_nonce_root` (binary) | UTF-8 `index:time:prev:nonce:merkle` SHA-256 |
| PoW | RandomX (tevador C API, unique salt per net); accept iff hash ≤ target | SHA-256 work; leading-hex-zero target |
| Work | `2^256 / (target + 1)`; most-work wins; length is not a key | `16**leading_zeros`; length-then-hash |
| Clock | 60 s target; retarget 2016; timespan clamp `[0.25×, 4×]` | 10 s; interval 20; ±1 hex step |
| Difficulty | compact `nBits`; no min/max clamp | `MIN_DIFFICULTY=1`, `MAX_DIFFICULTY=6` |
| Emission | `subsidy(h) = 5_000_000_000 >> (h / 2_102_400)`; 33 halvings then 0; 21e6 GIGA cap | flat `BLOCK_REWARD=50` |
| Genesis | index 0, prev 64 zeros, PoW-exempt, **unspendable** coinbase; mining starts at 1 | `new_genesis(host)` / live `time.time()` |
| Amounts | `u64` base units; consensus dust 546; reject bool/float | display integers as consensus |
| Block cap | 1_000_000 **binary** bytes | JSON 100_000; `MAX_TXS_PER_BLOCK` as money rule |
| Coinbase | first, only, unsigned; height in dummy input; value = subsidy+fees **exactly**; maturity 100 | maturity 5; skip coinbase `data` size |
| txid / merkle | dSHA256 of binary signing serialization; merkle over 32-byte txids, odd-last-duplicate | hex-string concat |
| Signatures | excluded from txid; libsecp256k1, strict DER, low-S, compressed `02`/`03` | Python `ecdsa`; one sig copied onto every input |
| Address | bech32 HRP + `0x00 \|\| HASH160(33B pubkey)` | hex SHA256[:40] |
| Inscription | optional 0–520 **raw** bytes in txid+sighash; no UTXO effect | hex/`0x` mutation; `st1`/`st2` as consensus |
| Time | MTP of last 11; ≤2 h ahead of local clock | non-decreasing-only |

Still ceremony/tag numbers, not vibes ([POW.md](docs/POW.md) §9): pinned tevador git commit, initial testnet/mainnet `nBits`, extra-nonce commitment encoding, genesis header bytes. Until those are in the tag, Gate 1 is false.

Testnet uses the **same** RandomX family, flags, and verify path, different salt (`Gigachain\x02`) and genesis. Regtest may mock. Mixing mock hashes onto testnet is a Gate 1 fail.

## Gate 2 — Two implementations, one vector set

Minimum:

- Rust `gigachaind` implements the constitution (not a scaffold that “almost” peers).
- Python oracle passes the **same** `conformance/` vectors for every v1 rule. Adding a consensus rule without a vector is incomplete.
- CI runs both on every commit. Rust/Python disagreement on a v1 rule: **stop** and fix. Do not prefer the faster one.

Required vector classes before any public net: reject-overspend, reject-double-spend, reject-missing-utxo, intra-tx duplicate outpoints, coinbase exact subsidy+fees, coinbase unique-per-height, immature-100, genesis-unspendable, binary txid/merkle/header, nBits encode/decode, work-only selection, RandomX `(K,H,out)` from the C library (Python must not re-derive), bech32 one-way map so prototype hex never decodes on `gc`/`tg`.

One shared `validate_regular_transaction` for mempool and chain. Coinbase is not a mempool tx.

## Gate 3 — Crypto and storage

- libsecp256k1 (or a formally bound equivalent) only on any process that peers with testnet/mainnet. Ban Python `ecdsa` on those nets.
- Crash-safe **binary** block files + header index + UTXO + undo. Append + fsync + `os.replace`. No full rewrite on persist. No full rescan on `add_block`. Missing store → `None`; corrupt/empty → hard fail.
- `chain.json` and in-memory chain arrays are **regtest-only**. Ban them as a testnet/mainnet backend.
- Reorg = disconnect to ancestor + connect by work, using undo. Ban wholesale `GET_CHAIN` / in-memory list replace. Length is not a selection key.
- Wallet: encrypt by default. Refuse plaintext v1 key files on testnet/mainnet. AEAD (ChaCha20-Poly1305 or AES-256-GCM); Argon2id (or scrypt) at frozen memory/time params; version+kdf+params as AAD; clamp attacker-controlled KDF cost; zeroize secrets. Prompt or fd unlock only — no `--password` / argv leak. File mode `0o600`.
- Persist `peers.json` + banlist. Versioned on-disk payloads. Never accept persisted blocks without validation.
- `node/crates/storage` must be a real backend, not `MemoryStore`.

## Gate 4 — Network

- Persistent binary sockets: magic, `version`/`verack`, `inv`, `addr`, `ping`/`pong` (nonce match), `getheaders`/`headers`, `getdata`/`block`/`tx`. 4-byte length prefix, 4 MiB payload cap.
- **No** `GET_CHAIN` / `CHAIN`. Locators + header window only. No tip-to-genesis dump.
- Headers-first IBD; incremental bodies after the peer’s headers prove more work. Reject foreign genesis. Ignore unauthenticated `NEW_BLOCK.sender` as identity.
- Eclipse controls: DNS seeds **and** hardcoded seeds operated by **more than one person**; outbound + reserved feeler slots; inbound cap; refuse before thread spawn (no thread-per-accept).
- DoS: per-key sliding window, per-command cost (headers/blocks ≠ ping), IPv4-mapped normalize, IPv6 `/64` aggregate, ban score, persistent banlist, disconnect on exceed (not a silent hang).
- Network isolation: magic/port/HRP; refuse mixed nets.
- Native RandomX miner only on testnet/mainnet (extra-nonce, roll timestamp/MTP, abort on new tip). Python hash loop is regtest/oracle.
- External eclipse attempt against a **public testnet** node, written up. Until that report exists, Gate 4 is false.

Transport encryption is **not** a blocker. Work authentication is.

## Gate 5 — Public testnet (required before any mainnet comms escalate)

Cannot start until Gates 1–4 are true on the same tagged binary.

- Distinct genesis, announced **time**, published nBits, no stealth premine, no spendable founder output. Do not later “promote” this chain to mainnet.
- Same PoW family as mainnet. If a node cannot run RandomX, it is not testnet.
- Runs **≥ 90 days** with unaffiliated miners.
- At least one reported: reorg, invalid-block reject, overflow/wrap, timewarp.
- At least one independent explorer and `gettxoutsetinfo` (or equivalent) match [EMISSION.md](docs/EMISSION.md) and each other. Disagreement is an incident, not a UI bug.
- Mempool is policy on this net: ancestor feerate, min-relay, dust 546, weight budget, defined RBF, re-admit disconnected txs on reorg. Zero-fee filler must not be the default.
- Wallet is network-aware: reject wrong-HRP and mixed-network addresses.

Silent-payments-style unmarked scan is **research after** this gate. It is not a mainnet blocker and must not be consensus-encoded.

## Gate 6 — Review

- Independent review of consensus **and** [THREAT_MODEL.md](THREAT_MODEL.md) updated for money (not “local prototype”). This file is an input, not the review.
- Reproducible tagged builds of `gigachaind`.
- Residual that review must still name: long-range timewarp, RandomX epoch-key edges, binding bugs (preimage, DER, compressed-only), inscription prune-vs-txid (commit `H(data)` or delete constitution prune language).

## Gate 7 — Mainnet ceremony (last)

Only after Gates 0–6.

- Genesis string, timestamp, nBits, and unspendable coinbase published **before** that timestamp. Retroactive genesis is a premine.
- Multiple independent operators ready at height 1. Single-operator height 1 is a fail.
- Emergency contact / disclosure path public.
- Constitution tag activates. Further rule changes are a version-bumped document and a coordinated hard fork.

If any earlier gate has regressed, stop. Do not ceremony around a known defect.

---

## Testnet-first comms

This is operational policy, not marketing.

**Allowed now**

- “Lab / oracle / prototype.” “Constitution is draft.” “No mainnet.”
- After a Gate 1–4 tag: announce **testnet** with genesis hash, time, nBits, magic, port `19333`, HRP `tg`, seed list, and the exact git tag. Invite unaffiliated miners. Publish how to verify supply (`gettxoutsetinfo` vs emission table).
- Report testnet incidents (reorgs, invalid blocks, eclipse attempts) in public.

**Forbidden until Gate 7 is checked in public**

- The word **mainnet** as a live network, a date, or a countdown.
- Ticker, “buy GIGA”, listings, founder allocation, premine-as-testnet.
- Shipping Python `run_node.py` / `chain.json` / SHA-256 string PoW as the money node.
- Implying the explorer, a website balance, or an in-memory UTXO is settlement.
- Publishing a mainnet genesis after blocks already exist, or reusing testnet history.
- Mixing HRPs, ports, or magics in docs, screenshots, or faucet copy.

**After Gate 5’s 90 days, still not mainnet**

Comms may say the testnet has run N days and list the Gate 5 evidence. They may not name a mainnet date until Gate 6 is done and Gate 7 materials (genesis string, time, unspendable coinbase, operator list, disclosure path) are published **ahead of** that time.

**Release channel**

| Channel | Until Gate 7 |
|---------|----------------|
| git `main` | draft + oracle |
| tagged `testnet-*` | only public money-shaped binary |
| tagged `v1.0` / mainnet | Gate 7 only |
| explorer / site | label network + tip; fail closed on stale data |

If a release, post, or binary disagrees with this table, Gate 0 is false and nothing downstream counts.


