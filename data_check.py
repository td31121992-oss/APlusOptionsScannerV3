"""Daily "is the data right?" check (read-only; sends a Telegram message only when something is wrong).

    .venv\\Scripts\\python data_check.py            # run now and print; sends nothing

stop_alert.py calls run() every minute; it does the work once in the morning (from 09:00) and once in the evening (from 18:30) of a trading day.
The stop-alert checks ask "is it running?". This asks whether the last session's data is there, complete, readable and current.
Report: data/data_check/latest.md.
"""

from __future__ import annotations

import gzip
import json
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from trading_calendar import is_trading_day

ROOT = Path(__file__).resolve().parent
LAST_OK = "15:25"                 # a full session's records reach at least this time
MIN_TICK_FILES = 200
FILING_FAIL_SHARE = 0.30
MIN_FREE_GB = 8
SLOTS = (("morning", "09:00", "12:00"), ("evening", "18:30", "23:59"))


def last_session(now: datetime) -> date:
    """The newest trading day whose session is over."""
    day = now.date() if now.strftime("%H:%M") >= "15:40" else now.date() - timedelta(days=1)
    while not is_trading_day(day)[0]:
        day -= timedelta(days=1)
    return day


def _tail(path: Path, size: int = 4000) -> list[str]:
    with path.open("rb") as handle:
        handle.seek(max(0, path.stat().st_size - size))
        return handle.read().decode("utf-8", "replace").strip().splitlines()


def _gzip_lines(path: Path) -> tuple[bool, str]:
    """(readable to the end, last line)."""
    last = ""
    try:
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as handle:
            for last in handle:
                pass
    except (OSError, EOFError):
        return False, last
    return True, last


def recorders(root: Path, day: str) -> list[str]:
    problems = []
    book = root / "data" / "order_book" / f"{day}.csv"
    if not book.exists():
        problems.append(f"order book: no file for {day}")
    elif _tail(book)[-1][11:16] < LAST_OK:
        problems.append(f"order book: stops at {_tail(book)[-1][11:16]}")
    watch = root / "data" / "chart_history" / day / "market_watch_1m.csv"
    if not watch.exists():
        problems.append(f"market watch: no file for {day}")
    else:
        head = watch.open(encoding="utf-8-sig").readline().strip().split(",")
        minute = _tail(watch)[-1].split(",")[head.index("minute")][-5:] if "minute" in head else LAST_OK
        if minute < LAST_OK:
            problems.append(f"market watch: stops at {minute}")
    futures = root / "data" / "futures" / f"{day}.csv.gz"
    if not futures.exists():
        problems.append(f"futures: no file for {day}")
    else:
        readable, last = _gzip_lines(futures)
        if not readable:
            problems.append(f"futures: the {day} file is damaged")
        elif last[11:16] < LAST_OK:
            problems.append(f"futures: stops at {last[11:16]}")
    ticks = sorted((root / "data" / "ticks" / day).glob("*.csv.gz"))
    if len(ticks) < MIN_TICK_FILES:
        problems.append(f"ticks: only {len(ticks)} stocks recorded for {day}")
    damaged, short = [], 0
    for path in ticks:
        readable, last = _gzip_lines(path)
        if not readable:
            damaged.append(path.name[:-7])
        elif last[:5] < LAST_OK:
            short += 1
    if damaged:
        problems.append(f"ticks: {len(damaged)} damaged files ({', '.join(damaged[:5])})")
    if short > len(ticks) * 0.1:
        problems.append(f"ticks: {short} stocks stop before {LAST_OK}")
    if not any((root / "data" / "option_ticks" / day).glob("*.csv.gz")):
        problems.append(f"option ticks: none for {day}")
    return problems


