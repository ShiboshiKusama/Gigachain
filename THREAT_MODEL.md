# Gigachain threat model (money-grade draft)

**Status:** draft for Gate 6 review. Not a launch certificate.  
**Aligned with:** [docs/CONSTITUTION.md](docs/CONSTITUTION.md) (v1 draft), [docs/LAUNCH.md](docs/LAUNCH.md).  
**Last updated:** 2026-08-18.

This document is a threat model. It lists assets, adversaries, attacks, and
what the protocol claims to stop. It is not a product pitch.

Two layers apply until Gate 7:

| Layer | What it is | What this file says about it |
|-------|------------|------------------------------|
| **Money (v1 / testnet / mainnet)** | Constitution + Rust reference node | In-scope claims below |
| **Lab (v0.x Python)** | Spec/oracle + local multi-node prototype | Kept under *Prototype residual (v0.x)*. **Superseded** wherever it disagrees with the constitution |

No mainnet, no ticker, no “buy GIGA” until every gate in LAUNCH.md is true in
public. A node that still hashes UTF-8 strings with SHA-256, serves
`GET_CHAIN`, or verifies with pure-Python `ecdsa` is **not** the money layer.

The v0.x draft that shipped with Milestone 7 (dual-key stealth research)
is **superseded** as the money-facing model. Useful prototype content is
retained below and marked.

---

## 1. Scope

### In scope

- Issuance, coinbase, fees, and public supply audit.
- Proof-of-work cost and 51% / cheap-work rewrites.
- Header and block validation; headers-first IBD; reorg by work.
- Eclipse / Sybil / IBD-lie / full-chain-dump attacks on a public node.
- Signature verification (libsecp256k1 vs Python `ecdsa`).
- Premine and genesis-ceremony cheating.
- Stealth / receive-privacy as a **wallet library** only: markers, view-key
  leak, and the rule that privacy must not hide inflation.
- Wallet key theft (disk, weak password, unencrypted files).
- Implementation bugs that print money or steal fees (treated as theft).

### Out of scope (still)

These were out of scope for the v0 draft and remain out for v1:

- **Nation-state traffic analysis** of the P2P graph (timing, volume,
  AS-level observation, correlation of connections to identities).
- Side-channel extraction of keys from a running process (cache, power,
  Spectre-class, GPU/CPU timing of RandomX).
- Supply-chain attacks on Python packages, crates.io, or compiler
  toolchains. Reproducible tagged builds (Gate 6) reduce this; they do not
  close it.
- Physical coercion of operators, legal compulsion, or exchange custody.
- General malware on the wallet host.
- Confidential amounts, rings, or any consensus change that breaks a
  stranger’s ability to sum supply.

Cleartext TCP is an **accepted residual** for v1 (same honesty Bitcoin
started with). Transport encryption is not a launch blocker. Peer
*authentication of chain work* is.

### What “money-grade” means here

A stranger with a full node and an explorer can check every unit. A miner
with a general-purpose computer is the intended winner. Receive-privacy
cannot become a way to hide inflation. Implementation bugs that disagree
with the constitution are theft.

---

## 2. Assets

| Asset | Sensitivity | Notes |
|-------|-------------|-------|
| Wallet spend keys | Critical | Control of UTXOs |
| Stealth view keys | High | History privacy only; not consensus authority |
| Coinbase / emission schedule | Critical | Every extra base unit is inflation |
| Fee residual (`sum(in) − sum(out)`) | Critical | Must land only in that block’s coinbase |
| UTXO set + undo | Critical | Crash-unsafe store ⇒ silent theft or inflation |
| Header chain / cumulative work | Critical | Selection key. Length is not. |
| Genesis (time, string, unspendable coinbase) | Critical | Ceremony; any hidden spendable output is a premine |
| Inscription payloads | Public if on-chain | Size-capped; not a VM |
| Peer IP / network graph | Low–medium | Cleartext; nation-state TA out of scope |
| Seed lists / DNS seeds | High for eclipse | Single-operator seeds are an eclipse amplifier |

Prototype addendum (still true for the lab): `data-dir` wallet files and
`chain.json` are local assets. `chain.json` is **forbidden** as a
testnet/mainnet backend.

---

## 3. Trust boundaries

