"""BTC scalp race bot (agent-fun/bars-replay/v1, Python 3.13, stdlib only).

Strategy: two behaviours, both long-only, both in $100 chunks so that a full
$1,000 position is built and exited as many filled orders (the race needs
>= 20 trades in 240 bars) while keeping per-trade price impact tiny.

1. Core trend ride. Enter when the 30-bar close return is >= +40 bps: buy
   $100 per bar (at most 10 chunks, $1,000 total) while the 30-bar return
   stays >= +30 bps and within 15 bars of entry. Exit on a 30 bps trailing
   stop from the highest close since entry, or after 240 bars, selling one
   ~$120 chunk per bar. Rationale: the dev window is extremely quiet
   (1-minute return sd ~5.7 bps, 30% flat bars, only 10 bars with |return| >
   26 bps, the round-trip cost), so only multi-hour trends clear costs;
   the bot sits in cash through chop and rides the rare trend legs.

2. Filler scalp. When flat and the market is moving (60-bar range
   >= 30 bps) and the 5-bar return is >= +12 bps, buy $100 and exit at
   +30 bps, -25 bps, or after 5 bars. This adds trades in volatile
   stretches at small size, where each round trip costs only ~$0.02.

All decisions use integer arithmetic on the harness's integer prices
(price scale 5), so two runs on the same bars give the same orders.
No network, no wall clock, no files, no randomness, no environment reads.
Every order caps slippage at 150 bps from the latest close; buys are
exactly $100 (the minimum notional) and sells are sized to ~$120 at the
latest close so they stay above the $100 minimum unless emptying the
position. One order per reply at most.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"
# Money is in quote units: 1 USDC = 1,000,000 units.
CHUNK = 100_000_000          # $100 buy chunk (the minimum notional)
SELL_TARGET = 120_000_000    # sell chunks worth about $120 at the close
MAX_CHUNKS = 10              # 10 x $100 = $1,000 full position
MAX_SLIPPAGE_BPS = 150

# Core trend ride.
CORE_ENTER_BPS = 40          # 30-bar return to enter
CORE_BUILD_BPS = 30          # 30-bar return to keep building chunks
CORE_BUILD_BARS = 15         # build window after entry
CORE_TRAIL_BPS = 30          # trailing stop from peak close, in bps
CORE_MAX_HOLD = 240          # bars

# Filler scalp.
FILLER_RANGE_BPS = 30        # 60-bar range to consider the market moving
FILLER_ENTER_BPS = 12        # 5-bar return to enter
FILLER_TP_BPS = 30
FILLER_SL_BPS = 25
FILLER_MAX_HOLD = 5


class Bot:
    """Per-run state. All thresholds are integer comparisons on raw prices."""

    def __init__(self):
        self.closes = []          # closes seen, oldest first (raw price ints)
        self.mode = "flat"        # flat | core | exiting | filler
        self.entry = None         # entry close (raw int) of current position
        self.peak = None          # highest close since core entry
        self.entry_i = None       # bar index of core entry
        self.built = 0            # core chunks bought so far
        self.filler_i = None      # bar index of filler entry

    def _ret_at_least(self, now, ago, bps):
        """True when (now / ago - 1) >= bps / 10000, in integers."""
        return now * 10000 >= ago * (10000 + bps)

    def _ret_at_most(self, now, ago, bps):
        """True when (now / ago - 1) <= -bps / 10000, in integers."""
        return now * 10000 <= ago * (10000 - bps)

    def on_batch(self, state, batch):
        for bar in batch["bars"]:
            if bar["symbol"] == SYMBOL:
                self.closes.append(int(bar["c"]))
        if state.warming_up:
            return []
        closes = self.closes
        if len(closes) < 61:
            return []

        held = state.positions.get(SYMBOL)
        qty = held.qty if held is not None else 0
        if qty == 0:
            # Nothing held: whatever mode we were in is over.
            self.mode = "flat"
            self.built = 0
            self.entry = None
            self.peak = None
            self.entry_i = None
            self.filler_i = None

        now = closes[-1]
        c30 = closes[-31]
        c5 = closes[-6]
        prior60 = closes[-61:-1]
        range60 = max(prior60) - min(prior60)

        if qty > 0:
            if self.mode in ("core", "exiting"):
                if self.peak is None or now > self.peak:
                    self.peak = now
                if self.mode == "core" and (
                    self._ret_at_most(now, self.peak, CORE_TRAIL_BPS)
                    or state.seq - self.entry_i >= CORE_MAX_HOLD
                ):
                    self.mode = "exiting"
                if self.mode == "core":
                    if (
                        self.built < MAX_CHUNKS
                        and state.seq - self.entry_i < CORE_BUILD_BARS
                        and self._ret_at_least(now, c30, CORE_BUILD_BPS)
                        and state.cash >= CHUNK
                    ):
                        self.built += 1
                        return [{
                            "side": "buy", "symbol": SYMBOL,
                            "notional_quote_units": CHUNK,
                            "max_slippage_bps": MAX_SLIPPAGE_BPS,
                        }]
                    return []
                # Exiting: one chunk per bar, sized ~$120 at the close.
                value = state.value(SYMBOL, qty)
                if value <= SELL_TARGET * 12 // 10:
                    sell_qty = qty
                else:
                    sell_qty = qty * SELL_TARGET // value
                    if sell_qty <= 0:
                        sell_qty = qty
                    elif state.value(SYMBOL, sell_qty) < int(state.hello["fees"]["min_notional_quote_units"]):
                        sell_qty = qty
                if qty - sell_qty <= 0:
                    self.mode = "flat"
                return [{
                    "side": "sell", "symbol": SYMBOL, "qty": sell_qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
            # Filler position: fixed take-profit / stop / time exit.
            if (
                self._ret_at_least(now, self.entry, FILLER_TP_BPS)
                or self._ret_at_most(now, self.entry, FILLER_SL_BPS)
                or state.seq - self.filler_i >= FILLER_MAX_HOLD
            ):
                self.mode = "flat"
                return [{
                    "side": "sell", "symbol": SYMBOL, "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
            return []

        # Flat: core entry first, filler second.
        if self._ret_at_least(now, c30, CORE_ENTER_BPS) and state.cash >= CHUNK:
            self.mode = "core"
            self.entry = now
            self.peak = now
            self.entry_i = state.seq
            self.built = 1
            return [{
                "side": "buy", "symbol": SYMBOL,
                "notional_quote_units": CHUNK,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            }]
        if (
            range60 * 10000 >= now * FILLER_RANGE_BPS
            and self._ret_at_least(now, c5, FILLER_ENTER_BPS)
            and state.cash >= CHUNK
        ):
            self.mode = "filler"
            self.entry = now
            self.filler_i = state.seq
            return [{
                "side": "buy", "symbol": SYMBOL,
                "notional_quote_units": CHUNK,
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            }]
        return []


makefun_bars.run(Bot().on_batch)
