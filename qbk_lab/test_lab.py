"""Real Chromium acceptance test using actual pilot archive and live isolated Docker workers."""
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer

from playwright.sync_api import sync_playwright, expect
from dashboard import Handler, Supervisor, AGENTS

OUT=Path(os.environ.get("QBK_LAB_ARTIFACTS","/tmp/qbk-lab-ui"))
OUT.mkdir(parents=True,exist_ok=True)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        sup=Supervisor(tmp);Handler.supervisor=sup
        srv=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1440,"height":1100},accept_downloads=True)
                errs=[]
                page.on("pageerror",lambda e:errs.append(str(e)))
                page.goto(url)
                expect(page.locator("#comparison tr")).to_have_count(3)
                expect(page.locator("#connection")).to_have_text("Máy chủ đã kết nối")
                page.locator("#cloud").click()
                expect(page.locator("#mode")).to_have_text("CLOUD PILOT · LƯU TRỮ")
                for a in AGENTS:
                    expect(page.locator("#equity"+a)).to_have_text("$2,000.00")
                    expect(page.locator("#counts"+a)).to_have_text("0 / 15")
                    expect(page.locator("#market"+a)).to_contain_text("3 payload")
                    expect(page.locator("#state"+a)).to_have_text("Hoàn thành")
                with page.expect_download() as d:
                    page.locator("#exportA").click()
                d.value.save_as(OUT/"archived-A.jsonl")
                archived=[json.loads(l) for l in (OUT/"archived-A.jsonl").read_text().splitlines()]
                assert archived[-1]["kind"]=="complete" and archived[-1]["samples"]==15
                page.screenshot(path=str(OUT/"01-real-archive.png"),full_page=True)
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                page.screenshot(path=str(OUT/"02-mobile.png"),full_page=True)
                page.set_viewport_size({"width":1440,"height":1100})
                page.locator("#local").click()
                expect(page.locator("#mode")).to_have_text("LIVE · CODESPACES")
                page.locator("#duration").select_option("75")
                page.locator("#start").click()
                expect(page.locator("#runState")).to_contain_text("RUNNING",timeout=20000)
                # Inspect the actual containers without exposing environment values.
                deadline=time.monotonic()+25;inspected=None
                while time.monotonic()<deadline:
                    with sup.lock:names=list(sup.names.values())
                    if len(names)==3:
                        proc=subprocess.run(["docker","inspect",*names],capture_output=True,text=True)
                        if proc.returncode==0:
                            data=json.loads(proc.stdout)
                            if all(v["State"]["Running"] for v in data):
                                inspected=data;break
                    time.sleep(.2)
                assert inspected is not None,"Could not inspect three running workers"
                networks=[]
                image=json.loads(subprocess.check_output(["docker","image","inspect","qbk-lab:local"],text=True))[0]
                image_env=dict(v.split("=",1) for v in image["Config"]["Env"])
                for c in inspected:
                    h=c["HostConfig"]
                    assert h["ReadonlyRootfs"] and not h["Privileged"] and h["IpcMode"]=="none"
                    assert "ALL" in h["CapDrop"]
                    assert not h.get("Binds") and not h.get("PortBindings")
                    assert not any(m["Type"] in {"bind","volume"} for m in c.get("Mounts",[]))
                    n=list(c["NetworkSettings"]["Networks"]);assert len(n)==1;networks+=n
                    actual_env=dict(v.split("=",1) for v in c["Config"]["Env"])
                    assert actual_env==image_env, "Container inherited host environment"
                    for name,v in actual_env.items():
                        if name=="GPG_KEY":
                            assert re.fullmatch(r"[0-9a-fA-F]{40}",v), "Expected public Python signing-key fingerprint"
                        else:
                            assert not any(word in name.upper() for word in ("TOKEN","KEY","SECRET","PASSWORD")), "Unexpected credential-like variable"
                assert len(set(networks))==3
                print("ISOLATION PASS: 3 running containers, distinct networks, read-only, no shared mounts, ports or secret environment variables",flush=True)
                page.wait_for_timeout(5000)
                page.screenshot(path=str(OUT/"03-live-running.png"),full_page=True)
                expect(page.locator("#runState")).to_contain_text("FINISHED",timeout=140000)
                for a in AGENTS:
                    ev=sup.events[a]
                    assert ev and ev[-1]["kind"]=="complete", (a,sup.states[a])
                    assert all(e["agent"]==a for e in ev)
                    assert ev[-1]["capital"]=="2000"
                    assert ev[-1]["status"] in {"COMPLETE","BLOCKED","STALE_MARK"}
                    (OUT/(a+"-local.jsonl")).write_text(sup.export(a))
                actual=sum(sup.events[a][-1]["samples"] for a in AGENTS)
                assert actual>0,"All live sources unavailable; UI live data test inconclusive"
                page.screenshot(path=str(OUT/"04-live-complete.png"),full_page=True)
                assert not errs,errs
                print("LAB UI PASS: real archive, mobile, export, three independent Docker trials, observed snapshots",actual,flush=True)
                browser.close()
        finally:
            sup.stop()
            for t in sup.threads:t.join(timeout=20)
            srv.shutdown()


if __name__=="__main__":main()
