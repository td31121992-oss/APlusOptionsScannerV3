"""Tomorrow's bias list from the latest NSE end-of-day file (READ ONLY, information only: nothing here allows, blocks or places a trade).

From data/nse_daily/summary/<day>.csv, after the close, two rules that held up in nse_daily_study.py (248 days, 49,880 stock-days, both halves of the dates):

    PUT_CALL_TOP   the stock's put / call open-interest ratio is in the top tenth of the day's stocks   -> next day tends UP   (+0.11% against the market median, day-level t=+4.1)
    BIG_BUILDUP    the stock moved 2% or more with futures open interest up 8% or more                   -> the move tends to CONTINUE next day (+0.24%, t=+2.4; weaker, fewer cases)

These are STOCK moves against the market median, small, and not option P&L. Stocks whose futures contract expires that day, or whose OI changed over 60%, are left out (roll noise).
    FALL_ON_DELIVERY  the stock fell 1% or more on delivery of at least 1.25x its own 20-day average                  -> next day tends to BOUNCE (about +0.19% against the market, t=-2.2 on the "more down" side, both halves; weak: about 14 rules were tried)

score_day() measures the rules forward: S04 = PUT_CALL_TOP + BIG_BUILDUP, S05 = FALL_ON_DELIVERY (kept apart so S04's record is not mixed): the signals from the previous file against the next file's close.
"""
from __future__ import annotations

import csv
import statistics as st
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
S04_RULES = ("PUT_CALL_TOP", "BIG_BUILDUP")
S05_RULES = ("FALL_ON_DELIVERY",)
DELIV_MIN_RATIO = 1.25


