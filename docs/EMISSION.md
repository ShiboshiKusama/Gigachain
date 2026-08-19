# Emission (v1)

Locked by [CONSTITUTION.md](CONSTITUTION.md) §3. Numbers here are the spreadsheet form.

## Parameters

| Parameter | Value |
|-----------|--------|
| Display unit | 1 GIGA |
| Base unit | 1e-8 GIGA |
| Initial subsidy | 50 GIGA = 5_000_000_000 base |
| Target block time | 60 s |
| Halving interval | 2_102_400 blocks |
| Calendar per era | 2_102_400 × 60 s ≈ 4.00 years |
| Halvings | 33 then zero |
| Tail emission | none in v1 |
| Max supply | 21_000_000 GIGA |
| Premine | none |
| Genesis coinbase | unspendable |

## Why this, not the prototype

The prototype prints 50 coins every ~10 seconds with no cap. That is ~157 million coins/year with no schedule. It cannot be money.

Fixed cap + halvings is boring on purpose. Strangers can audit it. Miners can model it. We do not copy Dogecoin’s unlimited inflation.

## Why no tail emission yet

CPU-mined chains feel fee-market risk after subsidy dies. A tail is a later, explicit political fork — not a silent parameter. v1 must be simple enough to audit.

## Height examples (base units)

| Height | Era | Subsidy (GIGA) |
|--------|-----|----------------|
| 0 | genesis | unspendable |
| 1 | 0 | 50 |
| 2_102_399 | 0 | 50 |
| 2_102_400 | 1 | 25 |
| 4_204_800 | 2 | 12.5 |
| 6_307_200 | 3 | 6.25 |

## Supply check

`sum_i 50 / 2^i * 2_102_400` for i = 0..32, plus genesis 0, equals 21e6 GIGA in the limit (last eras dust to 0).

A node must expose `gettxoutsetinfo` (or equivalent) so anyone can compare circulating supply to this schedule plus fees (fees do not add supply).