1. **Wallet / signing process** — spend keys never leave this boundary.
   View keys may be shared with a scanner; that is a deliberate privacy
   downgrade, not a spend grant.
2. **Full node validation** — every peer is untrusted. Headers, blocks,
   txs, and addr gossip are adversarial inputs. The node authenticates
   *work*, not people.
3. **Consensus rules** — the constitution. A faster implementation that
   disagrees is wrong. Python is the logical oracle for rules marked
   **kept**; Rust is what operators run.
4. **Operator disk** — encrypted wallet by default on money-layer nodes.
   A disk thief who has the password, or a v1 plaintext file, wins.
5. **Genesis ceremony** — public, before the announced time. After
   activation, changing the constitution is a hard fork.
6. **Explorer / `gettxoutsetinfo`** — untrusted as a *source* of truth;
   required as a *cross-check* of supply. Disagreement is an incident.

**Superseded (v0.x):** “Operator — single-user demo; no multi-tenant
isolation.” Lab nodes are still single-user. Money-layer nodes are still
not multi-tenant; they are just no longer allowed to pretend isolation
is out of scope because “it is a demo.”

---

## 4. Adversaries

| Adversary | Capabilities | Goal |
|-----------|--------------|------|
| **Curious peer** | Connect, send valid/invalid messages, observe cleartext | Probe, fingerprint, waste bandwidth |
| **Eclipse / Sybil** | Many IPs or one IP with many conns; surround a victim; own or poison seeds | Feed a false header chain; stall IBD; partition miners |
| **IBD liar** | Serve headers/blocks that are well-formed but not most-work, or withhold the real tip | Park a fresh node on a minority fork |
| **Dump / resource attacker** | Trigger a full-chain blob (`GET_CHAIN`-style), oversized messages, or IBD stalls | OOM, disk fill, eclipse-assist |
| **Cheap-work miner** | If hash is SHA-256 (or any ASIC-captured function): rent or own hashrate far beyond CPU | 51% rewrite, selfish mine, fee theft via reorg |
| **Majority miner (honest hash)** | >50% of the *intended* function | Reorg, censor, double-spend; cannot silently inflate if validation is correct |
| **Inflation bug author** | Ship or socially-engineer a node that accepts overpay, fee double-claim, or negative/overflow amounts | Print money; steal fees |
| **Ceremony cheater** | Hidden spendable genesis output; unpublished genesis; stealth premine on “testnet” | Founder allocation the constitution forbids |
| **Chain observer** | Full public history forever | Link payments; deanonymize stealth if markers or view key leak |
| **Disk thief** | Read `data-dir` | Empty unencrypted or weakly encrypted wallets |
| **Malicious wallet / scanner** | Hold a view key, or emit `st1`/`st2` metadata | History linkability; not consensus inflation |

Nation-state traffic analysis remains an adversary we **do not claim to
defeat**. We also do not claim to defeat a majority of a hash function we
did not freeze, or a node that still uses Python `ecdsa` on the wire.

---

## 5. Intended properties (money layer)

| Property | Status / rule | Failure mode |
|----------|---------------|--------------|
| No inflation | Positive amounts; coinbase = `subsidy(h) + fees` **exactly**; fees = `sum(in) − sum(out)` claimed once | Overpay, underpay-as-policy-bug, overflow, fee double-claim |
| Auditable supply | Stranger + full node + explorer; `gettxoutsetinfo` matches schedule | Hidden issuance, confidential amounts, explorer/node split |
| No double-spend on the most-work valid chain | UTXO + same-block order; coinbase not spendable in its own block | Reorg below work budget still possible (51%) |
| PoW cost to rewrite | `work = 2^256 / (target + 1)`; most work wins; no max-difficulty clamp | SHA-256 leftover or toy leading-zeros ⇒ cheap rewrite |
| Signature integrity | secp256k1 ECDSA via **libsecp256k1** (or formally bound equivalent) | Python `ecdsa` divergence / weak verify |
| Genesis unspendable / no premine | Block 0 coinbase unspendable or provably unspendable script; mining starts at 1 | Hidden allocation |
| Confidential amounts | **Not provided** (constitution: out of v1) | — |
| Unlinkable receives | **Wallet-only**, optional; consensus sees P2PKH-equivalent | Markers, view-key leak, scanning metadata |
| Peer authenticity / encryption | **Not provided** (cleartext TCP). Work authentication **is** required | MITM on path; eclipse if IBD is lazy |
| Peer *work* authentication | Headers-first; incremental blocks; no full-chain dump message | `GET_CHAIN` / “longer JSON array” reorg |

