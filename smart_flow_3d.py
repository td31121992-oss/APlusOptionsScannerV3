"""Smart Flow in live 3D (look only: reads /api/smart-flow, writes nothing, changes no trading).

Six 3D models built from the same data as the 2D page (smart_flow.py), refreshed every 8 seconds, in one scene you can orbit (drag), zoom (wheel), pick (hover / click) and fly between:

    Index flow     NIFTY 50 / BANK NIFTY / SENSEX: a column for every 5-minute net flow bar (green = net buying, red = net selling), one row per index, time left to right
    Sector surface every sector's average move through the day as a coloured surface (time x sector x move %), sectors ranked by move, labelled at both ends
    Stock curves   every F&O stock's move through the day as a ribbon, ordered by the day's move, the biggest movers labelled
    Movers         the 20 biggest gainers and 20 biggest losers as towers: height = net flow (Rs crore), colour = move
    Flow ring      outer ring: the 20 biggest net buyers / sellers of the day; inner ring: the last 30 minutes' buyers and sellers
    Breadth        a 3D histogram of every stock's move, with up / down pillars at the sides

Flow direction uses the tick rule, an estimate of who was the aggressor - not a trade signal. The old 2D page stays at /smart-flow-2d.
"""

HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>APlus Smart Flow 3D</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><script src="/static/three.min.js"></script>
<style>
:root{--bg:#0a0f1d;--panel:#101828;--line:#1f2b45;--text:#e6edf9;--muted:#8a9bb8;--blue:#4f8cff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:13px/1.4 "Segoe UI",Arial,sans-serif;overflow:hidden}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:8px 14px;border-bottom:1px solid var(--line);background:var(--panel)}
button,.btn{background:#0e1527;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:6px 12px;font:600 12.5px "Segoe UI",Arial;cursor:pointer;text-decoration:none}button.on{background:var(--blue);border-color:var(--blue)}
.sub{color:var(--muted);font-size:12px}#wrap{position:relative;height:calc(100vh - 100px)}canvas{display:block}
#tip{position:absolute;pointer-events:none;display:none;background:rgba(10,15,29,.94);border:1px solid #33466f;border-radius:8px;padding:7px 10px;font-size:12px;max-width:280px;z-index:5}
#info{position:absolute;left:12px;bottom:10px;background:rgba(16,24,40,.88);border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:12px;max-width:430px}
#legend{position:absolute;right:12px;top:10px;background:rgba(16,24,40,.88);border:1px solid var(--line);border-radius:10px;padding:8px 12px;font-size:12px;max-width:330px}
a{color:var(--blue);text-decoration:none;font-weight:700}
</style></head><body>
<div class="bar"><b>Smart Flow 3D</b><span id="tabs"></span><button id="spin">Auto-rotate</button><button id="reset">Reset view</button><a class="btn" href="/smart-flow-2d">2D view</a><span class="sub" id="meta">loading...</span></div>
<div id="wrap"><canvas id="c"></canvas><div id="tip"></div><div id="legend"></div><div id="info"></div></div>
<script>
var MODELS=[["all","Everything"],["idx","Index flow"],["sec","Sector surface"],["cur","Stock curves"],["mov","Movers"],["ring","Flow ring"],["br","Breadth"]],cur=localStorage.getItem("sf3d_view")||"all",D=null,spin=false,hover=null,sel=null;
var POS={idx:[-150,0,-80],sec:[0,0,-80],cur:[150,0,-80],mov:[-150,0,80],ring:[0,0,80],br:[150,0,80]},RAD={idx:95,sec:105,cur:105,mov:85,ring:70,br:80},LEG={
 idx:"<b>Index flow</b><br>one column per 5-minute net flow<br><span style='color:#2ecc71'>&#9632;</span> net buying &nbsp;<span style='color:#ff6363'>&#9632;</span> net selling<br>rows: NIFTY 50 (all F&amp;O) / BANK NIFTY / SENSEX proxy",
 sec:"<b>Sector surface</b><br>x time &nbsp; z sector (ranked by move) &nbsp; height = move from yesterday's close<br>green up, red down",
 cur:"<b>Stock curves</b><br>each ribbon = one stock's move through the day, ordered front to back by the day's move<br>the biggest movers are named",
 mov:"<b>Movers</b><br>tower height = net flow (Rs crore, down = selling)<br>colour = move; left to right: biggest gainers to biggest losers",
 ring:"<b>Flow ring</b><br>outer: biggest net buyers / sellers of the day<br>inner: last 30 minutes' buyers (up) and sellers (down)",
 br:"<b>Breadth</b><br>how many stocks sit at each move (0.5% bins)<br>side pillars: stocks up / down",
 all:"<b>Everything</b><br>six models, one world: drag to orbit, wheel to zoom, click a tab to fly to a model"};
var wrap=document.getElementById("wrap"),cv=document.getElementById("c"),tip=document.getElementById("tip");
var R=new THREE.WebGLRenderer({canvas:cv,antialias:true,alpha:false});R.setPixelRatio(Math.min(2,window.devicePixelRatio||1));R.setClearColor(0x0a0f1d,1);
var scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(50,1,0.1,2000),grp=new THREE.Group(),rc=new THREE.Raycaster(),mouse=new THREE.Vector2(),pickable=[];
scene.add(grp);scene.add(new THREE.AmbientLight(0xffffff,0.8));var dl=new THREE.DirectionalLight(0xffffff,0.8);dl.position.set(40,80,60);scene.add(dl);
var cs={th:0.7,ph:1.0,r:420},goal={th:0.7,ph:1.0,r:420,t:new THREE.Vector3(0,0,0)},tgt=new THREE.Vector3(0,0,0);
function place(){cam.position.set(tgt.x+cs.r*Math.sin(cs.ph)*Math.sin(cs.th),tgt.y+cs.r*Math.cos(cs.ph),tgt.z+cs.r*Math.sin(cs.ph)*Math.cos(cs.th));cam.lookAt(tgt)}
function size(){var w=wrap.clientWidth,h=wrap.clientHeight;R.setSize(w,h,false);cam.aspect=w/h;cam.updateProjectionMatrix()}
window.addEventListener("resize",size);
function fly(v){var p=v==="all"?[0,0,0]:POS[v];goal.t.set(p[0],v==="all"?0:6,p[2]);goal.r=v==="all"?430:RAD[v];goal.ph=v==="all"?1.0:1.02;goal.th=v==="all"?0.7:0.55}
var drag=false,lx=0,ly=0,moved=0;
cv.addEventListener("mousedown",function(e){drag=true;lx=e.clientX;ly=e.clientY;moved=0});window.addEventListener("mouseup",function(){drag=false});
window.addEventListener("mousemove",function(e){var b=cv.getBoundingClientRect();mouse.x=((e.clientX-b.left)/b.width)*2-1;mouse.y=-((e.clientY-b.top)/b.height)*2+1;
 if(drag){var dx=e.clientX-lx,dy=e.clientY-ly;moved+=Math.abs(dx)+Math.abs(dy);cs.th-=dx*0.006;goal.th=cs.th;cs.ph=Math.max(0.15,Math.min(3.0,cs.ph-dy*0.006));goal.ph=cs.ph;lx=e.clientX;ly=e.clientY}
 var tb=wrap.getBoundingClientRect();tip.style.left=Math.min(e.clientX-tb.left+14,tb.width-300)+"px";tip.style.top=(e.clientY-tb.top+14)+"px"});
cv.addEventListener("wheel",function(e){e.preventDefault();cs.r=Math.max(12,Math.min(900,cs.r*(e.deltaY>0?1.08:0.92)));goal.r=cs.r},{passive:false});
cv.addEventListener("click",function(){if(moved>6)return;sel=hover;showInfo()});
function label(text,color,scale){var c=document.createElement("canvas"),g=c.getContext("2d");c.width=256;c.height=64;g.font="600 28px Segoe UI,Arial";g.fillStyle=color||"#c7d3ea";g.textAlign="center";g.textBaseline="middle";g.fillText(String(text).slice(0,22),128,32);
 var t=new THREE.CanvasTexture(c),s=new THREE.Sprite(new THREE.SpriteMaterial({map:t,transparent:true,depthTest:false}));s.scale.set(scale||8,(scale||8)/4,1);return s}
function clear(){var rm=function(o){if(o.children)o.children.slice().forEach(rm);if(o.geometry)o.geometry.dispose();if(o.material){if(o.material.map)o.material.map.dispose();o.material.dispose()}};grp.children.slice().forEach(function(o){rm(o)});while(grp.children.length)grp.remove(grp.children[0]);pickable=[]}
function col(v,max){var k=Math.max(-1,Math.min(1,v/(max||1))),c=new THREE.Color();if(k>=0)c.setRGB(0.18,0.45+0.5*k,0.30+0.1*k);else c.setRGB(0.45-k*0.55,0.2+k*0.1,0.25+k*0.1);return c}
function line(a,b,c){var g=new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(a[0],a[1],a[2]),new THREE.Vector3(b[0],b[1],b[2])]);return new THREE.Line(g,new THREE.LineBasicMaterial({color:c||0x27334d}))}
function fmt(n,d){return (n>0?"+":"")+Number(n).toFixed(d==null?1:d)}
function mk(model){var g=new THREE.Group();var p=POS[model];g.position.set(p[0],p[1],p[2]);grp.add(g);return g}
function title(g,t,y){var l=label(t,"#e6edf9",26);l.position.set(0,y,0);g.add(l)}
function floor(g,w,d,y){var f=new THREE.Mesh(new THREE.PlaneGeometry(w,d),new THREE.MeshBasicMaterial({color:0x101828,side:THREE.DoubleSide}));f.rotation.x=-Math.PI/2;f.position.y=y==null?-0.05:y;g.add(f)}
function box(g,w,h,d,x,y0,z,color,data){var ah=Math.max(0.15,Math.abs(h)),m=new THREE.Mesh(new THREE.BoxGeometry(w,ah,d),new THREE.MeshLambertMaterial({color:color}));m.position.set(x,y0+(h>=0?ah/2:-ah/2),z);if(data){m.userData=data;pickable.push(m)}g.add(m);return m}
function hourLabels(g,T,W,z,y){D.times.forEach(function(t,i){if(t.slice(3)==="00"||i===0){var l=label(t,"#6f82a3",9);l.position.set((i/(Math.max(1,T-1))-0.5)*W,y,z);g.add(l)}})}
/* ---- 1 index flow ---- */
function mIdx(){var g=mk("idx");title(g,"INDEX FLOW",32);var C=D.cards||[],T=D.times.length,W=120,mx=1;C.forEach(function(c){c.bars.forEach(function(v){mx=Math.max(mx,Math.abs(v))})});floor(g,W+30,C.length*20+10);
 C.forEach(function(c,r){var z=(r-(C.length-1)/2)*20,bw=W/T*0.78;c.bars.forEach(function(v,i){if(i>=T)return;box(g,bw,v/mx*18,8,(i/Math.max(1,T-1)-0.5)*W,0,z,v>=0?0x2ecc71:0xff6363,{k:"idx",name:c.name,time:D.times[i],net:v})});
  var l=label(c.name+(c.chg!=null?"  "+fmt(c.chg,2)+"%":""),"#e6edf9",20);l.position.set(-W/2-16,4,z);g.add(l);var s=label("net "+fmt(c.net,0)+" cr","#8aa0c6",14);s.position.set(-W/2-16,0,z+4);g.add(s);g.add(line([-W/2,0,z],[W/2,0,z],0x33466f))});
 hourLabels(g,T,W,(C.length/2)*20+2,0)}
