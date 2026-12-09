"""Record the actual QBK Lab interface during a fresh isolated paper run."""
import json
import os
import sys
import tempfile
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"qbk_lab"))
from dashboard import Handler, Supervisor, AGENTS

OUT=Path(os.environ.get("QBK_DEMO_OUT","/tmp/qbk-demo-video"))
OUT.mkdir(parents=True,exist_ok=True)

def main():
    with tempfile.TemporaryDirectory() as tmp:
        supervisor=Supervisor(tmp);Handler.supervisor=supervisor
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                context=browser.new_context(viewport={"width":1600,"height":900},device_scale_factor=1,record_video_dir=str(OUT/"raw"),record_video_size={"width":1600,"height":900},reduced_motion="no-preference")
                page=context.new_page()
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                expect(page.locator("#connection")).to_have_text("Máy chủ đã kết nối")
                # Presentation label only; all financial values come from actual workers.
                page.locator("#mode").evaluate("(el)=>el.textContent='LIVE · CLOUD DEMO'")
                page.wait_for_timeout(2200)
                page.locator("#duration").select_option("75")
                page.locator("#start").click()
                expect(page.locator("#runState")).to_contain_text("RUNNING",timeout=20000)
                page.wait_for_timeout(3000)
                page.evaluate("document.querySelector('.compare').scrollIntoView({behavior:'smooth',block:'start'})")
                page.wait_for_timeout(10000)
                page.evaluate("document.querySelector('#agents').scrollIntoView({behavior:'smooth',block:'start'})")
                page.wait_for_timeout(11000)
                page.locator("#agentA details").nth(1).evaluate("(el)=>el.open=true")
                page.evaluate("document.querySelector('#agentA details:nth-of-type(2)').scrollIntoView({behavior:'smooth',block:'center'})")
                page.wait_for_timeout(9000)
                page.locator("#agentA details").nth(1).evaluate("(el)=>el.open=false")
                page.evaluate("document.querySelector('#logs').closest('section').scrollIntoView({behavior:'smooth',block:'start'})")
                page.wait_for_timeout(9000)
                page.evaluate("document.querySelector('.compare').scrollIntoView({behavior:'smooth',block:'start'})")
                expect(page.locator("#runState")).to_contain_text("FINISHED",timeout=140000)
                page.wait_for_timeout(3500)
                page.screenshot(path=str(OUT/"demo-final.png"),full_page=True)
                finals={}
                for a in AGENTS:
                    events=supervisor.events[a]
                    assert events and events[-1]["kind"]=="complete",(a,supervisor.states[a])
                    finals[a]=events[-1]
                    (OUT/(a+".jsonl")).write_text(supervisor.export(a),encoding="utf-8")
                (OUT/"demo-summary.json").write_text(json.dumps(finals,indent=2),encoding="utf-8")
                video=page.video
                context.close()
                video.save_as(OUT/"demo.webm")
                browser.close()
                print("QBK DEMO FINAL "+json.dumps(finals),flush=True)
                assert not errors,errors
                assert sum(r["samples"] for r in finals.values())>0,"No live quotes; video records blocked outcome"
        finally:
            supervisor.stop()
            for t in supervisor.threads:t.join(timeout=20)
            server.shutdown()

if __name__=="__main__":main()
