# Dev-window grade — btc-race-4h-20261201-1000 (shipped config, revised)

Grader: exact integer port of the kit harness's market model
(`grade_dev.py`, kept in the builder's scratch dir), driving `main.py`
as a subprocess over the real newline-JSON wire protocol with the same
runtime flags the grader uses (`python3 -P -s`, `PYTHONHASHSEED=0`).
Kit: `~/workspace/makefun/btc-race-4h-20261201-1000-kit/btc-race-4h-20261201-1000-kit/`
(dataset_sha256 `5cd5b707c3c14c51eade2f9c7c67706bbc7df06a2c1168402e61a0064b95f4d7`).

Revision vs the first verified grade (+3.237336): the anchor's
trend-break exit now needs price 25+ bps under the 240-bar EMA instead
of any dip under it — a shallow EMA cross at bar 951 had sold the
anchor into a dip and forfeited the rally to 1225. See NOTES.md step 9.

## Result

- bars 1440, deterministic (two runs reply byte for byte identically): True
- **net PnL +14.566886 USDC** (dev gate: > 0 — PASSES)
- trades **182**, rejected orders **0**
- fees 8.100699 USDC
- **max drawdown 1.238%** (guardrail: <= 25% — PASSES)
- at 2x fees: net PnL **+6.960263 USDC**, trades 171 (cost sensitivity
  only, not a gate — positive even at double fees)
- hourly block PnL (USDC): -0.15 -0.34 -0.32 -0.60 -1.00 -1.51 +0.36 +0.13
  -0.65 -0.70 -0.33 -0.22 +0.98 +3.42 -1.57 -1.65 +11.13 +4.62 -0.35 -1.90
  +2.12 +0.85 +2.64 +0.95

## Trades per 240-bar block (guardrail: >= 20)

| block | 0 | 1 | 2 | 3 | 4 | 5 |
|-------|---|---|---|---|---|---|
| trades | 22 | 34 | 24 | 37 | 37 | 28 |

Minimum 22 — above the 20-trade bar in every block, including the
quiet/choppy first block.

## Anchor fills (87% of equity)

| seq | side | notional (USDC) | price |
|-----|------|----------------|-------|
| 730 | buy | 865.43 | 59,176.82 |

The anchor buys once at bar 730 and is still held at the end of the
window; the harness flattens it at the last close. No anchor exit
fires on the dev window: the stop (-200 bps) and the buffered
trend-break exit never trigger. Anchor stop levels 100/150/200/300 bps
all grade identically, so the stop is purely race-window protection.

## Robustness

- Warm-up test: hello.warmup_bars = 0 / 60 / 240 — 0 orders during
  warm-up bars, normal trading after, 0 malformed replies.
- Paired block-bootstrap stress (60-bar blocks of the dev window's own
  close returns, 24 paths per family, real depths):
  DOWN median -20.00 (range -53.70..+67.51); UP (mirrored) median -21.22
  (range -55.74..+7.61). Resampled paths destroy the slow drift the
  anchor rides; a choppy/falling race window is expected to lose roughly
  that much, with the anchor stop capping the anchor's own drawdown near
  17% of equity.