/* ---- 2 sector surface ---- */
function mSec(){var g=mk("sec");title(g,"SECTOR SURFACE",34);var S=D.sectors.slice().sort(function(a,b){return b.chg-a.chg}),N=S.length,T=D.times.length,W=120,Zs=70;if(N<2)return;var mx=1;S.forEach(function(s){s.curve.forEach(function(v){if(v!=null)mx=Math.max(mx,Math.abs(v))})});
 var pos=new Float32Array(N*T*3),colr=new Float32Array(N*T*3),idx=[];
 for(var j=0;j<N;j++)for(var t=0;t<T;t++){var v=S[j].curve[t];if(v==null)v=0;var i=(j*T+t)*3;pos[i]=(t/Math.max(1,T-1)-0.5)*W;pos[i+1]=v/mx*20;pos[i+2]=(j/(N-1)-0.5)*Zs;var c=col(v,mx);colr[i]=c.r;colr[i+1]=c.g;colr[i+2]=c.b}
 for(var j2=0;j2<N-1;j2++)for(var t2=0;t2<T-1;t2++){var a=j2*T+t2,b=a+1,c2=a+T,d=c2+1;idx.push(a,c2,b,b,c2,d)}
 var geo=new THREE.BufferGeometry();geo.setAttribute("position",new THREE.BufferAttribute(pos,3));geo.setAttribute("color",new THREE.BufferAttribute(colr,3));geo.setIndex(idx);geo.computeVertexNormals();
 g.add(new THREE.Mesh(geo,new THREE.MeshLambertMaterial({vertexColors:true,side:THREE.DoubleSide})));g.add(new THREE.Mesh(geo,new THREE.MeshBasicMaterial({color:0x8aa0c6,wireframe:true,transparent:true,opacity:0.12})));
 g.add(line([-W/2,0,-Zs/2],[W/2,0,-Zs/2],0x33466f));g.add(line([-W/2,0,Zs/2],[W/2,0,Zs/2],0x33466f));
 S.forEach(function(s,j){var z=(j/(N-1)-0.5)*Zs,l=label(s.sec,"#c7d3ea",20);l.position.set(-W/2-13,1,z);g.add(l);var r=label(fmt(s.chg,2)+"%",s.chg>=0?"#2ecc71":"#ff8080",11);r.position.set(W/2+8,1,z);g.add(r);
  var m=new THREE.Mesh(new THREE.SphereGeometry(1.6,8,6),new THREE.MeshBasicMaterial({color:s.chg>=0?0x2ecc71:0xff6363}));m.position.set(W/2+0.5,Math.max(-20,Math.min(20,(s.curve[T-1]||0)/mx*20)),z);m.userData={k:"sec",d:s};pickable.push(m);g.add(m)});
 hourLabels(g,T,W,Zs/2+5,0)}
