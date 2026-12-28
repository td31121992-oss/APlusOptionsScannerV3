"""Monthly option price archive (read-only: downloads prices, places no orders, touches no scanner file).

    .venv\\Scripts\\python option_month_archive.py            # acts only on the monthly expiry day and the trading day before
    .venv\\Scripts\\python option_month_archive.py --force    # now, whatever the date (--limit N for a trial)

Upstox stops serving a contract's candles after it expires, so each month is saved before that: for every F&O stock, 5-minute candles of the CE and PE
of every strike that was at the money on any day of the last 35 days. Saved to E:\\APlusData\\option_months\\<expiry>\\<SYMBOL>.json.gz, and a report of each
day's top 10 CE and PE premium movers against the paper trades to data/reports/premium_movers_<expiry>.md.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import os
import socket
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from trading_calendar import is_trading_day

ROOT = Path(__file__).resolve().parent
OUT = Path(r"E:\APlusData\option_months")
LOOKBACK_DAYS, PIECE_DAYS, LOCK_PORT = 35, 28, 47831


def due(today: date, expiry: date) -> bool:
    """True on the expiry day and on the trading day before it."""
    if today == expiry:
        return True
    following = today + timedelta(days=1)
    while following < expiry and not is_trading_day(following)[0]:
        following += timedelta(days=1)
    return following == expiry and is_trading_day(today)[0]


def chunks(start: date, end: date) -> list[tuple[date, date]]:
    out = []
    while start <= end:
        stop = min(end, start + timedelta(days=PIECE_DAYS - 1))
        out.append((start, stop))
        start = stop + timedelta(days=1)
    return out


def atm_strikes(day_opens: dict[str, float], strikes: list[float]) -> dict[str, float]:
    return {day: min(strikes, key=lambda k: abs(k - price)) for day, price in day_opens.items()}


def day_move(candles: list[list[Any]], day: str) -> tuple[float, float, float] | None:
    """(first open, last close, highest price) of that day."""
    rows = sorted(c for c in candles if str(c[0])[:10] == day)
    return (rows[0][1], rows[-1][4], max(c[2] for c in rows)) if rows else None


def load_contracts(today: date) -> tuple[date | None, dict[str, dict[tuple[float, str], str]]]:
    with gzip.open(ROOT / "data" / "cache" / "upstox_NSE.json.gz") as handle:
        master = json.load(handle)
    stock = [(datetime.fromtimestamp(x["expiry"] / 1000).date(), x) for x in master
             if x.get("segment") == "NSE_FO" and x.get("instrument_type") in ("CE", "PE") and x.get("underlying_type") == "EQUITY"]
    later = [when for when, _ in stock if when >= today]
    if not later:
        return None, {}
    expiry = min(later)
    contracts: dict[str, dict[tuple[float, str], str]] = collections.defaultdict(dict)
    for when, x in stock:
        if when == expiry:
            contracts[x.get("underlying_symbol")][(float(x["strike_price"]), x["instrument_type"])] = x["instrument_key"]
    return expiry, contracts


def download(expiry: date, contracts: dict, today: date, priority: str, limit: int | None) -> tuple[int, int]:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from core.upstox_client import UpstoxClient, priority_scope
    from order_book_recorder import _universe

    client, folder = UpstoxClient(), OUT / expiry.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    start = expiry - timedelta(days=LOOKBACK_DAYS)
    failed = saved = 0

    def get(path: str) -> list[list[Any]]:
        for attempt in range(4):
            try:
                return (client._get(path, {}, auth=False).get("data") or {}).get("candles") or []
            except Exception:                                    # noqa: BLE001 - waits for request budget, then gives up on this one
                time.sleep(20.0 * (attempt + 1))
        raise RuntimeError(f"no answer for {path}")

    names = [(s, i) for s, i in _universe().items() if contracts.get(s)][:limit]
    with priority_scope(priority):
        for number, (symbol, security_id) in enumerate(names, 1):
            target = folder / f"{symbol}.json.gz"
            if target.exists() and date.fromtimestamp(target.stat().st_mtime) == today:
                saved += 1                                       # already done today: an interrupted run resumes here
                continue
            try:
                key = client.instrument_key("NSE_EQ", security_id)
                daily = get(f"/v3/historical-candle/{key}/days/1/{today.isoformat()}/{start.isoformat()}")
                atm = atm_strikes({str(c[0])[:10]: float(c[1]) for c in daily}, sorted({k for k, _ in contracts[symbol]}))
                candles = {}
                for strike in sorted(set(atm.values())):
                    for side in ("CE", "PE"):
                        option = contracts[symbol].get((strike, side))
                        if not option:
                            continue
                        rows = []
                        for first, last in chunks(start, today):
                            path = f"/v3/historical-candle/{option}/minutes/5/{last.isoformat()}/{first.isoformat()}"
                            rows += get(path)
                            if last == today:                    # today's candles come from the intraday endpoint
                                rows += [c for c in get(f"/v3/historical-candle/intraday/{option}/minutes/5") if str(c[0])[:10] == today.isoformat()]
                        candles[f"{strike:g}|{side}"] = sorted({str(c[0]): c for c in rows}.values())
                temporary = target.with_suffix(".tmp")
                with gzip.open(temporary, "wt", encoding="utf-8") as handle:
                    json.dump({"symbol": symbol, "expiry": expiry.isoformat(), "stock_daily": daily, "atm": atm, "candles": candles}, handle)
                os.replace(temporary, target)
                saved += 1
            except Exception as exc:                             # noqa: BLE001 - one stock failing must not stop the month
                failed += 1
                print("failed", symbol, type(exc).__name__, flush=True)
            if number % 20 == 0:
                print(f"{number}/{len(names)} stocks", flush=True)
    return saved, failed


def report(expiry: date) -> Path:
    import pandas as pd

    rows = []
    for path in (OUT / expiry.isoformat()).glob("*.json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
        for day, strike in data["atm"].items():
            for side in ("CE", "PE"):
                move = day_move(data["candles"].get(f"{strike:g}|{side}", []), day)
                if move and move[0] >= 2:
                    rows.append((day, side, data["symbol"], (move[1] / move[0] - 1) * 100))
    frame = pd.DataFrame(rows, columns=["day", "side", "symbol", "pct"])
    trades = json.loads((ROOT / "data" / "reports" / "paper_trade_history.json").read_text(encoding="utf-8"))["paper_trades"]
    taken = collections.defaultdict(float)
    for t in trades:
        taken[(str(t.get("entry_time"))[:10], t.get("symbol"), t.get("option_type"))] += float(t.get("net_pnl") or 0)
    trade_days = {k[0] for k in taken}
    count: collections.Counter = collections.Counter()
    lines, table = [], ["| Day | Side | Traded of 10 | Traded (net Rs) | Median top-10 premium move |", "|---|---|---|---|---|"]
    top_net = 0.0
    for day in sorted(set(frame.day) & trade_days):
        snapshot = ROOT / "data" / "signal_snapshots" / f"{day}.csv"
        seen = pd.read_csv(snapshot, usecols=["symbol", "direction", "status"], on_bad_lines="skip") if snapshot.exists() else pd.DataFrame(columns=["symbol", "direction", "status"])
        for side, direction in (("CE", "BULLISH"), ("PE", "BEARISH")):
            top = frame[(frame.day == day) & (frame.side == side)].nlargest(10, "pct")
            got = []
            for symbol in top.symbol:
                x = seen[(seen.symbol == symbol) & (seen.direction == direction)]
                if (day, symbol, side) in taken:
                    count["traded"] += 1
                    top_net += taken[(day, symbol, side)]
                    got.append(f"{symbol} {taken[(day, symbol, side)]:+,.0f}")
                elif x.empty:
                    count["never picked up"] += 1
                elif (x.status == "PASSED_ALL_GATES").any():
                    count["passed gates, no trade"] += 1
                else:
                    count["blocked: " + x.status.value_counts().index[0]] += 1
            table.append(f"| {day} | {side} | {len(got)} | {', '.join(got) or '-'} | {top.pct.median():+.0f}% |")
    total = sum(count.values())
    lines = [f"# Top 10 CE and PE premium movers each day, expiry {expiry}", "", "At-the-money at the day's open; premium first 5-minute open to last close.", "",
             f"Slots: {total}. Net on the traded top movers: Rs {top_net:+,.0f}.", ""]
    lines += [f"- {name}: {n} ({100 * n / max(1, total):.0f}%)" for name, n in count.most_common(10)]
    out = ROOT / "data" / "reports" / f"premium_movers_{expiry.isoformat()}.md"
    out.write_text("\n".join(lines + [""] + table) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--priority", default="low")
    args = parser.parse_args()
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        print("already running")
        return 0
    today = date.today()
    expiry, contracts = load_contracts(today)
    if expiry is None:
        print("no stock option contracts in the instrument file")
        return 1
    if not args.force and not due(today, expiry):
        print(f"nothing to do: next expiry {expiry}")
        return 0
    while not args.force and datetime.now().strftime("%H:%M") < "15:35":
        time.sleep(60)
    saved, failed = download(expiry, contracts, today, args.priority, args.limit)
    print(f"saved {saved} stocks, failed {failed} -> {OUT / expiry.isoformat()}")
    print("report", report(expiry))
    return 1 if failed > saved else 0


if __name__ == "__main__":
    sys.exit(main())
