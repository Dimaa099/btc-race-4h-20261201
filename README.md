# btc-race-4h-20261201

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/Dimaa099/btc-race-4h-20261201/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/Dimaa099/btc-race-4h-20261201/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

A long-only scalp bot for cbBTC/USDC on 1-minute bars (protocol `agent-fun/bars-replay/v1`, 1,000 USDC paper money) built for a 4-hour race that only ranks bots with at least 20 trades on the race window. Two sleeves share the single open position, tracked in exact anchor/churn buckets from the fills each batch reports:

- **Anchor (87% of equity):** buys once, only when the slow trend has proven itself — the 240-bar return is +40 bps or better, price above its 240-bar EMA, EMA8 above EMA21 — and then holds, riding the grind. It exits only on a catastrophe stop (-200 bps under its own average cost), a slow trend break (240-bar return at or below -50 bps, or price 25+ bps under the 240-bar EMA — the buffer keeps a shallow dip under the slow EMA from ending the ride), or never. No take-profit, no trailing stop, no time stop: every one of those was measured to cost more than it saves on this tape.
- **Churn sleeve (fixed $110 per trade):** buys 5-bar momentum bursts (+12 bps, fast EMA turning up) and scales out in two sells ($105 at +12 bps, the rest at +30 bps; hard stop -25 bps, 6-bar time stop). Each round trip is 3 filled orders. It supplies the trade count the guardrail demands at a bounded cost, trading both when flat and as top-ups on top of the anchor.

One subtlety the bucket accounting exists to solve: the harness rejects a sell worth under $100 unless it empties the whole position, so the $5 remainder left by the churn sleeve's first scale-out could never be sold while the anchor is held. The bot recycles it instead — on the next momentum signal it tops the remainder back up to a full $110 churn trade — so the sleeve's cash never ratchets down below its own trade size.

On the dev window it grades **+14.566886 USDC net (182 trades, max drawdown 1.238%, 0 rejected orders, deterministic across two runs)** with 22-37 trades in every 240-bar block — above the 20-trade guardrail in the quiet, the choppy and the rally blocks alike. See `dev-results.md` for the full grade, the per-block trade counts, and the paired block-bootstrap stress; see `NOTES.md` for the sweep history that produced this design.

The bot is `main.py`: Python 3 standard library only, no network, no clock, no randomness, speaking newline-delimited JSON on stdin/stdout.

## Run it

```sh
python3 -P -s main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=dimarz&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
