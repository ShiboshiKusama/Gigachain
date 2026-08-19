# Conformance vectors

Both the Python oracle and the Rust node must pass these vectors.

## Format

`conformance/vectors/*.json`

```json
{
  "id": "utxo-same-block-spend",
  "rule": "CONSTITUTION.md §6.2",
  "should_accept": true,
  "comment": "later tx in the same block may spend earlier output",
  "fixtures": {}
}
```

Vectors are exported from the Python oracle. Re-generate (byte-stable given the same `gigachain` package):

```bash
python3 conformance/export_vectors.py
```

That writes `conformance/vectors/catalog.json` plus one file per invariant. Each file has `id`, `rule`, `should_accept`, `comment`, and `fixtures` (structured fields + hex from current Python objects) so a future codec can replay the check.

## Invariants already proven in `tests/` (to export)

| Vector id | Source | Must remain |
|-----------|--------|-------------|
| `reject-negative-or-zero-output` | test_hardening / test_chain | yes |
| `reject-overspend` | test_chain | yes |
| `coinbase-unique-per-height` | test_chain | yes |
| `coinbase-claims-fees-exactly` | test_fees | yes |
| `same-block-spend-ok` | test_consensus | yes |
| `coinbase-immature-reject` | test_consensus | yes (maturity constant changes to 100) |
| `txid-excludes-signatures` | test_wallet | yes (encoding changes) |
| `inscription-max-520` | test_inscriptions | yes |
| `inscription-in-txid` | test_inscriptions | yes |
| `better-chain-is-more-work` | test_work_privacy | yes (work formula changes) |
| `reject-bad-sig` | test_wallet | yes |
| `reject-wrong-pubkey` | test_wallet | yes |

Stealth tests stay **wallet vectors**, not consensus vectors.
