let meta = #{
    name: "gigachain-mainnet-fanout",
    description: "100-agent audit and constitution fan-out for Gigachain mainnet",
    phases: [
        #{ title: "Fanout", detail: "100 read-only audits, tests, constitution, research" },
        #{ title: "Digest", detail: "compact the panel into a launch digest" },
        #{ title: "Synthesize", detail: "write constitution updates and landing notes" },
    ],
};

let report_schema = #{
    "type": "object",
    "required": ["id", "verdict", "must_change", "keep", "notes"],
    "properties": #{
        "id": #{ "type": "string" },
        "verdict": #{ "type": "string" },
        "must_change": #{ "type": "array", "maxItems": 8, "items": #{ "type": "string" } },
        "keep": #{ "type": "array", "maxItems": 6, "items": #{ "type": "string" } },
        "notes": #{ "type": "string", "maxLength": 400 },
    },
};

let root = "/Users/wen/Desktop/Gigachain";
if args != () && args.root != () { root = args.root; }

let tasks = [
    #{ id: "m-block", kind: "module-audit", paths: "gigachain/block.py", focus: "constants, hashing preimage, txid, merkle, coinbase, genesis — what survives a binary mainnet" },
    #{ id: "m-chain", kind: "module-audit", paths: "gigachain/chain.py", focus: "UTXO set, append, reorg, same-block spend, validation entrypoints" },
    #{ id: "m-validation", kind: "module-audit", paths: "gigachain/validation.py", focus: "shared tx rules; inflation, dust, inscription, sig checks" },
    #{ id: "m-miner", kind: "module-audit", paths: "gigachain/miner.py", focus: "PoW loop; why Python miner cannot be the network miner" },
    #{ id: "m-wallet", kind: "module-audit", paths: "gigachain/wallet.py", focus: "address derivation, ECDSA, signing message; mainnet address upgrade" },
    #{ id: "m-mempool", kind: "module-audit", paths: "gigachain/mempool.py", focus: "fee order, caps, replacement policy gaps" },
    #{ id: "m-node", kind: "module-audit", paths: "gigachain/node.py", focus: "TCP JSON P2P, GET_CHAIN, eclipse, DoS, what a real protocol replaces" },
    #{ id: "m-serialization", kind: "module-audit", paths: "gigachain/serialization.py", focus: "JSON vs required binary codec" },
    #{ id: "m-storage", kind: "module-audit", paths: "gigachain/storage.py", focus: "chain.json; required on-disk UTXO and headers" },
    #{ id: "m-inscription", kind: "module-audit", paths: "gigachain/inscription.py", focus: "520B data field; griefing, prunability, consensus vs policy" },
    #{ id: "m-difficulty", kind: "module-audit", paths: "gigachain/difficulty.py", focus: "leading-hex-zeros + clamp; nBits/work replacement" },
    #{ id: "m-stealth", kind: "module-audit", paths: "gigachain/privacy_stealth.py", focus: "keep as wallet-layer spec; markers leak; silent payments path" },
    #{ id: "m-ratelimit", kind: "module-audit", paths: "gigachain/rate_limit.py", focus: "per-IP limits; ban score, connection slots" },
    #{ id: "m-crypto", kind: "module-audit", paths: "gigachain/crypto_util.py", focus: "wallet encryption only; not consensus crypto" },
    #{ id: "m-runnode", kind: "module-audit", paths: "run_node.py", focus: "CLI surface that a production node must keep" },
    #{ id: "m-explorer", kind: "module-audit", paths: "explorer.py", focus: "explorer as a viewer, never a consensus oracle" },
    #{ id: "t-chain", kind: "test-extract", paths: "tests/test_chain.py", focus: "extract consensus invariants as named conformance vectors" },
    #{ id: "t-consensus", kind: "test-extract", paths: "tests/test_consensus.py", focus: "difficulty, maturity, work selection vectors" },
    #{ id: "t-stealth", kind: "test-extract", paths: "tests/test_dual_key_stealth.py", focus: "wallet-layer vectors only; not consensus" },
    #{ id: "t-fees", kind: "test-extract", paths: "tests/test_fees.py", focus: "fee accounting, coinbase claims fees" },
    #{ id: "t-hardening", kind: "test-extract", paths: "tests/test_hardening.py", focus: "reject-invalid cases that must stay in v1" },
    #{ id: "t-insc", kind: "test-extract", paths: "tests/test_inscriptions.py", focus: "size limit and txid commitment" },
    #{ id: "t-mempool", kind: "test-extract", paths: "tests/test_mempool.py", focus: "policy vs consensus split" },
    #{ id: "t-mining", kind: "test-extract", paths: "tests/test_mining.py", focus: "target/meet rules that change with nBits" },
    #{ id: "t-net", kind: "test-extract", paths: "tests/test_network.py", focus: "which messages are consensus-critical" },
    #{ id: "t-net3", kind: "test-extract", paths: "tests/test_network_m3.py", focus: "headers/ping/rate-limit behavior to keep" },
    #{ id: "t-product", kind: "test-extract", paths: "tests/test_product.py", focus: "packaging/CLI; not protocol" },
    #{ id: "t-storage", kind: "test-extract", paths: "tests/test_storage.py", focus: "load/save revalidation" },
    #{ id: "t-wallet", kind: "test-extract", paths: "tests/test_wallet.py", focus: "sign/verify message format" },
    #{ id: "t-workpriv", kind: "test-extract", paths: "tests/test_work_privacy.py", focus: "chain_work vs stealth tests split" },
    #{ id: "t-helpers", kind: "test-extract", paths: "tests/helpers.py", focus: "fixtures that should become vector builders" },
    #{ id: "t-conftest", kind: "test-extract", paths: "tests/conftest.py", focus: "shared setup; what a rust test harness needs" },
    #{ id: "d-arch", kind: "doc-audit", paths: "ARCHITECTURE.md", focus: "which design decisions are constitution vs prototype accident" },
    #{ id: "d-proto", kind: "doc-audit", paths: "PROTOCOL.md", focus: "v0.1 rules to promote, rewrite, or kill" },
    #{ id: "d-road", kind: "doc-audit", paths: "ROADMAP.md", focus: "replace milestone theater with launch gates" },
    #{ id: "d-priv", kind: "doc-audit", paths: "RESEARCH_PRIVACY.md", focus: "what is allowed on mainnet vs later" },
    #{ id: "d-threat", kind: "doc-audit", paths: "THREAT_MODEL.md", focus: "upgrade draft to money-grade adversaries" },
    #{ id: "d-readme", kind: "doc-audit", paths: "README.md", focus: "stop saying prototype in the product voice after v1 exists" },
    #{ id: "d-spec", kind: "doc-audit", paths: "SPEC.md", focus: "obsolete? merge or delete" },
    #{ id: "c-emission", kind: "constitution", paths: "docs + PROTOCOL.md + gigachain/block.py", focus: "propose frozen emission: subunits, reward, halvings, cap or tail" },
    #{ id: "c-hash", kind: "constitution", paths: "PROTOCOL.md + miner.py + difficulty.py", focus: "CPU-hard hash: RandomX vs alternatives; testnet vs mainnet" },
    #{ id: "c-target", kind: "constitution", paths: "difficulty.py", focus: "replace leading zeros with nBits-style target, uncapped" },
    #{ id: "c-addr", kind: "constitution", paths: "wallet.py", focus: "bech32 HRP gc/tg vs keep hex; version byte" },
    #{ id: "c-tx", kind: "constitution", paths: "block.py + serialization.py", focus: "v1 binary transaction layout" },
    #{ id: "c-header", kind: "constitution", paths: "block.py", focus: "80-byte-class header: version, prev, merkle, time, bits, nonce" },
    #{ id: "c-merkle", kind: "constitution", paths: "block.py", focus: "txid and merkle; midstate; witness later?" },
    #{ id: "c-sig", kind: "constitution", paths: "wallet.py + validation.py", focus: "libsecp256k1 ECDSA DER; signing preimage freeze" },
    #{ id: "c-coinbase", kind: "constitution", paths: "block.py + validation.py", focus: "height in coinbase, maturity 100, unique txid" },
    #{ id: "c-script", kind: "constitution", paths: "validation.py", focus: "no VM in v1; implicit p2pkh-equivalent only" },
    #{ id: "c-insc", kind: "constitution", paths: "inscription.py", focus: "data field vs OP_RETURN; 520B; prunable?" },
    #{ id: "c-stealth-bound", kind: "constitution", paths: "privacy_stealth.py + THREAT_MODEL.md", focus: "non-consensus boundary; no st1/st2 required" },
    #{ id: "c-p2p", kind: "constitution", paths: "node.py + PROTOCOL.md", focus: "versioned messages; kill GET_CHAIN full dump" },
    #{ id: "c-ibd", kind: "constitution", paths: "node.py", focus: "headers-first IBD, then blocks; no JSON full chain" },
    #{ id: "c-work", kind: "constitution", paths: "difficulty.py", focus: "work = 2**256 / (target+1); most work wins" },
    #{ id: "c-policy", kind: "constitution", paths: "mempool.py", focus: "min fee, RBF, standardness vs consensus" },
    #{ id: "c-disk", kind: "constitution", paths: "storage.py", focus: "headers, undo, UTXO db layout" },
    #{ id: "c-seeds", kind: "constitution", paths: "node.py", focus: "DNS + fixed seeds + peers.dat; PR20 ideas" },
    #{ id: "c-forks", kind: "constitution", paths: "ARCHITECTURE.md", focus: "version bits / hard fork policy" },
    #{ id: "c-genesis", kind: "constitution", paths: "block.py + run_node.py", focus: "ceremony: time, message, no silent premine" },
    #{ id: "r-randomx", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "RandomX as Gigachain PoW: verify, light mode, ASIC story, rust bindings" },
    #{ id: "r-argon2", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Argon2id as PoW — why it fails vs RandomX" },
    #{ id: "r-equihash", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Equihash — ASIC history, why not" },
    #{ id: "r-sha256", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "What happens if we ship SHA-256: ASIC takeover timeline" },
    #{ id: "r-rust-btc", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "rust-bitcoin / bitcoinconsensus reuse vs clean-room" },
    #{ id: "r-btccore", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Cost of forking Bitcoin Core vs new Rust node for THIS protocol" },
    #{ id: "r-secp", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "libsecp256k1 rust crates: secp256k1 vs k256; constant time" },
    #{ id: "r-db", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "redb vs rocksdb vs sled for UTXO; crash safety" },
    #{ id: "r-ibd-btc", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Bitcoin headers-first lessons for our IBD" },
    #{ id: "r-eclipse", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Eclipse/Sybil: connection slots, feeler, anchors" },
    #{ id: "r-btc-emit", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "21M/halving: apply to 60s blocks" },
    #{ id: "r-xmr-tail", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "tail emission vs fixed cap for CPU-miner security" },
    #{ id: "r-doge-inf", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "unlimited DOGE emission — why we will not copy it" },
    #{ id: "r-bip352", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Silent Payments vs current stealth markers" },
    #{ id: "r-cryptonote", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "CryptoNote dual-key: what we already have" },
    #{ id: "r-insc-dos", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "inscription griefing, witness discount no, size economics" },
    #{ id: "r-codec", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Bitcoin serialization vs length-prefixed protobuf — pick one" },
    #{ id: "r-bech32", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "bech32/bech32m for gc1... addresses" },
    #{ id: "r-cmpct", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "compact block relay necessity at 60s" },
    #{ id: "r-dnsseed", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "DNS seed + hardcoded seeds operations" },
    #{ id: "r-tor", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "cleartext TCP vs optional Tor; not required for v1 money" },
    #{ id: "r-repro", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "reproducible Rust builds / guix-like" },
    #{ id: "r-timing", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "Python ecdsa timing leaks vs libsecp" },
    #{ id: "r-blocktime", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "10s vs 60s vs 120s: orphan rate, finance UX" },
    #{ id: "r-maturity", kind: "research", paths: "PROTOCOL.md ARCHITECTURE.md", focus: "coinbase maturity 5 vs 100 vs 144" },
    #{ id: "i-magic", kind: "impl-spec", paths: "node.py", focus: "mainnet/testnet magic bytes and ports 9333/19333" },
    #{ id: "i-rpc", kind: "impl-spec", paths: "run_node.py explorer.py", focus: "minimal exchange RPC: getblock, gettx, sendraw, getutxo" },
    #{ id: "i-walletv3", kind: "impl-spec", paths: "storage.py crypto_util.py", focus: "wallet v3: libsecp keys, bech32, encrypted by default" },
    #{ id: "i-light", kind: "impl-spec", paths: "node.py", focus: "SPV/headers for mobile later; what v1 must not paint into a corner" },
    #{ id: "i-feemarket", kind: "impl-spec", paths: "mempool.py", focus: "min relay fee, block min fee; no fancy auction in v1" },
    #{ id: "i-supply-rpc", kind: "impl-spec", paths: "chain.py", focus: "gettxoutsetinfo-equivalent so supply is auditable" },
    #{ id: "i-nets", kind: "impl-spec", paths: "block.py PROTOCOL.md", focus: "testnet / regtest / mainnet constant split" },
    #{ id: "i-checks", kind: "impl-spec", paths: "chain.py", focus: "assumevalid/checkpoints policy — conservative" },
    #{ id: "i-banscore", kind: "impl-spec", paths: "rate_limit.py node.py", focus: "misbehavior score and disconnect" },
    #{ id: "i-timewarp", kind: "impl-spec", paths: "difficulty.py chain.py", focus: "timestamp attacks on retarget" },
    #{ id: "i-sameblock", kind: "impl-spec", paths: "chain.py validation.py", focus: "keep same-block spends; specify order" },
    #{ id: "i-dust", kind: "impl-spec", paths: "validation.py", focus: "min output value to prevent UTXO bloat" },
    #{ id: "i-reorg", kind: "impl-spec", paths: "node.py difficulty.py", focus: "deep reorg warnings; no automatic huge reorg without work" },
    #{ id: "i-runbook", kind: "impl-spec", paths: "README.md run_node.py", focus: "operator runbook: backups, seeds, upgrade" },
    #{ id: "i-comms", kind: "impl-spec", paths: "README.md ROADMAP.md", focus: "public language: testnet first; no ticker until gates pass" },
    #{ id: "i-vectors", kind: "impl-spec", paths: "tests/", focus: "JSON/hex conformance vector file format for rust+python" },
];

