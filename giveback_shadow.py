"""Two shadows (records only; no entry, stop or exit is changed). Registered 28 Dec 2026, counted on trades from 29 Dec.

dx_e_trig3     buy only if the option's ask reaches 3% above the signal price within 15 minutes (bought at that ask), then the usual stop steps.
dx_x_lockhalf  the usual stop steps, plus: once the option has been up 20%, never give back more than half of the best gain.

Each value is the net Rs the trade would have made; 0.0 when the entry rule would not have bought; None without recorded option prices or before 29 Dec.
Replay of 1,143 earlier trades: wait-for-3% lost Rs 155,561 on 611 trades against Rs 433,033 on all; lock-half cost Rs 19,587 and left no +20% trade flat.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

SINCE = "2026-12-29"
TRIGGER_PCT, TRIGGER_MINUTES = 3.0, 15
LOCK_FROM_PCT, LOCK_SHARE = 20.0, 0.5
CLOSE_SECOND = 15 * 3600 + 30 * 60


def steps(peak: float) -> float | None:
    """The live stop steps as % of the price paid, for the best gain seen so far."""
    if peak >= 50:
        return 0.70 * peak if 0.70 * peak > 15 else 15.0
    return 8.0 if peak >= 35 else 0.0 if peak >= 20 else None


def lock_half(peak: float) -> float | None:
    floors = [value for value in (steps(peak), LOCK_SHARE * peak if peak >= LOCK_FROM_PCT else None) if value is not None]
    return max(floors) if floors else None


def exit_gain(prices: Sequence[tuple[float, float]], paid: float, initial: float, ladder) -> float:
    """% gain at the first tick at or under the stop, else at the close. prices = [(second of day, last price)]."""
    peak, stop, gain = 0.0, initial, 0.0
    for second, last in prices:
        gain = (last / paid - 1) * 100
        if gain <= stop or second >= CLOSE_SECOND:
            break
        peak = max(peak, gain)
        level = ladder(peak)
        if level is not None:
            stop = max(stop, level)
    return gain


def tags(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, since: str = SINCE) -> dict[str, float | None]:
    empty: dict[str, float | None] = {"dx_e_trig3": None, "dx_x_lockhalf": None}
    entry_time = str(trade.get("entry_time") or "")
    try:
        paid, qty, net = (float(trade[key]) for key in ("entry_price", "quantity", "net_pnl"))
        start = int(entry_time[11:13]) * 3600 + int(entry_time[14:16]) * 60 + float(entry_time[17:19])
    except (KeyError, TypeError, ValueError):
        return empty
    path = [t for t in (ticks or []) if start < t[0] <= CLOSE_SECOND + 60]
    if entry_time[:10] < since or paid <= 0 or not path:
        return empty
    try:
        stop = float(trade.get("option_stop") or 0)
    except (TypeError, ValueError):
        stop = 0.0
    initial = (stop / paid - 1) * 100 if 0 < stop < paid else -16.0
    cost = float(trade.get("gross_pnl") or net) - net

    def rupees(part: Sequence[tuple[float, float, float]], price: float, ladder) -> float:
        return round(exit_gain([(t[0], t[1]) for t in part], price, initial, ladder) / 100 * price * qty - cost, 2)

    bought = next((i for i, (second, last, ask) in enumerate(path)
                   if second <= start + TRIGGER_MINUTES * 60 and max(ask, last) >= paid * (1 + TRIGGER_PCT / 100)), None)
    if bought is None:
        waited: float | None = 0.0
    elif bought + 1 < len(path):
        waited = rupees(path[bought + 1:], max(path[bought][1], path[bought][2]), steps)
    else:
        waited = None
    return {"dx_e_trig3": waited, "dx_x_lockhalf": rupees(path, paid, lock_half)}
