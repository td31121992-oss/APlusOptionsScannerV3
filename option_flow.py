"""Option Flow page data (READ ONLY, no Upstox call, no trading logic): where the option money is, calls against puts, strike by strike, and who looks to be pressing.

Source: the chain collector's saved captures, data/options_intelligence_upstox/<day>/option_chain_rows.csv.gz (nearest expiry, strikes around the money, per leg: last price, previous close,
open interest and its change from yesterday, day volume, bid / ask and their quantities). Only the LATEST in-session capture of each stock is used (the 09:14 pre-open capture still carries
yesterday's volume and is ignored), so what you see is the state at that capture - the page says when it was taken. A stock the collector has not reached since 09:15 is listed as "no data yet".

    premium traded     day volume x last price, per leg, in Rs crore (volume is in shares, as Upstox reports it)
    pressure per leg   from the day's price move (last price vs previous close) and the open-interest change (vs yesterday):
                           price up + OI up = long buildup (BUYING)      price up + OI down = short covering (BUYING)
                           price down + OI up = short buildup (SELLING / writing)   price down + OI down = long unwinding (SELLING)
                       weighted by the leg's premium traded. An estimate from the tape, not a buyer / seller tag.
    book pressure      bid quantity against ask quantity on the legs near the money (more bid = buyers waiting)
    reading            calls bought + puts sold = bullish, puts bought + calls sold = bearish; mixed otherwise
"""

from __future__ import annotations

import gzip
import csv
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "data" / "options_intelligence_upstox"
CR = 1e7
MIN_STAMP = "09:16"          # captures before this are the pre-open one (yesterday's volume)


def _f(v: Any) -> float:
    try:
        x = float(v)
        return x if x == x else 0.0
    except (TypeError, ValueError):
        return 0.0


def days(root: Path = ROOT) -> list[str]:
    base = root / "data" / "options_intelligence_upstox"
    try:
        return sorted((p.name for p in base.iterdir() if (p / "option_chain_rows.csv.gz").exists()), reverse=True)
    except OSError:
        return []


def load_latest(day: str, root: Path = ROOT) -> dict[str, list[dict[str, Any]]]:
    """{symbol: legs of its latest in-session capture}."""
    path = root / "data" / "options_intelligence_upstox" / day / "option_chain_rows.csv.gz"
    last: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as h:
            for r in csv.DictReader(h):
                if str(r.get("captured_at", ""))[11:16] < MIN_STAMP:
                    continue
                rows.append(r)
                if r["captured_at"] > last.get(r["symbol"], ""):
                    last[r["symbol"]] = r["captured_at"]
    except (OSError, EOFError):
        return {}
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["captured_at"] == last.get(r["symbol"]):
            out.setdefault(r["symbol"], []).append(r)
    return out


def leg(r: dict[str, Any]) -> dict[str, Any]:
    ltp, prev, vol = _f(r.get("ltp")), _f(r.get("previous_close")), _f(r.get("volume"))
    oi, doi = _f(r.get("oi")), _f(r.get("oi_change"))
    prem = vol * ltp
    chg = (ltp / prev - 1.0) * 100.0 if prev > 0 and ltp > 0 else None
    if chg is None or doi == 0 or abs(chg) < 0.05:
        kind = ""
    elif chg > 0:
        kind = "long buildup" if doi > 0 else "short covering"
    else:
        kind = "short buildup" if doi > 0 else "long unwinding"
    side = 0 if not kind else (1 if kind in ("long buildup", "short covering") else -1)
    return {"strike": _f(r.get("strike")), "side": r.get("side"), "ltp": ltp, "chg_pct": None if chg is None else round(chg, 1), "oi": oi, "oi_change": doi, "volume": vol,
            "prem_cr": prem / CR, "kind": kind, "dir": side, "bid_qty": _f(r.get("bid_qty")), "ask_qty": _f(r.get("ask_qty")), "iv": _f(r.get("iv"))}


