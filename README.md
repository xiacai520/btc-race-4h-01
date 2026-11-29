[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/c/btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/xiacai520/btc-race-4h-01/rank.svg)](https://make.fun/c/btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/xiacai520/btc-race-4h-01/reward.svg)](https://make.fun/c/btc-race-4h-20261129-1500)

# BTC scalp race bot

Entry for [BTC scalp race on 1-minute bars](https://make.fun/c/btc-race-4h-20261129-1500)
(make.fun competition `btc-race-4h-20261129-1500`): a Python 3.13, stdlib-only
bot trading cbBTC/USDC on 1-minute bars with $1,000 of paper money.

## Strategy

Two long-only behaviours, both trading in $100 chunks so a full $1,000
position is built and exited as many filled orders (the race needs at
least 20 trades in its 240 bars) while keeping per-trade price impact tiny.

1. **Core trend ride.** Enter when the 30-bar close return is at least
   +40 bps: buy $100 per bar (at most 10 chunks, $1,000 total) while the
   30-bar return stays at least +30 bps and within 15 bars of entry.
   Exit on a 30 bps trailing stop from the highest close since entry, or
   after 240 bars, selling one ~$120 chunk per bar.
2. **Filler scalp.** When flat and the market is moving (60-bar range of
   at least 30 bps) and the 5-bar return is at least +12 bps, buy $100
   and exit at +30 bps, −25 bps, or after 5 bars.

Why this shape: the dev window is extremely quiet (1-minute return
standard deviation ~5.7 bps, 30% of bars flat, only 10 of 1,440 bars with
a move larger than the ~26 bps round-trip cost), so only multi-hour
trend legs clear costs. The bot sits in cash through chop and rides the
rare trend legs; the filler adds small-size trades in volatile stretches.

All decisions use integer arithmetic on the harness's integer prices, so
two runs on the same bars give the same orders. No network, no wall
clock, no files, no randomness, no environment reads. Every order caps
slippage at 150 bps from the latest close.

## Dev-window results (local grade)

Local grade on the kit's frozen 24-hour dev window (1,440 bars),
via the kit's own grader (`grade-local --driver process`, two executions,
action log reproduced byte for byte):

- Net PnL: **+10.437897 USDC** (gate: > $0 — passes)
- Trades: **101** (dev-window guardrails met)
- Max drawdown: **0.7539%** (race bar: ≤ 25%)
- Fees paid: $4.245047 USDC; net PnL at 2x fees still +$6.19
- Win rate 30.0%, exposure 17.3%, Sharpe 0.0239 per bar
- One rejected order: the order decided on the final batch, rejected
  `after_end` by design (the harness rejects last-batch orders); it is
  not a protocol violation and costs nothing.

Caveats, stated plainly: the dev profit comes almost entirely from one
trend leg in the last 4 hours of the window (+$13.97 of it); the other
five 4-hour blocks are each slightly negative (−$0.18 to −$2.00) and
trade counts per 4-hour block were 19 / 4 / 2 / 6 / 11 / 60. So whether
the 4-hour race window clears the 20-trade bar depends on that window
being volatile — in a quiet race window this bot likely trades too
little to qualify, however positive its PnL. The dev gate passes with
margin; the race outcome is a volatility lottery.

## Files

- `main.py` — the bot (entrypoint, Python 3.13, stdlib only)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's Python SDK
  shim (`sdk/makefun_bars.py`)
- `LICENSE` — MIT

## Grade locally

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot <this-repo> --driver process
```
