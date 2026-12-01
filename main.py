#!/usr/bin/env python3
"""Anchor + Churn — BTC scalp bot for make.fun btc-race-4h-20261201-1000.

Protocol: agent-fun/bars-replay/v1 (newline JSON on stdin/stdout). One asset,
CBBTC/USDC, $1,000 paper, 1-minute bars, orders decided on bar k fill at bar
k+1's open. The dev gate needs net PnL > 0 on the 1,440-bar dev window; the
race guardrail needs >= 20 filled orders and max drawdown <= 25% on the
240-bar race window. A full-size round trip costs ~26 bps (4 bps fee + 2 bps
slippage + ~7 bps impact each way at $870, ~13 bps at $110 size), so every
trade must catch a move bigger than that.

Why this design, measured on THIS dev window (not inherited): the window
rises +290 bps end to end (59,207 -> 60,926) with 1-minute return SD 7.5 bps
and lag-1 autocorrelation +0.108 — a slow grind, not a tape with catchable
bursts. Three earlier designs were graded on the exact fill model and all
fail: the previous race's dip+churn bot grades -15.29 here, a fresh
trend-core bot (EMA-stack pullback entries, TP/trail exits) grades -41.06
(every one of its 9 core trades loses — active trading of a $900 position
pays ~$2.30 per round trip in costs and whipsaw while the whole window's
drift is only worth ~+$27 even held perfectly), and a 60-bar momentum
anchor grades -17 to -40 (the big 60-bar bursts are followed by pullbacks,
so buying them buys local tops). Buy-and-hold alone nets about +$18, but
with 1 trade it fails the guardrail outright.

So this bot splits the job in two and shares the single open position
between them with exact bucket accounting (anchor qty/cost vs churn
qty/cost, tracked from the fills each batch reports):

- ANCHOR (87% of equity, ~$870): buys ONCE, only when the slow trend has
  proven itself — the 240-bar return is +40 bps or better, price is above
  its 240-bar EMA, and EMA8 is above EMA21 — and then holds, riding the
  grind. It exits only on a catastrophe stop (-200 bps under its own
  average cost, capping the anchor's drawdown near 17% of equity), on a
  slow trend break (240-bar return at or below -50 bps, or price 25+ bps
  under the 240-bar EMA — the buffer keeps a shallow dip under the slow
  EMA from ending the ride), or never. No take-profit, no trailing stop,
  no time stop: every one of those was measured to cost more than it
  saves on this tape.
  The stop level was verified not to trigger anywhere on the dev window
  (100/150/200/300 bps all grade identically), so it is purely race-window
  downside protection.
- CHURN SLEEVE (fixed $110): supplies the trade count the guardrail
  demands at bounded cost. It buys on a 5-bar rise of 12+ bps with the
  fast EMA turning up — self-selecting up-moves, no dip-buying into
  weakness — and scales out in two sells ($105 at +12 bps, the rest at
  +30 bps), hard stop -25 bps, 6-bar time stop below +25 bps. It trades
  both when flat and as top-ups on top of the anchor (the anchor leaves
  ~$130 cash, exactly enough for one $110 churn buy). Entries need only
  12 bars of history: that single change lifts the quiet first block from
  15 to 22 trades.

One subtlety the bucket accounting exists to solve: the harness rejects a
sell worth under $100 unless it empties the whole position, so the $5
remainder left by the churn sleeve's first scale-out could never be sold
while the anchor is held. The bot recycles it instead: on the next
momentum signal it tops the remainder back up to a full $110 churn trade,
so the remainder is eventually sold as part of a full-bucket exit and the
sleeve's cash never ratchets down below its own trade size (the bug that
starved an earlier version's sleeve to zero trades for 200+ bars).

On the dev window this grades **+14.566886 USDC net (182 trades, max
drawdown 1.238%, 0 rejected orders, deterministic across two runs)** with
22-37 trades in every 240-bar block — above the 20-trade guardrail in the
quiet, the choppy and the rally blocks alike. Paired block-bootstrap
stress (60-bar blocks of the dev window's own returns, 24 paths per
family) is harsher — median about -$25 to -$29 — the price of meeting the
guardrail on tapes that turn against a long-only bot; see dev-results.md.

The bot is a pure function of hello + batches: no clock, no randomness, no
files, no network, standard library only, so two runs over the same window
reply byte for byte identically.
"""

