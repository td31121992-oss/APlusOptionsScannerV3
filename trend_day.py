"""Trend Day list (/trend-day): WATCH ONLY. It records and shows signals; it takes no trade and changes nothing in the scanner.

Signal (up = mirror image of down), first time per stock and side, on completed 5-minute candles from 10:00 to 14:30:
    at least 90 % of the candles since 09:30 closed below VWAP, the close is below the opening range (09:15-09:30) low,
    and this candle is the first to close below yesterday's low.

Built from the order-book recorder's once-a-minute readings (price and the exchange's average price = VWAP) and yesterday's day high / low from the
market-watch record. The back-test (29 Dec 2026) showed no reliable edge; this list is there to collect forward evidence.
Ledger: data/trend_day/signals.csv.
"""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from trading_calendar import is_trading_day

ROOT = Path(__file__).resolve().parent
OPEN_MINUTE, FIRST_SIGNAL, LAST_SIGNAL = 555, 600, 870          # 09:15, 10:00, 14:30 (candle start)
HELD = 0.9
FIELDS = ["day", "symbol", "side", "candle", "price", "seen_at", "close", "move_pct", "market_pct"]


def bars_from_book(path: Path, upto_minute: int) -> dict[str, list[dict[str, float]]]:
    """symbol -> completed 5-minute bars {m, h, l, c, vwap}; a candle counts only when its five minutes are over."""
    books: dict[str, dict[int, dict[str, float]]] = {}
    with path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                minute = int(row["time"][11:13]) * 60 + int(row["time"][14:16])
                price, vwap = float(row["ltp"]), float(row["avg_price"])
            except (ValueError, KeyError, TypeError):
                continue
            start = minute - (minute - OPEN_MINUTE) % 5
            if minute < OPEN_MINUTE or start + 5 > upto_minute or price <= 0:
                continue
            bar = books.setdefault(row["symbol"], {}).get(start)
            if bar is None:
                books[row["symbol"]][start] = {"m": start, "h": price, "l": price, "c": price, "vwap": vwap}
            else:
                bar.update(h=max(bar["h"], price), l=min(bar["l"], price), c=price, vwap=vwap)
    return {symbol: [bars[k] for k in sorted(bars)] for symbol, bars in books.items()}


def find(bars: list[dict[str, float]], previous_high: float, previous_low: float) -> list[dict[str, Any]]:
    """The first up and the first down signal in one stock's day."""
    if len(bars) < 10 or previous_low <= 0:
        return []
    opening = [b for b in bars if b["m"] < OPEN_MINUTE + 15]
    if not opening:
        return []
    out = []
    for side, level, edge, sign in (("DOWN", previous_low, min(b["l"] for b in opening), -1), ("UP", previous_high, max(b["h"] for b in opening), 1)):
        for i in range(1, len(bars)):
            bar, before = bars[i], bars[i - 1]
            if not FIRST_SIGNAL <= bar["m"] <= LAST_SIGNAL:
                continue
            since = [b for b in bars[: i + 1] if b["m"] >= OPEN_MINUTE + 15]
            held = sum(sign * (b["c"] - b["vwap"]) > 0 for b in since) / len(since)
            if held >= HELD and sign * (bar["c"] - edge) > 0 and sign * (bar["c"] - level) > 0 and sign * (before["c"] - level) <= 0:
                out.append({"side": side, "candle": f"{bar['m'] // 60:02d}:{bar['m'] % 60:02d}", "price": bar["c"]})
                break
    return out


