"""An "Indices" tab on the F&O Market Watch page (look only: no trading logic, no new data source).

The tab sits beside "Market Watch" and "Sector Performance". It swaps the stock table for a table of every index the main page's strip already shows (/api/indices: Nifty 50, Bank Nifty,
Fin Nifty, Midcap Select, Sensex, Nifty Next 50, India VIX and the sector / broad indices) with the last price, today's open, the change from yesterday's close, and the move from today's open.
India VIX is coloured the other way round (a rising VIX is the red one). Opening /fno-market-watch#indices lands on the tab. inject() returns the page unchanged when its anchors are missing.
"""

from __future__ import annotations

TAB_INACTIVE = "padding:8px 14px;border-radius:9px;border:1px solid #27334d;color:#e7eefc;background:#121a2d;font-weight:700;text-decoration:none"

TABLE = """<div class="tablewrap" id="idxwrap" style="display:none"><div class="sub" id="idxmeta" style="margin:2px 0 8px">Loading indices...</div><table><thead><tr><th>Index</th><th class="right">Last</th><th class="right">Open</th><th class="right">Prev Close</th><th class="right">Change</th><th class="right">From Prev Close %</th><th class="right">From Open %</th></tr></thead><tbody id="idxrows"></tbody></table></div>
"""

SCRIPT = r"""
var idxTimer=null;
function idxPct(v,inv){if(v==null)return '<span class="sub">-</span>';var up=inv?v<=0:v>=0;return '<span class="'+(up?'up':'down')+'">'+(v>=0?'+':'')+Number(v).toFixed(2)+'%</span>'}
function idxNum(v){return v==null||v<=0?'-':Number(v).toLocaleString('en-IN',{maximumFractionDigits:2})}
function idxDraw(d){var meta=document.getElementById('idxmeta'),body=document.getElementById('idxrows');if(!d||!d.ok){meta.textContent='Indices unavailable'+(d&&d.error?' ('+d.error+')':'');return}
 var html='',last='';d.rows.forEach(function(r){if(r.group!==last){last=r.group;html+='<tr><td colspan="7" class="sub" style="background:#0f1729;font-weight:800">'+(r.group==='main'?'MAIN INDICES':'SECTOR AND BROAD INDICES')+'</td></tr>'}
  var inv=r.name==='INDIA VIX',chg=r.change==null?'-':(r.change>=0?'+':'')+Number(r.change).toFixed(2);
  html+='<tr><td style="font-weight:800">'+r.name+'</td><td class="right">'+idxNum(r.ltp)+'</td><td class="right">'+idxNum(r.open)+'</td><td class="right">'+idxNum(r.prev_close)+'</td><td class="right '+(r.change==null?'':((inv?r.change<=0:r.change>=0)?'up':'down'))+'">'+chg+'</td><td class="right">'+idxPct(r.pct_prev,inv)+'</td><td class="right">'+idxPct(r.pct_open,inv)+'</td></tr>'});
 body.innerHTML=html;meta.textContent='Updated '+d.updated+(d.market_open?'':' (market closed)')+(d.prev_ready?'':' - loading yesterday\'s closes')+(d.stale?' - STALE':'')}
function idxLoad(){fetch('/api/indices',{cache:'no-store'}).then(function(r){return r.json()}).then(idxDraw).catch(function(){document.getElementById('idxmeta').textContent='Indices unavailable'})}
function showTab(t){var idx=t==='IDX';[].slice.call(document.querySelectorAll('.cards,.toolbar,.tablewrap')).forEach(function(e){e.style.display=(e.id==='idxwrap')===idx?'':'none'});
 var a=document.getElementById('tabMW'),b=document.getElementById('tabIDX'),base='padding:8px 14px;border-radius:9px;border:1px solid;font-weight:700;text-decoration:none;',on='border-color:#22d3ee;color:#9ffcff;background:#0f2730',off='border-color:#27334d;color:#e7eefc;background:#121a2d';
 a.style.cssText=base+(idx?off:on);b.style.cssText=base+(idx?on:off);
 if(idxTimer){clearInterval(idxTimer);idxTimer=null}if(idx){idxLoad();idxTimer=setInterval(idxLoad,5000)}
 try{history.replaceState(null,'',idx?'#indices':location.pathname)}catch(e){}return false}
if(location.hash==='#indices')showTab('IDX');
"""


def inject(html: str) -> str:
    market, end, footer = ">Market Watch</a>", "load();setInterval(load,5000)</script>", '<div class="footer">'
    if 'id="tabIDX"' in html or market not in html or end not in html or footer not in html:
        return html
    tab = f'<a href="#indices" id="tabIDX" onclick="return showTab(\'IDX\')" style="{TAB_INACTIVE}">Indices</a>'
    out = html.replace(market, f' id="tabMW" onclick="return showTab(\'MW\')">Market Watch</a>\n  {tab}', 1)
    out = out.replace(footer, TABLE + footer, 1)
    return out.replace(end, SCRIPT + end, 1)
