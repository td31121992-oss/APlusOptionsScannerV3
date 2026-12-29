"""The /ob-list dashboard page: every stock with a live order block, bullish and bearish. Watch only: it places, changes and blocks no trade.

Built from the recorded stock ticks (data/ticks/<day>/) as completed 5-minute candles of the previous day and today, with the same order block rule as Chart Lab.
Building reads ~100 MB, so it runs as a separate process (python ob_list.py) started by the page's data request, never more than one at a time, and only while the
page is open. Result: data/ob_list/latest.json.
"""

from __future__ import annotations

import csv
import gzip
import json
import os
import subprocess
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import order_block

ROOT = Path(__file__).resolve().parent
CACHE = Path("data") / "ob_list" / "latest.json"
REFRESH_SECONDS = 180
SPARK = 75
_BUILDER: subprocess.Popen | None = None


def tick_days(root: Path = ROOT) -> list[str]:
    return sorted(p.name for p in (root / "data" / "ticks").glob("20??-??-??") if p.is_dir() and next(p.glob("*.csv.gz"), None))


def candles(path: Path, until: int | None = None) -> list[SimpleNamespace]:
    """5-minute candles (09:15-15:25) from one tick file; `until` (minute of the day) leaves out the candle still forming."""
    bars: dict[int, list[float]] = {}                        # start minute -> [open, high, low, close, buy, sell, value, volume]
    last_volume: float | None = None
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    ts, price = row["ts"], float(row["ltp"])
                    minute = int(ts[:2]) * 60 + int(ts[3:5])
                except (KeyError, TypeError, ValueError):
                    continue
                try:
                    total = float(row.get("vol") or 0)
                except ValueError:
                    total = 0.0
                traded = max(total - last_volume, 0.0) if total and last_volume is not None else 0.0
                last_volume = total or last_volume
                start = minute // 5 * 5
                if price <= 0 or not 555 <= start <= 925 or (until is not None and start + 5 > until):
                    continue
                bar = bars.setdefault(start, [price, price, price, price, 0.0, 0.0, 0.0, 0.0])
                bar[1], bar[2], bar[3] = max(bar[1], price), min(bar[2], price), price
                try:
                    quantity = float(row.get("tq") or 0)
                except ValueError:
                    quantity = 0.0
                if row.get("side") == "B":
                    bar[4] += quantity
                elif row.get("side") == "S":
                    bar[5] += quantity
                bar[6] += price * traded
                bar[7] += traded
    except (OSError, EOFError, zlib.error):                  # still being written: keep the rows read so far
        pass
    return [SimpleNamespace(minute=m, open=b[0], high=b[1], low=b[2], close=b[3], buy=b[4], sell=b[5], value=b[6], volume=b[7]) for m, b in sorted(bars.items())]


def _hm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def setup(symbol: str, today: list[SimpleNamespace], before: list[SimpleNamespace]) -> dict[str, Any] | None:
    """The newest order block still standing for this stock, or None."""
    if not today:
        return None
    every = before + today
    found = []
    for direction, side in (("BULLISH", "bull"), ("BEARISH", "bear")):
        state = order_block.order_block_state(every, direction)
        if state["state"] != "NONE":
            found.append((state["age_bars"], side, state))
    if not found:
        return None
    age, side, state = min(found, key=lambda f: f[0])
    born = len(every) - 1 - age                              # the impulse candle: the block is known when it completes
    price = today[-1].close
    previous = before[-1].close if before else today[0].open
    volume = sum(c.volume for c in today)
    vwap = sum(c.value for c in today) / volume if volume else None
    buy, sell = sum(c.buy for c in today), sum(c.sell for c in today)
    low, high = state["zone_low"], state["zone_high"]
    away = 0.0 if low <= price <= high else (price - high if price > high else low - price) / price * 100
    return {"symbol": symbol, "side": side, "low": round(low, 2), "high": round(high, 2), "inside": state["state"] == "IN_FRESH_OB",
            "away": round(away, 2), "known": _hm(every[born].minute + 5), "earlier_day": born < len(before), "price": round(price, 2),
            "change": round((price / previous - 1) * 100, 2), "above_vwap": None if vwap is None else price > vwap,
            "buy_share": round(100 * buy / (buy + sell)) if buy + sell else None,
            "spark": [round(c.close, 2) for c in every[-SPARK:]]}