phase("Fanout");
log("Dispatching " + tasks.len().to_string() + " agents against " + root);
let jobs = [];
for t in tasks {
    let p = "";
    p += "You are a Gigachain mainnet engineer. This chain is intended to be money, not a demo. ";
    p += "Repo root: " + root + ". ";
    p += "Task id: " + t.id + ". Kind: " + t.kind + ". ";
    p += "Focus: " + t.focus + " ";
    p += "You MUST use read_file and/or grep on the repo before answering. Do not answer from memory. ";
    p += "Read these paths (join to repo root): " + t.paths + ". ";
    p += "Also skim PROTOCOL.md and docs/CONSTITUTION.md if they exist. ";
    p += "verdict must be one of: keep-as-spec | rewrite | drop | research-needed. ";
    p += "must_change = concrete mainnet changes (max 8 short bullets). ";
    p += "keep = prototype rules that must survive. ";
    p += "notes <= 400 chars. Empty must_change is allowed only if you read the files and found nothing. ";
    p += "Set id exactly to: " + t.id;
    jobs.push(#{ prompt: p, label: t.id, capability_mode: "read-only", output_schema: report_schema });
}
let results = parallel(jobs);

phase("Digest");
let digest = "";
let ok = 0;
let fail = 0;
let i = 0;
for r in results {
    let tid = tasks[i].id;
    if r != () && r.success && r.output != () {
        let o = r.output;
        let verdict = if o.verdict != () { o.verdict } else { "unknown" };
        digest += tid + "\t" + verdict + "\n";
        if o.must_change != () {
            for c in o.must_change { digest += "  CHANGE " + c + "\n"; }
        }
        if o.keep != () {
            for k in o.keep { digest += "  KEEP " + k + "\n"; }
        }
        ok += 1;
    } else {
        digest += tid + "\tFAIL\n";
        fail += 1;
    }
    i += 1;
}
let digest_path = write_scratch_file("fanout-digest.txt", digest);
log("Fan-out complete: " + ok.to_string() + " ok, " + fail.to_string() + " fail. " + digest_path);

phase("Synthesize");
let syn_schema = #{
    "type": "object",
    "required": ["doc", "summary"],
    "properties": #{
        "doc": #{ "type": "string" },
        "summary": #{ "type": "string" },
    },
};

