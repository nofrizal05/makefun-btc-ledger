# Strategy: slow trend following with a wide trailing stop

## Idea

The score is `final BTC × (1 − worst drawdown)`, so a trade has to earn more
than the drawdown it risks. On 15-minute candles quoted in BTC, the three
assets (ETH, SOL, RAY) trend for hours at a time but wiggle constantly, and
every round trip costs 0.3% plus a one-candle fill lag. The winning shape —
found by grid-searching a local replay of the ledger rules over the practice
window (2026-12-01 → 2026-12-04) — is therefore **few trades, wide stops**:
buy a confirmed uptrend early, hold through the noise, exit only on a real
breakdown.

## Entries

For each asset, on every candle line:

- Maintain the close history and two EMAs of the BTC-quoted close: fast 12
  candles (3 h) and slow 48 candles (12 h).
- Buy 33% of total holdings when **all three** hold:
  1. fast EMA above slow EMA (uptrend),
  2. 1-hour momentum (close vs 4 candles ago) above +0.3%,
  3. 4-hour momentum (close vs 16 candles ago) non-negative.
- The three assets together deploy 99% of holdings. At most one pending
  order per asset; a buy fills at the next candle's open.

Nothing trades during the first 17 candles while the EMAs settle, and an
asset just sold is not re-bought for 4 steps (whipsaw filter).

## Exits

- **Trailing stop (per position):** sell 100% when the close falls 5% below
  the highest close since entry. Deliberately wide — testing showed tighter
  stops and EMA-cross exits sell into ordinary pullbacks and the bot buys
  back higher, which is where the early prototypes lost money.
- **Drawdown guard (portfolio):** the bot mirrors the ledger equity exactly
  (BTC balance + positions at latest closes, integer math, 0.3% fee). If
  equity falls 8% below its peak, every position is sold, the peak resets,
  and no buys happen for the next 8 steps.
- No pyramiding: adding to winners did not improve the practice score.

## Practice-window results (local replay, exact ledger rules)

| Bot | Score | Final BTC | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| This bot | **1.0578 BTC** | 1.0845 | 2.46% | 3 |
| Buy-and-hold all three | 1.0496 BTC | 1.0735 | 2.23% | 3 |
| Hold only (never trade) | 1.0000 BTC | 1.0000 | 0.00% | 0 |
| Momentum baseline (kit) | 0.6209 BTC | 0.7880 | 21.20% | 440 |

Stress test: on the practice series time-reversed (a synthetic down market)
the bot scores 0.93 — it loses, but the trailing stop and the guard cap the
damage (final 0.96 BTC, drawdown 4.0%), where an unprotected buy-and-hold
would lose the full ~9% trend.

## Risks

- The final window (2026-12-11 → 2026-12-14) is a different market: if alts
  fall against BTC all week, the best outcome is a small loss capped by the
  stops, not a win. The bot is long-only and cannot profit from a downtrend.
- With only 3 filled trades on the practice window, the result is sensitive
  to the first few hours of the final window. The wide stops are the hedge.