/* ---- 3 stock curves ---- */
function mCur(){var g=mk("cur");title(g,"STOCK CURVES",34);var C=(D.curves||[]).filter(function(x){return x.c&&x.c.length>1}),T=D.times.length,W=120,Zs=70,all=[];C.forEach(function(x){x.last=x.c[x.c.length-1]||0;all.push(Math.abs(x.last))});all.sort(function(a,b){return a-b});var mx=Math.max(2,all[Math.floor(all.length*0.97)]||2);
 C.sort(function(a,b){return b.last-a.last});var N=C.length;floor(g,W+20,Zs+10);g.add(line([-W/2,0,-Zs/2],[W/2,0,-Zs/2],0x33466f));g.add(line([-W/2,0,Zs/2],[W/2,0,Zs/2],0x33466f));
 C.forEach(function(x,j){var z=(j/Math.max(1,N-1)-0.5)*Zs,pts=[];x.c.forEach(function(v,t){pts.push(new THREE.Vector3((t/Math.max(1,T-1)-0.5)*W,Math.max(-22,Math.min(22,(v||0)/mx*18)),z))});
  var big=Math.abs(x.last)>=mx*0.85,c=col(x.last,mx),ln=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),new THREE.LineBasicMaterial({color:c,transparent:true,opacity:big?1:0.55}));g.add(ln);
  var e=pts[pts.length-1];if(big||j<3||j>N-4){var l=label(x.s+" "+fmt(x.last,1)+"%",x.last>=0?"#7ff0b0":"#ff9a9a",14);l.position.set(e.x+11,e.y,z);g.add(l)}
  var m=new THREE.Mesh(new THREE.SphereGeometry(0.9,6,5),new THREE.MeshBasicMaterial({color:c}));m.position.copy(e);m.userData={k:"cur",d:{s:x.s,last:x.last}};pickable.push(m);g.add(m)});
 hourLabels(g,T,W,Zs/2+5,0)}
