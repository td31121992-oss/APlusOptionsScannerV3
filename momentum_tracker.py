"""Monthly momentum paper tracker (PAPER ONLY - records picks and their results, places no orders, touches no scanner file).

    .venv\\Scripts\\python momentum_tracker.py        # run on a trading evening, or before 09:15

Rule (registered 28 Dec 2026, from the 5-year test in that day's session): rank all F&O stocks by their return over the last 21 sessions, take the 10 strongest,
buy at the next session's open and sell at the close of the 20th session after the signal. A new group of 10 starts every 5 sessions, so groups overlap.
Each group is compared with the average F&O stock over the same days; 0.30% is taken off the picks for costs (cash shares, not options).
The 5-year figures were flattered by today's F&O list; only the results recorded here, going forward, count.

Pass mark (set before the first group): after 16 closed groups (about 5 months) the average edge over the average stock must still be above zero with the
2 best groups removed.

Files: data/momentum_tracker/cohorts.json (the ledger) and data/momentum_tracker/latest.md (the report).
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from trading_calendar import is_trading_day

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "data" / "momentum_tracker"
LEDGER = FOLDER / "cohorts.json"
REPORT = FOLDER / "latest.md"
LOOKBACK, TOP, HOLD, EVERY = 21, 10, 20, 5
COST_PCT = 0.30
SPLIT_JUMP = 0.18                 # an overnight move this large is a split / bonus or unusable data
PASS_GROUPS = 16

Data = dict[str, dict[str, tuple[float, float]]]      # symbol -> {day: (open, close)}


def session_days(data: Data) -> list[str]:
    """Days on which at least half of the stocks have a candle."""
    count: dict[str, int] = {}
    for rows in data.values():
        for day in rows:
            count[day] = count.get(day, 0) + 1
    return sorted(d for d, n in count.items() if n * 2 >= len(data))


def entry_not_yet_open(signal_day: str, now: datetime) -> bool:
    """True from the signal day's close until the next session opens: only then is a new group a genuine forward record."""
    day = date.fromisoformat(signal_day)
    if now.date() == day:
        return (now.hour, now.minute) >= (15, 35)
    between = day + timedelta(days=1)
    while between < now.date():
        if is_trading_day(between)[0]:
            return False
        between += timedelta(days=1)
    return now.date() > day and (not is_trading_day(now.date())[0] or (now.hour, now.minute) < (9, 15))


def _new_group(data: Data, days: list[str]) -> dict[str, Any] | None:
    signal, past = days[-1], days[-1 - LOOKBACK]
    momentum = {s: r[signal][1] / r[past][1] - 1 for s, r in data.items() if signal in r and past in r and r[past][1] > 0}
    if len(momentum) < TOP:
        return None
    picks = sorted(momentum, key=lambda s: (-momentum[s], s))[:TOP]
    return {"signal_date": signal, "picks": picks, "universe": sorted(momentum), "entry_date": None, "status": "WAITING"}


def _mark(group: dict[str, Any], data: Data, days: list[str]) -> None:
    later = [d for d in days if d > group["signal_date"]][:HOLD]
    if not later:
        return
    entry, last = later[0], later[-1]
    returns: dict[str, float] = {}
    excluded: list[str] = []
    for symbol in group["universe"]:
        rows = data.get(symbol) or {}
        if entry not in rows or last not in rows or rows[entry][0] <= 0:
            continue
        path = [group["signal_date"]] + later
        closes = [rows[d] for d in path if d in rows]
        if any(abs(o / prev[1] - 1) > SPLIT_JUMP for prev, (o, _c) in zip(closes, closes[1:]) if prev[1] > 0):
            excluded.append(symbol)
            continue
        returns[symbol] = (rows[last][1] / rows[entry][0] - 1) * 100
    held = {s: returns[s] for s in group["picks"] if s in returns}
    if not held:
        return
    group.update(entry_date=entry, last_date=last, sessions_held=len(later), status="CLOSED" if len(later) >= HOLD else "OPEN",
                 excluded=[s for s in group["picks"] if s in excluded], pick_returns={s: round(v, 2) for s, v in held.items()},
                 picks_pct=sum(held.values()) / len(held) - COST_PCT, average_pct=sum(returns.values()) / len(returns))
    group["edge_pct"] = group["picks_pct"] - group["average_pct"]


