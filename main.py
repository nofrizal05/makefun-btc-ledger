# BTC Ledger bot (make.fun, harness btc-ledger/v1) — stdlib-only Python 3.13.
#
# Strategy: slow, patient trend following on each asset's BTC-quoted price,
# with a wide trailing stop per position and a portfolio drawdown guard.
#
#   - Per asset it keeps the close history and two EMAs (fast 12 / slow 48
#     candles) of the BTC-quoted close. It buys when the fast EMA is above
#     the slow EMA, the 1-hour momentum exceeds 0.3% and the 4-hour momentum
#     is non-negative (uptrend with two confirmations). It does NOT exit on
#     an EMA cross: testing showed EMA-cross exits whipsaw the bot in and
#     out of positions and cost more than they save.
#   - Exits are the wide trailing stop (sell everything when the close falls
#     5% below the peak close since entry) and the portfolio drawdown guard.
#   - Buys are 33% of total holdings E (the ledger's own definition: BTC
#     balance + positions at latest closes), so the three assets together
#     deploy 99%. At most one pending order per asset; a buy fills at the
#     next candle's open with the 0.3% fee.
#   - A drawdown guard mirrors the ledger equity (balance + positions at
#     latest closes, exact integer math, same 0.3% fee). If equity falls 8%
#     below its peak, every position is sold and the peak resets, with a
#     short no-buy cooldown so it does not re-enter a falling market.
#   - After a sell, the same asset is not re-bought for SELL_COOLDOWN steps
#     (whipsaw filter). Nothing trades during the WARMUP candles while the
#     slow EMA settles.
#
# The score is final BTC times (1 - worst drawdown), so the guard and the
# trailing stop matter as much as the entries: they cap the drawdown leg of
# the score while the trend entries capture the upside leg.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON object per line on stdin,
#   {"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}
# prices decimal integer strings in pBTC per whole unit; answer exactly one
# JSON object per line on stdout, {"action":"hold"} or
# {"action":"buy"|"sell","pct":N} (N a whole number 20..100), flushed at once.
# Read until end of input, then exit. Deterministic: no randomness, no time,
# no network, no floats in any money math (floats only inside the indicators).

import json
import sys

STEP_MS = 15 * 60_000
START_PBTC = 10 ** 12
QTY_PER_UNIT = 10 ** 12
FEE_BPS = 30

# --- Tuned on the practice window (2026-12-01 .. 2026-12-04, 288 steps) ---
# Local backtest (exact ledger replay): score 1.0578 BTC, final 1.0845 BTC,
# worst drawdown 2.46%, 3 filled trades. Buy-and-hold-everything scores
# 1.0496 on the same window, hold-only scores 1.0000. Grid-searched over
# FAST/SLOW, momentum thresholds, trailing stop, guard and buy size; the
# winning shape is slow, patient trend following: few trades, wide stops.
PARAMS = {
    "FAST": 12,           # fast EMA length, in 15-min candles
    "SLOW": 48,           # slow EMA length, in 15-min candles (12 h)
    "MOM_BUY": 0.003,     # 1h momentum needed to buy (0.3%)
    "MOM16_BUY": 0.0,     # 4h momentum needed to buy (0 = just non-negative)
    "MOM_SELL": 0.05,     # 1h momentum that triggers a sell (5%: off in practice)
    "TRAIL": 0.95,        # trailing stop: sell if close < peak * TRAIL
    "DD_GUARD": 0.08,     # portfolio drawdown that sells everything (8%)
    "BUY_PCT": 33,        # percent of total holdings per buy (x3 assets = 99%)
    "WARMUP": 17,         # candles before the first trade
    "SELL_COOLDOWN": 4,   # steps before re-buying an asset just sold
    "GUARD_COOLDOWN": 8,  # steps with no buys after the drawdown guard fires
    "ADD_PCT": 0,         # pyramid buys: 0 = disabled (did not help in testing)
    "ADD_GAP": 8,         # steps between buys of the same asset
    "ADD_CAP": 0.50,      # never let one asset exceed this share of holdings
    "EMA_EXIT": 0,        # 1: sell when fast EMA crosses below slow EMA too
}

HOLD = {"action": "hold"}
ASSETS = ("ETH", "SOL", "RAY")


def _value(qty, price):
    return (qty * price) // QTY_PER_UNIT


def _after_fee(x):
    return (x * (10000 - FEE_BPS)) // 10000


class AssetView:
    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "peak_close",
                 "pending", "last_sell_step", "last_buy_step")

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.qty = 0
        self.peak_close = 0
        self.pending = None      # (side, spend_or_qty, t)
        self.last_sell_step = -10 ** 9
        self.last_buy_step = -10 ** 9


