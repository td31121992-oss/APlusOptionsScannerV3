"""Dashboard page /breakout-candidates (READ ONLY, information only): today's opening-range breakouts from breakout_candidates.py, best first. Nothing here trades."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import breakout_candidates as bc

ROOT = Path(__file__).resolve().parent


def payload(day: str | None = None, at: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    day = day or date.today().isoformat()
    rows = bc.scan(day, at or None, root)
    for r in rows:
        r.pop("tests", None)
    asof = max((r["time"] for r in rows), default="")
    return {"ok": True, "day": day, "as_of": asof, "now": datetime.now().strftime("%H:%M:%S"), "n": len(rows), "rows": rows,
            "rules": {"buffer": bc.BUFFER_PCT, "max_age": bc.MAX_AGE_MIN, "max_ext": bc.MAX_EXT_PCT, "min_vol": bc.MIN_VOL60_PCT}}


HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Breakout Candidates</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:16px;background:#0b1220;color:#dbe4f3}h1{font-size:20px;margin:0 0 4px}.sub{color:#8da2c0;font-size:13px;margin-bottom:10px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:5px 8px;border-bottom:1px solid #1d2a44;text-align:right;white-space:nowrap}th{color:#8da2c0;position:sticky;top:0;background:#0b1220;cursor:pointer}
td:first-child,th:first-child,td.l,th.l{text-align:left}.up{color:#35d07f}.dn{color:#ff6b6b}.ok{color:#35d07f}.no{color:#ff6b6b;opacity:.75}.pill{display:inline-block;padding:1px 7px;border-radius:9px;background:#1d2a44}
.bar{margin:8px 0;display:flex;gap:14px;flex-wrap:wrap;align-items:center}select,input{background:#121c33;color:#dbe4f3;border:1px solid #2a3b5c;border-radius:5px;padding:3px 6px}
.note{color:#8da2c0;font-size:12px;margin-top:10px;max-width:980px;line-height:1.5}</style></head><body>
<h1>Breakout candidates</h1><div class="sub" id="sub">loading...</div>
<div class="bar"><label>Show <select id="min"><option value="6">all 6 tests pass</option><option value="5" selected>5 or more</option><option value="4">4 or more</option><option value="0">every breakout</option></select></label>
<label>Side <select id="side"><option value="">both</option><option>BULLISH</option><option>BEARISH</option></select></label>
<label>Day <input id="day" type="date"></label><label>At <input id="at" size="5" placeholder="live"></label></div>
<table><thead><tr><th class="l">Stock</th><th class="l">Side</th><th class="l">Sector</th><th>Score</th><th>Broke at</th><th>Age (min)</th><th>Price</th><th>Level</th><th>Range %</th><th>Past level %</th><th>1-hr range %</th><th>Sector %</th><th class="l">Fails</th></tr></thead><tbody id="b"></tbody></table>
<div class="note">Opening range = first 15 minutes. Six tests: <b>fresh</b> (broke out within 30 minutes), <b>not extended</b> (within 1.0% of the level), <b>moving</b> (average 5-minute range of the last hour at least 0.40% from the 1-minute prices = the 0.69% of the trade tag), <b>wide range</b> (opening range at least 1.2%), <b>early</b> (broke out before 10:00), <b>sector agrees</b>. On the 46 saved days (7,970 first breakouts, stock moves only, no costs): all 6 tests pass = 178 events, +0.53% average to the close, 62% reached +0.7% before -0.7%, same in both halves; 5 or more = 1,700 events, +0.32%, 56%; all breakouts +0.12%, 52%. The wide-range and early tests were picked after looking at these same days, so only forward data proves them. Breakout-candle volume was tested on 14 days and told nothing. Information only.</div>
<script>
let D=null;const $=id=>document.getElementById(id);
function f(x,d=2){return x==null?'-':Number(x).toFixed(d)}
async function load(){const q=new URLSearchParams();if($('day').value)q.set('day',$('day').value);if($('at').value)q.set('at',$('at').value);
 try{D=await (await fetch('/api/breakout-candidates?'+q)).json()}catch(e){$('sub').textContent='could not load';return}draw()}
function draw(){if(!D||!D.ok){$('sub').textContent=(D&&D.error)||'no data';return}
 const m=+$('min').value,s=$('side').value;const R=D.rows.filter(r=>r.score>=m&&(!s||r.side===s));
 $('sub').textContent=D.day+' as of '+(D.as_of||'-')+' - '+D.n+' stocks beyond their opening range, '+R.length+' shown';
 $('b').innerHTML=R.map(r=>`<tr><td><b>${r.symbol}</b></td><td class="l ${r.side==='BULLISH'?'up':'dn'}">${r.side==='BULLISH'?'CALL side':'PUT side'}</td><td class="l">${r.sector}</td><td><span class="pill">${r.score}/4</span></td><td>${r.first_break}</td><td>${r.age_min}</td><td>${f(r.price)}</td><td>${f(r.level)}</td><td>${f(r.or_width)}</td><td>${f(r.ext_pct)}</td><td>${f(r.vol60)}</td><td class="${(r.sector_move||0)>=0?'up':'dn'}">${f(r.sector_move)}</td><td class="l no">${r.failed.join(', ')||'<span class=ok>none</span>'}</td></tr>`).join('')}
['min','side','day','at'].forEach(i=>$(i).addEventListener('change',()=>i==='min'||i==='side'?draw():load()));load();setInterval(()=>{if(!$('day').value&&!$('at').value)load()},30000);
</script></body></html>"""
