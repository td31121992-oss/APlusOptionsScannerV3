"""Shadow exit (a record only; no entry, stop or exit is changed). Registered 29 Dec 2026, counted on trades from 30 Dec.

dx_x_reversal20   the usual stop steps, plus: at the first 5-minute footprint candle after entry that turns against the trade (net buying for a put, net selling
                  for a call) and closes beyond the previous 3 candles, sell if the option has by then been up 20%. Only that first reversal counts, as tested.
                  Value = net Rs the trade would have made.

Replay to 29 Dec (1,134 trades with footprint data): -Rs 3.78 lakh against -Rs 4.54 lakh; better in both halves; helped 96, hurt 35. Picked from 3 versions.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Mapping, Sequence

from giveback_shadow import CLOSE_SECOND, steps

ROOT = Path(__file__).resolve().parent
SINCE = "2026-12-30"
FROM_PCT, LOOKBACK = 20.0, 3
LATE_ENOUGH = 15 * 3600 + 15 * 60
_DAYS: dict[tuple[str, str], dict[str, list[tuple[str, float, float, float, float]]]] = {}


def day_bars(day: str, root: Path = ROOT) -> dict[str, list[tuple[str, float, float, float, float]]]:
    """symbol -> [(HH:MM, high, low, close, delta)] in time order, from the footprint record."""
    key = (str(root), day)
    if key not in _DAYS:
        out: dict[str, list[tuple[str, float, float, float, float]]] = {}
        try:
            with (root / "data" / "ticks" / "footprint" / f"{day}.csv").open(encoding="utf-8") as handle:
                for r in csv.DictReader(handle):
                    try:
                        text = str(r["time"])
                        hm = text[-8:-3] if len(text) > 5 else text
                        if "09:15" <= hm <= "15:25":
                            out.setdefault(r["symbol"], []).append((hm, float(r["high"]), float(r["low"]), float(r["close"]), float(r["delta"])))
                    except (KeyError, TypeError, ValueError):
                        continue
        except OSError:
            return {}                       # not cached: the day's file may still appear
        for bars in out.values():
            bars.sort()
        _DAYS[key] = out
    return _DAYS[key]


def reversal_end(entry_hm: str, call: bool, bars: Sequence[tuple[str, float, float, float, float]]) -> int | None:
    """The second of the day at which the first reversal candle against the trade is complete."""
    side = 1 if call else -1
    for i in range(LOOKBACK, len(bars)):
        hm, _h, _l, close, delta = bars[i]
        if hm < entry_hm:
            continue
        before = bars[i - LOOKBACK:i]
        broke = close < min(b[2] for b in before) if call else close > max(b[1] for b in before)
        if broke and -side * delta > 0:
            return int(hm[:2]) * 3600 + int(hm[3:]) * 60 + 300
    return None


def exit_pnl(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, cut: int | None, since: str, from_pct: float | None = None) -> float | None:
    """Net Rs under the usual stop steps, plus selling at second `cut` (only if up from_pct by then, when given). None when the record cannot say."""
    entry_time = str(trade.get("entry_time") or "")
    try:
        paid, qty, net = (float(trade[key]) for key in ("entry_price", "quantity", "net_pnl"))
        start = int(entry_time[11:13]) * 3600 + int(entry_time[14:16]) * 60 + float(entry_time[17:19])
    except (KeyError, TypeError, ValueError):
        return None
    path = [t for t in (ticks or []) if start < t[0] <= CLOSE_SECOND + 60]
    if entry_time[:10] < since or paid <= 0 or not path:
        return None
    try:
        stop = float(trade.get("option_stop") or 0)
    except (TypeError, ValueError):
        stop = 0.0
    level = (stop / paid - 1) * 100 if 0 < stop < paid else -16.0
    if cut is not None and from_pct is not None and max([(last / paid - 1) * 100 for second, last, _ in path if second <= cut] or [0.0]) < from_pct:
        cut = None
    peak, gain = 0.0, 0.0
    for second, last, _ask in path:
        gain = (last / paid - 1) * 100
        if gain <= level or second >= CLOSE_SECOND:
            break
        peak = max(peak, gain)
        if cut and second >= cut and start < cut:
            break
        step = steps(peak)
        if step is not None:
            level = max(level, step)
    else:
        if path[-1][0] < LATE_ENOUGH:
            return None
    return round(gain / 100 * paid * qty - (float(trade.get("gross_pnl") or net) - net), 2)


def reversal_pnl(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, bars: Sequence[tuple[str, float, float, float, float]] | None,
                 since: str = SINCE) -> float | None:
    if not bars:
        return None
    cut = reversal_end(str(trade.get("entry_time") or "")[11:16], str(trade.get("option_type") or "").upper().startswith("C"), bars)
    return exit_pnl(trade, ticks, cut, since, FROM_PCT)


def tags(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, root: Path = ROOT, since: str = SINCE) -> dict[str, Any]:
    day = str(trade.get("entry_time") or "")[:10]
    bars = day_bars(day, root).get(str(trade.get("symbol") or "")) if day >= since else None
    return {"dx_x_reversal20": reversal_pnl(trade, ticks, bars, since)}