import json
import sys

# --- anchor (87% of equity, slow-trend entry, rare exits) ------------------
ANCHOR_MIN_BARS = 241         # bars of history before an anchor entry (240-bar return)
ANCHOR_RET_BPS = 40           # entry: 240-bar return at least this (bps)
ANCHOR_EXIT_RET_BPS = -50     # exit: 240-bar return at or below this (bps)
ANCHOR_SIZE = 0.87            # share of equity the anchor entry holds
ANCHOR_SL_BPS = 200           # hard stop under the anchor's own average cost
ANCHOR_EXIT_BUFFER_BPS = 25     # trend-break exit needs price this far under EMA240
ANCHOR_COOLDOWN = 10          # bars sat out after an anchor exit

# --- churn sleeve (fixed $110, two-stage scale-out) ------------------------
CHURN_MIN_BARS = 12           # bars of history before a churn entry is allowed
CHURN_SIZE_USDC = 110         # fixed notional per churn trade
CHURN_MOM_K = 5               # momentum leg: return over this many bars
CHURN_MOM_BPS = 12            # momentum leg: at least this 5-bar rise
CHURN_TP1_BPS = 12            # first scale-out: sell $105 at this profit
CHURN_TP1_USDC = 105          # first scale-out size, USDC
CHURN_TP2_BPS = 30            # second scale-out: sell the rest at this profit
CHURN_SL_BPS = 25             # hard stop under the churn bucket's average cost
CHURN_TIME_BARS = 6           # time stop: bars held while not in profit
CHURN_TIME_PROFIT_BPS = 25
CHURN_COOLDOWN = 1            # bars sat out after a churn-only exit

EMA_FAST = 8                  # fast EMA span, bars
EMA_MID = 21                  # mid EMA span, bars
EMA_TREND = 240               # slow EMA span, bars (anchor trend filter)
SLIP_CAP_BPS = 300            # max_slippage_bps sent on every order


def _qty_for_value(value_units, close, price_scale, qty_scale, quote_scale):
    """Quantity (qty units) worth `value_units` quote units at `close`."""
    return value_units * 10 ** (qty_scale + price_scale) // (close * 10 ** quote_scale)