/* ---- 4 movers ---- */
function mMov(){var g=mk("mov");title(g,"MOVERS",34);var L=(D.gainers||[]).concat((D.losers||[]).slice().reverse()),cols=10,gap=9,mx=1,mc=1;L.forEach(function(x){mx=Math.max(mx,Math.abs(x.net));mc=Math.max(mc,Math.abs(x.chg))});var rows=Math.ceil(L.length/cols);floor(g,cols*gap+10,rows*gap+10);
 L.forEach(function(x,i){var cx=(i%cols-(cols-1)/2)*gap,cz=(Math.floor(i/cols)-(rows-1)/2)*gap;box(g,5,x.net/mx*24,5,cx,0,cz,col(x.chg,mc),{k:"mov",d:x});
  var l=label(x.s,"#c7d3ea",10);l.position.set(cx,Math.max(0,x.net/mx*24)+2.5,cz);g.add(l);var v=label(fmt(x.chg,1)+"%",x.chg>=0?"#2ecc71":"#ff8080",7);v.position.set(cx,-1.6,cz+3.2);g.add(v)})}
/* ---- 5 flow ring ---- */
function mRing(){var g=mk("ring");title(g,"FLOW RING",34);var O=D.stockflow||[],mx=1;O.forEach(function(x){mx=Math.max(mx,Math.abs(x.net))});var B=(D.buyers||[]).concat(D.sellers||[]);B.forEach(function(x){mx=Math.max(mx,Math.abs(x.net))});floor(g,90,90);
 function ring(list,rad,key,w){list.forEach(function(x,i){var a=i/list.length*Math.PI*2,cx=Math.sin(a)*rad,cz=Math.cos(a)*rad;box(g,w,x.net/mx*22,w,cx,0,cz,x.net>=0?0x2ecc71:0xff6363,{k:key,d:x});var l=label(x.name||x.s,"#c7d3ea",9);l.position.set(cx*1.16,Math.max(0,x.net/mx*22)+2,cz*1.16);g.add(l)})}
 ring(O,32,"ring",3.4);ring(B,15,"ring2",3);var c=label("net buyers / sellers","#8aa0c6",16);c.position.set(0,1,0);g.add(c)}
