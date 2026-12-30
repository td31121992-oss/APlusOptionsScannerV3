"""Market rule, shadow record only: it blocks and changes no trade. Registered 30 Dec 2026, counted on trades from 31 Dec.

The market is the typical (median) F&O stock, % from its own open, on completed 5-minute candles. The rule takes a call only when the market is above 0 AND higher than 15 minutes
earlier, a put only when it is below 0 AND lower. In the replay to 29 Dec: 490 of 1,174 trades kept, -Rs 1.26 lakh against -Rs 5.48 lakh (still a loss).
Read from data/ticks/footprint/<day>.csv, written after the close, so a trade is marked that evening.
"""

from __future__ import annotations

import csv
from pathlib import Path
from statistics import median
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parent
SINCE = "2026-12-31"
MIN_STOCKS = 100
_CACHE: dict[tuple[str, str, float], dict[int, float]] = {}


def market(day: str, root: Path = ROOT) -> dict[int, float]:
    """candle minute -> the median stock's % from its open. {} when the day's file is missing or covers too few stocks."""
    path = root / "data" / "ticks" / "footprint" / f"{day}.csv"
    try:
        key = (str(root), day, path.stat().st_mtime)
    except OSError:
        return {}
    if key in _CACHE:
        return _CACHE[key]
    stocks: dict[str, dict[int, tuple[float, float]]] = {}
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                minute, opened, closed = int(row["minute"]), float(row["open"]), float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if 555 <= minute <= 925 and opened > 0:
                stocks.setdefault(row["symbol"], {})[minute] = (opened, closed)
    out: dict[int, float] = {}
    if len(stocks) > MIN_STOCKS:
        first = {s: c[min(c)][0] for s, c in stocks.items()}
        last: dict[str, float] = {}
        for minute in sorted({m for c in stocks.values() for m in c}):
            for symbol, candles in stocks.items():
                if minute in candles:
                    last[symbol] = (candles[minute][1] / first[symbol] - 1) * 100
            out[minute] = median(last.values())
    _CACHE[key] = out
    return out


def takes(option_type: str, entered: int, series: Mapping[int, float]) -> bool | None:
    """True = the rule would take a trade entered at minute `entered` of the day; None when it cannot be told."""
    done = [series[m] for m in sorted(series) if m + 5 <= entered]
    sign = {"CE": 1, "PE": -1}.get(option_type.upper())
    if not done or sign is None:
        return None
    before = done[-4] if len(done) >= 4 else 0.0
    return sign * done[-1] > 0 and sign * (done[-1] - before) > 0


def tags(trade: Mapping[str, Any], root: Path = ROOT) -> dict[str, bool | None]:
    stamp = str(trade.get("entry_time") or "")
    try:
        entered = int(stamp[11:13]) * 60 + int(stamp[14:16])
    except ValueError:
        return {"dx_market_rule": None}
    return {"dx_market_rule": takes(str(trade.get("option_type") or ""), entered, market(stamp[:10], root))}
