"""Mobile-first "Positions" panel that looks like a broker app (Zerodha / Dhan / Upstox style) for the paper trades.

Served by the dashboard at /positions and fed by /api/snapshot every few seconds. It is PAPER data and says so on screen.
Open positions have two manual controls (expand a card): set a tighter stop-loss, and Exit now. Both only queue a command for the
scanner's paper journal (manual_orders.py); no broker is involved.
"""

POSITIONS_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>APlus Positions</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0b1020">
<style>
:root{--bg:#0b1020;--panel:#121a2d;--panel2:#18223a;--line:#27334d;--text:#e7eefc;--muted:#8ea0bd;--green:#2ecc71;--red:#ff6363;--blue:#4c8dff}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);font:15px/1.35 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:560px;margin:0 auto;padding:0 14px calc(90px + env(safe-area-inset-bottom))}
header{position:sticky;top:0;z-index:5;background:var(--bg);padding:14px 0 10px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line)}
header h1{font-size:20px;margin:0;font-weight:800}.badge{background:#2a3350;color:#9fb3ff;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:800;letter-spacing:.4px}
.sub{color:var(--muted);font-size:12px}
.summary{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:16px;margin:14px 0}
.summary .big{font-size:34px;font-weight:800;margin:2px 0 6px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px;margin-top:8px}
.grid div span{display:block;color:var(--muted);font-size:12px}.grid div b{font-size:16px}
.pos{color:var(--green)}.neg{color:var(--red)}
.tabs{display:flex;gap:8px;margin:6px 0 12px}.tab{flex:1;text-align:center;padding:9px 6px;border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--muted);font-weight:700;font-size:14px;cursor:pointer}
.tab.on{background:var(--blue);border-color:var(--blue);color:#fff}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:13px 14px;margin-bottom:10px}
.row{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.name{font-weight:800;font-size:16px}.tag{font-size:11px;font-weight:800;border-radius:6px;padding:2px 6px;margin-left:6px;vertical-align:middle}
.tag.buy{background:#12351f;color:var(--green)}.tag.sell{background:#3a1717;color:var(--red)}.tag.mis{background:#2a3350;color:#9fb3ff}
.pnl{font-weight:800;font-size:19px;white-space:nowrap}.small{color:var(--muted);font-size:12.5px}.mid{margin:7px 0 4px}
.detail{display:none;margin-top:9px;padding-top:9px;border-top:1px dashed var(--line);font-size:12.5px;color:var(--muted)}.card.open .detail{display:block}
.detail div{display:flex;justify-content:space-between;padding:2px 0}.detail b{color:var(--text);font-weight:600}
.by{font-weight:700;color:#9fb3ff;margin-top:1px}.foot{text-align:center;color:var(--muted);font-size:12px;padding:18px 0 6px}.foot b{color:var(--text)}
.empty{text-align:center;color:var(--muted);padding:40px 0}
.ctl{margin-top:10px;padding-top:10px;border-top:1px dashed var(--line)}.ctl .line{display:flex;gap:8px;align-items:center;margin-top:6px;flex-wrap:wrap}
.ctl input{flex:1;min-width:90px;background:#0e1527;border:1px solid var(--line);color:var(--text);border-radius:9px;padding:9px 10px;font-size:15px}
.ctl button{border:0;border-radius:9px;padding:9px 12px;font-weight:800;font-size:14px;cursor:pointer;color:#fff;background:var(--blue)}
.ctl button.red{background:#c23b3b}.ctl button.grey{background:#2a3350;color:#cdd7ee}.ctl .msg{font-size:12.5px;margin-top:6px;color:var(--muted)}
.ctl select{background:#0e1527;border:1px solid var(--line);color:var(--text);border-radius:9px;padding:9px 8px;font-size:14px}.ctl .chip{padding:6px 9px;font-size:12.5px}.preview{margin-top:6px}
.detail div.ctl{display:block}.detail .ctl div{display:block;padding:0}.detail .ctl .line{display:flex;padding:0}.detail .ctl .chips{flex-wrap:wrap}.detail .ctl b{color:var(--text)}
.pend{color:#ffb454;font-weight:800;font-size:11px;margin-left:6px}
nav{position:fixed;left:0;right:0;bottom:0;background:#0e1527;border-top:1px solid var(--line);display:flex;justify-content:space-around;padding:8px 0 calc(8px + env(safe-area-inset-bottom))}
nav a{color:var(--muted);text-decoration:none;font-size:12px;font-weight:700;text-align:center;flex:1}nav a.on{color:var(--blue)}
</style></head><body><div class="wrap">
<header><div><h1>Positions</h1><div class="sub" id="asof">loading...</div><div class="sub by">Managed by Mr. Darpan Bobhate</div></div><span class="badge">PAPER</span></header>
<div class="summary"><div class="row"><div class="sub">Total P&amp;L (today) &middot; <span id="npos">-</span> positions</div><div class="badge" id="share" style="cursor:pointer">Share</div></div><div class="big" id="total">-</div>
<div class="grid"><div><span>Open P&amp;L</span><b id="openpnl">-</b></div><div><span>Closed P&amp;L</span><b id="closedpnl">-</b></div>
<div><span>Capital deployed</span><b id="cap">-</b></div><div><span>Win rate (closed)</span><b id="wr">-</b></div></div></div>
<div class="tabs"><div class="tab on" data-t="OPEN" id="tOPEN">Open</div><div class="tab" data-t="CLOSED" id="tCLOSED">Closed</div><div class="tab" data-t="ALL" id="tALL">All</div></div>
<div class="tabs" id="flt"><div class="tab on" data-p="ALL" id="pALL">All</div><div class="tab" data-p="PROFIT" id="pPROFIT">In profit</div><div class="tab" data-p="LOSS" id="pLOSS">In loss</div></div>
<div id="list"></div>
<div class="foot">APlus Software &middot; Managed by <b>Mr. Darpan Bobhate</b><br>(F&amp;O Trader with 7 years of experience)</div>
</div>
<nav><a href="/" >Dashboard</a><a href="/positions" class="on">Positions</a><a href="/control-room">Control room</a><a href="/alerts">Alerts</a></nav>
<script>
var tab="OPEN",pf="ALL",data=null,openIds={};
function inr(n,d){n=Number(n)||0;return(n<0?"-":"")+"₹"+Math.abs(n).toLocaleString("en-IN",{minimumFractionDigits:d==null?2:d,maximumFractionDigits:d==null?2:d})}
function pe(v,e){v=Number(v);e=Number(e);if(!(v>0)||!(e>0))return "";var p=(v/e-1)*100;return '<span class="'+(p>=0?"pos":"neg")+'">('+(p>=0?"+":"")+p.toFixed(1)+'%)</span>'}
function ageTxt(m){m=Number(m);return m>=60?Math.floor(m/60)+"h "+String(m%60).padStart(2,"0")+"m":m+"m"}
function cls(n){return Number(n)>=0?"pos":"neg"}
function sgn(n){n=Number(n)||0;return(n>0?"+":"")+n.toFixed(2)}
function expiry(e){if(!e)return"";var m=["JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC"],p=String(e).slice(0,10).split("-");return p.length==3?(p[2]+" "+m[Number(p[1])-1]):""}
function holdHint(x){
 if(!x||x.high_age_min==null||x.from_high_pct==null)return "";
 var m=Number(x.high_age_min),f=Number(x.from_high_pct),age=m>=60?Math.floor(m/60)+"h "+String(m%60).padStart(2,"0")+"m":m+"m";
 if(f>-0.05)return "At the option's high right now.";
 var st=x.stock_since_high_pct==null?"":" Stock "+(x.stock_since_high_pct>=0?"+":"")+Number(x.stock_since_high_pct).toFixed(2)+"% since the high.";
 var tail=x.high_state==="MELTING"?" The stock has not moved against you, so the premium is melting - consider tightening the stop or exiting.":(x.high_state==="STOCK_REVERSING"?" The stock has turned against you.":"");
 return "Peak was "+age+" ago, option is "+Math.abs(f).toFixed(1)+"% below it."+st+tail}
function gapLine(x){var h=Number(x.high),l=Number(x.last),e=Number(x.entry),q=Number(x.qty)||0;
 if(x.status!=="OPEN"||!(h>0)||!(l>0)||!(e>0)||l>=h)return "";
 var g=h-l;return 'Gap to high <b style="color:var(--text)">&#8377;'+g.toFixed(2)+'</b> ('+(g/h*100).toFixed(1)+'% of high) &middot; <b style="color:var(--text)">&#8377;'+Math.round(g*q).toLocaleString("en-IN")+'</b> given back &middot; '+(g/e*100).toFixed(1)+' pts'}
function needText(x){if(!x||x.status!=="OPEN"||x.need10==null)return "";
 return '<br><span style="color:var(--muted)" title="How far the stock must move in our favour for the option to gain 10 / 20 / 30% (time decay ignored)">Stock needs +'+x.need10+'% / +'+x.need20+'% / +'+x.need30+'% for option +10 / 20 / 30%</span>'}
function slText(x){if(!x||!x.cur_sl)return x&&x.sl?'SL '+Number(x.sl).toFixed(2):'';
 var s=Number(x.start_sl),c=Number(x.cur_sl),p=Number(x.sl_vs_entry_pct),col=p>=0?"#17c964":(c>s+0.004?"#ffb454":"var(--muted)");
 return 'Stop <span style="color:var(--muted)">'+s.toFixed(2)+'</span> &rarr; <b style="color:'+col+'">'+c.toFixed(2)+'</b> <span style="color:'+col+'">'+(x.sl_label||"")
  +(p!==0?" ("+(p>0?"+":"")+p+"%)":"")+'</span>'+(x.status==="OPEN"&&x.sl_next?'<br><span style="color:var(--muted)">next: '+x.sl_next+'</span>':"")+needText(x)}
function holdColor(x){return x&&x.high_state==="STOCK_REVERSING"?"#ff6363":(x&&x.high_state==="MELTING"?"#ffb454":"#8ea0bd")}
function ctl(x){
 var cur=Number(x.cur_sl)||Math.max(Number(x.sl)||0,Number(x.ladder_stop)||0),entry=Number(x.entry)||0,last=Number(x.last)||0;
 return '<div class="ctl" data-id="'+x.id+'" data-entry="'+entry+'" data-cur="'+cur+'" data-last="'+last+'">'
  +'<div class="line" style="justify-content:space-between"><span>Entry <b>'+entry.toFixed(2)+'</b></span><span>Last <b>'+last.toFixed(2)+'</b></span><span>Current stop <b>'+(cur?cur.toFixed(2):"-")+'</b></span></div>'
  +(x.manual_stop?'<div class="line"><span>Your manual stop <b>'+Number(x.manual_stop).toFixed(2)+'</b> ('+((Number(x.manual_stop)/entry-1)*100).toFixed(1)+'% from entry)</span></div>':'')
  +'<div class="line"><input type="number" inputmode="decimal" step="0.5" min="0" placeholder="Stop %" class="pctin">'
  +'<select class="dirsel"><option value="below">% below entry</option><option value="above">% above entry (lock profit)</option></select></div>'
  +'<div class="line chips"><button class="grey chip" data-d="below" data-p="5">5% below</button><button class="grey chip" data-d="below" data-p="10">10% below</button>'
  +'<button class="grey chip" data-d="below" data-p="15">15% below</button><button class="grey chip" data-d="above" data-p="0">At entry</button><button class="grey chip" data-d="above" data-p="3">+3%</button></div>'
  +(holdHint(x)?'<div class="small" style="margin-top:6px;color:'+holdColor(x)+'">'+holdHint(x)+'</div>':'')
  +'<div class="preview small">Type a % to see the stop price for this trade.</div>'
  +'<div class="line"><button class="setstop">Set stop</button>'+(x.manual_stop?'<button class="grey clrstop">Clear</button>':'')+'</div>'
  +'<div class="line"><button class="red exitnow">Exit now at market</button></div>'
  +(data&&data.manual_ready===false?'<div class="msg" style="color:#ffb454">Manual controls are NOT active yet: the running scanner has not loaded them (needs a restart). Commands are refused until then.</div>':'')
  +'<div class="msg">A manual stop can only tighten risk (above the current stop, below the last price). Paper trade; applies at the next position update.</div></div>'}
function stopPrice(box){
 var p=parseFloat(box.querySelector(".pctin").value),d=box.querySelector(".dirsel").value,e=Number(box.getAttribute("data-entry"));
 if(!(p>=0)||!(e>0))return null;var v=e*(1+(d==="above"?1:-1)*p/100);return Math.round(v/0.05)*0.05}
function preview(box){
 var v=stopPrice(box),pv=box.querySelector(".preview"),cur=Number(box.getAttribute("data-cur")),last=Number(box.getAttribute("data-last")),e=Number(box.getAttribute("data-entry"));
 if(v==null){pv.textContent="Type a % to see the stop price for this trade.";pv.style.color="";return}
 var risk=(v/e-1)*100,txt="Stop = "+v.toFixed(2)+" ("+(risk>=0?"+":"")+risk.toFixed(1)+"% from entry "+e.toFixed(2)+")",bad="";
 if(v<=cur)bad="Not allowed: must be above the current stop "+cur.toFixed(2)+" (a manual stop can only tighten).";
 else if(last>0&&v>=last)bad="Too high: the last price is "+last.toFixed(2)+". Use Exit now to leave at the market.";
 pv.textContent=bad?txt+" - "+bad:txt+" - this is "+((1-v/last)*100).toFixed(1)+"% below the last price.";pv.style.color=bad?"#ff6363":"#2ecc71"}
function act(url,body,box){var m=box.querySelector(".msg");m.textContent="Sending...";
 fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}).then(function(r){return r.json()}).then(function(d){m.textContent=d.message||"Done";m.style.color=d.ok?"#2ecc71":"#ff6363";if(d.ok)setTimeout(load,1500)}).catch(function(){m.textContent="Could not reach the dashboard.";m.style.color="#ff6363"})}
function render(){
 if(!data)return;var rows=data.rows||[];
 var open=rows.filter(function(x){return x.status==="OPEN"}),closed=rows.filter(function(x){return x.status==="CLOSED"});
 var t=document.getElementById("total");t.textContent=inr(data.total_pnl);t.className="big "+cls(data.total_pnl);
 var o=document.getElementById("openpnl");o.textContent=inr(data.open_pnl);o.className=cls(data.open_pnl);
 var c=document.getElementById("closedpnl");c.textContent=inr(data.closed_pnl);c.className=cls(data.closed_pnl);
 document.getElementById("npos").textContent=data.trade_count||0;document.getElementById("cap").textContent=inr(data.capital,0);document.getElementById("wr").textContent=(data.win_rate||0)+"%";
 document.getElementById("asof").textContent=(data.trading_day||"")+", "+(data.trading_date||"")+" - updated "+(data.updated_at||"");
 document.getElementById("tOPEN").textContent="Open ("+open.length+")";document.getElementById("tCLOSED").textContent="Closed ("+closed.length+")";
 ["OPEN","CLOSED","ALL"].forEach(function(k){document.getElementById("t"+k).className="tab"+(tab===k?" on":"")});
 var show=tab==="OPEN"?open:tab==="CLOSED"?closed:rows;
 var nP=show.filter(function(x){return Number(x.pnl)>0}).length,nL=show.filter(function(x){return Number(x.pnl)<0}).length;
 document.getElementById("pALL").textContent="All ("+show.length+")";document.getElementById("pPROFIT").textContent="In profit ("+nP+")";document.getElementById("pLOSS").textContent="In loss ("+nL+")";
 ["ALL","PROFIT","LOSS"].forEach(function(k){document.getElementById("p"+k).className="tab"+(pf===k?" on":"")});
 if(pf==="PROFIT")show=show.filter(function(x){return Number(x.pnl)>0});if(pf==="LOSS")show=show.filter(function(x){return Number(x.pnl)<0});
 if(!show.length){document.getElementById("list").innerHTML='<div class="empty">No '+(tab==="ALL"?"":tab.toLowerCase()+" ")+'positions</div>';return}
 document.getElementById("list").innerHTML=show.map(function(x){
  var bull=/BULL/i.test(x.side||""),opt=(String(x.side||"").split(" ").pop()||""),pnl=Number(x.pnl)||0,isOpen=x.status==="OPEN";
  var label=x.symbol+" "+(x.strike?String(Number(x.strike)):"")+" "+opt;
  var exp=expiry(x.expiry),qty=Number(x.qty)||0;
  var last=isOpen?x.last:(x.exit_price||x.last);
  return '<div class="card'+(openIds[x.id]?" open":"")+'" data-id="'+x.id+'">'
  +'<div class="row"><div><span class="name">'+label+'</span><span class="tag buy">BUY</span><span class="tag mis">MIS</span>'+(x.manual_exit_pending?'<span class="pend">EXIT PENDING</span>':'')+(isOpen&&x.manual_stop?'<span class="pend">MANUAL SL '+Number(x.manual_stop).toFixed(2)+'</span>':'')+'</div><div class="pnl '+cls(pnl)+'">'+inr(pnl)+'</div></div>'
  +'<div class="small">'+(exp?exp+" expiry - ":"")+(bull?"bullish view":"bearish view")+(x.sector&&x.sector!=="-"?" - "+x.sector:"")+(isOpen?"":" - "+(x.exit_reason||"closed"))+'</div>'
  +'<div class="row mid"><div class="small">Qty <b style="color:var(--text)">'+qty.toLocaleString("en-IN")+'</b> &nbsp; Avg <b style="color:var(--text)">'+Number(x.entry).toFixed(2)+'</b> &nbsp; Capital <b style="color:var(--blue)">'+inr(x.capital,0)+'</b></div>'
  +'<div class="small">'+(isOpen?"LTP":"Exit")+' <b style="color:var(--text)">'+Number(last).toFixed(2)+'</b> <span class="'+cls(x.return_pct)+'">('+sgn(x.return_pct)+'%)</span></div></div>'
  +(x.high?'<div class="row small"><div>High <b style="color:var(--text)">'+Number(x.high).toFixed(2)+'</b> '+pe(x.high,x.entry)+' '+(x.high_time||"")+'</div><div style="text-align:right;color:'+(!isOpen?"var(--muted)":(x.high_age_min>=30?"#ff6363":(x.high_age_min>=15?"#ffb454":"var(--muted)")))+'">'
      +(x.high_age_min==null?"":ageTxt(x.high_age_min)+" since high")+(isOpen&&x.from_high_pct!=null&&x.from_high_pct<=-0.05?" &middot; "+Number(x.from_high_pct).toFixed(1)+"% from high":"")+'</div></div>':'')
  +(gapLine(x)?'<div class="small" style="margin-top:2px;color:var(--muted)">'+gapLine(x)+'</div>':'')
  +(isOpen&&x.high_state?'<div class="small" style="color:'+(x.high_state==="MELTING"?"#ffb454":"#ff6363")+';margin-top:2px">'+(x.high_state==="MELTING"?"Stock flat - option melting":"Stock moved against")
      +(x.stock_since_high_pct==null?"":" ("+(x.stock_since_high_pct>=0?"+":"")+Number(x.stock_since_high_pct).toFixed(2)+"% since high)")+'</div>':'')
  +'<div class="row small"><div>'+slText(x)+(x.tp?' &nbsp; Target '+Number(x.tp).toFixed(2):'')+'</div><div>'+(x.entry_time||"")+(x.exit_time&&x.exit_time!=="-"?" - "+x.exit_time:"")+' &nbsp; '+(x.duration||"")+'</div></div>'
  +'<div class="detail"><div><a href="/trade?id='+encodeURIComponent(x.id)+'" style="color:var(--blue);font-weight:800;text-decoration:none">Open stock + option charts &rsaquo;</a></div><div><span>Highest since entry</span><b>'+(x.high?Number(x.high).toFixed(2):"-")+' '+pe(x.high,x.entry)+' '+(x.high_time||"")+'</b></div>'
  +'<div><span>Lowest since entry</span><b>'+(x.low?Number(x.low).toFixed(2):"-")+' '+pe(x.low,x.entry)+' '+(x.low_time||"")+'</b></div>'
  +'<div><span>Capital</span><b>'+inr(x.capital,0)+'</b></div><div><span>Setup</span><b>'+(x.setup||"-")+'</b></div>'
  +(isOpen?ctl(x):"")+'</div></div>'}).join("")
}
document.getElementById("list").addEventListener("input",function(e){var b=e.target.closest(".ctl");if(b)preview(b)});
document.getElementById("list").addEventListener("change",function(e){var b=e.target.closest(".ctl");if(b)preview(b)});
document.getElementById("list").addEventListener("click",function(e){
 var box=e.target.closest(".ctl");
 if(box){var id=box.getAttribute("data-id");
  if(e.target.classList.contains("chip")){box.querySelector(".pctin").value=e.target.getAttribute("data-p");box.querySelector(".dirsel").value=e.target.getAttribute("data-d");preview(box);return}
  if(e.target.classList.contains("setstop")){var v=stopPrice(box);if(v==null||!(v>0)){var m=box.querySelector(".msg");m.textContent="Enter the stop % first.";m.style.color="#ff6363";return}
   if(confirm("Set stop-loss at "+v.toFixed(2)+" ("+box.querySelector(".pctin").value+"% "+box.querySelector(".dirsel").value+" entry) for this paper trade?"))act("/api/manual-stop",{id:id,stop:Math.round(v*100)/100},box)}
  else if(e.target.classList.contains("clrstop")){act("/api/manual-stop",{id:id,stop:0},box)}
  else if(e.target.classList.contains("exitnow")){if(confirm("Exit this paper trade now at the market price?"))act("/api/manual-exit",{id:id},box)}
  return}
 var c=e.target.closest(".card");if(!c)return;var id=c.getAttribute("data-id");openIds[id]=!openIds[id];c.classList.toggle("open")});
document.querySelector(".tabs").addEventListener("click",function(e){var t=e.target.getAttribute("data-t");if(t){tab=t;render()}});
document.getElementById("flt").addEventListener("click",function(e){var p=e.target.getAttribute("data-p");if(p){pf=p;render()}});
document.getElementById("share").addEventListener("click",function(){var d=data||{},txt="APlus paper P&L "+inr(d.total_pnl)+" on "+(d.trade_count||0)+" positions ("+(d.trading_date||"")+") - managed by Mr. Darpan Bobhate";if(navigator.share){navigator.share({title:"APlus positions",text:txt}).catch(function(){})}else if(navigator.clipboard){navigator.clipboard.writeText(txt);document.getElementById("share").textContent="Copied"}});
function load(){fetch("/api/snapshot",{cache:"no-store"}).then(function(r){return r.json()}).then(function(d){data=d;var a=document.activeElement;if(!(a&&a.classList&&(a.classList.contains("pctin")||a.classList.contains("dirsel"))))render()}).catch(function(){document.getElementById("asof").textContent="connection lost - retrying"})}
load();setInterval(load,5000);
</script></body></html>
"""