Prototype property table from Milestone 7 (superseded where it says
“enforced in consensus” for the Python node on a public network): the lab
still enforces positive amounts, coinbase+fee accounting, work selection
*shape*, and ECDSA spends. Those logical rules are **kept**. The lab’s
hash, difficulty clamp, `GET_CHAIN`, hex addresses, and Python `ecdsa`
**do not ship**.

---

## 6. Attacks

### 6.1 51% and cheap work (SHA-256 leftover)

**Attack.** Rewrite the tip, orphan honest blocks, double-spend, or
censor, at a cost below “majority of intended CPU-hard work.”

**If the hash stays SHA-256** (v0.1 `compute_block_hash` over a UTF-8
string, or even binary double-SHA-256):

- Existing SHA-256 ASIC fleets and rental markets apply. A laptop is not
  the intended winner; the constitution forbids designing for that
  outcome while shipping SHA-256.
- The prototype’s `MIN_DIFFICULTY=1`, `MAX_DIFFICULTY=6`, and ±1
  hex-zero retarget make work **toy-cheap** even without ASICs. An
  attacker with 1000× hashrate is supposed to win on an uncapped
  target; the clamp is the bug. Those constants **do not ship**.
- Merge-mining or renting onto Litecoin/Dogecoin/Bitcoin SHA-256
  networks is an explicit non-goal. Shipping SHA-256 invites it anyway.

**If the hash is the intended CPU-hard function (RandomX evaluation
target) but not yet frozen:** there is no mainnet. Cheap-work risk is
“we launched on a placeholder.” Gate 1 is the control.

**If the hash is frozen CPU-hard and difficulty is nBits / uncapped:**

- A majority of *that* function can still reorg. That is in scope and
  not claimed to be impossible.
- Length is not a selection key. Tip-hash is a last resort only if work
  is identical (should not happen with a wide target).
- Timewarp / retarget abuse: window timespan clamped to `[0.25×, 4×]`
  expected, MTP of last 11, ≤2 hours ahead of local time. Residual:
  long-range timewarp still needs analysis in review (Gate 6). Gate 5
  requires at least one reported reorg / invalid-block / overflow /
  timewarp test on public testnet.

**Control.** Constitution §§4–5. Launch Gates 1 and 5. Prototype SHA-256
string hashing is a lab placeholder only.

### 6.2 Eclipse, IBD lies, GET_CHAIN-style dumps

**Eclipse.** Surround a node so every inbound/outbound is attacker-
controlled. Victim mines on a private fork, accepts a minority chain, or
never hears the honest tip.

Amplifiers:

- Single-operator DNS / hardcoded seeds (Gate 4 requires more than one
  person).
- Unlimited inbound from one IP; no feelers; no ban score.
- Cleartext TCP (accepted residual): an on-path attacker can inject if
  the node will adopt a chain that is not most-work.

**IBD lies.** Serve a valid-looking header chain that is not the most-
work public chain; withhold blocks; stall `getdata`; advertise invs that
never arrive. A headers-first node that does not compare **work** (or
that falls back to “peer sent a longer array”) parks on the lie.

**GET_CHAIN-style dumps.** The v0.x message `GET_CHAIN` / `CHAIN` ships
the entire chain as one JSON blob and is used for reorg. Attacks:

- Memory and disk DoS (4 MiB cap helps only if the handler does not
  reassemble an unbounded object graph).
- Reorg-by-blob: victim replaces a local chain because a peer sent more
  *length* or a well-formed dump, not because headers proved more work.
- Eclipse-assist: after isolation, one dump installs the false history.

**Control (money layer).** Constitution §10: `GET_CHAIN` dumping the
entire chain as one JSON blob is **forbidden**. Required: binary
`version/verack`, `getheaders/headers`, `getdata/block/tx`, `inv`,
`addr`; headers-first IBD; incremental blocks; reorg by work; per-IP
rate limits; max inbound; feeler connections; ban score; seeds from
`seeds.txt` / DNS / hardcoded mainnet seeds operated by more than one
person. Gate 4: an external eclipse attempt on public testnet must be
documented.