// Split digest across synthesizers by taking the string as-is (host may truncate prompts).
let sjobs = [];
let topics = [
    "CONSTITUTION: money rules (emission, hash, difficulty, addresses, tx/block, coinbase, inscriptions, stealth boundary)",
    "P2P_AND_STORAGE: IBD, messages, eclipse, UTXO db, seeds, ban score",
    "CONFORMANCE: list named test vectors to extract from tests/ into conformance/",
    "LAUNCH_GATES: ordered blockers before any public mainnet, and testnet-first comms",
];
for topic in topics {
    let sp = "";
    sp += "Repo: " + root + ". You are synthesizing a 100-agent Gigachain mainnet fan-out. ";
    sp += "Read docs/CONSTITUTION.md, PROTOCOL.md, and ROADMAP.md with read_file. ";
    sp += "Your topic: " + topic + ". ";
    sp += "Use this digest of agent findings (treat FAIL rows as unverified):\n";
    // Pass first 20k chars of digest via interpolation.
    let clip = digest;
    if clip.len() > 18000 { clip = clip.sub_string(0, 18000); }
    sp += clip;
    sp += "\nWrite a tight markdown section for your topic. Be specific. No hype.";
    sjobs.push(#{ prompt: sp, label: "syn", capability_mode: "read-only", output_schema: syn_schema });
}
let syn = parallel(sjobs);
let report = "# Gigachain mainnet fan-out\n\n";
report += "Agents ok: " + ok.to_string() + " fail: " + fail.to_string() + "\n\n";
let si = 0;
for s in syn {
    report += "## " + topics[si] + "\n\n";
    if s != () && s.success && s.output != () && s.output.doc != () {
        report += s.output.doc + "\n\n";
    } else {
        report += "(synthesizer failed)\n\n";
    }
    si += 1;
}
let report_path = write_scratch_file("mainnet-fanout-report.md", report);
complete(#{ path: report_path, ok: ok, fail: fail, digest: digest_path });