def traded_today(day: str, root: Path = ROOT) -> dict[str, str]:
    try:
        trades = json.loads((root / "data" / "reports" / "paper_trade_history.json").read_text(encoding="utf-8"))["paper_trades"]
    except (OSError, ValueError, KeyError):
        return {}
    return {str(t.get("symbol")): str(t.get("option_type") or "") for t in trades if str(t.get("entry_time") or "").startswith(day)}


def earlier_candles(day: str, root: Path = ROOT) -> dict[str, list[SimpleNamespace]]:
    """A finished day's candles for every stock. Read from its ticks once, then from data/ob_list/candles_<day>.json."""
    saved = root / CACHE.parent / f"candles_{day}.json"
    try:
        return {s: [SimpleNamespace(**c) for c in bars] for s, bars in json.loads(saved.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, TypeError):
        pass
    out = {p.name.split(".")[0]: candles(p) for p in sorted((root / "data" / "ticks" / day).glob("*.csv.gz"))}
    saved.parent.mkdir(parents=True, exist_ok=True)
    for old in saved.parent.glob("candles_*.json"):
        old.unlink(missing_ok=True)
    saved.write_text(json.dumps({s: [vars(c) for c in bars] for s, bars in out.items()}), encoding="utf-8")
    return out


def build(root: Path = ROOT, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now()
    days = tick_days(root)
    if not days:
        return {"day": "", "built": now.strftime("%H:%M:%S"), "rows": []}
    day, previous = days[-1], days[-2] if len(days) > 1 else None
    until = now.hour * 60 + now.minute if day == now.strftime("%Y-%m-%d") else None
    trades = traded_today(day, root)
    older = earlier_candles(previous, root) if previous else {}
    rows = []
    for path in sorted((root / "data" / "ticks" / day).glob("*.csv.gz")):
        symbol = path.name.split(".")[0]
        row = setup(symbol, candles(path, until), older.get(symbol, []))
        if row:
            row["traded"] = trades.get(symbol, "")
            rows.append(row)
    return {"day": day, "built": now.strftime("%H:%M:%S"), "rows": rows}


def write(root: Path = ROOT) -> Path:
    target = root / CACHE
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".tmp")
    partial.write_text(json.dumps(build(root)), encoding="utf-8")
    os.replace(partial, target)
    return target


def stale(root: Path = ROOT, clock: float | None = None) -> bool:
    """True when there is no list yet, or it is old AND ticks have arrived since it was built."""
    target = root / CACHE
    if not target.exists():
        return True
    built = target.stat().st_mtime
    if (clock or time.time()) - built < REFRESH_SECONDS:
        return False
    days = tick_days(root)
    return bool(days) and any(p.stat().st_mtime > built for p in (root / "data" / "ticks" / days[-1]).glob("*.csv.gz"))


def data(root: Path = ROOT) -> dict[str, Any]:
    """What the page shows: the saved list at once, with a rebuild started behind it when it is stale."""
    global _BUILDER
    running = _BUILDER is not None and _BUILDER.poll() is None
    if not running and stale(root):
        _BUILDER = subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        running = True
    try:
        out = json.loads((root / CACHE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        out = {"day": "", "built": "", "rows": []}
    out["building"] = running
    return out


PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Order blocks</title>
<style>
body{background:#07090f;color:#e7eefc;font:14px system-ui;margin:14px}a{color:#7dd3fc}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}
button,select,input{background:#121a2d;color:#e7eefc;border:1px solid #27334d;border-radius:999px;padding:7px 13px;font:inherit}
button.on{background:#e7eefc;color:#07090f;font-weight:700}
#live{margin-left:auto;color:#93a4c4}#dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#64748b;margin-right:6px}
#cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:10px}
.card{border:1px solid #27334d;border-radius:12px;padding:11px;background:linear-gradient(135deg,var(--tint),#0b1020 70%)}
.bull{--tint:#0d2b1d;--c:#22c55e}.bear{--tint:#31121a;--c:#f4525f}
.top{display:flex;justify-content:space-between;align-items:baseline}.sym{font-size:17px;font-weight:800;color:#e7eefc;text-decoration:none}
.chg{font-weight:800;font-size:17px}.up{color:#22c55e}.down{color:#f4525f}
.tag{display:inline-block;border-radius:6px;padding:2px 8px;font-size:11px;font-weight:800;margin-right:5px;background:#1d2740}
.side{background:var(--c);color:#07090f}
svg{width:100%;height:64px;margin:8px 0;display:block}
.facts{display:grid;grid-template-columns:1fr 1fr 1fr;gap:4px;color:#93a4c4;font-size:11px}.facts b{display:block;color:#e7eefc;font-size:13px}
</style></head><body>
<p><a href="/">&larr; Dashboard</a></p><h2 style="margin:4px 0">Order blocks <span style="color:#93a4c4;font-size:13px">watch only, no trade is taken from this page</span></h2>
<div style="color:#93a4c4;font-size:12px">In testing, an order block with VWAP and market direction did not make money on options. Treat a card as a chart to look at, not a signal.</div>
<div class=bar>
<button data-side="" class=on>All <span id=na></span></button><button data-side=bull>Bullish <span id=nu></span></button><button data-side=bear>Bearish <span id=nd></span></button>
<select id=sort><option value=known>Newest block first</option><option value=move>Biggest move first</option><option value=near>Price nearest the block</option></select>
<input id=findbox placeholder="Search stock">
<span id=live><span id=dot></span><span id=stamp>loading</span></span></div>
<div id=cards></div>
<script>
let rows=[],side="",day="";
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function spark(r){const v=r.spark,lo=Math.min(r.low,...v),hi=Math.max(r.high,...v),y=p=>60-(p-lo)/((hi-lo)||1)*56,x=i=>i/((v.length-1)||1)*300;
 return `<svg viewBox="0 0 300 64" preserveAspectRatio="none"><rect x="0" y="${y(r.high)}" width="300" height="${Math.max(2,y(r.low)-y(r.high))}" fill="var(--c)" opacity=".18"/>`
 +`<polyline fill="none" stroke="var(--c)" stroke-width="1.6" vector-effect="non-scaling-stroke" points="${v.map((p,i)=>x(i)+","+y(p)).join(" ")}"/></svg>`}
function draw(){
 const q=findbox.value.trim().toUpperCase(),key={known:r=>(r.earlier_day?"0":"1")+r.known,move:r=>Math.abs(r.change),near:r=>-r.away}[sort.value];
 na.textContent=rows.length;nu.textContent=rows.filter(r=>r.side=="bull").length;nd.textContent=rows.filter(r=>r.side=="bear").length;
 const list=rows.filter(r=>(!side||r.side==side)&&r.symbol.includes(q)).sort((a,b)=>key(b)>key(a)?1:key(b)<key(a)?-1:0);
 cards.innerHTML=list.map(r=>`<div class="card ${r.side}"><div class=top><a class=sym href="/chart-lab?symbol=${encodeURIComponent(r.symbol)}">${esc(r.symbol)}</a>
<span class="chg ${r.change>=0?"up":"down"}">${r.change>=0?"+":""}${r.change.toFixed(2)}%</span></div>
<div style="margin-top:6px"><span class="tag side">${r.side=="bull"?"BULLISH":"BEARISH"}</span>${r.inside?'<span class=tag>price in block</span>':''}${r.traded?`<span class=tag>traded ${esc(r.traded)}</span>`:''}</div>
${spark(r)}<div class=facts><div>Price<b>${r.price}</b></div><div>Block<b>${r.low} - ${r.high}</b></div><div>Known at<b>${r.earlier_day?"prev ":""}${esc(r.known)}</b></div>
<div>From block<b>${r.away?r.away+"%":"inside"}</b></div><div>VWAP<b>${r.above_vwap===null?"-":r.above_vwap?"above":"below"}</b></div><div>Buyers<b>${r.buy_share===null?"-":r.buy_share+"%"}</b></div></div></div>`).join("")||"<p>No stocks to show yet.</p>";
}
async function load(){
 try{const d=await (await fetch("/api/ob-list",{cache:"no-store"})).json();rows=d.rows;day=d.day;
  const today=new Date().toLocaleDateString("en-CA"),fresh=day==today;
  stamp.textContent=(day?`${day} - built ${d.built}`:"first build running")+(d.building?" - updating":"")+(day&&!fresh?" - last recorded day":"");
  dot.style.background=fresh?"#22c55e":"#64748b";draw();setTimeout(load,d.building?8000:30000);
 }catch(e){stamp.textContent="connection lost, retrying";dot.style.background="#f4525f";setTimeout(load,30000)}
}
document.querySelectorAll("button[data-side]").forEach(b=>b.onclick=()=>{side=b.dataset.side;document.querySelectorAll("button[data-side]").forEach(x=>x.classList.toggle("on",x===b));draw()});
sort.onchange=draw;findbox.oninput=draw;load();
</script></body></html>"""


def page() -> str:
    return PAGE


if __name__ == "__main__":
    print(write())