/* ---- 6 breadth ---- */
function mBr(){var g=mk("br");title(g,"BREADTH",34);var dots=D.dots||[],bins={},lo=-6,hi=6,step=0.5,nb=Math.round((hi-lo)/step),cnt=[];for(var i=0;i<nb;i++)cnt.push(0);dots.forEach(function(v){var b=Math.floor((Math.max(lo,Math.min(hi-0.001,v))-lo)/step);cnt[b]++});var mx=Math.max.apply(null,cnt)||1,W=84;floor(g,W+40,30);
 cnt.forEach(function(n,i){var mid=lo+(i+0.5)*step,x=(i/(nb-1)-0.5)*W;box(g,W/nb*0.8,n/mx*26,8,x,0,0,col(mid,4),{k:"br",d:{from:lo+i*step,to:lo+(i+1)*step,n:n}});if(i%2===0){var l=label(fmt(lo+i*step,0)+"%","#6f82a3",7);l.position.set(x,-2,6);g.add(l)}});
 var up=(D.breadth||{}).up||0,dn=(D.breadth||{}).down||0,n=(D.breadth||{}).n||1;box(g,7,up/n*34,7,-W/2-14,0,0,0x2ecc71,{k:"brs",d:{t:"up",n:up}});box(g,7,dn/n*34,7,W/2+14,0,0,0xff6363,{k:"brs",d:{t:"down",n:dn}});
 var a=label("UP "+up,"#2ecc71",14);a.position.set(-W/2-14,up/n*34+3,0);g.add(a);var b=label("DOWN "+dn,"#ff8080",14);b.position.set(W/2+14,dn/n*34+3,0);g.add(b)}
