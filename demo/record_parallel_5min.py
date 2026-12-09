"""Capture a real headed Chromium screen at 60 samples/s with visible Vietnamese chapters."""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"qbk_lab"))
from dashboard import Handler, Supervisor, AGENTS

OUT=Path(os.environ.get("QBK_DEMO_OUT","/tmp/qbk-demo-video"))
OUT.mkdir(parents=True,exist_ok=True)
SIZE="1600x900"
SECONDS=265
VIDEO_SECONDS=300
chapters=[]
samples=[]


def stamp(t):
    ms=max(0,round(t*1000))
    h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        sup=Supervisor(tmp);Handler.supervisor=sup
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        Thread(target=server.serve_forever,daemon=True).start()
        video=OUT/"QBK_Parallel_Trading_5min_60FPS.mp4"
        proc=None;started=None;end=0;capture_log=None;errors=[]
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=False,args=["--kiosk","--window-position=0,0","--window-size=1600,900","--disable-dev-shm-usage"])
                context=browser.new_context(no_viewport=True,reduced_motion="no-preference")
                page=context.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}")
                expect(page.locator("#connection")).to_have_text("Máy chủ đã kết nối")
                page.locator("#mode").evaluate("(el)=>el.textContent='LIVE · PAPER DEMO'")
                page.evaluate("""()=>{const d=document.createElement('div');d.className='demo-caption';d.id='demoCaption';d.append(document.createElement('small'),document.createElement('span'));document.body.append(d)}""")
                print("QBK SCREEN VIEWPORT",page.evaluate("()=>[innerWidth,innerHeight,devicePixelRatio]"),flush=True)
                capture_log=(OUT/"capture.log").open("w",encoding="utf-8")
                proc=subprocess.Popen(["ffmpeg","-hide_banner","-loglevel","warning","-y",
                    "-thread_queue_size","512","-f","x11grab","-framerate","60","-video_size",SIZE,
                    "-draw_mouse","0","-i",os.environ["DISPLAY"]+"+0,0","-an","-c:v","libx264",
                    "-preset","ultrafast","-crf","22","-pix_fmt","yuv420p","-r","60","-fps_mode","cfr",
                    "-t",str(VIDEO_SECONDS),"-movflags","+faststart",str(video)],stdin=subprocess.PIPE,stdout=capture_log,stderr=capture_log)
                started=time.monotonic()

                def chapter(title,description):
                    chapters.append({"start_s":round(time.monotonic()-started,3),"title":title,"text":description})
                    page.locator("#demoCaption").evaluate("(e,c)=>{e.firstChild.textContent=c[0];e.lastChild.textContent=c[1]}",[title,description])
                    print("QBK CHAPTER",title,flush=True)

                def wait(ms):
                    deadline=time.monotonic()+ms/1000
                    while time.monotonic()<deadline:
                        page.wait_for_timeout(min(2500,max(20,int((deadline-time.monotonic())*1000))))
                        fps=page.evaluate("window.qbkLabFps||null")
                        if fps:samples.append({"at_s":round(time.monotonic()-started,3),**fps})
                        if proc.poll() is not None and time.monotonic()-started<297:raise RuntimeError("Screen recorder exited early")

                def scroll(selector):
                    page.locator(selector).evaluate("(el)=>el.scrollIntoView({block:'start',behavior:'smooth'})")

                chapter("01 / KHỞI ĐỘNG","QBK 2.4 • 3 worker riêng • 2.000 USD ảo mỗi agent. Demo theo lịch, không phải AI đã chứng minh sinh lời.")
                wait(3500)
                page.locator("#duration").select_option(str(SECONDS))
                page.locator("#startDemo").click()
                expect(page.locator("#runState")).to_contain_text("RUNNING",timeout=20000)
                page.locator("#focusMode").click()
                chapter("02 / SONG SONG","Ba agent cùng lấy báo giá API thật, giữ sổ tiền riêng. Không gửi lệnh blockchain.")
                # Keep all three cards in frame throughout, including entry and exit animations.
                chapters_at=[
                    (25,"03 / MUA PAPER","BUY màu xanh: trừ tiền ảo, ghi phí và số token ước tính. Mỗi hiệu ứng bắt nguồn từ sự kiện worker."),
                    (55,"04 / BÁN PAPER","SELL màu đỏ: đóng vị thế theo lịch riêng, tính phí và lãi/lỗ thực hiện. Giá API có thể lặp."),
                    (90,"05 / VÒNG GIAO DỊCH TIẾP THEO","Các vòng mua/bán lặp theo lịch giữ 18/23/28 giây. Không chia sẻ tín hiệu hoặc vốn."),
                    (125,"06 / BIỂU ĐỒ REALTIME","Đường vốn và giá cập nhật từ báo giá nhận được. Marker BUY/SELL không phải khớp lệnh tại sàn."),
                    (165,"07 / KIỂM SOÁT VỐN","Mỗi agent dùng lệnh khoảng 40 USD ảo. Không ép có lãi; chặn khi thiếu giá hoặc thanh khoản."),
                    (205,"08 / TIẾP TỤC SONG SONG","Quan sát cả ba sổ tiền, số vị thế và log giao dịch. FPS trình duyệt được đo riêng."),
                    (245,"09 / KẾT THÚC CÁC VỊ THẾ","Không mở lệnh mới khi gần hết phiên. Không tạo lệnh bán nếu nguồn giá không đáp ứng.")
                ]
                for at,title,description in chapters_at:
                    wait(max(0,int((at-(time.monotonic()-started))*1000)))
                    chapter(title,description)
                deadline=started+290
                while "FINISHED" not in page.locator("#runState").text_content():
                    # In focus mode runState is hidden but still updated by the real browser.
                    if time.monotonic()>deadline:raise RuntimeError("Trial did not finish within recording budget")
                    wait(1000)
                finals={};trade_events=[]
                for a in AGENTS:
                    ev=sup.events[a]
                    assert ev and ev[-1]["kind"]=="complete",(a,sup.states[a])
                    finals[a]=ev[-1]
                    trade_events.extend(e for e in ev if e["kind"]=="trade")
                    (OUT/(a+".jsonl")).write_text(sup.export(a),encoding="utf-8")
                positions=set();max_open=0
                for e in sorted(trade_events,key=lambda e:e["source"]["received_unix"]):
                    if e["side"]=="BUY":positions.add(e["agent"])
                    else:positions.discard(e["agent"])
                    max_open=max(max_open,len(positions))
                total=sum(r["samples"] for r in finals.values());trades=sum(r["trades"] for r in finals.values())
                pnl=sum(float(r["pnl"]) for r in finals.values())
                chapter("10 / KẾT QUẢ NGHIỆM THU",f"{trades} lệnh paper • {sum(r['closed'] for r in finals.values())} vòng đóng • tối đa {max_open}/3 vị thế đồng thời • PnL {pnl:+.4f} USD.")
                page.screenshot(path=str(OUT/"demo-final.png"))
                restored=Supervisor(tmp)
                assert restored.run_id==sup.run_id and restored.status=="FINISHED"
                assert all(restored.events[a]==sup.events[a] for a in AGENTS)
                (OUT/"parallel-check.json").write_text(json.dumps({"max_simultaneous_positions":max_open,"all_agents_round_trip":all(r["closed"]>=1 and not r["position_open"] for r in finals.values()),"mode":"SCHEDULED_PAPER_DEMO"},indent=2))
                wait(max(0,int((298-(time.monotonic()-started))*1000)))
                (OUT/"demo-summary.json").write_text(json.dumps(finals,indent=2),encoding="utf-8")
                metrics={"source":"Browser requestAnimationFrame, rolling samples while recording; not display/GPU presentation","sample_count":len(samples),"samples":samples}
                if samples:
                    metrics["median_fps"]=statistics.median(s["fps"] for s in samples)
                    metrics["worst_sample_p95_ms"]=max(s["p95"] for s in samples)
                    metrics["windows_meeting_target"]=sum(s["fps"]>=58 and s["p95"]<=20 and s["late_pct"]<=1 for s in samples)
                (OUT/"browser-fps.json").write_text(json.dumps(metrics,indent=2),encoding="utf-8")
                print("QBK ACCEPTANCE FINAL "+json.dumps(finals),flush=True)
                print("QBK BROWSER FPS "+json.dumps({k:v for k,v in metrics.items() if k!="samples"}),flush=True)
                print("QBK RECOVERY PASS",flush=True)
                assert not errors,errors
                assert total>0,"All live data unavailable; trial inconclusive"
                assert all(r["closed"]>=1 and not r["position_open"] for r in finals.values()),"Not all agents completed a paper round trip"
                assert max_open==3,"Three simultaneous positions not observed"
                # Finalize capture while the real browser is still open.
                end=VIDEO_SECONDS
                if proc.wait(timeout=20)!=0:raise RuntimeError("ffmpeg capture failed")
                context.close();browser.close()
        finally:
            if proc and proc.poll() is None:
                try:proc.stdin.write(b"q\n");proc.stdin.flush();proc.wait(timeout=20)
                except Exception:proc.kill();proc.wait()
            if capture_log:capture_log.close()
            if started is not None:
                end=end or time.monotonic()-started
                (OUT/"chapters.json").write_text(json.dumps(chapters,ensure_ascii=False,indent=2),encoding="utf-8")
                with (OUT/"QBK_Parallel_Trading_VI.srt").open("w",encoding="utf-8") as f:
                    for i,ch in enumerate(chapters):
                        until=chapters[i+1]["start_s"] if i+1<len(chapters) else end
                        f.write(f"{i+1}\n{stamp(ch['start_s'])} --> {stamp(until)}\n{ch['title']}\n{ch['text']}\n\n")
            sup.stop()
            for t in sup.threads:t.join(timeout=20)
            server.shutdown()
    if not video.exists() or video.stat().st_size==0:raise RuntimeError("Missing video")


if __name__=="__main__":main()