def summarize(sym: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    legs = [leg(r) for r in rows]
    spot = _f(rows[0].get("spot")) if rows else 0.0
    ce, pe = [x for x in legs if x["side"] == "CE"], [x for x in legs if x["side"] == "PE"]
    ce_cr, pe_cr = sum(x["prem_cr"] for x in ce), sum(x["prem_cr"] for x in pe)
    near = sorted(legs, key=lambda x: abs(x["strike"] - spot))[:8] if spot else legs

    def net(side: list[dict[str, Any]]) -> float:                     # -1..1 share of the side's premium that looks bought minus sold
        w = sum(x["prem_cr"] for x in side if x["dir"])
        return sum(x["prem_cr"] * x["dir"] for x in side) / w if w > 0 else 0.0

    nc, np_ = net(ce), net(pe)
    bid, ask = sum(x["bid_qty"] for x in near), sum(x["ask_qty"] for x in near)
    score = (nc - np_) / 2.0                                           # calls bought + puts sold -> +1
    reading = "BULLISH" if score >= 0.25 else "BEARISH" if score <= -0.25 else "MIXED"
    return {"symbol": sym, "spot": spot, "captured_at": rows[0]["captured_at"] if rows else "", "expiry": rows[0].get("expiry") if rows else "", "ce_cr": round(ce_cr, 3), "pe_cr": round(pe_cr, 3),
            "total_cr": round(ce_cr + pe_cr, 3), "call_share": round(ce_cr / (ce_cr + pe_cr) * 100, 1) if ce_cr + pe_cr > 0 else None,
            "ce_oi_change": sum(x["oi_change"] for x in ce), "pe_oi_change": sum(x["oi_change"] for x in pe), "call_net": round(nc, 2), "put_net": round(np_, 2),
            "book_bid_share": round(bid / (bid + ask) * 100, 1) if bid + ask > 0 else None, "score": round(score, 2), "reading": reading, "legs": legs}


def insight(s: dict[str, Any]) -> list[str]:
    lines = []
    t = s["captured_at"][11:16]
    if s["total_cr"] <= 0:
        return [f"No option volume recorded yet in the {t} capture."]
    lines.append(f"At {t}: calls Rs {s['ce_cr']:.2f} cr vs puts Rs {s['pe_cr']:.2f} cr of premium traded ({s['call_share']:.0f}% calls).")

    def word(n: float, side: str) -> str:
        return f"{side} mostly BOUGHT" if n >= 0.25 else f"{side} mostly SOLD / written" if n <= -0.25 else f"{side} buying and selling about even"

    lines.append(f"Pressure: {word(s['call_net'], 'calls')}; {word(s['put_net'], 'puts')}. Reading: {s['reading']}.")
    top = sorted(s["legs"], key=lambda x: -x["prem_cr"])[:3]
    lines.append("Busiest strikes: " + ", ".join(f"{x['strike']:g} {x['side']} (Rs {x['prem_cr']:.2f} cr{', ' + x['kind'] if x['kind'] else ''})" for x in top) + ".")
    if s["book_bid_share"] is not None:
        lines.append(f"Order book near the money: {s['book_bid_share']:.0f}% of queued quantity is on the bid ({'buyers waiting' if s['book_bid_share'] >= 55 else 'sellers heavier' if s['book_bid_share'] <= 45 else 'balanced'}).")
    lines.append("An estimate from price, open interest and volume at one capture - not a buyer / seller tag.")
    return lines


def payload(day: str | None = None, symbol: str | None = None, root: Path = ROOT) -> dict[str, Any]:
    avail = days(root)
    day = day if day in avail else (avail[0] if avail else date.today().isoformat())
    latest = load_latest(day, root)
    summ = {sym: summarize(sym, rows) for sym, rows in latest.items()}
    stocks = [{k: v for k, v in s.items() if k != "legs"} for s in sorted(summ.values(), key=lambda s: -s["total_cr"])]
    out: dict[str, Any] = {"ok": True, "day": day, "days": avail[:10], "stocks": stocks, "n": len(stocks)}
    if not latest:
        out.update(ok=False, error="No in-session option chain capture for this day yet.")
    if symbol and symbol.upper() in summ:
        s = summ[symbol.upper()]
        by: dict[float, dict[str, Any]] = {}
        for x in s["legs"]:
            by.setdefault(x["strike"], {"strike": x["strike"]})[x["side"]] = x
        gex = None
        try:
            import gex_levels

            g = gex_levels.levels(day, root).get(s["symbol"])
            if g:
                gex = {"call_wall": g["call_wall"], "put_wall": g["put_wall"], "call_edge": g["call_wall_edge"], "put_edge": g["put_wall_edge"], "flip": g["flip"], "regime": g["regime"], "iv": round(g["atm_iv"] * 100), "table": gex_levels.strike_table(g)}
        except Exception:                                   # noqa: BLE001 - information only
            gex = None
        out["detail"] = {"gex": gex, "symbol": s["symbol"], "spot": s["spot"], "captured_at": s["captured_at"], "expiry": s["expiry"], "reading": s["reading"], "insight": insight(s),
                         "strikes": [by[k] for k in sorted(by)]}
    return out


HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Option Flow</title>
<style>:root{--bg:#0b1020;--card:#121a2d;--line:#27334d;--tx:#e7eefc;--mu:#8ea0bd;--up:#34d399;--dn:#f87171;--ac:#22d3ee}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.45 Segoe UI,Arial,sans-serif}
.wrap{max-width:1250px;margin:0 auto;padding:14px}h2{margin:18px 0 6px;font-size:16px}.sub{color:var(--mu);font-size:12px}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin:10px 0}
table{width:100%;border-collapse:collapse}th,td{padding:5px 8px;border-bottom:1px solid #1c2740;text-align:right;white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--mu);font-size:12px;cursor:default}
tr.row:hover{background:#16213a;cursor:pointer}.up{color:var(--up)}.dn{color:var(--dn)}select,input{background:var(--card);color:var(--tx);border:1px solid var(--line);border-radius:8px;padding:6px 8px}
.pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:700}.BULLISH{background:#10382b;color:var(--up)}.BEARISH{background:#3b1a1f;color:var(--dn)}.MIXED{background:#2a3350;color:#cbd5e1}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:900px){.two{grid-template-columns:1fr}}li{margin:3px 0}</style></head><body><div class="wrap">
<div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap"><b style="font-size:18px">Option Flow</b><select id="day"></select><input id="find" placeholder="stock..." size="10"><span class="sub" id="meta"></span></div>
<div class="sub">Premium traded = day volume x price, from the chain collector's latest in-session capture of each stock (nearest expiry, strikes around the money). Click a bubble or row for the strike-by-strike view. Estimates only: the buy / sell reading comes from the day's price move and open interest, so a stock that rallied all day will read bullish almost by definition - use it to see WHERE the money sits (strikes, calls vs puts), not as a signal.</div>
<div class="card"><b>Call vs put premium</b> <span class="sub">- right of the line = more call money, above it = more put money. Bubble size = total premium. Green = bullish reading, red = bearish.</span><div id="bub"></div></div>
<div class="card" id="det" style="display:none"></div>
<div class="card"><b>All stocks</b> <span class="sub">(largest premium first)</span><div style="overflow:auto;max-height:520px"><table><thead><tr><th>Stock</th><th>Capture</th><th>Calls cr</th><th>Puts cr</th><th>Call share</th><th>Call OI chg</th><th>Put OI chg</th><th>Calls bought-sold</th><th>Puts bought-sold</th><th>Bid share</th><th>Reading</th></tr></thead><tbody id="rows"></tbody></table></div></div>
</div><script>
var D=null,sel=null,NS="http://www.w3.org/2000/svg";
function $(i){return document.getElementById(i)}function n0(v){return v==null?"-":Number(v).toLocaleString("en-IN",{maximumFractionDigits:0})}function n2(v){return v==null?"-":Number(v).toFixed(2)}
function sg(v){return '<span class="'+(v>0?'up':v<0?'dn':'')+'">'+(v>0?'+':'')+n0(v)+'</span>'}
function load(sym){var q="/api/option-flow?day="+encodeURIComponent($("day").value||"")+(sym?"&symbol="+encodeURIComponent(sym):"");fetch(q,{cache:"no-store"}).then(function(r){return r.json()}).then(function(d){D=d;draw(d)})}
function draw(d){var s=$("day");if(!s.options.length)d.days.forEach(function(x){var o=document.createElement("option");o.value=o.textContent=x;s.appendChild(o)});s.value=d.day;
 $("meta").textContent=d.ok?(d.n+" stocks with in-session captures"):d.error;var f=($("find").value||"").toUpperCase(),st=d.stocks.filter(function(x){return !f||x.symbol.indexOf(f)>=0});
 $("rows").innerHTML=st.map(function(x){return '<tr class="row" onclick="load(\''+x.symbol+'\')"><td><b>'+x.symbol+'</b></td><td>'+x.captured_at.slice(11,16)+'</td><td>'+n2(x.ce_cr)+'</td><td>'+n2(x.pe_cr)+'</td><td>'+(x.call_share==null?'-':x.call_share.toFixed(0)+'%')+'</td><td>'+sg(x.ce_oi_change)+'</td><td>'+sg(x.pe_oi_change)+'</td><td>'+n2(x.call_net)+'</td><td>'+n2(x.put_net)+'</td><td>'+(x.book_bid_share==null?'-':x.book_bid_share.toFixed(0)+'%')+'</td><td><span class="pill '+x.reading+'">'+x.reading+'</span></td></tr>'}).join("");
 bubbles(st.filter(function(x){return x.total_cr>0}));if(d.detail)detail(d.detail)}
function el(p,n,a,t){var e=document.createElementNS(NS,n);for(var k in a)e.setAttribute(k,a[k]);if(t!=null)e.textContent=t;p.appendChild(e);return e}
function bubbles(st){var W=1180,H=420,L=56,B=34,T=10,R=14,b=$("bub");b.innerHTML="";var s=document.createElementNS(NS,"svg");s.setAttribute("viewBox","0 0 "+W+" "+H);s.style.width="100%";b.appendChild(s);if(!st.length){b.textContent="No data yet";return}
 var mx=Math.max.apply(null,st.map(function(x){return Math.max(x.ce_cr,x.pe_cr)}))*1.1||1,mt=Math.max.apply(null,st.map(function(x){return x.total_cr}))||1;
 function X(v){return L+v/mx*(W-L-R)}function Y(v){return H-B-v/mx*(H-B-T)}
 for(var i=0;i<=4;i++){var v=mx*i/4;el(s,"line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"#1c2740"});el(s,"text",{x:L-5,y:Y(v)+4,fill:"#8ea0bd","font-size":11,"text-anchor":"end"},v.toFixed(1));el(s,"text",{x:X(v),y:H-16,fill:"#8ea0bd","font-size":11,"text-anchor":"middle"},v.toFixed(1))}
 el(s,"line",{x1:X(0),y1:Y(0),x2:X(mx),y2:Y(mx),stroke:"#475569","stroke-dasharray":"4 4"});el(s,"text",{x:W/2,y:H-2,fill:"#8ea0bd","font-size":12,"text-anchor":"middle"},"Call premium traded (Rs cr)");el(s,"text",{x:12,y:H/2,fill:"#8ea0bd","font-size":12,transform:"rotate(-90 12 "+H/2+")","text-anchor":"middle"},"Put premium (Rs cr)");
 st.slice().sort(function(a,c){return c.total_cr-a.total_cr}).forEach(function(x){var r=5+Math.sqrt(x.total_cr/mt)*30,col=x.reading==="BULLISH"?"#34d399":x.reading==="BEARISH"?"#f87171":"#94a3b8";
  var c=el(s,"circle",{cx:X(x.ce_cr),cy:Y(x.pe_cr),r:r,fill:col,"fill-opacity":.35,stroke:col,"stroke-width":sel===x.symbol?3:1});c.style.cursor="pointer";c.onclick=function(){load(x.symbol)};var t=document.createElementNS(NS,"title");t.textContent=x.symbol+"  calls "+x.ce_cr.toFixed(2)+" cr, puts "+x.pe_cr.toFixed(2)+" cr, "+x.reading;c.appendChild(t);
  if(r>13)el(s,"text",{x:X(x.ce_cr),y:Y(x.pe_cr)+3,fill:"#e7eefc","font-size":10,"text-anchor":"middle","pointer-events":"none"},x.symbol.slice(0,9))})}
function gexBox(d){var g=d.gex;if(!g)return '<div class="sub">No GEX levels for this day.</div>';return '<div class="card" style="margin:0"><b>GEX levels</b> <span class="sub">(09:14 open interest; information only, a model)</span><div>Put wall <b>'+g.put_wall+(g.put_edge?'*':'')+'</b> &nbsp; Call wall <b>'+g.call_wall+(g.call_edge?'*':'')+'</b> &nbsp; Flip <b>'+(g.flip?Number(g.flip).toFixed(1):'-')+'</b></div><div class="sub">Net gamma '+(g.regime>0?'positive':'negative')+' (flat IV ~'+g.iv+'%). * = on the outermost strike kept, may lie further out. Tested on 26 days: no measurable effect on range or on trade results (gex_study.md).</div></div>'}
function gexTable(d){var g=d.gex,t=g&&g.table;if(!t)return '';var mx=1e-9;t.rows.forEach(function(r){mx=Math.max(mx,r.call_gex,-r.put_gex)});function cr(v){return (v>=0?'+':'-')+Math.abs(v).toFixed(2)}
 var h='<h2 style="margin-top:14px">GEX by strike <span class="sub">(Rs crore per 1% move, from the 09:14 open interest; information only, a model - tested on 26 days with no measurable effect)</span></h2><div class="sub" style="margin-bottom:6px">Spot '+t.spot+' | Net GEX <b class="'+(t.net_gex>=0?'up':'dn')+'">'+cr(t.net_gex)+'</b> | Call GEX '+cr(t.call_gex)+' | Put GEX '+cr(t.put_gex)+' | Total '+t.total_gex.toFixed(2)+' | Call/Put ratio '+(t.ratio==null?'-':t.ratio)+' | Call wall '+g.call_wall+' ('+(t.call_wall_dist>=0?'+':'')+t.call_wall_dist+'%) | Put wall '+g.put_wall+' ('+t.put_wall_dist+'%) | Flip '+(g.flip?Number(g.flip).toFixed(1):'-')+'</div>';
 h+='<table><thead><tr><th>Strike</th><th>Put OI</th><th>Put GEX</th><th style="text-align:center">Put | Call</th><th>Call GEX</th><th>Call OI</th><th>Net GEX</th></tr></thead><tbody>';
 t.rows.slice().reverse().forEach(function(r){var near=Math.abs(r.strike-t.spot)===Math.min.apply(null,t.rows.map(function(z){return Math.abs(z.strike-t.spot)})),w=r.strike===g.call_wall?' CALL WALL':r.strike===g.put_wall?' PUT WALL':'';
  h+='<tr'+(near?' style="background:#16213a"':'')+'><td style="font-weight:800">'+r.strike+(near?' (spot)':'')+'<span class="sub">'+w+' '+(r.dist_pct>=0?'+':'')+r.dist_pct+'%</span></td><td>'+Number(r.pe_oi).toLocaleString('en-IN')+'</td><td class="dn">'+r.put_gex.toFixed(2)+'</td><td style="text-align:center"><span style="display:inline-block;width:'+Math.round(-r.put_gex/mx*90)+'px;height:11px;background:#f87171;border-radius:3px 0 0 3px;vertical-align:middle"></span><span style="display:inline-block;width:'+Math.round(r.call_gex/mx*90)+'px;height:11px;background:#34d399;border-radius:0 3px 3px 0;vertical-align:middle"></span></td><td class="up">'+r.call_gex.toFixed(2)+'</td><td>'+Number(r.ce_oi).toLocaleString('en-IN')+'</td><td class="'+(r.net_gex>=0?'up':'dn')+'">'+cr(r.net_gex)+'</td></tr>'});
 return h+'</tbody></table>'}
function detail(d){sel=d.symbol;var c=$("det");c.style.display="";var mp=1e-9;d.strikes.forEach(function(k){["CE","PE"].forEach(function(s){if(k[s])mp=Math.max(mp,k[s].prem_cr)})});
 var h='<b style="font-size:16px">'+d.symbol+'</b> <span class="pill '+d.reading+'">'+d.reading+'</span> <span class="sub">spot '+n2(d.spot)+' | expiry '+d.expiry+' | capture '+d.captured_at.slice(11,16)+'</span><div class="two"><div><ul>'+d.insight.map(function(t){return '<li>'+t+'</li>'}).join("")+'</ul></div><div>'+gexBox(d)+'</div></div>';
 h+='<table><thead><tr><th>Puts: premium cr</th><th>Put pressure</th><th>Put OI chg</th><th>Put price</th><th style="text-align:center">Strike</th><th>Call price</th><th>Call OI chg</th><th>Call pressure</th><th style="text-align:left">Calls: premium cr</th></tr></thead><tbody>';
 d.strikes.forEach(function(k){var p=k.PE,c=k.CE,atm=Math.abs(k.strike-d.spot)===Math.min.apply(null,d.strikes.map(function(z){return Math.abs(z.strike-d.spot)}));
  function bar(x,left){if(!x)return"";var w=Math.round(x.prem_cr/mp*130);return left?'<div style="display:flex;justify-content:flex-end;align-items:center;gap:6px">'+x.prem_cr.toFixed(2)+'<span style="display:inline-block;height:12px;width:'+w+'px;background:#f87171;border-radius:3px"></span></div>':'<div style="display:flex;align-items:center;gap:6px"><span style="display:inline-block;height:12px;width:'+w+'px;background:#34d399;border-radius:3px"></span>'+x.prem_cr.toFixed(2)+'</div>'}
  function pr(x){return x&&x.kind?'<span class="'+(x.dir>0?'up':'dn')+'">'+x.kind+'</span>':'<span class="sub">-</span>'}
  function px(x){return x?n2(x.ltp)+(x.chg_pct==null?'':' <span class="'+(x.chg_pct>=0?'up':'dn')+'">('+(x.chg_pct>=0?'+':'')+x.chg_pct+'%)</span>'):'-'}
  h+='<tr'+(atm?' style="background:#16213a"':'')+'><td>'+bar(p,true)+'</td><td>'+pr(p)+'</td><td>'+(p?sg(p.oi_change):'')+'</td><td>'+px(p)+'</td><td style="text-align:center;font-weight:800">'+k.strike+(atm?' *':'')+'</td><td>'+px(c)+'</td><td>'+(c?sg(c.oi_change):'')+'</td><td>'+pr(c)+'</td><td style="text-align:left">'+bar(c,false)+'</td></tr>'});
 c.innerHTML=h+'</tbody></table><div class="sub" style="margin-top:6px">* = nearest to spot. OI change is against yesterday. Price change is against the previous close.</div>'+gexTable(d);c.scrollIntoView({block:"nearest"})}
$("day").onchange=function(){load(sel)};$("find").oninput=function(){if(D)draw(D)};load();setInterval(function(){load(sel)},60000);
</script></body></html>"""