function build(){clear();hover=null;sel=null;document.getElementById("info").innerHTML="";tip.style.display="none";if(!D||!D.ok)return;[mIdx,mSec,mCur,mMov,mRing,mBr].forEach(function(f){try{f()}catch(e){console.error(f.name,e)}});statusInfo()}
function statusInfo(){var b=D.breadth||{};document.getElementById("info").innerHTML="Flow to <b>"+D.as_of+"</b> &nbsp; up "+b.up+" / down "+b.down+" of "+b.n+"<br>leading sector <b>"+D.lead+"</b> "+fmt(D.lead_chg,2)+"% &nbsp; lagging <b>"+D.lag+"</b> "+fmt(D.lag_chg,2)+"%<br><span class='sub'>Tick-rule flow estimates, not a trade signal. Hover or click a column.</span>"}
function describe(o){if(!o)return "";var d=o.d;switch(o.k){case "idx":return "<b>"+o.name+"</b> "+o.time+"<br>net flow "+fmt(o.net,1)+" cr";
 case "sec":return "<b>"+d.sec+"</b><br>move "+fmt(d.chg,2)+"% &nbsp; flow "+fmt(d.flow)+"%<br>net "+fmt(d.net,0)+" cr, "+d.n+" stocks";
 case "cur":return "<b>"+d.s+"</b> "+fmt(d.last,2)+"% from yesterday's close";
 case "mov":return "<b>"+d.s+"</b> ("+d.sec+")<br>move "+fmt(d.chg,2)+"% &nbsp; net flow "+fmt(d.net,1)+" cr<br>traded "+d.cr+" cr, flow "+fmt(d.flow)+"%";
 case "ring":return "<b>"+d.name+"</b> ("+d.sec+")<br>net "+fmt(d.net,1)+" cr today, move "+fmt(d.chg,2)+"%";case "ring2":return "<b>"+d.s+"</b> last 30 min<br>net "+fmt(d.net,1)+" cr of "+d.cr+" cr, move "+fmt(d.chg,2)+"%";
 case "br":return "<b>"+d.n+" stocks</b> between "+fmt(d.from,1)+"% and "+fmt(d.to,1)+"%";case "brs":return "<b>"+d.n+"</b> stocks "+d.t}return ""}
function showInfo(){var el=document.getElementById("info");if(!sel){statusInfo();return}var h=describe(sel),s=(sel.d&&(sel.d.s||sel.d.name));if(s&&(sel.k==="mov"||sel.k==="ring"||sel.k==="ring2"||sel.k==="cur"))h+='<br><a href="/chart-lab?symbol='+s+'">open chart</a> &nbsp; <a href="/stock-analysis?symbol='+s+'">analysis</a>';el.innerHTML=h}
function pick(){rc.setFromCamera(mouse,cam);var hit=rc.intersectObjects(pickable,false)[0];var o=hit?hit.object.userData:null;if(o!==hover){hover=o;tip.style.display=o?"block":"none";tip.innerHTML=describe(o);cv.style.cursor=o?"pointer":"grab"}}
function loop(){requestAnimationFrame(loop);if(!drag){tgt.lerp(goal.t,0.08);cs.r+=(goal.r-cs.r)*0.08;cs.ph+=(goal.ph-cs.ph)*0.08;if(spin){goal.th+=0.0035}cs.th+=(goal.th-cs.th)*0.08}place();if(!drag)pick();R.render(scene,cam)}
function tabs(){document.getElementById("tabs").innerHTML=MODELS.map(function(v){return '<button data-v="'+v[0]+'" class="'+(v[0]===cur?"on":"")+'">'+v[1]+"</button>"}).join(" ");document.querySelectorAll("#tabs button").forEach(function(b){b.onclick=function(){cur=b.dataset.v;localStorage.setItem("sf3d_view",cur);tabs();fly(cur);document.getElementById("legend").innerHTML=LEG[cur]}})}
function load(){fetch("/api/smart-flow",{cache:"no-store"}).then(function(r){return r.json()}).then(function(d){D=d;document.getElementById("meta").textContent=d.ok?("live - flow to "+(d.as_of||"-")+" - refreshes every 8 s"):(d.error||"no data");build()}).catch(function(){document.getElementById("meta").textContent="could not load"})}
document.getElementById("spin").onclick=function(){spin=!spin;this.className=spin?"on":""};document.getElementById("reset").onclick=function(){fly(cur)};
tabs();size();fly(cur);cs.r=goal.r;cs.th=goal.th;cs.ph=goal.ph;tgt.copy(goal.t);document.getElementById("legend").innerHTML=LEG[cur];place();load();loop();setInterval(function(){if(!document.hidden&&!drag&&!sel)load()},8000);
</script></body></html>"""
