"use strict";
// Presentation-only renderer. Financial numbers remain in the Python report.
window.QBKPerformance=(()=>{
  const $=id=>document.getElementById(id), NS="http://www.w3.org/2000/svg";
  const W=800,L=86,R=30,T=18,B=28,MAX_BUCKETS=320;
  const charts=new Map(), motionQuery=matchMedia("(prefers-reduced-motion: reduce)");
  let manualLite=false,frame=0,lastFrame=0,lastLabel=0,samples=[],latest=null;
  let drawn=0,visiblePoints=0;
  const lite=()=>manualLite||motionQuery.matches;
  function text(id,value){const el=$(id),v=String(value);if(el&&el.textContent!==v)el.textContent=v}
  const axisNumber=new Intl.NumberFormat("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
  function elSVG(tag,attrs,content){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,String(v));if(content!==undefined)e.textContent=content;return e}
  function attach(id,H){
    let root=$(id),base=document.createElement("canvas"),over=document.createElement("canvas");
    base.setAttribute("aria-hidden","true");over.setAttribute("aria-hidden","true");
    base.className="chart-base";over.className="chart-overlay";
    let markers=elSVG("svg",{viewBox:"0 0 800 "+H,class:"chart chart-markers","aria-hidden":"true"});
    root.replaceChildren(base,over,markers);
    const state={root,base,over,markers,ctx:base.getContext("2d"),octx:over.getContext("2d"),H,width:0,height:0,points:[],count:0,trades:[],key:"equity_usd",initial:0,dirty:true,animate:false,moving:null,lastUpdate:0,duration:180,displayed:0,markerCount:-1};
    charts.set(id,state);
    const ro=new ResizeObserver(entries=>{const rect=entries[0].contentRect;state.width=rect.width;state.height=rect.height;state.dirty=true;state.animate=false;state.moving=null});
    ro.observe(root);state.observer=ro;return state;
  }
  function update(id,points,count,trades,key,H,initial){
    let s=charts.get(id)||attach(id,H);
    const n=Math.max(0,Math.min(points.length,Math.trunc(count))),now=performance.now();
    s.animate=n>0&&(s.points===points?n===s.count+1:n===1);
    s.duration=Math.min(180,Math.max(20,(now-s.lastUpdate)*.8));
    if(s.points!==points||n<s.count)s.markerCount=-1;
    s.points=points;s.count=n;s.trades=trades;s.key=key;s.initial=Number(initial);s.lastUpdate=now;s.dirty=true;s.moving=null;
  }
  // Preserve each bucket's min and max in chronological order, plus endpoints.
  function decimate(points,n,key){
    if(n<=0)return [];
    if(n<=MAX_BUCKETS*2)return Array.from({length:n},(_,i)=>i);
    const out=[0],size=Math.ceil((n-2)/MAX_BUCKETS);
    for(let start=1;start<n-1;start+=size){
      const end=Math.min(n-1,start+size);let min=start,max=start,lo=Number(points[start][key]),hi=lo;
      for(let i=start+1;i<end;i++){const v=Number(points[i][key]);if(v<lo){lo=v;min=i}if(v>hi){hi=v;max=i}}
      if(min===max)out.push(min);else out.push(Math.min(min,max),Math.max(min,max));
    }
    out.push(n-1);return out;
  }
  function dimensions(s){
    const ratio=Math.min(2,Math.max(1,devicePixelRatio||1)),w=Math.max(1,Math.round(s.width*ratio)),h=Math.max(1,Math.round(s.height*ratio));
    for(const c of [s.base,s.over]){if(c.width!==w)c.width=w;if(c.height!==h)c.height=h}
    for(const c of [s.ctx,s.octx])c.setTransform(w/W,0,0,h/s.H,0,0);
  }
  function clear(c,H){c.clearRect(0,0,W,H)}
  function line(c,x1,y1,x2,y2,color,width=1,dash=[]){c.beginPath();c.strokeStyle=color;c.lineWidth=width;c.setLineDash(dash);c.moveTo(x1,y1);c.lineTo(x2,y2);c.stroke();c.setLineDash([])}
  function label(c,txt,x,y,align="start"){c.fillStyle="#91a9a8";c.font="10px ui-monospace,monospace";c.textAlign=align;c.fillText(txt,x,y)}
  function prepare(s,ts){
    if(s.width<=0||s.height<=0)return;
    s.dirty=false;dimensions(s);clear(s.ctx,s.H);clear(s.octx,s.H);s.moving=null;
    const c=s.ctx,n=s.count,h=s.H-T-B,bottom=T+h;
    if(!n){label(c,"Chờ dữ liệu replay",W/2,s.H/2,"center");s.markers.replaceChildren();s.markerCount=-1;s.displayed=0;return}
    let min=Infinity,max=-Infinity;
    for(let i=0;i<n;i++){const v=Number(s.points[i][s.key]);min=Math.min(min,v);max=Math.max(max,v)}
    if(s.key==="equity_usd"){min=Math.min(min,s.initial);max=Math.max(max,s.initial)}
    const pad=Math.max((max-min)*.13,Math.abs(max)*.00001,1e-10);min-=pad;max+=pad;
    const x=i=>L+i/Math.max(1,s.points.length-1)*(W-L-R),y=v=>T+(max-v)/(max-min)*h,at=i=>[x(i),y(Number(s.points[i][s.key]))];
    const tint=s.key==="mid_usd"?"#7ccedc":"#59e6b0";
    for(let j=0;j<=4;j++){let v=min+(max-min)*j/4,Y=y(v);line(c,L,Y,W-R,Y,"#23383a",1,[4,5]);label(c,s.key==="equity_usd"?axisNumber.format(v):v.toPrecision(5),L-10,Y+3,"end")}
    const total=s.points.length;
    for(const i of [...new Set([0,Math.floor((total-1)/2),total-1])])label(c,"#"+(i+1),x(i),s.H-8,i===0?"start":i===total-1?"end":"center");
    const moving=s.animate&&!lite()&&n>1;
    const prefix=moving?n-1:n,idx=decimate(s.points,prefix,s.key);
    const xy=idx.map(at);s.displayed=xy.length+(moving?1:0);
    if(xy.length){c.beginPath();c.moveTo(...xy[0]);for(let i=1;i<xy.length;i++)c.lineTo(...xy[i]);c.lineTo(xy[xy.length-1][0],bottom);c.lineTo(xy[0][0],bottom);c.closePath();c.fillStyle="rgba(36,90,70,.27)";c.fill();
      c.beginPath();c.moveTo(...xy[0]);for(let i=1;i<xy.length;i++)c.lineTo(...xy[i]);c.strokeStyle=tint;c.lineWidth=2.2;c.lineCap="round";c.lineJoin="round";c.stroke()}
    const end=at(n-1),from=moving?at(n-2):end;
    s.moving={from,end,bottom,tint,start:ts,duration:moving?s.duration:0,segment:moving};
    if(s.key==="equity_usd"){
      const fresh=s.markerCount!==n;
      s.markers.replaceChildren();
      for(const trade of s.trades){if(trade.index<0||trade.index>=n)continue;
        const [tx,ty]=at(trade.index);
        const cls=(trade.side==="BUY"?"trade-buy":"trade-sell")+(fresh&&trade.index===n-1&&!lite()?" new-marker":"");
        s.markers.append(elSVG("circle",{cx:tx,cy:ty,r:6,class:cls,"data-trade":trade.side}),elSVG("text",{x:Math.min(tx+10,W-65),y:Math.max(T+9,ty-9),class:"trade-label"},trade.side));
      }
      s.markerCount=n;
    }
    s.animate=false;
  }
  function paint(s,ts){
    if(!s.moving||s.width<=0||s.height<=0)return;
    const m=s.moving,c=s.octx,t=lite()||!m.duration?1:Math.min(1,(ts-m.start)/m.duration),ease=1-Math.pow(1-t,3);
    const X=m.from[0]+(m.end[0]-m.from[0])*ease,Y=m.from[1]+(m.end[1]-m.from[1])*ease;
    clear(c,s.H);
    if(m.segment){
      c.beginPath();c.moveTo(...m.from);c.lineTo(X,Y);c.lineTo(X,m.bottom);c.lineTo(m.from[0],m.bottom);c.closePath();c.fillStyle="rgba(36,90,70,.27)";c.fill();
      line(c,m.from[0],m.from[1],X,Y,m.tint,2.2);
    }
    line(c,X,T,X,m.bottom,"rgba(140,166,164,.5)",1,[3,5]);c.beginPath();c.arc(X,Y,4,0,Math.PI*2);c.fillStyle=m.tint;c.fill();c.strokeStyle="#101b1e";c.lineWidth=2;c.stroke();
    if(t>=1)s.moving=null;
  }
  function flash(el){
    if(el._qbkFlash)el._qbkFlash.cancel();
    if(!lite())el._qbkFlash=el.animate([{opacity:.65,transform:"translateY(3px)"},{opacity:1,transform:"translateY(0)"}],{duration:650,easing:"ease-out"});
  }
  function percentile(a,p){if(!a.length)return 0;const b=a.slice().sort((x,y)=>x-y);return b[Math.min(b.length-1,Math.ceil(b.length*p)-1)]}
  function summarize(items){
    const valid=items.filter(v=>v.gap>0),gaps=valid.map(v=>v.gap),costs=items.filter(v=>v.work).map(v=>v.cpu);
    if(!gaps.length)return null;
    const fps=1000*gaps.length/gaps.reduce((a,b)=>a+b,0),p95=percentile(gaps,.95),late=gaps.filter(v=>v>25).length/gaps.length*100;
    return {fps,p95_ms:p95,late_pct:late,draw_p95_ms:percentile(costs,.95),frames:gaps.length,draw_frames:costs.length,target_met:fps>=58&&p95<=20&&late<=1};
  }
  function publish(ts){
    latest=summarize(samples);if(!latest||latest.frames<20)return;
    const m=latest;
    text("fpsChip","FPS "+m.fps.toFixed(1));$("fpsChip").classList.toggle("good",m.target_met);$("fpsChip").classList.toggle("slow",!m.target_met);
    text("perfFps",m.fps.toFixed(1));text("perfP95",m.p95_ms.toFixed(2)+" ms");text("perfLate",m.late_pct.toFixed(2)+"%");text("perfCpu",m.draw_frames?m.draw_p95_ms.toFixed(2)+" ms":"—");text("perfPoints",visiblePoints.toLocaleString("en-US"));
    text("perfStatus",(m.target_met?"Đạt ngưỡng mục tiêu trong mẫu hiện tại.":"Chưa đạt ngưỡng mục tiêu trong mẫu hiện tại.")+(lite()?" · Giảm chuyển động đang bật.":""));
    lastLabel=ts;
  }
  function loop(ts){
    if(document.hidden){frame=0;return}
    const before=performance.now();let work=false;
    visiblePoints=0;
    for(const s of charts.values()){
      if(s.width<=0||s.height<=0)continue;
      if(s.dirty){prepare(s,ts);work=true}
      if(s.moving){paint(s,ts);work=true}
      visiblePoints+=s.displayed;
    }
    const cpu=performance.now()-before;if(work)drawn++;
    if(lastFrame){samples.push({ts,gap:ts-lastFrame,cpu,work});while(samples.length&&samples[0].ts<ts-2000)samples.shift()}
    lastFrame=ts;if(ts-lastLabel>=1000)publish(ts);
    frame=requestAnimationFrame(loop);
  }
  function setLite(on){manualLite=!!on;document.body.classList.toggle("motion-lite",manualLite);$("motionToggle").setAttribute("aria-pressed",String(manualLite));text("motionToggle","Giảm hiệu ứng: "+(manualLite?"Bật":"Tắt"));for(const s of charts.values()){s.dirty=true;s.animate=false;s.moving=null}if(lite()){const el=$("signal");if(el?._qbkFlash)el._qbkFlash.cancel()}}
  $("fpsChip").addEventListener("click",()=>{const panel=$("performancePanel");panel.hidden=!panel.hidden;$("fpsChip").setAttribute("aria-expanded",String(!panel.hidden));if(!panel.hidden)panel.scrollIntoView({block:"nearest",behavior:lite()?"instant":"smooth"})});
  $("motionToggle").addEventListener("click",()=>setLite(!manualLite));motionQuery.addEventListener("change",()=>setLite(manualLite));
  document.addEventListener("visibilitychange",()=>{if(document.hidden){cancelAnimationFrame(frame);frame=0;samples=[];lastFrame=0;latest=null;text("fpsChip","FPS —");text("perfFps","—");text("perfP95","—");text("perfLate","—");text("perfCpu","—");text("perfStatus","Tab ẩn: tạm ngừng đo.");$("fpsChip").classList.remove("good","slow")}else if(!frame){lastLabel=0;frame=requestAnimationFrame(loop)}});
  frame=requestAnimationFrame(loop);
  return Object.freeze({update,flash,decimate,snapshot:()=>({metrics:latest,draw_frames_total:drawn,visible_points:visiblePoints,reduced_motion:lite()})});
})();