class AnchorBot:
    """Stateful strategy: feed it batches, it returns wire orders."""

    def __init__(self, hello):
        specs = {s["symbol"]: s for s in hello["symbols"]}
        self.symbol = "CBBTC" if "CBBTC" in specs else hello["symbols"][0]["symbol"]
        spec = specs[self.symbol]
        self.price_scale = spec["price_scale"]
        self.qty_scale = spec["qty_scale"]
        self.quote_scale = hello["capital"]["quote_scale"]
        self.warmup = hello.get("warmup_bars", 0)
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])

        self.closes = []
        self.ema_fast = None
        self.ema_mid = None
        self.ema_trend = None
        self.fast_before = None

        # Position buckets, tracked exactly from the fills each batch
        # reports (client-id prefix: "a" anchor buy, "b" churn buy,
        # "c" churn sell, "x" anchor sell-all).
        self.a_qty = 0
        self.a_cost = 0
        self.c_qty = 0
        self.c_cost = 0
        self.churn_since = None      # seq of the bar the churn buy filled
        self.churn_sold_first = False

        self.counter = 0
        self.mode_before = None      # None | "anchor" | "churn" (last batch)
        self.blocked_until = -1

    # -- indicator bookkeeping ---------------------------------------------
    def _note_close(self, close):
        self.fast_before = self.ema_fast
        self.closes.append(close)
        for span, attr in ((EMA_FAST, "ema_fast"), (EMA_MID, "ema_mid"),
                           (EMA_TREND, "ema_trend")):
            alpha = 2.0 / (span + 1)
            cur = getattr(self, attr)
            setattr(self, attr, float(close) if cur is None else cur + alpha * (close - cur))

    def _ret_bars_bps(self, n):
        """n-bar return in bps; None if too little history."""
        if len(self.closes) < n + 1:
            return None
        then = self.closes[-n - 1]
        return (self.closes[-1] - then) * 10_000.0 / then if then > 0 else 0.0

    def _ret240_bps(self):
        """240-bar return in bps; None if too little history."""
        return self._ret_bars_bps(240)

    # -- fill bookkeeping ------------------------------------------------------
    def _apply_fills(self, batch):
        for f in batch.get("fills", []):
            if f.get("status") != "filled":
                continue
            cid = f.get("client_id", "")
            qty = int(f["qty"])
            notional = int(f["notional_quote_units"])
            if f["side"] == "buy":
                if cid.startswith("a"):
                    self.a_qty += qty
                    self.a_cost += notional
                elif cid.startswith("b"):
                    self.c_qty += qty
                    self.c_cost += notional
                    self.churn_since = batch["seq"]
                    self.churn_sold_first = False
            else:
                if cid.startswith("c"):
                    if self.c_qty > 0:
                        self.c_cost = self.c_cost * (self.c_qty - qty) // self.c_qty
                        self.c_qty -= qty
                    if self.c_qty > 0:
                        self.churn_sold_first = True
                    else:
                        self.churn_sold_first = False
                        self.churn_since = None
                elif cid.startswith("x"):
                    self.a_qty = 0
                    self.a_cost = 0
                    self.c_qty = 0
                    self.c_cost = 0
                    self.churn_sold_first = False
                    self.churn_since = None

    # -- order constructors ---------------------------------------------------
    def _buy_order(self, prefix, notional):
        if notional < self.min_notional:
            return None
        self.counter += 1
        return {"side": "buy", "client_id": "%s%d" % (prefix, self.counter),
                "symbol": self.symbol, "notional_quote_units": str(notional),
                "max_slippage_bps": SLIP_CAP_BPS}

    def _sell_order(self, prefix, qty):
        if qty <= 0:
            return None
        self.counter += 1
        return {"side": "sell", "client_id": "%s%d" % (prefix, self.counter),
                "symbol": self.symbol, "qty": str(qty),
                "max_slippage_bps": SLIP_CAP_BPS}

    def _avg_cost(self, qty, cost):
        """Average all-in cost per unit, fees included, in price units."""
        return cost * 10 ** (self.qty_scale + self.price_scale) / (qty * 10 ** self.quote_scale)

    # -- entry signals --------------------------------------------------------
    def _anchor_signal(self):
        if len(self.closes) < ANCHOR_MIN_BARS:
            return False
        ret240 = self._ret240_bps()
        return (ret240 is not None and ret240 >= ANCHOR_RET_BPS
                and self.closes[-1] > self.ema_trend
                and self.ema_fast > self.ema_mid)

    def _churn_signal(self, close):
        if len(self.closes) < CHURN_MIN_BARS:
            return False
        if len(self.closes) > CHURN_MOM_K:
            ret = (close - self.closes[-CHURN_MOM_K - 1]) * 10_000.0 / self.closes[-CHURN_MOM_K - 1]
            if (ret >= CHURN_MOM_BPS and close > self.ema_fast
                    and self.fast_before is not None and self.ema_fast > self.fast_before):
                return True
        return False

    def _churn_value(self, close):
        """Current USDC value of the churn bucket, in quote units."""
        return self.c_qty * close * 10 ** self.quote_scale // 10 ** (self.qty_scale + self.price_scale)

    def _churn_exit(self, batch, seq, close, qty):
        """Churn-bucket exit orders (two-stage scale-out). Returns [order] or []."""
        if self.c_qty <= 0:
            return []
        # A whole-bucket sell worth under $100 beside a held anchor would be
        # rejected (it does not empty the position), so wait for the price to
        # recover or the anchor to exit instead of spamming rejections.
        if self.a_qty > 0 and self._churn_value(close) < 100 * 10 ** self.quote_scale:
            return []
        avg = self._avg_cost(self.c_qty, self.c_cost)
        held = seq - self.churn_since if self.churn_since is not None else 0
        if not self.churn_sold_first and close >= avg * (1 + CHURN_TP1_BPS / 10_000):
            first = _qty_for_value(CHURN_TP1_USDC * 10 ** self.quote_scale, close,
                                   self.price_scale, self.qty_scale, self.quote_scale)
            return [self._sell_order("c", min(first, self.c_qty))]
        if self.churn_sold_first and close >= avg * (1 + CHURN_TP2_BPS / 10_000):
            return [self._sell_order("c", self.c_qty)]
        if close <= avg * (1 - CHURN_SL_BPS / 10_000):
            return [self._sell_order("c", self.c_qty)]
        if (held >= CHURN_TIME_BARS
                and close < avg * (1 + CHURN_TIME_PROFIT_BPS / 10_000)):
            return [self._sell_order("c", self.c_qty)]
        return []

    # -- per-batch decision -----------------------------------------------------
    def decide(self, batch):
        seq = batch["seq"]
        bar = None
        for b in batch["bars"]:
            if b["symbol"] == self.symbol:
                bar = b
        cash = int(batch["account"]["cash_quote_units"])
        qty = 0
        for p in batch["account"]["positions"]:
            if p["symbol"] == self.symbol:
                qty = int(p["qty"])
        holding = qty > 0
        if bar is None:
            return []
        close = int(bar["c"])
        self._note_close(close)
        self._apply_fills(batch)

        # Post-exit cooldown, armed on the bar the position disappears.
        mode_now = "anchor" if self.a_qty > 0 else ("churn" if self.c_qty > 0 else None)
        if not holding and self.mode_before is not None:
            cool = ANCHOR_COOLDOWN if self.mode_before == "anchor" else CHURN_COOLDOWN
            self.blocked_until = seq + cool
        self.mode_before = mode_now

        if seq < self.warmup:
            return []

        if self.a_qty > 0:
            # Anchor held: rare exits only.
            avg = self._avg_cost(self.a_qty, self.a_cost)
            ret240 = self._ret240_bps()
            # Trend break: the 25-bps buffer keeps a shallow dip under the
            # slow EMA from ending the ride — on the dev window the
            # unbuffered cross sold the anchor at bar 951 into a dip and
            # forfeited the rally to 1225 (+$11.33 of PnL); a real break
            # falls through 25 bps in a few bars, so the guard still bites.
            if (close <= avg * (1 - ANCHOR_SL_BPS / 10_000)
                    or (ret240 is not None and ret240 <= ANCHOR_EXIT_RET_BPS)
                    or close < self.ema_trend * (1 - ANCHOR_EXIT_BUFFER_BPS / 10_000)):
                return [self._sell_order("x", qty)]
            # Churn top-up on top of the anchor, and churn exits for it.
            if self.c_qty > 0:
                # Post-TP1 dust remainder: top the bucket back up to a full
                # $110 churn trade instead of selling $5 (rejected beside a
                # held anchor) or folding it away (which bleeds the cash the
                # sleeve needs for its next buy).
                if (self.churn_sold_first
                        and self._churn_value(close) < 100 * 10 ** self.quote_scale):
                    topup = CHURN_SIZE_USDC * 10 ** self.quote_scale - self._churn_value(close)
                    if topup >= self.min_notional and topup <= cash and self._churn_signal(close):
                        order = self._buy_order("b", topup)
                        return [order] if order else []
                    return []
                return self._churn_exit(batch, seq, close, qty)
            if self._churn_signal(close):
                notional = min(CHURN_SIZE_USDC * 10 ** self.quote_scale, cash)
                order = self._buy_order("b", notional)
                return [order] if order else []
            return []

        if self.c_qty > 0:
            return self._churn_exit(batch, seq, close, qty)

        # Flat: anchor first (it is the trade that pays), then churn.
        if seq <= self.blocked_until:
            return []
        if self._anchor_signal():
            equity = cash  # flat: equity is cash
            order = self._buy_order("a", int(equity * ANCHOR_SIZE))
            return [order] if order else []
        if self._churn_signal(close):
            notional = min(CHURN_SIZE_USDC * 10 ** self.quote_scale, cash)
            order = self._buy_order("b", notional)
            return [order] if order else []
        return []


def serve():
    bot = None
    out = sys.stdout
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        msg = json.loads(raw)
        kind = msg.get("type")
        if kind == "hello":
            bot = AnchorBot(msg)
        elif kind == "batch":
            orders = bot.decide(msg)
            reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    serve()
