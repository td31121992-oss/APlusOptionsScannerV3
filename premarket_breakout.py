"""Pre-market breakout watchlist (PAPER ONLY - lists stocks and records what happened; places no orders, touches no scanner file).

    .venv\\Scripts\\python premarket_breakout.py              # once a day before 09:15: scores earlier lists, then records today's
    .venv\\Scripts\\python premarket_breakout.py --history    # the same rule replayed on the stored 5-year candles

Rule (registered 28 Dec 2026, not tuned): from completed days only. UP list = F&O stocks closing within 3% under their 20-session high; DOWN list = within 3%
over their 20-session low. Rank each by the average of three ranks: nearer to the level, quieter lately (5-day range / 20-day range), busier lately (5-day
volume / 20-day volume). Take the 10 best of each. The comparison list is the 10 simply nearest to the level.

Result of the next session, per stock: did it BREAK the level, did it CLOSE beyond it, and the paper trade: enter at the level when touched (at the open if it
opens beyond), leave at the close, 0.25% cost.

Pass mark (set before the first list): after 40 scored days the average trade must be above zero with the 2 best days removed, AND the list must close beyond
the level more often than the nearest-only list.

Files: data/premarket_breakout/ledger.json and latest.md.
"""

from __future__ import annotations

import gzip
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "data" / "premarket_breakout"
LEDGER, REPORT = FOLDER / "ledger.json", FOLDER / "latest.md"
WINDOW, NEAR_PCT, TOP, COST_PCT = 20, 3.0, 10, 0.25
SPLIT_JUMP = 0.18
PASS_DAYS = 40
FIELDS = ("open", "high", "low", "close", "volume")

Frames = dict[str, pd.DataFrame]          # field -> day (str) x symbol


def measures(frames: Frames) -> dict[str, pd.DataFrame]:
    """Everything known at each day's close."""
    high, low, close, volume = (frames[k] for k in ("high", "low", "close", "volume"))
    day_range = (high - low) / close
    return {"UP": high.rolling(WINDOW).max(), "DOWN": low.rolling(WINDOW).min(),
            "quiet": day_range.rolling(5).mean() / day_range.rolling(WINDOW).mean(),
            "busy": volume.rolling(5).mean() / volume.rolling(WINDOW).mean(), "close": close}