def _f(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def files(root: Path = ROOT) -> list[str]:
    return sorted(p.stem for p in (root / "data" / "nse_daily" / "summary").glob("20??-??-??.csv"))


def load(day: str, root: Path = ROOT) -> dict[str, dict[str, str]]:
    try:
        with (root / "data" / "nse_daily" / "summary" / f"{day}.csv").open(encoding="utf-8", newline="") as h:
            return {r["symbol"]: r for r in csv.DictReader(h)}
    except OSError:
        return {}


def avg_delivery(day: str, root: Path = ROOT) -> dict[str, float]:
    """symbol -> its average delivery % over the 20 files before `day` (needs 10 or more)."""
    days = [d for d in files(root) if d < day][-20:]
    acc: dict[str, list[float]] = {}
    for d in days:
        for s, r in load(d, root).items():
            v = _f(r.get("deliv_per"))
            if v:
                acc.setdefault(s, []).append(v)
    return {s: sum(v) / len(v) for s, v in acc.items() if len(v) >= 10}


def bias(day: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    days = files(root)
    day = day if day in days else (days[-1] if days else "")
    data = load(day, root) if day else {}
    out: dict[str, Any] = {"ok": bool(data), "day": day, "rows": []}
    if len(data) < 50:
        out["ok"] = False
        return out
    pcr = {s: float(r["put_oi"]) / float(r["call_oi"]) for s, r in data.items() if _f(r.get("put_oi")) and _f(r.get("call_oi"))}
    cut = sorted(pcr.values())[len(pcr) * 9 // 10] if len(pcr) >= 50 else None
    avg_dp = avg_delivery(day, root)
    for s, r in sorted(data.items()):
        c, pc, oi, doi = _f(r.get("close")), _f(r.get("prev_close")), _f(r.get("fut_oi")), _f(r.get("fut_oi_chg"))
        if not c or not pc or not oi or doi is None:
            continue
        px, oi_pct = (c / pc - 1) * 100, doi / max(oi - doi, 1) * 100
        if str(r.get("fut_expiry") or "")[:10] <= day or abs(oi_pct) > 60:
            continue
        rules = []
        if cut is not None and s in pcr and pcr[s] >= cut:
            rules.append(("PUT_CALL_TOP", "BULLISH"))
        if abs(px) >= 2 and oi_pct >= 8:
            rules.append(("BIG_BUILDUP", "BULLISH" if px > 0 else "BEARISH"))
        dp = _f(r.get("deliv_per"))
        if px <= -1 and dp and s in avg_dp and dp >= DELIV_MIN_RATIO * avg_dp[s]:
            rules.append(("FALL_ON_DELIVERY", "BULLISH"))
        for rule, side in rules:
            out["rows"].append({"symbol": s, "rule": rule, "side": side, "close": c, "px_pct": round(px, 2), "fut_oi_pct": round(oi_pct, 1), "pcr": round(pcr.get(s, 0), 2),
                                "delivery_pct": _f(r.get("deliv_per")), "turnover_cr": _f(r.get("turnover_cr"))})
    out["rows"].sort(key=lambda x: (["BIG_BUILDUP", "FALL_ON_DELIVERY", "PUT_CALL_TOP"].index(x["rule"]), -x["pcr"]))
    out["n"] = len(out["rows"])
    return out


def score_day(day: str, root: Path = ROOT, rules: tuple[str, ...] = S04_RULES) -> list[float]:
    """For the S04 watch: the signals built from the file BEFORE `day`, scored on `day`'s close against the previous close, minus the market median that day, in the signal's direction."""
    days = files(root)
    if day not in days or days.index(day) == 0:
        return []
    prev = days[days.index(day) - 1]
    now = load(day, root)
    rets = {}
    for s, r in now.items():
        c, pc = _f(r.get("close")), _f(r.get("prev_close"))
        if c and pc and abs(c / pc - 1) < 0.2:
            rets[s] = (c / pc - 1) * 100
    if len(rets) < 100:
        return []
    med = st.median(rets.values())
    seen: set[tuple[str, str]] = set()
    res = []
    for r in bias(prev, root)["rows"]:
        k = (r["symbol"], r["rule"])
        if r["rule"] in rules and r["symbol"] in rets and k not in seen:
            seen.add(k)
            res.append((1 if r["side"] == "BULLISH" else -1) * (rets[r["symbol"]] - med))
    return res


def payload(day: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    out = bias(day, root)
    out["days"] = files(root)[-10:][::-1]
    return out


HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Tomorrow's Bias</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:16px;background:#0b1220;color:#dbe4f3}h1{font-size:20px;margin:0 0 4px}.sub{color:#8da2c0;font-size:13px;margin-bottom:10px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:5px 8px;border-bottom:1px solid #1d2a44;text-align:right;white-space:nowrap}th{color:#8da2c0;background:#0b1220}
td:first-child,th:first-child,td.l,th.l{text-align:left}.up{color:#35d07f}.dn{color:#ff6b6b}select{background:#121c33;color:#dbe4f3;border:1px solid #2a3b5c;border-radius:5px;padding:3px 6px}
.note{color:#8da2c0;font-size:12px;margin-top:10px;max-width:980px;line-height:1.5}</style></head><body>
<h1>Tomorrow's bias (from the NSE end-of-day file)</h1><div class="sub" id="sub">loading...</div>
<div style="margin:8px 0"><label>File day <select id="day"></select></label></div>
<table><thead><tr><th class="l">Stock</th><th class="l">Rule</th><th class="l">Leans</th><th>Close</th><th>Day move %</th><th>Futures OI chg %</th><th>Put/call OI</th><th>Delivery %</th><th>Turnover cr</th></tr></thead><tbody id="b"></tbody></table>
<div class="note"><b>PUT_CALL_TOP</b>: the put/call open-interest ratio is in the top tenth of the day's stocks, and the next day tends UP (+0.11% against the market median, day-level t=+4.1, both halves of 248 days). <b>BIG_BUILDUP</b>: a 2%+ move with futures OI up 8%+ tends to continue (+0.25%, t=+2.3, weaker). <b>FALL_ON_DELIVERY</b>: fell 1%+ on delivery 1.25x its own 20-day average, tends to bounce (about +0.19%, t=-2.2 on the fall-continues side, both halves; the weakest of the three, 14 rules were tried). These are small stock moves against the market, not option P&amp;L; many stocks will go the other way. Forward watches S04 (first two rules) and S05 (the bounce rule) are collecting the real record. Information only.</div>
<script>
const $=id=>document.getElementById(id);const f=(x,d=2)=>x==null?'-':Number(x).toFixed(d);
async function load(){const q=$('day').value?'?day='+$('day').value:'';let D;try{D=await (await fetch('/api/daily-bias'+q)).json()}catch(e){$('sub').textContent='could not load';return}
 if(!D.ok){$('sub').textContent='no NSE file yet';return}
 if(!$('day').options.length)$('day').innerHTML=D.days.map(d=>`<option>${d}</option>`).join('');$('day').value=D.day;
 $('sub').textContent='Built from the '+D.day+' close - '+D.n+' signals for the next session';
 $('b').innerHTML=D.rows.map(r=>`<tr><td><b>${r.symbol}</b></td><td class="l">${r.rule}</td><td class="l ${r.side==='BULLISH'?'up':'dn'}">${r.side==='BULLISH'?'UP':'DOWN'}</td><td>${f(r.close)}</td><td class="${r.px_pct>=0?'up':'dn'}">${f(r.px_pct)}</td><td>${f(r.fut_oi_pct,1)}</td><td>${f(r.pcr)}</td><td>${f(r.delivery_pct,1)}</td><td>${f(r.turnover_cr,1)}</td></tr>`).join('')}
$('day').addEventListener('change',load);load();
</script></body></html>"""
