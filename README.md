# makefun-btc-ledger

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/nofrizal05/makefun-btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/nofrizal05/makefun-btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A slow trend-following trading bot for make.fun's "BTC Ledger: Trade 14 Assets, Keep the Most BTC" bounty, $50 in USDC. It trades ETH, SOL and RAY against BTC on 15-minute candles, buying confirmed uptrends (EMA 12/48 crossover + 1h/4h momentum) at 33% of holdings per asset, and exits on a 5% trailing stop or an 8% portfolio drawdown guard. See [STRATEGY.md](STRATEGY.md) for the full reasoning and practice-window results (score 1.0578 BTC vs 1.0000 for holding).

## Run it

```sh
python3 main.py < candles.jsonl
```

The bot reads one JSON candle per line on stdin (`{"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}`, prices as decimal integer strings in pBTC) and writes exactly one decision per line on stdout (`{"action":"hold"}` or `{"action":"buy"|"sell","pct":N}`), then exits at end of input. Standard library only, Python 3.13, deterministic, no network.

---

<sub>Entered on [make.fun](https://make.fun/?ref=31w76kz9&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
