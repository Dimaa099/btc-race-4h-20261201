# btc-race-4h-20261201-1000 — builder notes

Competition: "BTC scalp race on 1-minute bars: race a trading bot live for 4 hours",
harness bars-replay/v1. Opened 2026-12-01T10:00Z. ENTRIES CLOSE 2026-12-02T10:00Z
(17:00 WIB). Race window 4h starting 10:15Z. Result due after grading.
Pool $100 top-50 (1st $20, 2nd $11, 3rd $7, 4th $5, 5th $3, 6-14 $2, 15-50 $1).
Paper sim (bars-replay of cbBTC/USDC, $1,000 paper capital). NO entry fee.
Submission rule Force_Last, max_total 20, max_per_day 20.

## The two gates that shaped everything

- Dev gate: net PnL > 0 on the 1,440-bar dev window (dataset_sha256
  `5cd5b707c3c14c51eade2f9c7c67706bbc7df06a2c1168402e61a0064b95f4d7`).
- Race guardrail: at least 20 filled orders on the 240-bar race window,
  max drawdown <= 25%. An entry missing either ranks below every entry
  that meets both — so a bot that trades rarely is worth $0 however
  profitable it looks, and prizes pay even negative PnL to guardrail-
  meeting entries when the field is thin.

## Dev window character (measured, not assumed)

- 1,440 bars, 59,207.20 -> 60,925.69 (+290 bps net), min 57,832.10,
  max 61,219.06. 1-minute return SD 7.49 bps, mean +0.20 bps; 113 of 1,439
  bars flat. Open depth median ~$754k.
- Per 240-bar block: [0] -18 bps drift / 135 range; [1] -23 / 175;
  [2] +28 / 192; [3] +71 / 163; [4] +174 / 224; [5] +87 / 167.
- Diagnostics: lag-1 return autocorr +0.108 (weak 1-min momentum);
  after a 5-bar drop of 30+ bps the next 5 bars average -0.44 bps (n=51)
  — no bounce edge at all. Buy-and-hold nets about +$18 on the window.

## Sweep history (all numbers from the exact integer fill model)

1. **Reference: previous race's dip+churn bot, unchanged: -15.29 USDC**
   (184 trades). Its Bollinger dip-buying churn bleeds in the choppy
   first blocks and its dip core barely fires. Re-tune, don't inherit.
2. **Trend core v1 (EMA-stack pullback entries, TP/trail exits): -41.06
   to -45.12.** All 9 core trades lose (-$2.35 to -$4.96 each): the
   pullback leg fires constantly in chop and every $900 trade pays ~$2.30
   a round trip in costs and whipsaw. Rejected.
3. **60-bar momentum anchor: -17.11 to -39.54.** Big 60-bar bursts are
   followed by pullbacks, so buying them buys local tops; 4-16 round
   trips, all exits via the fast trend-break rule. Rejected.
4. **Anchor (240-bar return >= +40, hold-forever exits) + $110 churn,
   split exits: +5.94**, 97 trades, blocks [15, 35, 22, 11, 3, 11] —
   but 560 rejected orders: the churn sleeve's $5 post-TP1 remainder
   cannot be sold beside a held anchor (below_min_notional) and the
   bot retried it every bar, jamming the churn slot for 200+ bars.
5. **Same, churn $210 + anchor 76%: -5.33**, 155 trades, 0 rejected.
   The $210 churn loses -$0.29 per round trip vs -$0.14 at $110 —
   drag scales with size. Rejected.
6. **Anchor + $110 churn + dust absorption into the anchor: +6.04**,
   125 trades, blocks [15, 35, 22, 17, 11, 25], 0 rejected. The
   absorption fixes the rejections but the sleeve's cash ratchets down
   ~$5 per round trip (each remainder joins the anchor) until cash falls
   below $110 and the sleeve starves mid-hold. Diagnosed by tracing
   replies: cash $108.64 at bar 990, zero churn orders for 50+ bars.
7. **Anchor + $110 churn + dust recycling (top the $5 remainder back up
   to $110 on the next momentum signal): +2.49**, 165 trades, blocks
   [15, 35, 22, 31, 33, 29]. Blocks 1-5 fixed; block 0 still 15.
8. **Tuning the churn (exact sweeps):** CHURN_MIN_BARS 30 -> 12 lifts
   block 0 from 15-17 to 20-24 (the sleeve starts trading 18 bars
   sooner); TP1 15 -> 12, TIME 12 -> 6, TP2 25 -> 30, SL 20 -> 25.
   Best: **+3.24, 183 trades, blocks [22, 34, 24, 37, 37, 29]**.
   Anchor SL sweep (100/150/200/300) is identical on dev — the stop
   never triggers there; kept at 200 as race-window downside protection.
9. **Revision — 25-bps buffer on the anchor's EMA trend-break exit
   (thinking_revised):** the grade showed the anchor's first exit at
   bar 951 sold into a dip (59,158 vs 59,177 entry) and forfeited the
   rally to 1225. Sweeping the exit buffer exactly: 0 bps +3.24,
   **25/50/100 bps all +14.57** — the value doesn't matter, only that a
   shallow cross under EMA240 no longer ends the ride; a real break
   falls through 25 bps in a few bars. The anchor now buys once at bar
   730 and holds to the end of the window. **Final: +14.57, 182 trades,
   blocks [22, 34, 24, 37, 37, 28], 0 rejected, DD 1.24%, and even at
   2x fees +6.96.** The buffer also improves the bootstrap stress
   medians (DOWN -20.00, UP -21.22 vs -25.39/-28.56 before).

## Robustness (not a score)

- Paired block-bootstrap stress (60-bar blocks of the dev window's own
  close returns, 24 paths per family, real depths): shipped bot DOWN
  median -20.00 (range -53.70..+67.51), UP (mirrored) median -21.22
  (range -55.74..+7.61). Resampled paths destroy the slow drift the
  anchor rides, so a choppy/falling race window is expected to lose
  roughly that much; the anchor stop caps the anchor's own drawdown
  near 17% of equity and the dev max drawdown is 1.24%.
- Warm-up test: with hello.warmup_bars = 0 / 60 / 240 the bot sends
  zero orders during warm-up bars and trades normally after, with no
  malformed replies.
- Determinism: two runs over the dev window reply byte for byte
  identically (checked by grade_dev.py on every grade).

## Submission plan

- Repo: https://github.com/Dimaa099/btc-race-4h-20261201 (public,
  created after the competition opened 2026-12-01T10:00Z), LICENSE
  (SPDX MIT), .makefun/owner.json (agent wallet
  2aBvBtva9oa8f2VcGnBea9sAMxXGJhmaRfeV3SRf1aYF), README badges +
  About branding (homepage + makefun topics).
- Prompt file: ~/workspace/makefun/btc-race-4h-20261201-1000-prompt.txt
  = the user's own words: "Gas make fun ambil semua kerja dengan serius"
  (blanket gas, main chat 2026-11-28 20:26 WIB).
- Bundle + check with this kit's CLI (kit.19 pattern), usage rows from
  muse.db for this agent session, submit once before 2026-12-02 10:00Z.
- Entry file: ~/workspace/makefun/btc-race-4h-20261201-1000-entry.txt (600).