def chart(day: str, candles: Callable[[str, str], dict[str, Any]] | None = None) -> list[str]:
    if candles is None:
        from chart_lab import candles
    result = candles("RELIANCE", "5m")
    rows = result.get("candles") or []
    if not result.get("ok") or not rows:
        return [f"Chart Lab: no candles ({str(result.get('error', 'empty'))[:80]})"]
    newest = datetime.utcfromtimestamp(rows[-1]["t"]).date().isoformat()          # chart times already carry the IST offset
    return [f"Chart Lab: newest candle is {newest}, expected {day}"] if newest < day else []


def _json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def trackers(root: Path, day: str, slot: str) -> list[str]:
    problems = []
    if slot == "morning":                                           # both run before 09:00
        watch = _json(root / "data" / "premarket_breakout" / "ledger.json", [])
        if not watch or watch[-1].get("signal_date") != day:
            problems.append(f"pre-market watchlist: no list made from {day}")
        groups = _json(root / "data" / "momentum_tracker" / "cohorts.json", [])
        cursor, since = date.fromisoformat(day), 0
        while groups and cursor.isoformat() > groups[-1].get("signal_date", "") and since <= 6:
            since += bool(is_trading_day(cursor)[0])
            cursor -= timedelta(days=1)
        if not groups or since > 5:
            problems.append("momentum tracker: no new group recorded when one was due")
    elif not (root / "data" / "shadow_scoreboard" / f"{day}.md").exists():
        problems.append(f"shadow scoreboard: not written for {day}")
    return problems


def filings(root: Path, now: datetime) -> list[str]:
    since = (now - timedelta(days=2)).isoformat()
    reads = []
    try:
        with (root / "data" / "news_intelligence" / "pdf_facts.jsonl").open(encoding="utf-8") as handle:
            for text in handle:
                try:
                    row = json.loads(text)
                except ValueError:
                    continue
                if str(row.get("read_at", "")) >= since:
                    reads.append(row.get("status"))
    except OSError:
        return ["filings: the read log is missing"]
    failed = reads.count("FETCH_FAILED")
    if len(reads) >= 10 and failed > len(reads) * FILING_FAIL_SHARE:
        return [f"filings: {failed} of {len(reads)} PDF downloads failed in the last 2 days"]
    return []


def disk(root: Path, free_bytes: int | None = None) -> list[str]:
    """The recorders stop writing when the drive fills; the option downloader already stops below 8 GB."""
    free = (shutil.disk_usage(root).free if free_bytes is None else free_bytes) / 1e9
    return [f"disk: only {free:.1f} GB free on the recording drive (warns below {MIN_FREE_GB} GB)"] if free < MIN_FREE_GB else []


def check(now: datetime, slot: str, root: Path = ROOT, candles: Callable[[str, str], dict[str, Any]] | None = None) -> list[str]:
    day = last_session(now).isoformat()
    problems: list[str] = []
    for name, part in (("recorders", lambda: recorders(root, day)), ("chart", lambda: chart(day, candles)),
                       ("trackers", lambda: trackers(root, day, slot)), ("filings", lambda: filings(root, now)), ("disk", lambda: disk(root))):
        try:
            problems += part()
        except Exception as exc:                            # noqa: BLE001 - a check that cannot run is itself a problem
            problems.append(f"{name}: could not be checked ({type(exc).__name__})")
    return problems


def _feed(rows: list[tuple[str, str, float]]) -> dict[str, dict[str, float]]:
    """(minute HH:MM, symbol, price) -> minute -> symbol -> price."""
    out: dict[str, dict[str, float]] = {}
    for minute, symbol, price in rows:
        out.setdefault(minute, {})[symbol] = price
    return out


def _read_tail(path: Path, time_field: str, size: int) -> list[tuple[str, str, float]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig") as handle:
        head = handle.readline().strip().split(",")
    at, sym, ltp = head.index(time_field), head.index("symbol"), head.index("ltp")
    rows = []
    for text in _tail(path, size)[1:]:
        cells = text.split(",")
        try:
            clock = cells[at][11:16] if "T" in cells[at] else cells[at][-5:]
            rows.append((clock, cells[sym], float(cells[ltp])))
        except (IndexError, ValueError):
            continue
    return rows


def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:5])