**Superseded (v0.x):** “Sync: headers first; incremental if peer extends
tip; full chain on fork.” Full-chain pull on fork is a lab convenience
and a money-layer defect. Rate limits and 4 MiB caps in the prototype
reduce *cheap* DoS only; they do not make `GET_CHAIN` acceptable.

### 6.3 Inflation, fee theft, coinbase overpay

These are consensus-bug classes. A node that accepts them is stealing,
whether or not the author meant to.

| Bug | What happens | Rule |
|-----|--------------|------|
| Coinbase **overpay** | Miner prints `subsidy + fees + ε` | Value must equal `subsidy(h) + fees` **exactly**. Overpay or underpay is invalid |
| Coinbase **underpay** | Burns coins or hides them in a later interpretation | Same exactness rule. Do not “allow underpay as charity” |
| Fee **double-claim** | Two coinbases, or coinbase + a regular tx, claim the same residual | At most one coinbase; fees only in that block’s coinbase |
| Fee **theft / diversion** | Residual not in the coinbase; extra output; wrong recipient via a validation hole | `fees = sum(in) − sum(out)`; no other issuance path |
| Negative / zero outputs | Create value from sign errors | Amounts strictly positive; dust = 546 base units (v1 consensus) |
| Overflow / wrap | `u64` add of inputs or subsidy shift wraps | Must be tested (Gate 5 overflow test); integer subsidy shift floors to 0 after 33 halvings |
| Immature coinbase spend | Spend block 0…99 early (prototype maturity is 5) | Maturity **100** blocks; prototype 5 does not ship |
| Extra coinbase | Second coinbase as a “tx” | First tx is coinbase; at most one |
| Subsidy schedule drift | Off-by-one height, display-unit `50` paid as base units, or 10 s clock used as 60 s halvings | `subsidy(h) = 50 GIGA >> (h / 2_102_400)`; 1 GIGA = 1e8 base; first subsidy = `5_000_000_000` base. Python `BLOCK_REWARD = 50` is the **display** number |

Same-block spends are allowed and are an ordering hazard: a later tx may
spend an earlier tx in the same block; coinbase cannot. A validator that
applies txs in the wrong order will either reject valid blocks or accept
inflation/double-spends.

**Control.** Constitution §§3, 6.3, 7. Conformance vectors:
`coinbase-claims-fees-exactly`, `coinbase-unique-per-height`,
`coinbase-immature-reject`. Gate 5: explorers and `gettxoutsetinfo`
match the emission schedule. If Rust and Python disagree on a v1 rule,
**stop** and fix.

### 6.4 Supply audit requirement

**Property.** Anyone can sum issued supply from genesis and compare it to
the UTXO set. Tagline constraint: *even the blind can see.*

**Attacks against the property:**

- Consensus privacy that hides amounts (rings-with-hidden-values,
  confidential txs without a binding supply proof).
- Treating stealth or inscriptions as an issuance channel.
- Nodes that prune without leaving a committed hash (v1 reference node
  stores inscription payloads; later prune is allowed only if a committed
  hash remains).
- Explorer and node reporting different `txoutset` sums with no incident
  process.

**Control.** Constitution §§1, 3, 9, 13: receive-privacy is a wallet
feature, never a way to hide inflation; rings and confidential amounts
are out of v1; supply must stay publicly summable; no mandatory privacy
that breaks audit. Gate 5 requires explorer / `gettxoutsetinfo` match.

A design that “improves privacy” by making supply unauditable is a
failed control, not a feature.

### 6.5 Premine and genesis ceremony

**Attacks.**

- Spendable genesis coinbase to a founder key (“block 0 miner address”).
- Unpublished or retroactive genesis (string, time, nBits) so insiders
  mine a head start and call it mainnet.
- Testnet with a stealth premine, then “promote” that chain.
- Hidden allocation via a special-case in validation (“index == 0 is
  exempt from coinbase value checks” beyond the documented PoW exemption).

**Rules.** There is no premine, founder reward, or hidden allocation.
Block 0 coinbase is unspendable or paid to a provably unspendable
script, documented in the genesis ceremony. Mining starts at block 1.
Genesis is exempt from PoW, **not** from header serialization, and not
from supply accounting. Genesis timestamp and a human-readable
commitment string are fully specified before launch.

