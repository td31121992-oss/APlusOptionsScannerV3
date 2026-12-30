"""SuperTrend (10, 3) at entry, shadow record only: it blocks and changes no trade. Registered 30 Dec 2026, counted on trades from 31 Dec.

dx_st_against   True when the stock's 5-minute SuperTrend, on candles of the previous day and today completed before the entry, pointed against the trade
                (down for a call, up for a put). In the replay to 29 Dec: 108 trades against it lost Rs 1.38 lakh, about Rs 1,300 each.
Read from the footprint record written after the close, so a trade is marked that evening.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from ob_exit_shadow import day_candles, previous_day

ROOT = Path(__file__).resolve().parent
MIN_CANDLES = 20


def direction(candles: Sequence[Any], period: int = 10, mult: float = 3.0) -> int:
    """1 = SuperTrend up, -1 = down, on the last candle."""
    atr = upper = lower = None
    trend = 1
    for i, c in enumerate(candles):
        before = candles[i - 1].close if i else c.close
        span = max(c.high - c.low, abs(c.high - before), abs(c.low - before))
        atr = span if atr is None else (atr * (period - 1) + span) / period
        middle = (c.high + c.low) / 2
        high, low = middle + mult * atr, middle - mult * atr
        old_high, old_low = high if upper is None else upper, low if lower is None else lower
        upper = high if high < old_high or before > old_high else old_high
        lower = low if low > old_low or before < old_low else old_low
        if trend == -1 and c.close > old_high:
            trend = 1
        elif trend == 1 and c.close < old_low:
            trend = -1
    return trend


def _second(hm: str) -> int:
    return int(hm[:2]) * 3600 + int(hm[3:5]) * 60


def tags(trade: Mapping[str, Any], root: Path = ROOT) -> dict[str, bool | None]:
    stamp = str(trade.get("entry_time") or "")
    day, symbol, side = stamp[:10], str(trade.get("symbol") or ""), str(trade.get("option_type") or "").upper()[:1]
    today = day_candles(day, root).get(symbol) if len(stamp) >= 16 and side in ("C", "P") else None
    if not today:
        return {"dx_st_against": None}
    previous = previous_day(day, root)
    before = day_candles(previous, root).get(symbol, []) if previous else []
    done = before + [c for c in today if _second(c.hm) + 300 <= _second(stamp[11:16])]
    if len(done) < MIN_CANDLES:
        return {"dx_st_against": None}
    return {"dx_st_against": direction(done) != (1 if side == "C" else -1)}