def previous_levels(root: Path, day: str) -> dict[str, tuple[float, float]]:
    """symbol -> (high, low) of the latest recorded session before `day`."""
    earlier = sorted(p.parent.name for p in (root / "data" / "chart_history").glob("20??-??-??/market_watch_1m.csv") if p.parent.name < day)
    out: dict[str, tuple[float, float]] = {}
    if earlier:
        with (root / "data" / "chart_history" / earlier[-1] / "market_watch_1m.csv").open(encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                try:
                    out[row["symbol"]] = (float(row["day_high"]), float(row["day_low"]))
                except (ValueError, KeyError, TypeError):
                    continue
    return out


def ledger(root: Path) -> list[dict[str, str]]:
    try:
        with (root / "data" / "trend_day" / "signals.csv").open(encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def _save(root: Path, rows: list[dict[str, Any]]) -> None:
    folder = root / "data" / "trend_day"
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / "signals.tmp"
    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(folder / "signals.csv")


def update(now: datetime, root: Path = ROOT) -> int:
    """Called each minute (stop_alert): every 5 minutes records new signals, and after the close fills in how each day's signals ended. Returns new signals."""
    if not is_trading_day(now.date())[0]:
        return 0
    clock, day = now.hour * 60 + now.minute, now.date().isoformat()
    book = root / "data" / "order_book" / f"{day}.csv"
    state = root / "data" / "trend_day" / "state.json"
    try:
        last = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    closing = clock >= 935
    if not book.exists() or clock < FIRST_SIGNAL + 5 or (closing and last.get("closed") == day) or (not closing and now.timestamp() - last.get("at", 0) < 290):
        return 0
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"at": now.timestamp(), "closed": day if closing else last.get("closed")}), encoding="utf-8")
    books = bars_from_book(book, min(clock, 930))
    levels = previous_levels(root, day)
    rows: list[dict[str, Any]] = list(ledger(root))
    known = {(r["day"], r["symbol"], r["side"]) for r in rows}
    new = 0
    for symbol, bars in books.items():
        for signal in find(bars, *levels.get(symbol, (0.0, 0.0))):
            if (day, symbol, signal["side"]) not in known:
                rows.append({"day": day, "symbol": symbol, **signal, "seen_at": now.strftime("%H:%M")})
                new += 1
    if closing:
        for row in rows:
            bars = books.get(row["symbol"])
            if row["day"] != day or not bars:
                continue
            sign = 1 if row["side"] == "UP" else -1
            start = int(row["candle"][:2]) * 60 + int(row["candle"][3:])
            market = []                                             # the average stock over the same minutes
            for other in books.values():
                at = next((b["c"] for b in other if b["m"] == start), None)
                if at:
                    market.append((other[-1]["c"] / at - 1) * 100)
            row.update(close=bars[-1]["c"], move_pct=round(sign * (bars[-1]["c"] / float(row["price"]) - 1) * 100, 2),
                       market_pct=round(sign * sum(market) / len(market), 2) if market else "")
    _save(root, rows)
    return new


def summary(rows: list[dict[str, str]]) -> str:
    done = [(r["side"], float(r["move_pct"]) - float(r["market_pct"] or 0)) for r in rows if r.get("move_pct")]
    if not done:
        return "No finished signals yet."
    parts = []
    for side in ("UP", "DOWN"):
        values = [v for s, v in done if s == side]
        if values:
            parts.append(f"{side.title()}: {len(values)} signals, {sum(values) / len(values):+.2f}% against the average stock")
    return f"Finished signals over {len({r['day'] for r in rows if r.get('move_pct')})} day(s) &middot; " + " &middot; ".join(parts)


def page(root: Path = ROOT, now: datetime | None = None) -> str:
    now = now or datetime.now()
    rows = ledger(root)
    day = max((r["day"] for r in rows), default=now.date().isoformat())
    latest: dict[str, float] = {}
    book = root / "data" / "order_book" / f"{day}.csv"
    if book.exists():
        latest = {s: b[-1]["c"] for s, b in bars_from_book(book, 935).items() if b}
    body = []
    for r in sorted((r for r in rows if r["day"] == day), key=lambda r: r["candle"], reverse=True):
        sign = 1 if r["side"] == "UP" else -1
        price, last = float(r["price"]), latest.get(r["symbol"])
        move = sign * (last / price - 1) * 100 if last else None
        body.append(f"<tr><td>{r['candle']}</td><td><a href='/chart-lab?symbol={html.escape(r['symbol'])}'>{html.escape(r['symbol'])}</a></td>"
                    f"<td class={'u' if sign > 0 else 'd'}>{r['side']}</td><td>{price:.2f}</td><td>{f'{last:.2f}' if last else '-'}</td>"
                    f"<td class={'u' if (move or 0) > 0 else 'd'}>{f'{move:+.2f}%' if move is not None else '-'}</td></tr>")
    table = ("<table><tr><th>Candle</th><th>Stock</th><th>Side</th><th>Signal price</th><th>Last</th><th>Move its way</th></tr>" + "".join(body) + "</table>") if body else "<p>No signals yet. The first can appear after 10:05.</p>"
    return f"""<!doctype html><html><head><meta charset=utf-8><meta http-equiv=refresh content=60><title>Trend Day</title>
<style>body{{background:#0b1020;color:#e7eefc;font:14px system-ui;margin:14px}}a{{color:#7dd3fc}}table{{border-collapse:collapse}}td,th{{border:1px solid #27334d;padding:5px 12px;text-align:left}}th{{background:#121a2d}}.u{{color:#4ade80;font-weight:700}}.d{{color:#f87171;font-weight:700}}</style></head><body>
<p><a href="/">Dashboard</a></p><h2>Trend Day list {html.escape(day)} &mdash; watch only, no trades</h2>
<p>Held one side of VWAP since 09:30, outside the opening range, first close beyond yesterday's high / low.</p>{table}
<p>{summary(rows)}</p><p>The back-test showed no reliable edge after costs. This is a list to watch while evidence builds up, not a buy signal.</p></body></html>"""