def upstox_candles(symbol: str, tf: str = "5m") -> dict[str, Any]:
    """Today's 5-minute candles straight from Upstox (Chart Lab fills gaps from the recorded ticks, which would hide a stalled feed)."""
    import chart_lab

    chart_lab.symbols()
    now = datetime.now()
    data = chart_lab._client().get_intraday_candles(security_id=chart_lab._STATE["uni"][symbol], segment="NSE_EQ", interval=5,
                                                    from_datetime=now - timedelta(days=1), to_datetime=now + timedelta(minutes=1))
    return {"ok": True, "candles": [{"t": r["t"] + chart_lab.SHIFT} for r in chart_lab._rows(data)]}


def live(now: datetime, root: Path = ROOT, candles: Callable[[str, str], dict[str, Any]] | None = None) -> list[str]:
    """During market hours: is every feed updating now, moving, complete and in agreement with the others?"""
    day, clock = now.date().isoformat(), _minutes(now.strftime("%H:%M"))
    problems: list[str] = []
    feeds = {"order book": _feed(_read_tail(root / "data" / "order_book" / f"{day}.csv", "time", 500_000)),
             "market watch": _feed(_read_tail(root / "data" / "chart_history" / day / "market_watch_1m.csv", "minute", 900_000))}
    newest: dict[str, dict[str, float]] = {}
    for name, minutes in feeds.items():
        if not minutes:
            problems.append(f"{name}: no data today")
            continue
        last = max(minutes)
        recent: dict[str, float] = {}
        for minute in sorted(minutes):
            if _minutes(last) - _minutes(minute) <= 2:
                recent.update(minutes[minute])
        newest[name] = recent
        if clock - _minutes(last) > 3:
            problems.append(f"{name}: not updated since {last}")
            continue
        if len(recent) < MIN_TICK_FILES:
            problems.append(f"{name}: only {len(recent)} stocks updating")
        earlier = next((minutes[m] for m in sorted(minutes, reverse=True) if _minutes(last) - _minutes(m) >= 10), None)
        if earlier:
            both = set(earlier) & set(recent)
            frozen = sum(earlier[s] == recent[s] for s in both)
            if len(both) >= 100 and frozen > 0.6 * len(both):
                problems.append(f"{name}: prices frozen ({frozen} of {len(both)} unchanged in 10 minutes)")
        bad = sum(price <= 0 for price in recent.values())
        if bad:
            problems.append(f"{name}: {bad} zero or negative prices")
    if len(newest) == 2:
        a, b = newest.values()
        apart = sorted(s for s in set(a) & set(b) if a[s] > 0 and abs(b[s] / a[s] - 1) > 0.015)
        if len(apart) > 5:
            problems.append(f"prices disagree: {len(apart)} stocks differ by more than 1.5% between feeds ({', '.join(apart[:5])})")
    stamp = now.timestamp()
    ticks = list((root / "data" / "ticks" / day).glob("*.csv.gz"))
    fresh = sum(stamp - p.stat().st_mtime <= 180 for p in ticks)
    if fresh < MIN_TICK_FILES:
        problems.append(f"ticks: only {fresh} stocks updated in the last 3 minutes")
    futures = root / "data" / "futures" / f"{day}.csv.gz"
    if not futures.exists() or stamp - futures.stat().st_mtime > 180:
        problems.append("futures: not updated in the last 3 minutes")
    scan = root / "data" / "signal_snapshots" / f"analysed_{day}.csv"
    if clock >= _minutes("09:30") and (not scan.exists() or stamp - scan.stat().st_mtime > 600):
        problems.append("scanner: no stock analysed in the last 10 minutes")
    if clock >= _minutes("09:45"):                        # open paper trades are exited on these option prices
        options = (root / "data" / "option_ticks" / day).glob("*.csv.gz")
        if not any(stamp - p.stat().st_mtime <= 300 for p in options):
            problems.append("option prices: none updated in the last 5 minutes")
    result = (candles or upstox_candles)("RELIANCE", "5m")
    rows = result.get("candles") or []
    if not rows:
        problems.append("chart: no candles from Upstox")
    else:
        at = datetime.utcfromtimestamp(rows[-1]["t"])
        if at.date() != now.date() or clock - (at.hour * 60 + at.minute) > 15:
            problems.append(f"chart: newest candle is {at:%d %b %H:%M}")
    return problems