def update(ledger: list[dict[str, Any]], data: Data, now: datetime) -> list[dict[str, Any]]:
    """Mark every group that is not closed yet, and start a new one when five sessions have passed."""
    days = session_days(data)
    groups = [dict(g) for g in ledger]
    if len(days) <= LOOKBACK:
        return groups
    for group in groups:
        if group["status"] != "CLOSED":
            _mark(group, data, days)
    due = not groups or sum(d > groups[-1]["signal_date"] for d in days) >= EVERY
    if due and entry_not_yet_open(days[-1], now):
        group = _new_group(data, days)
        if group:
            groups.append(group)
    return groups


def report(groups: list[dict[str, Any]], now: datetime) -> str:
    lines = [f"# Monthly momentum paper tracker ({now:%d %b %Y %H:%M})", "",
             "Paper only. Top 10 one-month gainers, bought next open, held 20 sessions, 0.30% cost, compared with the average F&O stock.", "",
             "| Signal day | State | Days | Picks | Average stock | Edge | Stocks |", "|---|---|---|---|---|---|---|"]
    for g in reversed(groups):
        if g.get("edge_pct") is None:
            lines.append(f"| {g['signal_date']} | {g['status']} | 0 | - | - | - | {', '.join(g['picks'])} |")
        else:
            names = ", ".join(f"{s} {g['pick_returns'][s]:+.1f}" if s in g["pick_returns"] else f"{s} (no data)" for s in g["picks"])
            lines.append(f"| {g['signal_date']} | {g['status']} | {g['sessions_held']} | {g['picks_pct']:+.2f}% | {g['average_pct']:+.2f}% | {g['edge_pct']:+.2f}% | {names} |")
    edges = sorted(g["edge_pct"] for g in groups if g["status"] == "CLOSED" and g.get("edge_pct") is not None)
    lines += ["", f"Closed groups: {len(edges)} of the {PASS_GROUPS} needed to judge."]
    if edges:
        lines.append(f"Average edge {sum(edges) / len(edges):+.2f}%; without the 2 best {sum(edges[:-2]) / max(1, len(edges) - 2):+.2f}%.")
    return "\n".join(lines) + "\n"


def fetch(now: datetime) -> Data:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from core.upstox_client import UpstoxClient, priority_scope
    from daily_indicators import completed_day
    from order_book_recorder import _universe

    universe = _universe()
    client, data = UpstoxClient(), {}
    with priority_scope("low"):                                     # the scanner and the open-position monitor keep their request share
        for symbol, security_id in universe.items():
            candles = None
            for attempt in range(3):
                try:
                    candles = client.get_daily_candles(security_id=security_id, segment="NSE_EQ", from_date=now.date() - timedelta(days=90), to_date=now.date())
                    break
                except Exception:                                   # noqa: BLE001 - one stock failing must not stop the run
                    time.sleep(2.0 * (attempt + 1))
            if not candles:
                continue
            rows = {}
            for stamp, o, c in zip(candles["timestamp"], candles["open"], candles["close"]):
                day = datetime.fromtimestamp(stamp).date()
                if completed_day(day, now) and o > 0 and c > 0:
                    rows[day.isoformat()] = (o, c)
            data[symbol] = rows
    if len(data) < 0.8 * max(1, len(universe)):
        raise RuntimeError(f"daily candles for only {len(data)} of {len(universe)} stocks; nothing recorded")
    return data


def main() -> int:
    now = datetime.now()
    groups = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else []
    groups = update(groups, fetch(now), now)
    FOLDER.mkdir(parents=True, exist_ok=True)
    temporary = LEDGER.with_suffix(".tmp")
    temporary.write_text(json.dumps(groups, indent=1), encoding="utf-8")
    os.replace(temporary, LEDGER)
    REPORT.write_text(report(groups, now), encoding="utf-8")
    print(report(groups, now))
    if not groups:
        print("No group recorded yet: a new one starts only after a session's close and before the next open.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