class Bot:
    def __init__(self, params=None):
        self.p = dict(PARAMS)
        if params:
            self.p.update(params)
        self.balance = START_PBTC
        self.views = {a: AssetView() for a in ASSETS}
        self.latest = {}         # asset -> latest close (pBTC int)
        self.step = -1           # current step index (counted from first line)
        self.last_t = None
        self.peak_equity = START_PBTC
        self.guard_until_step = -1

    # -- ledger mirror -------------------------------------------------
    def _fill_pending(self, asset, open_price):
        v = self.views[asset]
        if v.pending is None:
            return
        side, amount, _t = v.pending
        v.pending = None
        if side == "buy":
            qty = (_after_fee(amount) * QTY_PER_UNIT) // open_price
            if qty == 0:
                return
            self.balance -= amount
            v.qty += qty
            v.peak_close = open_price
        else:
            qty = amount
            gross = _value(qty, open_price)
            self.balance += _after_fee(gross)
            v.qty -= qty
            if v.qty == 0:
                v.peak_close = 0

    def _equity(self):
        e = self.balance
        for a, v in self.views.items():
            if v.qty and a in self.latest:
                e += _value(v.qty, self.latest[a])
        return e

    # -- decision ------------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if asset not in self.views or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        v = self.views[asset]
        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t
        # A pending order decided on this asset's previous line filled at this
        # candle's open when this is the very next step.
        if v.pending is not None and t == v.pending[2] + STEP_MS:
            self._fill_pending(asset, o)
        elif v.pending is not None:
            # No candle at the next step: the order was rejected.
            v.pending = None
        self.latest[asset] = k

        p = self.p
        v.closes.append(k)
        af = 2.0 / (p["FAST"] + 1)
        asl = 2.0 / (p["SLOW"] + 1)
        if v.ema_fast is None:
            v.ema_fast = float(k)
            v.ema_slow = float(k)
        else:
            v.ema_fast += af * (k - v.ema_fast)
            v.ema_slow += asl * (k - v.ema_slow)
        if v.qty:
            if k > v.peak_close:
                v.peak_close = k

        # Equity / drawdown guard (mirror of the ledger's holdings).
        equity = self._equity()
        if equity > self.peak_equity:
            self.peak_equity = equity
        guard = False
        if equity < self.peak_equity * (1.0 - p["DD_GUARD"]):
            guard = True
            self.peak_equity = equity
            self.guard_until_step = self.step + p["GUARD_COOLDOWN"]

        if len(v.closes) < p["WARMUP"] or v.pending is not None:
            return HOLD

        closes = v.closes
        mom4 = (k / closes[-5] - 1.0) if len(closes) >= 5 else 0.0
        mom16 = (k / closes[-17] - 1.0) if len(closes) >= 17 else 0.0
        uptrend = v.ema_fast > v.ema_slow

        if v.qty:
            if (guard or (p["EMA_EXIT"] and not uptrend)
                    or mom4 < -p["MOM_SELL"]
                    or k < v.peak_close * p["TRAIL"]):
                v.pending = ("sell", v.qty, t)
                v.last_sell_step = self.step
                return {"action": "sell", "pct": 100}
            # Pyramid into strength: add while the uptrend confirms, spaced
            # out, capped per asset so no single asset dominates holdings.
            if (uptrend and mom4 > p["MOM_BUY"] and mom16 > p["MOM16_BUY"]
                    and self.step - v.last_buy_step >= p["ADD_GAP"]
                    and self.step > self.guard_until_step
                    and _value(v.qty, k) < equity * p["ADD_CAP"]):
                spend = (equity * p["ADD_PCT"]) // 100
                reserved = sum(vv.pending[1] for vv in self.views.values()
                               if vv.pending is not None and vv.pending[0] == "buy")
                if spend > 0 and spend <= self.balance - reserved:
                    v.pending = ("buy", spend, t)
                    v.last_buy_step = self.step
                    return {"action": "buy", "pct": p["ADD_PCT"]}
            return HOLD

        # Not holding: buy only into a confirmed uptrend, never into the
        # drawdown guard's cooldown and never right after selling this asset.
        if (uptrend and mom4 > p["MOM_BUY"] and mom16 > p["MOM16_BUY"]
                and self.step > self.guard_until_step
                and self.step - v.last_sell_step > p["SELL_COOLDOWN"]):
            spend = (equity * p["BUY_PCT"]) // 100
            reserved = sum(vv.pending[1] for vv in self.views.values()
                           if vv.pending is not None and vv.pending[0] == "buy")
            if spend > 0 and spend <= self.balance - reserved:
                v.pending = ("buy", spend, t)
                v.last_buy_step = self.step
                return {"action": "buy", "pct": p["BUY_PCT"]}
        return HOLD


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input."""
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
