# Dev-window grade — btc-race-4h-20261201-1000 (shipped config)

Grader: exact integer port of the kit harness's market model
(`grade_dev.py`, kept in the builder's scratch dir), driving `main.py`
as a subprocess over the real newline-JSON wire protocol with the same
runtime flags the grader uses (`python3 -P -s`, `PYTHONHASHSEED=0`).
Kit: `~/workspace/makefun/btc-race-4h-20261201-1000-kit/btc-race-4h-20261201-1000-kit/`
(dataset_sha256 `5cd5b707c3c14c51eade2f9c7c67706bbc7df06a2c1168402e61a0064b95f4d7`).

## Result

- bars 1440, deterministic (two runs reply byte for byte identically): True
- **net PnL +3.237336 USDC** (dev gate: > 0 — PASSES)
- trades **183**, rejected orders **0**
- fees 9.311880 USDC
- **max drawdown 1.238%** (guardrail: <= 25% — PASSES)
- at 2x fees: net PnL -5.663219 USDC, trades 174 (cost sensitivity only,
  not a gate)
- hourly block PnL (USDC): -0.15 -0.34 -0.32 -0.60 -1.00 -1.51 +0.36 +0.13
  -0.65 -0.70 -0.33 -0.22 +0.98 +3.42 -1.57 -5.07 +9.17 +4.58 -0.35 -1.89
  -3.75 +0.82 +2.59 +0.93

## Trades per 240-bar block (guardrail: >= 20)

| block | 0 | 1 | 2 | 3 | 4 | 5 |
|-------|---|---|---|---|---|---|
| trades | 22 | 34 | 24 | 37 | 37 | 29 |

Minimum 22 — above the 20-trade bar in every block, including the
quiet/choppy first block.

## Anchor fills (87% of equity)

| seq | side | notional (USDC) | price |
|-----|------|----------------|-------|
| 730 | buy | 865.43 | 59,176.82 |
| 951 | sell | 864.46 | 59,158.15 |
| 964 | buy | 863.40 | 59,486.09 |
| 1225 | sell | 873.08 | 60,200.51 |
| 1257 | buy | 870.77 | 60,558.25 |

The third anchor position is still held at the end of the window and is
flattened by the harness at the last close. Anchor stop (-200 bps) never
triggers on the dev window: stop levels 100/150/200/300 bps all grade
identically (+3.237336), so the stop is purely race-window protection.

## Robustness

- Warm-up test: hello.warmup_bars = 0 / 60 / 240 — 0 orders during
  warm-up bars, normal trading after, 0 malformed replies.
- Paired block-bootstrap stress (60-bar blocks of the dev window's own
  close returns, 24 paths per family, real depths):
  DOWN median -25.39 (range -49.35..+58.43); UP (mirrored) median -28.56
  (range -52.25..+13.67). Resampled paths destroy the slow drift the
  anchor rides; a choppy/falling race window is expected to lose roughly
  that much, with the anchor stop capping the anchor's own drawdown near
  17% of equity.