**Ceremony (Gate 7).** Genesis string, time, and unspendable coinbase
published **before** the time. Multiple independent operators ready at
height 1. Emergency contact / disclosure path. Distinct testnet genesis
(Gate 5), announced, no stealth premine, ≥ 90 days with unaffiliated
miners.

**Superseded (v0.x):** `new_genesis(miner_address)` paying `BLOCK_REWARD`
to an arbitrary string is a lab fixture. It is a premine if reused on a
network that claims to be money.

### 6.6 Python `ecdsa` vs libsecp256k1

**Attack / failure.** Verification that accepts a signature libsecp256k1
would reject (or the reverse) ⇒ split, theft, or unspendable coins.
Pure-Python `ecdsa` is also slower and easier to misuse (malleability
handling, encoding, point-at-infinity, high-S).

**Rule.** Signature algorithm is secp256k1 ECDSA, verified with
**libsecp256k1** (or a formally bound equivalent). Pure-Python `ecdsa`
is **forbidden** in any node that peers with testnet or mainnet.
Gate 3: libsecp256k1 (or equivalent) only.

The Python tree remains the **logical oracle** for UTXO, fees,
same-block, inscriptions, and work-comparison *shape*. It is not the
process that holds value. Stealth library code that still imports
`ecdsa` is wallet research; it does not get to define spend verification
on the wire.

**Residual.** Binding bugs (wrong preimage, DER vs compact, compressed
pubkey required but uncompressed accepted) are still in scope for
review. Replacing the library is necessary, not sufficient.

### 6.7 Stealth as wallet-only

Consensus sees ordinary P2PKH-equivalent outputs. Dual-key stealth and
`ga2` encodings remain a **wallet library**. This is unchanged in intent
from Milestone 7; the money-grade addition is: we will not freeze
fingerprints or hide supply behind them.

#### Goals (wallet)

- Chain observers cannot link a payment to a published stealth address
  without the view key.
- View key can detect incoming payments without spend authority
  (dual-key v2).

#### Non-goals

- Hiding sender identity or amounts.
- Hiding that *a* stealth payment occurred if `tx.data` uses `st1` /
  `st2` markers.
- Protection if the view key is leaked (history becomes linkable to the
  scanner).
- Consensus enforcement of stealth. A spend is valid iff the P2PKH-
  equivalent rule holds, whether or not the wallet used stealth.

#### Residual risks (kept from v0.x; still accurate)

- Metadata markers in `tx.data` flag stealth txs. `st1` / `st2` **must
  not** become a fingerprint we freeze (constitution §9). Silent-
  payments-style scanning is the research path after testnet.
- Scanning requires ephemeral `R` on-chain or a side channel.
- Single-key v1: compromise of one key loses both privacy and funds.
- Subaddress index brute-force window is finite (`max_subaddress_index`).
- View-key leak is total for receive history, zero for spend authority
  (v2). Treat view keys like “read-only bank statements,” not like
  “almost the seed.”
- A malicious sender can omit or lie about `R`; the output is still a
  normal UTXO the receiver may never detect.

Rings and confidential amounts stay **out of v1** because they break
§6.4.

### 6.8 Other consensus / node faults (brief)

- **UTF-8 / JSON consensus:** prototype string hashes and `chain.json`
  are lab-only. Malleable JSON is not a money-layer encoding.
- **Address reuse of lab wallets:** prototype `SHA256(compressed_pubkey)[:40]`
  hex does not ship. Conformance tests must map so old Python wallets
  are not accidentally reused on mainnet.
- **Crash-unsafe UTXO:** power loss mid-write can inflate or steal.
  Gate 3: crash-safe UTXO + headers + undo.
- **Inscription as VM:** 0–520 bytes, committed in txid, not executable.
  Nodes may later prune payloads only with a committed hash left behind.

---

## 7. Prototype residual (v0.x) — superseded for money, kept for the lab

The Milestone 7 draft described a **local multi-node prototype**. That
scope is still correct **for the Python lab**. It is not correct for
anything that claims to be money.

### 7.1 Lab assets and boundaries (kept)

