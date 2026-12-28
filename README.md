# Steady Forex Bot

Live paper-trading forex bot for predicted.gg (make.fun bounty
`predicted-forex-week-01`). Trend-following (EMA20/50) with RSI
overbought/oversold guardrails and flat-regime mean reversion.
Small fixed notional ($8k of $100k paper equity), max 3 positions,
0.6% stop-loss, 1.2% take-profit, 72h max hold. Hourly Kraken quotes.

- `main.py` — grader entrypoint, copies `PREDICTED.json` to `/output`.
- `live_bot.py` — live runner; `--live` places paper orders tagged
  `mf1.<commit8>.<n>`; dry-run by default. Key from `CT_API_KEY` env.
- `strategy.py` — signals and risk rules. `test_strategy.py` — tests.

MIT licensed. Paper trading only; no real money.
