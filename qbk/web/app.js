"use strict";
const $=id=>document.getElementById(id), N=Number, fmt=(v,d=2)=>N(v).toLocaleString("en-US",{minimumFractionDigits:d,maximumFractionDigits:d});
const usd=v=>(N(v)<0?"−$":"$")+fmt(Math.abs(N(v))), signed=v=>(N(v)<0?"−$":N(v)>0?"+$":"$")+fmt(Math.abs(N(v)),4);
const pc=v=>fmt(v,4)+"%", utc=s=>s?s.replace("T"," ").replace("+00:00"," UTC"):"—";
const reasons={baseline_entry:"Mua theo baseline",stop_loss:"Stop loss",take_profit:"Take profit",time_limit:"Hết thời gian"};
let report=null,index=-1,timer=null,running=false,busy=false,completed=false,stopped=false,scenario=0,peak=0,dd=0,realized=0,open=0,closed=0,completedReports=[],audio=null,sound=false;
const inputs=$("settings").querySelectorAll("input");
function node(tag,txt,cls){const el=document.createElement(tag);if(txt!==undefined)el.textContent=txt;if(cls)el.className=cls;return el}
function set(id,txt){$(id).textContent=txt}
function color(el,v){el.classList.toggle("negative",v<0);el.classList.toggle("positive",v>0)}
function status(text,cls=""){set("status",text);$("status").className="status "+cls;document.dispatchEvent(new CustomEvent("qbk:status",{detail:text}))}
function controls(){const available=!!report&&!stopped&&index<report.observations-1;$("pause").disabled=busy||!available;$("step").disabled=busy||!available||running;$("run").disabled=busy||running||(!!report&&!completed&&index>=0);$("reset").disabled=busy;set("pause",running?"Tạm dừng":"Tiếp tục");inputs.forEach(el=>el.disabled=busy||(!!report&&!completed&&index>=0));$("export").disabled=!completed;$("emergency").disabled=busy||!available;$("quickStart").disabled=$("run").disabled;document.querySelectorAll(".preset").forEach(b=>b.disabled=busy||running||(!!report&&!completed&&index>=0));document.dispatchEvent(new Event("qbk:controls"))}
function stopTimer(){clearTimeout(timer);timer=null;running=false}
function beep(kind){if(!sound||!audio)return;try{let osc=audio.createOscillator(),gain=audio.createGain();osc.type="sine";osc.frequency.setValueAtTime(kind==="buy"?780:kind==="warning"?330:480,audio.currentTime);gain.gain.setValueAtTime(.045,audio.currentTime);gain.gain.exponentialRampToValueAtTime(.001,audio.currentTime+.23);osc.connect(gain).connect(audio.destination);osc.start();osc.stop(audio.currentTime+.25)}catch{}}
function event(kind,title,detail,log=true){
  const box=$("signal");box.dataset.kind=kind;box.classList.remove("flash");void box.offsetWidth;box.classList.add("flash");
  set("signalIcon",kind==="buy"?"▲":kind==="sell"?"▼":kind==="warning"?"!":kind==="done"?"✓":"◎");
  set("signalTitle",title);set("signalText",detail);
  if(log){$("events").prepend(node("div",title+" · "+detail,"event "+kind));set("eventCount",$("events").children.length+" SỰ KIỆN");beep(kind)}
}
function empty(tbody,span,txt){const tr=node("tr"),td=node("td",txt);td.colSpan=span;tr.append(td);tbody.replaceChildren(tr)}
function resetView(){stopTimer();report=null;index=-1;completed=false;stopped=false;peak=0;dd=0;realized=0;open=0;closed=0;
  const c=N($("settings").elements.capital.value)||2000;set("capital",usd(c));set("equity",usd(c));set("cash","Tiền mặt "+usd(c));set("pnl","$0.00");color($("pnl"),0);set("return","0.0000%");set("drawdown","0.0000%");set("positions","0 VỊ THẾ");set("tick","0 / 0 quan sát");set("price","—");set("timestamp","—");set("mint","—");set("realized","$0.00");set("unrealized","$0.00");set("closed","0");$("progress").value=0;$("progress").max=1;$("events").replaceChildren();set("eventCount","0 SỰ KIỆN");empty($("trades"),6,"Chưa có lệnh mô phỏng");empty($("observations"),5,"Chưa có dữ liệu phát");draw("equityChart",[],[],"equity_usd",250,0);draw("priceChart",[],[],"mid_usd",165,0);event("idle","Đang chờ","Chọn cấu hình và chạy replay.",false);status("SẴN SÀNG");controls();
}
const NS="http://www.w3.org/2000/svg";
function svg(tag,attrs={},txt){let e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,String(v));if(txt!==undefined)e.textContent=txt;return e}
function draw(id,points,trades,key,H,initial){
  const root=$(id);root.replaceChildren();const W=800,L=86,R=30,T=18,B=28,w=W-L-R,h=H-T-B;
  if(!points.length){root.append(svg("text",{x:W/2,y:H/2,"text-anchor":"middle",class:"axis"},"Chờ dữ liệu replay"));return}
  const vals=points.map(p=>N(p[key]));if(key==="equity_usd")vals.push(initial);
  let min=Math.min(...vals),max=Math.max(...vals),pad=Math.max((max-min)*.13,Math.abs(max)*.00001,1e-10);min-=pad;max+=pad;
  const x=i=>L+(points.length===1?0:i/(points.length-1))*w,y=v=>T+(max-v)/(max-min)*h;
  const axisFmt=v=>key==="equity_usd"?fmt(v,2):N(v).toPrecision(5);
  for(let n=0;n<=4;n++){const v=min+(max-min)*n/4,Y=y(v);root.append(svg("line",{x1:L,x2:W-R,y1:Y,y2:Y,class:"gridline"}),svg("text",{x:L-10,y:Y+3,"text-anchor":"end",class:"axis"},axisFmt(v)))}
  const n=points.length;const coords=points.map((p,i)=>[x(i),y(N(p[key]))]);const path=coords.map((p,i)=>(i?"L":"M")+p.join(" ")).join(" ");
  root.append(svg("path",{d:path+" L"+x(n-1)+" "+(T+h)+" L"+x(0)+" "+(T+h)+" Z",class:"area"}),svg("path",{d:path,class:"line"+(key==="mid_usd"?" price-line":"")}));
  for(const i of [...new Set([0,Math.floor((n-1)/2),n-1])])root.append(svg("text",{x:x(i),y:H-8,"text-anchor":i===0?"start":i===n-1?"end":"middle",class:"axis"},"#"+(i+1)));
  const [X,Y]=coords[n-1];root.append(svg("line",{x1:X,x2:X,y1:T,y2:T+h,class:"cursor"}),svg("circle",{cx:X,cy:Y,r:4,class:"dot"}));
  if(key==="equity_usd")for(const t of trades){if(t.index>=n)continue;const [tx,ty]=coords[t.index];root.append(svg("circle",{cx:tx,cy:ty,r:6,class:(t.side==="BUY"?"trade-buy":"trade-sell")+(t.index===n-1?" new-marker":""),"data-trade":t.side}),svg("text",{x:Math.min(tx+10,W-65),y:Math.max(T+9,ty-9),class:"trade-label"},t.side))}
}
function addTrade(t){
  const tr=node("tr",undefined,"enter"),side=node("td"),badge=node("span",t.side,"tradebadge "+(t.side==="BUY"?"positive":"negative"));badge.dataset.side=t.side;side.append(badge);
  const amt=node("td",signed(t.cash_change_usd),"amount");color(amt,N(t.cash_change_usd));
  const sig=node("td"),code=node("code",t.reference_signature.slice(0,16)+"…");code.title=t.reference_signature;sig.append(code);
  tr.append(node("td",utc(t.timestamp)),side,amt,node("td",fmt(t.tokens,2),"amount"),node("td",reasons[t.reason]||t.reason),sig);
  if(!$("trades").querySelector("[data-side]"))$("trades").replaceChildren();$("trades").append(tr)
}
function appendObservation(p){const tr=node("tr");tr.append(node("td",p.index+1),node("td",utc(p.timestamp)),node("td",N(p.mid_usd).toPrecision(8),"amount"),node("td",fmt(p.cash_usd,4),"amount"),node("td",fmt(p.equity_usd,4),"amount"));if(p.index===0)$("observations").replaceChildren();$("observations").append(tr)}
function render(){
  const p=report.equity_curve[index],capital=N(report.initial_usd),equity=N(p.equity_usd),pnl=N(p.pnl_usd);
  dd=N(p.max_drawdown_pct);
  set("capital",usd(capital));set("equity",usd(equity));set("cash","Tiền mặt "+usd(p.cash_usd));set("pnl",signed(pnl));color($("pnl"),pnl);set("return",pc(p.return_pct));set("drawdown",pc(dd));set("tick",(index+1)+" / "+report.observations+" quan sát");set("timestamp",utc(p.timestamp));set("price","$"+N(p.mid_usd).toPrecision(6));$("progress").value=index+1;
  for(const t of report.trades.filter(t=>t.index===index)){
    addTrade(t);
    if(t.side==="BUY"){open=1;realized=N(t.cash_change_usd);event("buy","BUY · Khớp giả lập",signed(t.cash_change_usd)+" · "+utc(t.timestamp))}
    else{open=0;closed++;realized+=N(t.cash_change_usd);event(t.reason==="stop_loss"?"warning":"sell","SELL · "+(reasons[t.reason]||t.reason),signed(t.cash_change_usd)+" · "+utc(t.timestamp))}
  }
  set("positions",open+" VỊ THẾ");set("closed",closed);set("realized",signed(p.realized_pnl_usd));set("unrealized",signed(p.unrealized_pnl_usd));
  appendObservation(p);
  const visible=report.equity_curve.slice(0,index+1);draw("equityChart",visible,report.trades,"equity_usd",250,capital);draw("priceChart",visible,[],"mid_usd",165,capital);
}
function finish(){
  stopTimer();completed=true;
  set("pnl",signed(report.pnl_usd));color($("pnl"),N(report.pnl_usd));set("equity",usd(report.final_equity_usd));set("return",pc(report.return_pct));set("drawdown",pc(report.max_drawdown_pct));set("realized",signed(report.realized_pnl_usd));set("unrealized",signed(report.unrealized_pnl_usd));status("HOÀN TẤT");
  event(report.open_positions?"warning":"done",report.open_positions?"Kết thúc · vị thế còn mở":"Replay hoàn tất","PNL "+signed(report.pnl_usd)+" · "+report.observations+" quan sát");
  completedReports.push({run:scenario,report});document.dispatchEvent(new CustomEvent("qbk:completed",{detail:{run:scenario,report}}));controls();
}
function next(){if(!report||completed||stopped)return;index++;render();if(index>=report.observations-1){finish();return}controls();if(running)schedule()}
function schedule(){clearTimeout(timer);if(running)timer=setTimeout(next,N($("speed").value))}
function readSettings(){let data={};for(const[name,v] of new FormData($("settings"))){data[name]=["stop_loss","take_profit","fee_rate","slippage_rate"].includes(name)?String(N(v)/100):v}return data}
$("settings").addEventListener("submit",async e=>{
  e.preventDefault();if(busy||running||!e.currentTarget.reportValidity())return;
  const data=readSettings();busy=true;$("error").hidden=true;stopTimer();controls();
  try{const res=await fetch("/api/replay",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});const result=await res.json();if(!res.ok)throw Error(result.error||"Không thể chạy");resetView();report=result;scenario++;peak=N(report.initial_usd);$("progress").max=report.observations;set("mint",report.mint);running=true;status("ĐANG PHÁT","running");busy=false;next()}
  catch(err){$("error").hidden=false;set("error",err.message);event("warning","Không thể chạy",err.message);busy=false;controls()}
});
$("pause").addEventListener("click",()=>{if(!report||completed||stopped)return;if(running){stopTimer();status("TẠM DỪNG","paused")}else{running=true;status("ĐANG PHÁT","running");schedule()}controls()});
$("step").addEventListener("click",()=>{if(!running)next()});$("speed").addEventListener("change",()=>{if(running)schedule()});
$("reset").addEventListener("click",()=>{resetView();$("error").hidden=true});
$("emergency").addEventListener("click",()=>{if(!report||completed||stopped)return;stopTimer();stopped=true;status("ĐÃ DỪNG","paused");event("warning","Đã dừng mô phỏng","Giữ nguyên tick và vị thế mô phỏng đang xem; không có lệnh thật. Đặt lại để bắt đầu phiên mới.");controls()});
$("sound").addEventListener("click",async()=>{try{if(!sound){audio=audio||new (window.AudioContext||window.webkitAudioContext)();await audio.resume();sound=true;beep("buy")}else sound=false;$("sound").setAttribute("aria-pressed",String(sound));set("sound","Âm thanh: "+(sound?"Bật":"Tắt"))}catch{event("warning","Âm thanh không khả dụng","Trình duyệt không hỗ trợ Web Audio.")}});
$("export").addEventListener("click",()=>{if(!report||!completed)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));const a=node("a");a.href=url;a.download="qbk-paper-replay-"+scenario+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
empty($("history"),6,"Chưa hoàn thành lượt replay");resetView();