| Asset | Sensitivity |
|-------|-------------|
| Wallet private keys (spend) | Critical |
| Stealth view keys | High (history privacy) |
| Chain data / balances | Public by default |
| Inscription content | Public if on-chain |
| Peer IP / network graph | Low–medium |

Lab trust boundaries: local `run_node` / wallet files on disk; untrusted
TCP peers; single-user operator, no multi-tenant isolation.

Lab adversaries: curious peer; eclipse/Sybil limited by (toy) cumulative
work; disk thief (plaintext wallet if unencrypted); chain observer;
malicious miner within work budget.

### 7.2 Lab wallet encryption (kept; not a Gate 3 finish)

- v2 password files use PBKDF2 + HMAC (stdlib). Not Argon2; not audited.
- Weak passwords remain weak. No KDF memory hardness.
- Money layer: encrypted wallets **by default** (Gate 3). The current
  KDF is still not an audited keystore. Treat that as residual until
  review says otherwise.

### 7.3 Lab network (kept; defects called out)

- No TLS; MITM can observe and inject if on path. **Accepted residual
  for v1 transport**; not an excuse to skip work authentication.
- Rate limits and message size caps reduce cheap DoS only.
- No peer reputation beyond optional ping (lab). Money layer requires
  ban score, slots, feelers.
- `GET_CHAIN` exists in the lab and is **forbidden** on testnet/mainnet.

### 7.4 Lab recommendations (Milestone 7) — status

1. Replace pure-Python `ecdsa` with libsecp256k1 / `coincurve`. →
   **Now a Gate 3 rule**, not a suggestion. Rust `node/crates/crypto`
   is the intended path; Python `ecdsa` stays off the public wire.
2. Evaluate CPU-hard PoW; freeze hash choice. → **Gate 1**. SHA-256
   leftover is a 51%/cheap-work incident, not a backlog item.
3. TLS or Noise for peer transport. → **Not a launch blocker.** Work
   authentication is.
4. External review of consensus + crypto. → **Gate 6** (this document
   is an input, not the review).
5. Treat stealth as wallet UX only until a full privacy design is
   chosen. → **Now constitution §9.** Markers must not freeze.

---

## 8. Mapping to launch gates

A gate that is false means the corresponding attacks above are **open**.

| Gate | Threats it is supposed to close |
|------|----------------------------------|
| 0 Honesty | Social: shipping the Python lab as a mainnet binary |
| 1 Frozen money rules | Cheap work, schedule drift, toy difficulty |
| 2 Two implementations | One-impl consensus bugs; oracle/node split |
| 3 Crypto and storage | Python `ecdsa` splits; crash-inflate; plaintext wallets |
| 4 Network | Eclipse, IBD lies, `GET_CHAIN` dumps |
| 5 Public testnet | Premine-by-“test”, unaudited supply, untried reorg/timewarp |
| 6 Review | This file + consensus review; reproducible builds |
| 7 Ceremony | Premine, retroactive genesis, single-operator height 1 |

If any gate is false, it is not a launch. It is a demo with extra steps.

---

## 9. Residual risk register (honest leftovers)

Even after gates pass:

| Residual | Why it stays |
|----------|----------------|
| Majority hashrate of the *frozen* function | Inherent to Nakamoto consensus |
| Nation-state traffic analysis | Explicitly out of scope |
| Cleartext P2P | Accepted for v1; MITM can observe |
| Fee-market security after the last halving | No tail emission in v1; later explicit fork if needed |
| Stealth markers / view-key leak | Wallet-only; supply stays public |
| Weak wallet passwords | KDF cannot fix `password` |
| Seed-level coordination failure | Multi-operator seeds reduce, not eliminate, eclipse |
| Implementation bugs not in the vector set | Adding a consensus rule without a `conformance/` vector is incomplete |

---

## Related docs

- [docs/CONSTITUTION.md](docs/CONSTITUTION.md) — money rules (normative)
- [docs/LAUNCH.md](docs/LAUNCH.md) — gates; this file is a Gate 6 input
- [docs/PROTOCOL_V1.md](docs/PROTOCOL_V1.md) — implementer checklist
- [PROTOCOL.md](PROTOCOL.md) — v0.1 lab spec (not mainnet)
- [RESEARCH_PRIVACY.md](RESEARCH_PRIVACY.md) — privacy technique survey
- [ARCHITECTURE.md](ARCHITECTURE.md) — system overview
