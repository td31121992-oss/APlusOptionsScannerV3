"""Bar replay for Chart Lab: play a recorded session candle by candle (read-only practice and review; nothing here places or changes a trade).

The server sends 1-minute candles (the chosen day plus a few earlier days for indicator warm-up), 5-minute buy / sell delta and the scanner's paper
trades on that stock. The browser shows only what had happened by the replay clock: every timeframe, indicator and smart-analysis overlay is rebuilt
from the cut-off candles, and a trade's marker appears only once the clock passes it. Candles come from data/ticks (tick_recorder.py).
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

WARMUP_DAYS = 5
TRADES = Path("data") / "reports" / "paper_trade_history.json"


def trades(symbol: str, day: str, root: Path, shift: int) -> list[dict[str, Any]]:
    try:
        rows = json.loads((root / TRADES).read_text(encoding="utf-8"))["paper_trades"]
    except (OSError, ValueError, KeyError):
        return []
    out = []
    for row in rows:
        if str(row.get("symbol")) != symbol or str(row.get("entry_time", ""))[:10] != day:
            continue
        stamp = lambda key: int(datetime.fromisoformat(row[key]).timestamp()) + shift if row.get(key) else None          # noqa: E731
        out.append({"entry": stamp("entry_time"), "exit": stamp("exit_time"), "option": f"{row.get('strike', 0):g}{row.get('option_type', '')}",
                    "buy": row.get("entry_price"), "sell": row.get("exit_price"), "pnl": row.get("net_pnl"), "bull": row.get("option_type") != "PE"})
    return sorted(out, key=lambda r: r["entry"])


def payload(symbol: str, day: str = "", root: Path | None = None) -> dict[str, Any]:
    import chart_lab as cl

    root = root or cl.ROOT
    symbol = str(symbol or "").upper()
    folder = root / "data" / "ticks"
    days = sorted(p.name for p in folder.glob("20??-??-??") if (p / f"{symbol}.csv.gz").exists()) if symbol.replace("&", "").replace("-", "").isalnum() else []
    if not days:
        return {"ok": False, "error": f"no recorded ticks for {symbol or 'this symbol'}"}
    day = day if day in days else days[-1]
    used = days[max(0, days.index(day) - WARMUP_DAYS):days.index(day) + 1]
    candles, delta = [], []
    for name in used:
        build = lambda name=name: (cl.recorded(symbol, "", 1, root, only=name), cl.delta_bars(symbol, name, root))          # noqa: E731
        ttl = 30 if name == datetime.now(cl.IST).date().isoformat() else 6 * 3600
        rows, bars = cl._ttl(("replay", str(root), symbol, name), ttl, build)
        candles += [{"t": r["t"] + cl.SHIFT, "o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"], "v": r["v"]} for r in rows]
        delta += bars
    return {"ok": True, "symbol": symbol, "day": day, "days": days[::-1], "candles": candles, "delta": delta, "trades": trades(symbol, day, root, cl.SHIFT)}


BAR_HTML = r"""<div class="bar" id="rpbar"><b>Replay</b><label class="sub">day <select id="rpday"><option value="">latest</option></select></label>
<label class="sub">from <input type="time" id="rpfrom" value="09:30" min="09:16" max="15:30"></label><button id="rpstart">Start replay</button>
<button id="rpback" title="one candle back (left arrow)">&#9664;</button><button id="rpplay">Play</button><button id="rpnext" title="one candle forward (right arrow)">&#9654;</button>
<label class="sub">speed <select id="rpspeed"><option value="2000">slow</option><option value="1000" selected>1 candle a second</option><option value="400">fast</option><option value="150">very fast</option></select></label>
<button id="rpstop">Back to live</button><span id="rpinfo" style="font-weight:700;color:#ffd166"></span></div>"""

JS = r"""<script>
var RP={on:false,d:null,T:0,timer:null,live:null};
function rpStep(){return S.tf==="1d"?900:DUR[S.tf]}
function rpBase(){var d=RP.d.day;return Date.parse(d+"T00:00:00Z")/1000}
function rpResample(rows,tf){var out=[],cur=null,sec=DUR[tf];rows.forEach(function(r){var mid=r.t-(r.t%86400),start=tf==="1d"?mid:mid+33300+Math.floor((r.t-mid-33300)/sec)*sec;
 if(!cur||cur.k!==start){cur={k:start,t:tf==="1d"?day(r.t):start,day:day(r.t),o:r.o,h:r.h,l:r.l,c:r.c,v:r.v};out.push(cur)}else{cur.h=Math.max(cur.h,r.h);cur.l=Math.min(cur.l,r.l);cur.c=r.c;cur.v+=r.v}});return out}
