"""Measure real Chromium rAF cadence; chart stress data is synthetic, never a trading result."""
import json
import os
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
from dashboard import Handler

OUT = Path(os.environ.get("QBK_UI_ARTIFACTS", "/tmp/qbk-ui-artifacts"))
OUT.mkdir(parents=True, exist_ok=True)

MEASURE = """
async ({duration,stress})=>{
 const perf=window.QBKPerformance;
 const synthetic=stress?Array.from({length:12000},(_,i)=>({
   equity_usd:2000+Math.sin(i/31)*12+Math.cos(i/3)*.5,
   mid_usd:.000005+Math.sin(i/17)*.000001
 })):null;
 let tick=0,updates=0,interval=null;
 if(stress){
   const draw=()=>{const count=Math.min(12000,10000+(++tick)*5);perf.update("equityChart",synthetic,count,[],"equity_usd",250,2000);perf.update("priceChart",synthetic,count,[],"mid_usd",165,2000);updates++;if(updates%10===0)perf.flash(document.getElementById("signal"))};
   draw();interval=setInterval(draw,50);
 }
 await new Promise(r=>setTimeout(r,1000));
 const before=perf.snapshot().draw_frames_total;
 const times=await new Promise(resolve=>{
   const stamps=[];let start;
   const cb=t=>{if(start===undefined)start=t;stamps.push(t);if(t-start<duration)requestAnimationFrame(cb);else resolve(stamps)};
   requestAnimationFrame(cb);
 });
 if(interval!==null)clearInterval(interval);
 const gaps=times.slice(1).map((t,i)=>t-times[i]),sorted=gaps.slice().sort((a,b)=>a-b);
 const fps=1000*gaps.length/gaps.reduce((a,b)=>a+b,0),p95=sorted[Math.ceil(sorted.length*.95)-1],late=gaps.filter(x=>x>25).length/gaps.length*100;
 const snap=perf.snapshot();
 return {fps,p95_ms:p95,late_pct:late,frames:gaps.length,draw_frames:snap.draw_frames_total-before,canvas_points:snap.visible_points,updates,monitor:snap.metrics,target_met:fps>=58&&p95<=20&&late<=1};
}
"""


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width":1440,"height":1250}, device_scale_factor=1,
                                reduced_motion="no-preference")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        page.locator("#proMode").click()
        page.locator("#run").click()
        expect(page.locator("#tick")).to_have_text("1 / 22 quan sát")
        page.locator("#equityChart").scroll_into_view_if_needed()
        expect(page.locator("#equityChart canvas")).to_have_count(2)
        expect(page.locator("#priceChart canvas")).to_have_count(2)
        results["historical_replay"] = page.evaluate(MEASURE, {"duration":6000,"stress":False})
        expect(page.locator("#status")).to_have_text("HOÀN TẤT", timeout=18000)
        expect(page.locator("#pnl")).to_have_text("−$3.3554")
        expect(page.locator("#trades tr")).to_have_count(2)
        assert results["historical_replay"]["draw_frames"] > 10
        page.locator("#fpsChip").click()
        expect(page.locator("#performancePanel")).to_be_visible()
        expect(page.locator("#perfFps")).not_to_have_text("—")
        page.screenshot(path=str(OUT / "10-performance-replay.png"), full_page=True)
        # Isolated synthetic visual stress, not a paper-trading scenario.
        stress = browser.new_page(viewport={"width":1440,"height":1250}, device_scale_factor=1,
                                  reduced_motion="no-preference")
        stress.on("pageerror", lambda error: errors.append(str(error)))
        stress.goto(url)
        stress.locator("#proMode").click()
        stress.locator("#equityChart").scroll_into_view_if_needed()
        stress.evaluate("""()=>{const n=document.createElement('p');n.textContent='SYNTHETIC RENDER BENCHMARK — NOT TRADE DATA';document.querySelector('.charts').prepend(n)}""")
        results["synthetic_2x10000_points_20hz"] = stress.evaluate(MEASURE, {"duration":6000,"stress":True})
        s = results["synthetic_2x10000_points_20hz"]
        assert s["updates"] >= 100 and s["draw_frames"] >= 180
        assert 10 < s["canvas_points"] <= 1286
        stress.locator("#fpsChip").click()
        stress.screenshot(path=str(OUT / "11-performance-stress.png"), full_page=True)
        # Decimator preserves an isolated spike and dip; does not mutate source.
        assert stress.evaluate("""()=>{const p=Array.from({length:10000},()=>({v:0}));p[1234].v=100;p[5678].v=-100;const ix=QBKPerformance.decimate(p,p.length,'v');return ix.includes(0)&&ix.includes(9999)&&ix.includes(1234)&&ix.includes(5678)&&ix.length<=642&&p[1234].v===100}""")
        page.locator("#motionToggle").click()
        assert page.evaluate("QBKPerformance.snapshot().reduced_motion")
        page.locator("#motionToggle").click()
        page.emulate_media(reduced_motion="reduce")
        assert page.evaluate("QBKPerformance.snapshot().reduced_motion")
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        page.screenshot(path=str(OUT / "12-performance-mobile.png"), full_page=True)
        assert not errors, errors
        browser.close()
    server.shutdown()
    output={"method":"Chromium headless, visible rAF callback intervals; not physical display/GPU presentation","viewport":"1440x1250 DPR 1","duration_ms_each":6000,"stress_input":"Synthetic 10,000+ visible observations per chart (12,000 allocated), approximately 20 updates/sec with animated chart tails, not a market feed","target":"FPS >=58, p95 <=20 ms, gaps >25 ms <=1%","results":results}
    (OUT/"performance.json").write_text(json.dumps(output,indent=2)+"\n")
    print("QBK PERFORMANCE RESULTS "+json.dumps(output),flush=True)
    for name,m in results.items():
        # A shared CI runner can be noisy; distinguish the target from a hard regression gate.
        assert m["fps"]>=55 and m["p95_ms"]<=25 and m["late_pct"]<=5, (name,m)
    print("PERFORMANCE REGRESSION GATE PASS; 60 FPS TARGET "+("PASS" if all(m["target_met"] for m in results.values()) else "NOT MET"),flush=True)


if __name__=="__main__":
    main()
