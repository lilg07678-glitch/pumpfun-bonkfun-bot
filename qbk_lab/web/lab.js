"use strict";
const $=id=>document.getElementById(id), ids=["A","B","C"], labels={A:"Momentum",B:"Mean Reversion",C:"Breakout"};
const statuses={IDLE:"Chưa chạy",STARTING:"Khởi tạo",RESEARCHING:"Đang nghiên cứu",OBSERVING:"Đang quan sát",COMPLETE:"Hoàn thành",BLOCKED:"Bị khóa · thiếu dữ liệu",STALE_MARK:"Kết thúc · giá cũ",STOPPED:"Đã dừng",INTERRUPTED:"Gián đoạn · không tự chạy lại",FAILED:"Lỗi",ARMED:"Có chiến lược",CASH_ONLY:"Giữ tiền mặt"};
const money=new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",minimumFractionDigits:2,maximumFractionDigits:2}), num=new Intl.NumberFormat("en-US",{maximumFractionDigits:4});
const fmt=v=>v===null||v===undefined||!Number.isFinite(Number(v))?"—":money.format(Number(v)), n=v=>v===null||v===undefined||!Number.isFinite(Number(v))?"—":num.format(Number(v)), pct=v=>v===null||v===undefined?"—":n(v)+"%";
let mode="local",runId=null,cursors={A:0,B:0,C:0},runStatus="IDLE",records={},polling=false,epoch=0,logs=[],pollTimer=null,pollAbort=null;
function create(tag,txt,cls){const x=document.createElement(tag);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x}
function text(id,t){$(id).textContent=String(t)}
function value(el,t){const s=String(t);if(el.textContent!==s)el.textContent=s}
function shade(el,v){el.classList.toggle("positive",Number(v)>0);el.classList.toggle("negative",Number(v)<0)}
function emptyState(){return {status:"IDLE",strategy:null,market:null,last:null,complete:null,points:[],prices:[],hashes:new Set(),sources:[],trades:[],events:[],signal:"Chưa có dữ liệu.",signalKind:"",error:null,stream:null,requestMs:[],computeMs:[],demo:false,lastTrade:null,paintedTrade:null}}
function renderCard(a){const e=create("article",undefined,"agent");e.id="agent"+a;
e.innerHTML='<div class="section-head"><div><div class="agent-tag">EXPERIMENT '+a+'</div><h2 id="agentName'+a+'">'+labels[a]+'</h2></div><span id="state'+a+'" class="state">Chưa chạy</span></div><div class="metric-grid"><div class="metric"><small>TÀI SẢN</small><strong id="equity'+a+'">$2,000.00</strong><span id="cash'+a+'">Tiền mặt —</span></div><div class="metric"><small>PNL SAU PHÍ</small><strong id="pnl'+a+'">—</strong><span id="realized'+a+'">Đã thực hiện —</span></div><div class="metric"><small>MAX DRAWDOWN</small><strong id="dd'+a+'">—</strong><span id="position'+a+'">0 vị thế</span></div><div class="metric"><small>LỆNH / QUAN SÁT</small><strong id="counts'+a+'">0 / 0</strong><span id="latency'+a+'">Độ trễ API —</span></div></div><div class="execution" id="execution'+a+'"><span id="execSide'+a+'">STANDBY</span><strong id="execAmount'+a+'">—</strong><small id="execInfo'+a+'">Chờ sự kiện lệnh</small></div><small>ĐƯỜNG VỐN · USD</small><canvas class="chart" id="chart'+a+'" role="img" aria-label="Biểu đồ tài sản '+a+'"></canvas><small>GIÁ THỊ TRƯỜNG · USD</small><canvas class="chart price-chart" id="price'+a+'" role="img" aria-label="Biểu đồ giá thị trường '+a+'"></canvas><p class="note" id="market'+a+'">Chưa chọn thị trường.</p><p class="note stream-note" id="stream'+a+'">On-chain: chưa kết nối.</p><div class="signal" id="signal'+a+'">Chưa có dữ liệu.</div><details open><summary>Chiến lược đã chọn</summary><div class="configs" id="strategy'+a+'"></div></details><details><summary>Nguồn nghiên cứu & kiểm chứng</summary><div class="sources" id="sources'+a+'"></div></details><details><summary>Nhật ký giao dịch của thử nghiệm</summary><div class="trade-list" id="trades'+a+'"></div></details><div class="bottom"><span id="fresh'+a+'">Chưa nhận giá</span><button id="export'+a+'" disabled>Tải JSONL</button></div>';
$("agents").append(e);$("export"+a).onclick=()=>exportAgent(a)}
ids.forEach(renderCard);
function reset(){records=Object.fromEntries(ids.map(a=>[a,emptyState()]));cursors={A:0,B:0,C:0};logs=[];for(const a of ids){paint(a);draw(a)}comparison();paintLogs();paintTotals()}
function statusClass(s){return ["STARTING","RESEARCHING","OBSERVING"].includes(s)?"active":["BLOCKED","FAILED","STALE_MARK","STOPPED"].includes(s)?"error":""}
function detail(e){if(e.kind==="start")return "Khởi động · vốn "+fmt(e.budget)+" · "+e.family;
if(e.kind==="source_health")return e.source+" · "+e.status+" · chờ "+n(e.retry_after_seconds)+" giây";
if(e.kind==="source")return e.phase+" · "+(e.symbol||"khám phá pool")+" · "+(e.candle_count||"")+" · HTTP "+e.source?.http_status;
if(e.kind==="strategy")return e.status+" · "+e.family+" · "+e.variants_tested+" biến thể · "+n(e.research_compute_ms)+" ms";
if(e.kind==="trade")return e.side+" "+e.symbol+" · "+fmt(e.cash_change)+" · "+(e.mode==="SCHEDULED_PAPER_DEMO"?"lệnh paper theo lịch":e.reason);
if(e.kind==="snapshot")return e.symbol+" · "+fmt(e.equity)+" · giá "+String(e.quote?.price);
if(e.kind==="complete")return e.status+" · "+e.reason+" · PnL "+fmt(e.pnl);
return e.phase?e.phase+" · "+e.message:e.message||e.kind}
function apply(a,e){const r=records[a];if(!e||e.agent!==a||typeof e.kind!=="string")return;r.events.push(e);
switch(e.kind){
case "start":r.demo=e.mode==="SCHEDULED_PAPER_DEMO";r.status="RESEARCHING";r.signal=r.demo?"Demo có lịch mua/bán riêng · đang tải báo giá.":"Đang tải và phân tích dữ liệu Internet riêng.";break;
case "source":r.sources.push(e);break;
case "strategy":r.strategy=e;r.market=e.selected_pool;r.status="OBSERVING";r.signal=r.demo?"Đã chọn pool · chờ lịch mua/bán mô phỏng.":e.research_available===false?"Thiếu nến lịch sử; chỉ quan sát giá thật và WebSocket, không được mở lệnh.":e.status==="CASH_ONLY"?"Không có cấu hình đủ điều kiện validation; tiếp tục quan sát, giữ tiền mặt.":"Đã khóa chiến lược. Chờ tín hiệu từ báo giá tiếp theo.";r.signalKind=e.status==="CASH_ONLY"?"warning":"";break;
case "trade":r.trades.push(e);r.lastTrade=e;if(e.equity!==undefined)r.last=e;r.signal=detail(e);r.signalKind="trade";break;
case "source_health":r.signal="Nguồn "+e.source+" giới hạn yêu cầu; tạm nghỉ "+n(e.retry_after_seconds)+" giây hoặc bỏ qua nguồn.";r.signalKind="warning";break;
case "stream":r.stream=e;break;
case "snapshot":r.last=e;if(e.stream)r.stream=e.stream;r.market=e.quote;r.points.push({t:e.source.received_unix,y:Number(e.equity)});r.prices.push({t:e.source.received_unix,y:Number(e.quote.price)});r.hashes.add(e.source.sha256);r.requestMs.push(Number(e.source.latency_ms));r.computeMs.push(Number(e.compute_ms));if(e.mark_known===false){r.signal="Giá thanh lý không xác nhận được; đang giữ giá trị ghi nhận gần nhất.";r.signalKind="warning"}break;
case "complete":r.complete=e;r.last=e;if(e.stream)r.stream=e.stream;r.status=e.status;r.signal=e.reason;r.signalKind=e.status==="COMPLETE"?"":"warning";break;
case "error":case "supervisor":r.error=e;if(e.equity!==undefined)r.last=e;r.signal=detail(e);r.signalKind="warning";if(e.kind==="supervisor")r.status=e.status;break;
}
if(e.kind!=="snapshot"){logs.push(e);if(logs.length>600)logs.shift()}
}
function paint(a){const r=records[a],s=r.last,st=$("state"+a);value($("agentName"+a),r.demo?"Agent "+a+" · Paper":labels[a]);paintExecution(a,r);value(st,statuses[r.status]||r.status);st.className="state "+statusClass(r.status);
value($("equity"+a),s?fmt(s.equity):"$2,000.00");value($("cash"+a),"Tiền mặt "+(s?fmt(s.cash):"—"));value($("pnl"+a),s?fmt(s.pnl):"—");shade($("pnl"+a),s?.pnl);
value($("realized"+a),"Đã thực hiện "+fmt(s?.realized));value($("dd"+a),pct(s?.drawdown_pct));value($("position"+a),(s?.position_open?"1":"0")+" vị thế"+(s?.mark_known===false?" · giá cũ":""));
value($("counts"+a),(s?.trades||0)+" / "+(s?.samples||0));value($("latency"+a),"API "+(r.requestMs.length?n(r.requestMs.at(-1))+" ms":"—")+" · xử lý "+(r.computeMs.length?n(r.computeMs.at(-1))+" ms":"—"));
value($("market"+a),r.market?r.market.symbol+" · "+r.market.dex+" · giá "+String(r.market.price)+" USD · thanh khoản "+fmt(r.market.liquidity)+" · "+r.hashes.size+" payload khác nhau":"Chưa chọn thị trường.");
const sig=$("signal"+a);if(sig.textContent!==r.signal){sig.textContent=r.signal;sig.className="signal "+r.signalKind;if(!matchMedia("(prefers-reduced-motion: reduce)").matches)sig.animate([{opacity:.65,transform:"translateY(3px)"},{opacity:1,transform:"translateY(0)"}],{duration:450})}
value($("stream"+a),r.stream?"On-chain "+r.stream.status+" · "+r.stream.notifications+" log · slot "+(r.stream.last_slot??"—")+" · không phải giá khớp":"On-chain: chưa kết nối.");
value($("fresh"+a),s?.last_quote_at?"Nhận giá "+s.last_quote_at.slice(11,19)+" UTC":"Chưa nhận giá");$("export"+a).disabled=!r.events.length;
const strategy=$("strategy"+a);strategy.replaceChildren();if(r.strategy){const z=r.strategy,c=z.selected?.config;strategy.append(create("p",(r.demo?"LỊCH DEMO · GIỮ "+z.demo_hold_seconds+" GIÂY":z.research_available===false?"CHỈ QUAN SÁT · THIẾU NẾN":z.status==="ARMED"?"Đã chọn: "+z.selected.pair.symbol:"CASH ONLY")+" · "+z.variants_tested+" biến thể · "+n(z.research_compute_ms)+" ms"));if(c)strategy.append(create("p","Window "+c.window+" · threshold "+pct(Number(c.threshold)*100)+" · SL "+pct(Number(c.stop)*100)+" · TP "+pct(Number(c.take)*100)+" · giữ "+c.hold_minutes+" phút"));
const wrap=create("div",undefined,"table-scroll"),table=create("table");const head=create("thead");head.innerHTML="<tr><th>TOKEN</th><th>WINDOW</th><th>TRAIN PNL</th><th>VAL PNL</th></tr>";table.append(head);for(const f of z.finalists||[]){const tr=create("tr");[f.pair.symbol,f.config.window,fmt(f.train.pnl),fmt(f.validation.pnl)].forEach(t=>tr.append(create("td",t)));table.append(tr)}wrap.append(table);strategy.append(wrap)}else strategy.append(create("p","Chờ dữ liệu nghiên cứu."));
const src=$("sources"+a);src.replaceChildren();for(const e of r.sources){const line=create("div",undefined,"source");line.append(create("b",e.phase+" "+(e.symbol||"")),create("p",e.source.url),create("p","HTTP "+e.source.http_status+" · "+e.source.received_at+" · "+n(e.source.latency_ms)+" ms"),create("p","SHA256 "+e.source.sha256));src.append(line)}
const trades=$("trades"+a);trades.replaceChildren();for(const t of r.trades){trades.append(create("p",t.at.slice(11,19)+" "+detail(t)))}if(!r.trades.length)trades.append(create("p","Chưa có giao dịch."))}
function draw(a){drawSeries(a,false);drawSeries(a,true)}
function drawSeries(a,price){const el=$((price?"price":"chart")+a),r=records[a],rect=el.getBoundingClientRect();if(!rect.width)return;const d=Math.min(2,devicePixelRatio||1),w=Math.round(rect.width*d),h=Math.round(rect.height*d);if(el.width!==w)el.width=w;if(el.height!==h)el.height=h;const c=el.getContext("2d");c.setTransform(d,0,0,d,0,0);const W=rect.width,H=rect.height;c.clearRect(0,0,W,H);const pts=price?r.prices:r.points;if(!pts.length){c.fillStyle="#93adaa";c.font="12px system-ui";c.fillText("Chờ báo giá có thật",14,H/2);return}
const values=pts.map(p=>p.y);if(!price)values.push(2000);let lo=Math.min(...values),hi=Math.max(...values),pad=Math.max((hi-lo)*.1,price?Math.max(1e-12,Math.abs(hi)*.0002):.02);lo-=pad;hi+=pad;const x=i=>65+i/Math.max(1,pts.length-1)*(W-80),y=v=>12+(hi-v)/(hi-lo)*(H-35);
for(let i=0;i<4;i++){const v=lo+(hi-lo)*i/3,Y=y(v);c.strokeStyle="#294044";c.beginPath();c.moveTo(65,Y);c.lineTo(W-12,Y);c.stroke();c.fillStyle="#93adaa";c.font="10px monospace";c.fillText(price?v.toPrecision(5):v.toFixed(2),4,Y+3)}
c.beginPath();pts.forEach((p,i)=>i?c.lineTo(x(i),y(p.y)):c.moveTo(x(i),y(p.y)));c.strokeStyle=price?"#83d9e8":pts.at(-1).y>=2000?"#66e8ad":"#ff8e96";c.lineWidth=2;c.stroke();c.beginPath();c.arc(x(pts.length-1),y(pts.at(-1).y),3.5,0,Math.PI*2);c.fillStyle=c.strokeStyle;c.fill();
for(const t of r.trades){let i=pts.findIndex(p=>p.t>=t.source?.received_unix);if(i<0)continue;const X=x(i),Y=y(pts[i].y);c.fillStyle=t.side==="BUY"?"#66e8ad":"#ff8e96";c.beginPath();c.arc(X,Y,4.5,0,Math.PI*2);c.fill();c.font="bold 9px system-ui";c.fillText(t.side,Math.min(X+5,W-30),Math.max(9,Y-8));}}
function comparison(){const b=$("comparison");b.replaceChildren();for(const a of ids){const r=records[a],s=r.last,tr=create("tr");const cells=["Agent "+a,statuses[r.status]||r.status,r.demo?"Demo theo lịch":r.strategy?(r.strategy.status==="CASH_ONLY"?"Giữ tiền":r.strategy.family):labels[a],"$2,000.00",s?fmt(s.equity):"—",s?fmt(s.pnl):"—",pct(s?.drawdown_pct),s?.trades||0,s?.samples||0];cells.forEach((v,i)=>{const td=create("td",v);if(i===5)shade(td,s?.pnl);tr.append(td)});b.append(tr)}}
function paintLogs(){const b=$("logs"),f=$("filter").value;b.replaceChildren();const sorted=logs.filter(e=>f==="all"||e.agent===f).sort((a,b)=>String(b.at||"").localeCompare(String(a.at||""))).slice(0,100);for(const e of sorted){const tr=create("tr");[e.at?.slice(11,19)||"—",e.agent,e.kind,detail(e)].forEach((v,i)=>tr.append(create("td",v,i===2?"event-"+e.kind:"")));b.append(tr)}}
function control(){const active=["RUNNING","STOPPING"].includes(runStatus);$("start").disabled=mode!=="local"||active;$("startDemo").disabled=mode!=="local"||active;$("stop").disabled=mode!=="local"||!active;$("duration").disabled=mode!=="local"||active;$("cloud").disabled=mode!=="local"||active;$("local").hidden=mode==="local";$("openSaved").disabled=active||mode!=="local";$("savedRuns").disabled=active||mode!=="local"}
async function poll(){if(mode!=="local"||polling)return;polling=true;const current=epoch;try{const q=new URLSearchParams({run:runId||"",...cursors,wait:runStatus==="RUNNING"?"15":"0"});pollAbort=new AbortController();const response=await fetch("/api/state?"+q,{cache:"no-store",signal:AbortSignal.any([pollAbort.signal,AbortSignal.timeout(20000)])});if(!response.ok)throw Error("HTTP "+response.status);const data=await response.json();if(current!==epoch||mode!=="local")return;if(data.run_id!==runId){runId=data.run_id;reset()}runStatus=data.status;for(const a of ids){const v=data.agents[a];for(const e of v.events)apply(a,e);records[a].status=v.status;cursors[a]=v.total;if(v.events.length||v.status!==records[a].lastPaintStatus){records[a].lastPaintStatus=v.status;paint(a);requestAnimationFrame(()=>draw(a))}}comparison();paintLogs();paintTotals();text("runState",data.status+(runId?" · "+runId:""));text("connection","Máy chủ đã kết nối");control()}catch{if(current===epoch){text("connection","Mất kết nối máy chủ");text("runState","Dữ liệu cũ · không xác nhận đang chạy.");$("start").disabled=true;$("startDemo").disabled=true;$("stop").disabled=true}}finally{polling=false;pollAbort=null;clearTimeout(pollTimer);if(mode==="local")pollTimer=setTimeout(poll,runStatus==="RUNNING"?25:1000)}}
async function action(path,body){$("error").hidden=true;$("start").disabled=true;try{const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}),v=await r.json();if(!r.ok)throw Error(v.error||"Request failed");if(pollAbort)pollAbort.abort();else await poll()}catch(e){text("error",e.message);$("error").hidden=false;control()}}
$("start").onclick=()=>action("/api/start",{seconds:Number($("duration").value)});$("startDemo").onclick=()=>action("/api/start",{seconds:Number($("duration").value),mode:"demo"});$("stop").onclick=()=>action("/api/stop",{});
$("cloud").onclick=async()=>{const current=++epoch;if(pollAbort)pollAbort.abort();try{const r=await fetch("/api/pilot");const data=await r.json();if(current!==epoch)return;if(!Object.keys(data.reports||{}).length)throw Error("Chưa có báo cáo cloud lưu trong repo. Xem GitHub Actions.");mode="archive";reset();for(const a of ids){for(const e of data.reports[a]||[])apply(a,e);paint(a);requestAnimationFrame(()=>draw(a))}comparison();paintLogs();paintTotals();text("mode","CLOUD PILOT · LƯU TRỮ");text("runState","Báo cáo thực đã kết thúc · không phải live hiện tại");text("connection","Dữ liệu cloud lưu trữ");control()}catch(e){text("error",e.message);$("error").hidden=false}};
$("local").onclick=()=>{epoch++;mode="local";runId=null;reset();text("mode","LIVE · CODESPACES");poll()};
async function refreshRuns(){try{const r=await fetch("/api/runs");const d=await r.json();const select=$("savedRuns"),prev=select.value;select.replaceChildren(create("option","Chọn phiên đã lưu"));select.firstChild.value="";for(const id of d.runs){const opt=create("option",id);opt.value=id;select.append(opt)}select.value=prev}catch{}}
$("savedRuns").addEventListener("focus",refreshRuns);
$("openSaved").onclick=async()=>{if(["RUNNING","STOPPING"].includes(runStatus))return;const id=$("savedRuns").value;if(!id)return;const current=++epoch;if(pollAbort)pollAbort.abort();try{const r=await fetch("/api/archive?run="+encodeURIComponent(id));if(!r.ok)throw Error("Không đọc được phiên");const d=await r.json();if(current!==epoch)return;mode="archive";reset();for(const a of ids){for(const e of d.reports[a]||[])apply(a,e);if(!records[a].complete)records[a].status="INTERRUPTED";paint(a);requestAnimationFrame(()=>draw(a))}comparison();paintLogs();paintTotals();text("mode","PHIÊN LƯU TRỮ · LOCAL");text("runState",id+" · không phải live hiện tại");text("connection","Dữ liệu lưu trữ");control()}catch(e){text("error",e.message);$("error").hidden=false}};
refreshRuns();
function paintExecution(a,r){
 const el=$("execution"+a),t=r.lastTrade;
 if(!t){el.className="execution";value($("execSide"+a),"STANDBY");value($("execAmount"+a),"—");value($("execInfo"+a),"Chờ sự kiện lệnh");return}
 const key=t.at+":"+t.side;
 el.className="execution "+(t.side==="BUY"?"buy":"sell");
 value($("execSide"+a),t.side+" · "+t.symbol);
 value($("execAmount"+a),fmt(t.cash_change));
 value($("execInfo"+a),"PAPER FILL · "+t.at.slice(11,19)+" UTC · "+r.trades.length+" lệnh");
 if(r.paintedTrade!==key){
   r.paintedTrade=key;
   if(mode==="local"&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
     for(const x of el.getAnimations())x.cancel();
     el.animate([{transform:"scale(.975)",opacity:.45},{transform:"scale(1.025)",opacity:1,offset:.2},{transform:"scale(1)",opacity:1}],{duration:1100,easing:"ease-out"});
     el.querySelector("strong").animate([{transform:"translateY(8px)",opacity:.1},{transform:"translateY(0)",opacity:1}],{duration:700,easing:"ease-out"});
   }
 }
}
function paintTotals(){
 const list=Object.values(records),demo=list.some(r=>r.demo);
 $("tradingBanner").hidden=!demo&&!document.body.classList.contains("focus-view");
 value($("openTotal"),list.filter(r=>r.last?.position_open).length+"/3");
 value($("tradeTotal"),list.reduce((v,r)=>v+r.trades.length,0));
 const total=list.reduce((v,r)=>v+Number(r.last?.pnl||0),0);
 value($("pnlTotal"),list.some(r=>r.last)?fmt(total):"—");shade($("pnlTotal"),total);
}
function focusView(on){document.body.classList.toggle("focus-view",on);paintTotals();requestAnimationFrame(()=>ids.forEach(draw));window.scrollTo(0,0)}
$("focusMode").onclick=()=>focusView(true);$("exitFocus").onclick=()=>focusView(false);
function exportAgent(a){const r=records[a];const blob=new Blob([r.events.map(e=>JSON.stringify(e)).join("\n")+"\n"],{type:"application/x-ndjson"}),url=URL.createObjectURL(blob),link=create("a");link.href=url;link.download="qbk-"+mode+"-"+a+".jsonl";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
$("filter").onchange=paintLogs;const ro=new ResizeObserver(()=>requestAnimationFrame(()=>ids.forEach(draw)));ids.forEach(a=>{ro.observe($("chart"+a));ro.observe($("price"+a))});reset();poll();

/* Real requestAnimationFrame cadence, not GPU presentation or encoded frame count. */
(()=>{let last=0,start=0,gaps=[],lastPublish=0;
 const el=$("fpsLab");
 function frame(t){if(!document.hidden){if(last){gaps.push(t-last);if(gaps.length>240)gaps.shift()}last=t;if(t-lastPublish>=1000&&gaps.length>=30){const sorted=gaps.slice().sort((a,b)=>a-b),fps=1000*gaps.length/gaps.reduce((a,b)=>a+b,0),p95=sorted[Math.ceil(sorted.length*.95)-1];el.textContent=fps.toFixed(1)+" FPS · P95 "+p95.toFixed(1)+" ms";window.qbkLabFps={fps,p95,late_pct:gaps.filter(x=>x>25).length/gaps.length*100,frames:gaps.length};lastPublish=t}}else{last=0;gaps=[];el.textContent="FPS —"}requestAnimationFrame(frame)}
 requestAnimationFrame(frame);
})();