def run_live(now: datetime, send: Callable[[str], tuple[bool, str]], root: Path = ROOT) -> bool:
    """Every 5 minutes, 09:20-15:30 on trading days. Messages when a new problem appears, hourly while it lasts, and once when all is normal again."""
    if not is_trading_day(now.date())[0] or not "09:20" <= now.strftime("%H:%M") <= "15:30":
        return False
    folder = root / "data" / "data_check"
    path = folder / "live.json"
    state = _json(path, {})
    stamp = now.timestamp()
    if stamp - state.get("checked", 0) < 290:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**state, "checked": stamp}), encoding="utf-8")
    try:
        problems = live(now, root)
    except Exception as exc:                                # noqa: BLE001 - a monitor that cannot run is itself a problem
        problems = [f"monitor: could not be checked ({type(exc).__name__})"]
    (folder / "live.md").write_text(f"# Live data check {now:%d %b %H:%M}\n\n" + ("\n".join(f"- {p}" for p in problems) or "All good.") + "\n", encoding="utf-8")
    kinds = sorted({p.split(":")[0] for p in problems})
    told = state.get("told", [])
    message = None
    if problems and (set(kinds) - set(told) or stamp - state.get("sent", 0) >= 3600):
        message = f"⚠️ APlus data problem at {now:%H:%M} - check trades taken now:\n" + "\n".join(f"- {p}" for p in problems[:10])
    elif not problems and told:
        message = f"✅ APlus data is normal again at {now:%H:%M}."
    if message is None:
        path.write_text(json.dumps({**state, "checked": stamp}), encoding="utf-8")
        return False
    ok, _ = send(message)
    if ok:
        path.write_text(json.dumps({"checked": stamp, "told": kinds, "sent": stamp}), encoding="utf-8")
    return ok


def run(now: datetime, send: Callable[[str], tuple[bool, str]], root: Path = ROOT) -> bool:
    """Once per slot on a trading day. True when a message went out."""
    if not is_trading_day(now.date())[0]:
        return False
    clock = now.strftime("%H:%M")
    slot = next((name for name, start, end in SLOTS if start <= clock <= end), None)
    if slot is None:
        return False
    folder = root / "data" / "data_check"
    state, key = folder / "state.json", f"{now.date().isoformat()} {slot}"
    done = _json(state, [])
    if key in done:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps((done + [key])[-20:]), encoding="utf-8")        # claim the slot first: the check outlives a minute on a slow disk
    problems = check(now, slot, root)
    (folder / "latest.md").write_text(f"# Data check {now:%d %b %Y %H:%M}\n\n" + ("\n".join(f"- {p}" for p in problems) or "All good.") + "\n", encoding="utf-8")
    if not problems:
        return False
    ok, _ = send("⚠️ APlus data check found problems:\n" + "\n".join(f"- {p}" for p in problems[:10]))
    return ok


def main() -> int:
    now = datetime.now()
    if is_trading_day(now.date())[0] and "09:20" <= now.strftime("%H:%M") <= "15:30":
        print("Live checks:\n" + ("\n".join(f"- {p}" for p in live(now)) or "All good."))
    slot = "morning" if "09:00" <= now.strftime("%H:%M") <= "12:00" else "evening"
    problems = check(now, slot)
    print(f"Last session {last_session(now)} ({slot} checks):")
    print("\n".join(f"- {p}" for p in problems) or "All good.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
