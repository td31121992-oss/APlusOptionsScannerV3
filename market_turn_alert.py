"""Market turn alert and its shadow exit (read-only: sends a Telegram message, never touches a trade).

A "turn" is when the share of F&O stocks above yesterday's close moves 20 points off its low (red to green) or off its high (green to red) and stays there for
3 minutes. stop_alert.py calls run() every minute. The message lists open paper trades on the wrong side; nothing is closed.

Shadow exit dx_x_mktsw20 (registered 28 Dec 2026, counted from 29 Dec): close a LOSING option when 20 points of stocks have switched against it since entry.
Replay of 1,023 trades before that: +Rs 10,223 before costs, small and picked from 14 versions, so only forward results count.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "data" / "market_turn" / "state.json"
SWING, HOLD_MINUTES, MIN_STOCKS = 0.20, 3, 150
SHADOW_SINCE = "2026-12-29"


def turns(shares: Sequence[tuple[str, float]], swing: float = SWING, hold: int = HOLD_MINUTES) -> list[dict[str, Any]]:
    """shares = [(HH:MM, share of stocks up)] in time order. Alternating GREEN / RED turns."""
    found: list[dict[str, Any]] = []
    if not shares:
        return found
    low = high = shares[0][1]
    last, up, down = None, 0, 0
    for minute, share in shares:
        low, high = min(low, share), max(high, share)
        up = up + 1 if last != "GREEN" and share - low >= swing - 1e-9 else 0
        down = down + 1 if last != "RED" and high - share >= swing - 1e-9 else 0
        if up >= hold:
            found.append({"minute": minute, "to": "GREEN", "from_share": low, "share": share})
        elif down >= hold:
            found.append({"minute": minute, "to": "RED", "from_share": high, "share": share})
        else:
            continue
        last, low, high, up, down = found[-1]["to"], share, share, 0, 0
    return found


def message(turn: Mapping[str, Any], trades: Sequence[Mapping[str, Any]]) -> str:
    green = turn["to"] == "GREEN"
    wrong = "PE" if green else "CE"
    against = [f"{t.get('symbol')} {t.get('option_type')}" for t in trades if t.get("status") == "OPEN" and t.get("option_type") == wrong]
    return (f"{'🟢' if green else '🔴'} Market turning {'RED to GREEN' if green else 'GREEN to RED'} at {turn['minute']}: "
            f"stocks up went from {turn['from_share']:.0%} to {turn['share']:.0%}.\n"
            + (f"Open {wrong} paper trades on the wrong side ({len(against)}): {', '.join(against)}" if against else f"No open {wrong} paper trades.")
            + "\nAlert only - nothing was closed.")


def share_by_minute(day: str, root: Path = ROOT) -> dict[str, float]:
    path = root / "data" / "chart_history" / day / "market_watch_1m.csv"
    if not path.exists():
        return {}
    import pandas as pd

    rows = pd.read_csv(path, usecols=["minute", "symbol", "from_prev_close_pct"], encoding="utf-8-sig", on_bad_lines="skip")
    wide = rows.drop_duplicates(["minute", "symbol"], keep="last").pivot(index="minute", columns="symbol", values="from_prev_close_pct").sort_index().ffill()
    count = wide.notna().sum(axis=1)
    share = (wide > 0).sum(axis=1)[count >= MIN_STOCKS] / count[count >= MIN_STOCKS]
    return {str(minute): float(value) for minute, value in share.items()}


def switch_exit_pnl(trade: Mapping[str, Any], ticks: Sequence[tuple[float, float, float]] | None, shares: Mapping[str, float]) -> float | None:
    """Net Rs had the shadow exit been real; the real net when it would not have fired; None when it cannot be told or the trade is too old."""
    day = str(trade.get("entry_time") or "")[:10]
    try:
        entry, exit_price, qty, net = (float(trade[k]) for k in ("entry_price", "exit_price", "quantity", "net_pnl"))
    except (KeyError, TypeError, ValueError):
        return None
    if day < SHADOW_SINCE or not ticks or not shares:
        return None
    start, end = str(trade.get("entry_time"))[11:16], str(trade.get("exit_time"))[11:16]
    before = [m for m in shares if m <= start]
    if not before:
        return None
    base, side = shares[max(before)], 1 if trade.get("option_type") == "CE" else -1
    cost = float(trade.get("gross_pnl") or net) - net
    held = 0
    for minute in sorted(m for m in shares if start < m < end):
        held = held + 1 if (shares[minute] - base) * side <= -SWING + 1e-9 else 0
        if held < HOLD_MINUTES:
            continue
        second = int(minute[:2]) * 3600 + int(minute[3:]) * 60 + 59
        seen = [t for t in ticks if second - 180 <= t[0] <= second]
        if not seen:
            continue
        _, last, ask = seen[-1]
        price = min(last, 2 * last - ask) if ask > last else last       # about the bid
        if price < entry:
            return round((price - entry) * qty - cost, 2)
    return round(net, 2)


def run(now: datetime, send: Callable[[str], tuple[bool, str]], root: Path = ROOT) -> bool:
    """Send the newest turn once, and only while it is fresh. True when a message went out."""
    if now.weekday() >= 5 or not "09:20" <= now.strftime("%H:%M") <= "15:30":
        return False
    day = now.date().isoformat()
    shares = share_by_minute(day, root)
    found = turns(sorted((m, v) for m, v in shares.items() if m >= "09:20"))
    if not found:
        return False
    newest = found[-1]
    key = f"{day} {newest['minute']} {newest['to']}"
    state = root / "data" / "market_turn" / "state.json"
    if state.exists() and json.loads(state.read_text(encoding="utf-8")).get("sent") == key:
        return False
    age = (now.hour * 60 + now.minute) - (int(newest["minute"][:2]) * 60 + int(newest["minute"][3:]))
    if age > 5:
        return False
    from paper_trade_history_store import load_history

    ok, _why = send(message(newest, load_history(root / "data" / "reports")))
    if ok:
        state.parent.mkdir(parents=True, exist_ok=True)
        temporary = state.with_suffix(".tmp")
        temporary.write_text(json.dumps({"sent": key}), encoding="utf-8")
        os.replace(temporary, state)
    return ok
