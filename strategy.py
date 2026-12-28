"""Steady forex strategy: trend-following with mean-reversion guardrails.

Goal: positive risk-adjusted return (MPPM gamma=10), not maximum PnL.
Small fixed notional per trade, hard stop, take-profit, max concurrent
positions, no martingale, no leverage beyond account defaults.
"""
from dataclasses import dataclass

PAIRS = [
    ("EUR-USD.MASSIVE_FX", "EURUSD"),
    ("GBP-USD.MASSIVE_FX", "GBPUSD"),
    ("USD-JPY.MASSIVE_FX", "USDJPY"),
    ("AUD-USD.MASSIVE_FX", "AUDUSD"),
    ("USD-CAD.MASSIVE_FX", "USDCAD"),
    ("USD-CHF.MASSIVE_FX", "USDCHF"),
]
NOTIONAL_USD = 8000.0
MAX_POSITIONS = 3
STOP_PCT = 0.006
TAKE_PCT = 0.012
MAX_HOLD_HOURS = 72

def ema(values, period):
    if not values:
        return None
    k = 2.0 / (period + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out

def rsi(values, period=14):
    if len(values) <= period:
        return 50.0
    gains = losses = 0.0
    for i in range(-period, 0):
        d = values[i] - values[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    rs = (gains / period) / (losses / period)
    return 100.0 - 100.0 / (1.0 + rs)

@dataclass
class Signal:
    symbol: str
    side: str
    strength: float
    reason: str

def signal(symbol, closes):
    if len(closes) < 55:
        return Signal(symbol, "flat", 0.0, "insufficient history")
    fast, slow = ema(closes[-60:], 20), ema(closes[-60:], 50)
    r = rsi(closes)
    price = closes[-1]
    trend = (fast - slow) / slow
    if trend > 0.0008 and price > fast and r < 68:
        return Signal(symbol, "buy", min(1.0, trend / 0.004), f"uptrend rsi={r:.0f}")
    if trend < -0.0008 and price < fast and r > 32:
        return Signal(symbol, "sell", min(1.0, -trend / 0.004), f"downtrend rsi={r:.0f}")
    if abs(trend) <= 0.0008 and r <= 28:
        return Signal(symbol, "buy", 0.4, f"oversold rsi={r:.0f}")
    if abs(trend) <= 0.0008 and r >= 72:
        return Signal(symbol, "sell", 0.4, f"overbought rsi={r:.0f}")
    return Signal(symbol, "flat", 0.0, f"no edge trend={trend:.5f} rsi={r:.0f}")

def exit_reason(entry_price, price, side, held_hours):
    if entry_price <= 0:
        return None
    move = (price - entry_price) / entry_price
    if side == "sell":
        move = -move
    if move <= -STOP_PCT:
        return "stop_loss"
    if move >= TAKE_PCT:
        return "take_profit"
    if held_hours >= MAX_HOLD_HOURS:
        return "max_hold"
    return None

def qty_for(symbol, price, notional=NOTIONAL_USD):
    if price <= 0:
        return "0"
    q = notional / price if not symbol.startswith("USD-") else notional
    return str(max(1, int(round(q))))
