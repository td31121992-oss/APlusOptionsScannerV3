"""Smart moves: stocks showing real buying or selling in one 5-minute candle. Watch and record only: it places, changes and blocks no trade.

The signs, fixed on 30 Dec 2026 before the first live record (the stock's FIRST such breakout of the day on each side, candles from 09:45 to 14:30):
  breakout    the candle moves 0.4% or more and closes beyond the previous 6 candles
  volume      3 times or more the stock's own average for that time (previous 10 recorded days)
  aggressive  buying minus selling is 20% or more of the candle's volume, the breakout's way
  futures     near-month open interest up 0.5% or more over 15 minutes
In the replay (40 days) the stock moved +0.27% more than the market by the close. As options: +2.36% a trade after 1% cost, but the 5 best of 127 trades made all of it.

    python smart_moves.py --watch          run through the session, recording each new signal with its option quote (one low-priority chain call per signal)
    python smart_moves.py --once [day]     one pass; a signal found more than 10 minutes late is recorded without an option quote

Record: data/smart_moves/<day>.csv. Page: /smart-moves.
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import socket
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

import ob_list

ROOT = Path(__file__).resolve().parent
FOLDER = Path("data") / "smart_moves"
HISTORY_DAYS, MIN_DAYS = 10, 4
MOVE_PCT, VOLUME_X, SIDE_SHARE, OI_PCT, BEFORE = 0.4, 3.0, 0.2, 0.5, 6
FIRST_MINUTE, LAST_MINUTE = 9 * 60 + 30, 14 * 60 + 30
LATE_AFTER = 10                                              # minutes after the candle completed
LOCK_PORT = 8797
FIELDS = ["day", "symbol", "side", "candle_end", "price", "volume_x", "side_share_pct", "oi_chg_pct", "found", "late", "option", "expiry", "security_id", "opt_ltp", "opt_bid", "opt_ask"]


def _hm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def norms(day: str, root: Path = ROOT) -> dict[tuple[str, int], float]:
    """(symbol, candle minute) -> average volume over the previous recorded days."""
    files = sorted(p for p in (root / "data" / "ticks" / "footprint").glob("20??-??-??.csv") if p.stem < day)[-HISTORY_DAYS:]
    seen: dict[tuple[str, int], list[float]] = {}
    for path in files:
        with open(path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    seen.setdefault((row["symbol"], int(row["minute"])), []).append(float(row["buy_vol"]) + float(row["sell_vol"]))
                except (KeyError, TypeError, ValueError):
                    continue
    return {key: sum(values) / len(values) for key, values in seen.items() if len(values) >= MIN_DAYS}


def futures_oi(day: str, root: Path = ROOT) -> dict[tuple[str, int], float]:
    """(symbol, candle minute) -> last near-month open interest recorded inside that candle."""
    out: dict[tuple[str, int], float] = {}
    try:
        with gzip.open(root / "data" / "futures" / f"{day}.csv.gz", "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    stamp, oi = row["captured_at"], float(row["oi"])
                    if row["contract"] == "NEAR" and oi > 0:
                        out[row["symbol"], (int(stamp[11:13]) * 60 + int(stamp[14:16])) // 5 * 5] = oi
                except (KeyError, TypeError, ValueError):
                    continue
    except (OSError, EOFError, zlib.error):                  # still being written
        pass
    return out


def signals(symbol: str, candles: Sequence[Any], norm: Mapping[tuple[str, int], float], oi: Mapping[tuple[str, int], float], oi_until: int) -> list[dict[str, Any]]:
    """The qualifying first breakouts. A candle is judged only when a later candle and later futures data exist, so it is complete."""
    out, seen = [], set()
    for i in range(BEFORE, len(candles) - 1):
        c = candles[i]
        if not FIRST_MINUTE <= c.minute <= LAST_MINUTE or c.open <= 0:
            continue
        before = candles[i - BEFORE:i]
        for side in (1, -1):
            broke = c.close > max(x.high for x in before) if side == 1 else c.close < min(x.low for x in before)
            if side in seen or not (broke and side * (c.close / c.open - 1) * 100 >= MOVE_PCT):
                continue
            seen.add(side)                                   # only the first breakout each way counts, qualifying or not
            volume = c.buy + c.sell
            usual = norm.get((symbol, c.minute), 0.0)
            now, then = oi.get((symbol, c.minute)), oi.get((symbol, c.minute - 15))
            if oi_until <= c.minute or not (usual > 0 and volume >= VOLUME_X * usual and now and then):
                continue
            share, change = side * (c.buy - c.sell) / volume, (now / then - 1) * 100
            if share >= SIDE_SHARE and change >= OI_PCT:
                out.append({"symbol": symbol, "side": "BUYING" if side == 1 else "SELLING", "minute": c.minute, "price": round(c.close, 2),
                            "volume_x": round(volume / usual, 1), "side_share_pct": round(share * 100), "oi_chg_pct": round(change, 2)})
    return out


def quote(symbol: str, side: str, price: float, day: str) -> dict[str, Any]:
    """The at-the-money option of the first expiry after `day`, as quoted now. {} when it cannot be had: the signal is recorded all the same."""
    try:
        from core.upstox_client import UpstoxClient, priority_scope
        from order_book_recorder import _universe

        sid = _universe()[symbol]
        client = UpstoxClient()
        leg_name = "ce" if side == "BUYING" else "pe"
        with priority_scope("low"):
            expiry = next(e for e in client.get_expiries(sid) if e > day)
            chain = client.get_option_chain(sid, expiry)
        strike, leg = min(((r["strike"], r[leg_name]) for r in chain["rows"] if r.get(leg_name)), key=lambda x: abs(x[0] - price))
        return {"option": f"{strike:g} {leg_name.upper()}", "expiry": expiry, "security_id": leg.get("security_id"), "opt_ltp": leg.get("ltp"),
                "opt_bid": leg.get("bid"), "opt_ask": leg.get("ask")}
    except Exception as error:                               # noqa: BLE001
        print(f"no quote for {symbol}: {type(error).__name__}: {str(error)[:120]}", flush=True)
        return {}


def load_record(day: str, root: Path = ROOT) -> list[dict[str, Any]]:
    try:
        with open(root / FOLDER / f"{day}.csv", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def _replace(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".tmp")
    partial.write_text(text, encoding="utf-8", newline="")
    os.replace(partial, target)


def one_pass(day: str, root: Path = ROOT, now: datetime | None = None, norm: Mapping[tuple[str, int], float] | None = None, get_quote=quote) -> list[dict[str, Any]]:
    now = now or datetime.now()
    norm = norm if norm is not None else norms(day, root)
    oi = futures_oi(day, root)
    oi_until = max((minute for _s, minute in oi), default=0)
    record = load_record(day, root)
    known = {(r["symbol"], r["side"]) for r in record}
    last: dict[str, float] = {}
    for path in sorted((root / "data" / "ticks" / day).glob("*.csv.gz")):
        symbol = path.name.split(".")[0]
        candles = ob_list.candles(path)
        if not candles:
            continue
        last[symbol] = candles[-1].close
        for found in signals(symbol, candles, norm, oi, oi_until):
            if (symbol, found["side"]) in known:
                continue
            end = found.pop("minute") + 5
            late = day != now.strftime("%Y-%m-%d") or now.hour * 60 + now.minute - end > LATE_AFTER
            row = {**{k: "" for k in FIELDS}, "day": day, **found, "candle_end": _hm(end), "found": now.strftime("%H:%M:%S"), "late": "yes" if late else ""}
            if not late:
                row.update(get_quote(symbol, found["side"], found["price"], day))
            record.append(row)
            known.add((symbol, found["side"]))
    record.sort(key=lambda r: (r["candle_end"], r["symbol"]))
    lines = [",".join(FIELDS)] + [",".join("" if r.get(k) is None else str(r.get(k, "")) for k in FIELDS) for r in record]
    _replace(root / FOLDER / f"{day}.csv", "\n".join(lines) + "\n")
    shown = []
    for r in record:
        price, current = float(r["price"]), last.get(r["symbol"])
        move = None if current is None else round((current / price - 1) * 100 * (1 if r["side"] == "BUYING" else -1), 2)
        shown.append({**r, "now": current, "move": move})
    _replace(root / FOLDER / "latest.json", json.dumps({"day": day, "updated": now.strftime("%H:%M:%S"), "rows": shown}))
    return record


def watch(root: Path = ROOT) -> None:
    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))                  # one watcher at a time
    except OSError:
        print("already running")
        return
    day = datetime.now().strftime("%Y-%m-%d")
    norm = norms(day, root)
    while datetime.now().strftime("%H:%M") < "15:31":
        if (root / "data" / "ticks" / day).is_dir():
            try:
                one_pass(day, root, norm=norm)
            except Exception as error:                       # noqa: BLE001 - one bad pass must not end the day's record
                print(f"pass failed: {type(error).__name__}: {str(error)[:200]}", flush=True)
        time.sleep(20)


def data(root: Path = ROOT, clock: float | None = None) -> dict[str, Any]:
    target = root / FOLDER / "latest.json"
    try:
        out = json.loads(target.read_text(encoding="utf-8"))
        out["watching"] = (clock or time.time()) - target.stat().st_mtime < 180
    except (OSError, ValueError):
        out = {"day": "", "updated": "", "rows": [], "watching": False}
    return out


PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Smart moves</title>
<style>
body{background:#07090f;color:#e7eefc;font:14px system-ui;margin:14px}a{color:#7dd3fc}
table{border-collapse:collapse;width:100%;margin-top:10px}td,th{border-bottom:1px solid #27334d;padding:7px 9px;text-align:right;white-space:nowrap}
th{color:#93a4c4;font-size:12px}td:nth-child(2),th:nth-child(2),td:first-child,th:first-child{text-align:left}
.up{color:#22c55e;font-weight:700}.down{color:#f4525f;font-weight:700}.note{color:#93a4c4;font-size:12px}
#dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#64748b;margin-right:6px}
</style></head><body>
<p><a href="/">&larr; Dashboard</a></p><h2 style="margin:4px 0">Smart moves <span class=note>watch only, no trade is taken from this page</span></h2>
<div class=note>A stock appears when one 5-minute candle breaks out with 3x its usual volume, one side pushing and futures open interest rising.
In testing, 5 big winners out of 127 made all the profit and most did not work. Not advice to buy.</div>
<p><span id=dot></span><span id=stamp>loading</span></p>
<div style="overflow-x:auto"><table><thead><tr><th>Known at</th><th>Stock</th><th>Sign</th><th>Price then</th><th>Price now</th><th>Move its way</th><th>Volume</th><th>One side</th><th>Futures OI</th><th>Option</th><th>Option then (bid / ask)</th></tr></thead><tbody id=list></tbody></table></div>
<script>
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const el=id=>document.getElementById(id);
async function load(){
 try{const d=await (await fetch("/api/smart-moves",{cache:"no-store"})).json();
  el("stamp").textContent=(d.day?`${d.day} - updated ${d.updated}`:"nothing recorded yet")+(d.watching?" - watching":" - watcher not running");
  el("dot").style.background=d.watching?"#22c55e":"#f4525f";
  el("list").innerHTML=d.rows.slice().reverse().map(r=>`<tr><td>${esc(r.candle_end)}${r.late?' <span class=note>(found later)</span>':''}</td>
<td><a href="/chart-lab?symbol=${encodeURIComponent(r.symbol)}">${esc(r.symbol)}</a></td><td class="${r.side=="BUYING"?"up":"down"}">${esc(r.side)}</td><td>${esc(r.price)}</td><td>${esc(r.now??"-")}</td>
<td class="${r.move>=0?"up":"down"}">${r.move===null?"-":(r.move>0?"+":"")+r.move+"%"}</td><td>${esc(r.volume_x)}x</td><td>${esc(r.side_share_pct)}%</td><td>+${esc(r.oi_chg_pct)}%</td>
<td>${esc(r.option||"-")}</td><td>${r.opt_ask?esc(r.opt_bid)+" / "+esc(r.opt_ask):"-"}</td></tr>`).join("")||'<tr><td colspan=11>No stock has shown all the signs yet.</td></tr>';
 }catch(e){el("stamp").textContent="connection lost, retrying";el("dot").style.background="#f4525f"}
 setTimeout(load,20000);
}
load();
</script></body></html>"""


def page() -> str:
    return PAGE


def main(argv: Sequence[str]) -> int:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    if "--watch" in argv:
        watch()
    elif "--once" in argv:
        days = [a for a in argv if a[:2] == "20"]
        record = one_pass(days[0] if days else ob_list.tick_days()[-1])
        print(len(record), "signals")
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
