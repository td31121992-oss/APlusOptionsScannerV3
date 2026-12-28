"""VWAP hold-and-trail exit, SHADOW ONLY: it records what the trade would have made; no entry, stop or exit is changed. Registered 29 Dec 2026, counted on trades from that day.

dx_x_vwap  A call is held while the stock's completed 5-minute candles close above VWAP, a put while they close below it (the VWAP line is the trailing stop).
           Sold at the first candle that closes on the other side, at the trade's initial option stop, or at 15:30. The profit steps of the live ladder are not applied.

Value = net Rs the trade would have made; None before 29 Dec or when the option or VWAP record does not cover the trade.
Replay of 1,043 earlier trades: VWAP exit -Rs 2,57,168 against -Rs 3,25,959 on the ladder, but on 28 Dec alone -Rs 33,651 against -Rs 18,427.
VWAP = the exchange's average price, from the order-book recorder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from trend_day import bars_from_book

SINCE = "2026-12-29"
CLOSE_SECOND = 15 * 3600 + 30 * 60
LATE_ENOUGH = 15 * 3600 + 15 * 60          # an option record that stops before this cannot say where a trade that never exited ended
_BOOKS: dict[str, tuple[float, dict[str, list[dict[str, float]]]]] = {}


def day_bars(day: str, root: Path) -> dict[str, list[dict[str, float]]]:
    path = root / "data" / "order_book" / f"{day}.csv"
    try:
        changed = path.stat().st_mtime
    except OSError:
        return {}
    if _BOOKS.get(str(path), (None,))[0] != changed:
        _BOOKS[str(path)] = (changed, bars_from_book(path, 930))
    return _BOOKS[str(path)][1]


def tags(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, root: Path, since: str = SINCE) -> dict[str, float | None]:
    empty: dict[str, float | None] = {"dx_x_vwap": None}
    entry_time = str(trade.get("entry_time") or "")
    side = str(trade.get("option_type") or "").upper()[:1]
    try:
        paid, qty, net = (float(trade[key]) for key in ("entry_price", "quantity", "net_pnl"))
        start = int(entry_time[11:13]) * 3600 + int(entry_time[14:16]) * 60 + float(entry_time[17:19])
    except (KeyError, TypeError, ValueError):
        return empty
    if entry_time[:10] < since or paid <= 0 or side not in ("C", "P"):
        return empty
    path = [t for t in (ticks or []) if start < t[0] <= CLOSE_SECOND + 60]
    bars = day_bars(entry_time[:10], root).get(str(trade.get("symbol") or ""))
    if not path or not bars:
        return empty
    try:
        stop = float(trade.get("option_stop") or 0)
    except (TypeError, ValueError):
        stop = 0.0
    initial = (stop / paid - 1) * 100 if 0 < stop < paid else -16.0
    cost = float(trade.get("gross_pnl") or net) - net
    sign = 1 if side == "C" else -1
    crossed = next(((b["m"] + 5) * 60 for b in bars if (b["m"] + 5) * 60 > start and sign * (b["c"] - b["vwap"]) < 0), None)
    for second, last, _ask in path:
        gain = (last / paid - 1) * 100
        if gain <= initial or (crossed is not None and second >= crossed) or second >= CLOSE_SECOND:
            break
    else:
        if path[-1][0] < LATE_ENOUGH:
            return empty
    return {"dx_x_vwap": round(gain / 100 * paid * qty - cost, 2)}