function rpMarkers(){if(!RP.on||!RP.d)return[];var cs=S.data[S.tf]||[],m=[];function at(t){for(var i=cs.length-1;i>=0;i--)if(tnum(cs[i].t)<=t)return cs[i].t;return null}
 RP.d.trades.forEach(function(x){if(x.entry<RP.T){var a=at(x.entry);if(a!=null)m.push({time:a,position:x.bull?"belowBar":"aboveBar",color:"#ffd166",shape:x.bull?"arrowUp":"arrowDown",text:"BUY "+x.option+" @"+x.buy})}
  if(x.exit&&x.exit<RP.T){var b=at(x.exit);if(b!=null)m.push({time:b,position:x.bull?"aboveBar":"belowBar",color:x.pnl>=0?"#2ecc71":"#ff6363",shape:"circle",text:"EXIT @"+x.sell+" ("+(x.pnl>=0?"+":"")+Math.round(x.pnl)+")"})}});return m}
function rpApply(){var rows=RP.d.candles.filter(function(r){return r.t<RP.T});S.data={};TFL.forEach(function(tf){S.data[tf]=rpResample(rows,tf)});
 S.delta={bars:RP.d.delta.filter(function(b){return b.t+300<=RP.T})};S.fx={};render();
 var hm=new Date(RP.T*1000).toISOString().slice(11,16),last=rows.length?rows[rows.length-1].c:0,done=RP.d.trades.filter(function(x){return x.exit&&x.exit<RP.T}),net=done.reduce(function(s,x){return s+x.pnl},0),open=RP.d.trades.filter(function(x){return x.entry<RP.T&&!(x.exit&&x.exit<RP.T)}).length;
 document.getElementById("meta").textContent="REPLAY "+RP.d.symbol+" "+RP.d.day+" "+S.tf;
 document.getElementById("rpinfo").textContent=hm+" · "+last.toFixed(2)+(RP.d.trades.length?" · scanner trades: "+open+" open, "+done.length+" closed ("+(net>=0?"+":"")+Math.round(net)+")":" · no scanner trade on this stock this day")}
function rpMove(n){if(!RP.on)return false;var lo=rpBase()+556*60,hi=rpBase()+930*60,step=rpStep(),start=rpBase()+555*60;
 var k=Math.round((RP.T-start)/step)+n,next=Math.min(hi,Math.max(lo,start+k*step));if(next===RP.T)return false;RP.T=next;rpApply();return true}
function rpPause(){clearInterval(RP.timer);RP.timer=null;document.getElementById("rpplay").textContent="Play"}
function rpPlay(){if(!RP.on)return;if(RP.timer){rpPause();return}document.getElementById("rpplay").textContent="Pause";RP.timer=setInterval(function(){if(!rpMove(1))rpPause()},+document.getElementById("rpspeed").value)}
function rpStart(){rpPause();var from=(document.getElementById("rpfrom").value||"09:30").split(":");document.getElementById("rpinfo").textContent="loading...";
 return fetch("/api/chart-lab-replay?symbol="+S.sym+"&day="+document.getElementById("rpday").value,{cache:"no-store"}).then(function(r){return r.json()}).then(function(d){if(!d.ok)throw new Error(d.error||"no data");
  RP.d=d;RP.on=true;var sel=document.getElementById("rpday");sel.innerHTML=d.days.map(function(x){return '<option'+(x===d.day?' selected':'')+'>'+x+'</option>'}).join("");
  RP.T=rpBase()+Math.min(930,Math.max(556,+from[0]*60+ +from[1]))*60;document.getElementById("fresh").textContent="";rpApply()}).catch(function(e){document.getElementById("rpinfo").textContent=String(e.message||e)})}
(function(){var _need=need,_load=load,_fresh=fresh;
 need=function(tf){if(RP.on)return Promise.resolve(S.data[tf]);return _need(tf).then(function(x){if(RP.on)rpApply();return x})};
 load=function(){if(!RP.on)return _load.apply(null,arguments);if(RP.d.symbol!==S.sym)return rpStart();rpApply();return Promise.resolve()};
 fresh=function(){if(!RP.on)_fresh()};
 document.getElementById("rpstart").onclick=rpStart;document.getElementById("rpplay").onclick=rpPlay;
 document.getElementById("rpback").onclick=function(){rpPause();rpMove(-1)};document.getElementById("rpnext").onclick=function(){rpPause();rpMove(1)};
 document.getElementById("rpspeed").onchange=function(){if(RP.timer){rpPause();rpPlay()}};
 document.getElementById("rpday").onchange=function(){if(RP.on)rpStart()};
 document.getElementById("rpstop").onclick=function(){if(!RP.on)return;rpPause();RP.on=false;RP.d=null;document.getElementById("rpinfo").textContent="";S.data={};load()};
 document.addEventListener("keydown",function(e){if(!RP.on||/INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;if(e.key==="ArrowRight"||e.key==="ArrowLeft"){e.preventDefault();rpPause();rpMove(e.key==="ArrowRight"?1:-1)}})})();
</script>"""