def pick(m: dict[str, pd.DataFrame], day: str, side: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(watchlist, nearest-only list) for the session after `day`."""
    close, level = m["close"].loc[day], m[side].loc[day]
    gap = ((level / close - 1) if side == "UP" else (close / level - 1)) * 100
    table = pd.DataFrame({"gap": gap, "quiet": m["quiet"].loc[day], "busy": m["busy"].loc[day], "level": level}).dropna()
    table = table[(table.gap >= 0) & (table.gap <= NEAR_PCT)]
    if table.empty:
        return [], []
    score = (table.gap.rank() + table.quiet.rank() + table.busy.rank(ascending=False)) / 3
    rows = lambda names: [{"symbol": s, "level": round(float(table.level[s]), 2), "gap_pct": round(float(table.gap[s]), 2)} for s in names]
    ordered = table.assign(score=score).sort_values(["score", "gap"])
    return rows(ordered.index[:TOP]), rows(table.sort_values("gap").index[:TOP])


def outcome(item: dict[str, Any], side: str, o: float, h: float, l: float, c: float, previous_close: float) -> dict[str, Any] | None:
    """What the session did to one listed stock; None for a split / unusable candle."""
    if not (o > 0 and c > 0 and previous_close > 0) or abs(o / previous_close - 1) > SPLIT_JUMP:
        return None
    level, up = float(item["level"]), side == "UP"
    broke = h > level if up else l < level
    held = c > level if up else c < level
    trade = None
    if broke:
        entry = max(o, level) if up else min(o, level)
        trade = round(((c / entry - 1) if up else (entry / c - 1)) * 100 - COST_PCT, 3)
    return {"broke": bool(broke), "held": bool(held), "trade_pct": trade}


def summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    """results = [{day, broke, held, trade_pct}]. `without_best` is the average trade with the 2 best days removed."""
    trades = [r for r in results if r["trade_pct"] is not None]
    by_day: dict[str, float] = {}
    for r in trades:
        by_day[r["day"]] = by_day.get(r["day"], 0.0) + r["trade_pct"]
    best = set(sorted(by_day, key=by_day.get, reverse=True)[:2])
    rest = [r["trade_pct"] for r in trades if r["day"] not in best]
    share = lambda key: 100 * sum(r[key] for r in results) / len(results) if results else 0.0
    return {"listed": len(results), "broke": share("broke"), "held": share("held"), "trades": len(trades),
            "average": sum(r["trade_pct"] for r in trades) / len(trades) if trades else 0.0, "without_best": sum(rest) / len(rest) if rest else 0.0}


def line(name: str, s: dict[str, Any]) -> str:
    return f"| {name} | {s['listed']} | {s['broke']:.0f}% | {s['held']:.0f}% | {s['average']:+.3f}% | {s['without_best']:+.3f}% |"


HEADER = ["| List | Stocks listed | Broke the level | Closed beyond it | Average trade after cost | Without 2 best days |", "|---|---|---|---|---|---|"]


def history_frames() -> Frames:
    rows: dict[str, dict[str, list[float]]] = {}
    ist = timezone(timedelta(hours=5, minutes=30))
    for folder in sorted((ROOT / "data" / "backtest5y" / "equity5m").iterdir()):
        days: dict[str, list[float]] = {}
        for path in sorted(folder.glob("*.json.gz")):
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                c = json.load(handle)
            for stamp, o, h, l, close, volume in zip(c["timestamp"], *(c[k] for k in FIELDS)):
                day = datetime.fromtimestamp(stamp, ist).date().isoformat()
                bar = days.get(day)
                if bar is None:
                    days[day] = [o, h, l, close, volume]
                else:
                    bar[1], bar[2], bar[3], bar[4] = max(bar[1], h), min(bar[2], l), close, bar[4] + volume
        rows[folder.name] = days
    count: dict[str, int] = {}
    for days in rows.values():
        for day in days:
            count[day] = count.get(day, 0) + 1
    calendar = sorted(d for d, n in count.items() if n * 2 >= len(rows))
    return {field: pd.DataFrame({s: {d: v[i] for d, v in days.items()} for s, days in rows.items()}).reindex(calendar) for i, field in enumerate(FIELDS)}


def replay(frames: Frames) -> str:
    m, days = measures(frames), list(frames["close"].index)
    results: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for signal, session in zip(days[WINDOW:-1], days[WINDOW + 1:]):
        for side in ("UP", "DOWN"):
            for name, items in zip(("watchlist", "nearest only"), pick(m, signal, side)):
                for item in items:
                    s = item["symbol"]
                    got = outcome(item, side, *(frames[k].at[session, s] for k in FIELDS[:4]), frames["close"].at[signal, s])
                    if got:
                        results.setdefault((name, side), []).append({"day": session, **got})
    out = [f"Replay {days[WINDOW + 1]} to {days[-1]}, {frames['close'].shape[1]} stocks (today's F&O list, which flatters the past).", ""]
    for label, chosen in (("all years", lambda d: True), ("first half", lambda d: d < days[len(days) // 2]), ("second half", lambda d: d >= days[len(days) // 2])):
        out += [f"**{label}**", "", *HEADER]
        out += [line(f"{name} {side}", summary([r for r in v if chosen(r['day'])])) for (name, side), v in results.items()]
        out.append("")
    return "\n".join(out)


def update(ledger: list[dict[str, Any]], frames: Frames, now: datetime) -> list[dict[str, Any]]:
    """Score every waiting list whose session is complete, and record a new list only before that session opens."""
    from momentum_tracker import entry_not_yet_open

    days = list(frames["close"].index)
    entries = [dict(e) for e in ledger]
    for entry in entries:
        if entry.get("session"):
            continue
        later = [d for d in days if d > entry["signal_date"]]
        if not later:
            continue
        session = later[0]
        for block in entry["lists"]:
            for item in block["items"]:
                s = item["symbol"]
                if s in frames["close"].columns:
                    item["result"] = outcome(item, block["side"], *(float(frames[k].at[session, s]) for k in FIELDS[:4]),
                                             float(frames["close"].at[entry["signal_date"], s]))
        entry["session"] = session
    if len(days) > WINDOW and (not entries or entries[-1]["signal_date"] < days[-1]) and entry_not_yet_open(days[-1], now):
        m, lists = measures(frames), []
        for side in ("UP", "DOWN"):
            for name, items in zip(("watchlist", "nearest only"), pick(m, days[-1], side)):
                lists.append({"name": name, "side": side, "items": items})
        entries.append({"signal_date": days[-1], "made": now.isoformat(timespec="seconds"), "lists": lists, "session": None})
    return entries


def report(entries: list[dict[str, Any]], now: datetime) -> str:
    out = [f"# Pre-market breakout watchlist ({now:%d %b %Y %H:%M})", "", "Paper only. A list to watch, not a buy signal.", ""]
    if entries:
        newest = entries[-1]
        out.append(f"## For the session after {newest['signal_date']}" + (" (already scored)" if newest.get("session") else ""))
        for block in newest["lists"]:
            if block["name"] == "watchlist":
                names = ", ".join(f"{i['symbol']} {i['level']:g} ({i['gap_pct']:.1f}% away)" for i in block["items"]) or "none"
                out += ["", f"**{block['side']}** - level to break: {names}"]
    results: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        for block in entry["lists"] if entry.get("session") else []:
            results.setdefault(f"{block['name']} {block['side']}", []).extend({"day": entry["session"], **i["result"]} for i in block["items"] if i.get("result"))
    scored = sum(1 for e in entries if e.get("session"))
    out += ["", f"## Results: {scored} of the {PASS_DAYS} days needed to judge", ""]
    if results:
        out += HEADER + [line(k, summary(v)) for k, v in results.items()]
    return "\n".join(out) + "\n"


def fetch(now: datetime) -> Frames:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from core.upstox_client import UpstoxClient, priority_scope
    from daily_indicators import completed_day
    from order_book_recorder import _universe

    universe = _universe()
    client, rows = UpstoxClient(), {}
    with priority_scope("low"):
        for symbol, security_id in universe.items():
            candles = None
            for attempt in range(3):
                try:
                    candles = client.get_daily_candles(security_id=security_id, segment="NSE_EQ", from_date=now.date() - timedelta(days=60), to_date=now.date())
                    break
                except Exception:                                   # noqa: BLE001 - one stock failing must not stop the run
                    time.sleep(2.0 * (attempt + 1))
            if not candles:
                continue
            days = {}
            for stamp, *bar in zip(candles["timestamp"], *(candles[k] for k in FIELDS)):
                day = datetime.fromtimestamp(stamp).date()
                if completed_day(day, now) and bar[0] > 0 and bar[3] > 0:
                    days[day.isoformat()] = bar
            rows[symbol] = days
    if len(rows) < 0.8 * max(1, len(universe)):
        raise RuntimeError(f"daily candles for only {len(rows)} of {len(universe)} stocks; nothing recorded")
    calendar = sorted({d for days in rows.values() for d in days})
    calendar = [d for d in calendar if 2 * sum(d in days for days in rows.values()) >= len(rows)]
    return {field: pd.DataFrame({s: {d: v[i] for d, v in days.items()} for s, days in rows.items()}).reindex(calendar) for i, field in enumerate(FIELDS)}


def main(argv: list[str]) -> int:
    if "--history" in argv:
        print(replay(history_frames()))
        return 0
    now = datetime.now()
    entries = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else []
    entries = update(entries, fetch(now), now)
    FOLDER.mkdir(parents=True, exist_ok=True)
    temporary = LEDGER.with_suffix(".tmp")
    temporary.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    os.replace(temporary, LEDGER)
    REPORT.write_text(report(entries, now), encoding="utf-8")
    print(report(entries, now))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
