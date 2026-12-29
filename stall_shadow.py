"""Two shadows (records only; no entry, stop or exit is changed). Registered 29 Dec 2026, counted on trades from 30 Dec.

dx_x_stall60       the usual stop steps, plus: once the option has been up 20%, sell when 60 minutes pass with no new high. Value = net Rs the trade would have made.
dx_e_putfall_block a PUT bought after the stock had already fallen 0.4% or more in the previous 15 minutes (True = would have been blocked).

Replay to 28 Dec: the 60-minute exit -Rs 4.01 lakh against -Rs 4.46 lakh (1,111 trades; picked from 14 variants). Puts after a fall averaged -Rs 1,056 (380 trades)
against -Rs 280 for all other trades, but on 29 Dec, outside that test, they were the profitable group.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from giveback_shadow import CLOSE_SECOND, steps

SINCE = "2026-12-30"
STALL_FROM_PCT, STALL_MINUTES = 20.0, 60
FALL_PCT = -0.4
LATE_ENOUGH = 15 * 3600 + 15 * 60          # an option record that stops before this cannot say where a trade that never exited ended


def put_after_fall(trade: Mapping[str, Any], since: str = SINCE) -> bool | None:
    if str(trade.get("entry_time") or "")[:10] < since:
        return None
    try:
        move = float(trade.get("recent_move_15m_percent"))
    except (TypeError, ValueError):
        return None
    return str(trade.get("option_type") or "").upper().startswith("P") and move <= FALL_PCT


def stall_pnl(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, since: str = SINCE) -> float | None:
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
    peak, peak_at, gain = 0.0, start, 0.0
    for second, last, _ask in path:
        gain = (last / paid - 1) * 100
        if gain <= level or second >= CLOSE_SECOND:
            break
        if gain > peak:
            peak, peak_at = gain, second
        if peak >= STALL_FROM_PCT and second - peak_at >= STALL_MINUTES * 60:
            break
        step = steps(peak)
        if step is not None:
            level = max(level, step)
    else:
        if path[-1][0] < LATE_ENOUGH:
            return None
    return round(gain / 100 * paid * qty - (float(trade.get("gross_pnl") or net) - net), 2)


def tags(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, since: str = SINCE) -> dict[str, Any]:
    return {"dx_x_stall60": stall_pnl(trade, ticks, since), "dx_e_putfall_block": put_after_fall(trade, since)}
