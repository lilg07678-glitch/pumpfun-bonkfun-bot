"""End-to-end browser test of the actual QBK replay dashboard."""
import json
import os
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

from dashboard import Handler, simulate

OUT = Path(os.environ.get("QBK_UI_ARTIFACTS", "/tmp/qbk-ui-artifacts"))
OUT.mkdir(parents=True, exist_ok=True)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    default = json.loads(json.dumps(simulate({}), default=str))
    assert json.load(urlopen(url + "/api/replay")) == default
    for bad in ({"order_usd": "101"}, {"capital": "NaN"}, {"private_key": "invalid"},
                {"max_hold_seconds": "1.5"}):
        req = Request(url + "/api/replay", json.dumps(bad).encode(),
                      {"Content-Type": "application/json"})
        try:
            urlopen(req)
            raise AssertionError("Invalid request accepted")
        except HTTPError as exc:
            assert exc.code == 400
    print("API validation: 4 invalid requests rejected; default matches engine", flush=True)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1160},
                                reduced_motion="no-preference", accept_downloads=True)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.locator("#basicMode")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("[name=fee_rate]")).not_to_be_visible()
        page.locator("#proMode").click()
        expect(page.locator("[name=fee_rate]")).to_be_visible()
        expect(page.locator("#equity")).to_have_text("$2,000.00")
        page.locator("#run").click()
        expect(page.locator("#tick")).to_have_text("1 / 22 quan sát")
        expect(page.locator("#signal")).to_have_attribute("data-kind", "buy")
        assert page.locator("#signal").evaluate("(e)=>e.getAnimations().some(a=>a.playState==='running')")
        assert page.locator("#equityChart [data-trade=BUY]").evaluate("(e)=>e.getAnimations().some(a=>a.playState==='running')")
        print("BUY signal and chart-marker animations are running in Chromium", flush=True)
        page.screenshot(path=str(OUT / "01-buy.png"))
        page.locator("#pause").click()
        before = page.locator("#tick").inner_text()
        page.wait_for_timeout(900)
        assert before == page.locator("#tick").inner_text()
        expect(page.locator("#status")).to_have_text("TẠM DỪNG")
        page.locator("#step").click()
        assert page.locator("#tick").inner_text() != before
        page.locator("#speed").select_option("300")
        page.locator("#pause").click()
        expect(page.locator("#signal")).to_have_attribute("data-kind", "warning", timeout=10000)
        expect(page.locator("#signalTitle")).to_contain_text("Stop loss")
        assert page.locator("#signal").evaluate("(e)=>e.getAnimations().some(a=>a.playState==='running')")
        print("SELL stop-loss alert animation, pause and single-step verified", flush=True)
        page.screenshot(path=str(OUT / "02-stop-loss.png"))
        expect(page.locator("#status")).to_have_text("HOÀN TẤT", timeout=15000)
        expect(page.locator("#equity")).to_have_text("$1,996.64")
        expect(page.locator("#pnl")).to_have_text("−$3.3554")
        expect(page.locator("#trades tr")).to_have_count(2)
        expect(page.locator("#observations tr")).to_have_count(22)
        expect(page.locator("#history tr")).to_have_count(1)
        with page.expect_download() as download:
            page.locator("#export").click()
        download.value.save_as(OUT / "run-1.json")
        assert json.loads((OUT / "run-1.json").read_text()) == default
        page.screenshot(path=str(OUT / "03-run-1-complete.png"), full_page=True)
        # Second independent scenario, same historical fixture, not a second live fill.
        page.locator("[name=order_usd]").fill("40")
        page.locator("#speed").select_option("120")
        page.locator("#run").click()
        expect(page.locator("#status")).to_have_text("ĐANG PHÁT")
        expect(page.locator("#status")).to_have_text("HOÀN TẤT", timeout=15000)
        expect(page.locator("#history tr")).to_have_count(2)
        expected = json.loads(json.dumps(simulate({"order_usd": "40"}), default=str))
        with page.expect_download() as download:
            page.locator("#export").click()
        download.value.save_as(OUT / "run-2.json")
        assert json.loads((OUT / "run-2.json").read_text()) == expected
        expect(page.locator("#equity")).to_have_text("$"+format(float(expected["final_equity_usd"]),",.2f"))
        expect(page.locator("#trades tr")).to_have_count(len(expected["trades"]))
        page.locator("details.data summary").click()
        page.screenshot(path=str(OUT / "04-run-2-complete.png"), full_page=True)
        page.set_viewport_size({"width": 390,"height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), "Mobile horizontal overflow"
        page.screenshot(path=str(OUT / "05-mobile.png"), full_page=True)
        assert not errors, errors
        page.reload()
        expect(page.locator("#history tr")).to_have_count(2)
        expect(page.locator("#basicMode")).to_have_attribute("aria-pressed", "true")
        print("Basic/Pro views and local history reload verified", flush=True)
        print("Both exported reports exactly equal Python engine results; no page errors", flush=True)
        print("RUN 1", default["final_equity_usd"], default["pnl_usd"], flush=True)
        print("RUN 2", expected["final_equity_usd"], expected["pnl_usd"], flush=True)
        print("Screenshots and JSON captured:", OUT, flush=True)
        browser.close()
    server.shutdown()
    print("QBK UI E2E PASS", flush=True)


if __name__ == "__main__":
    main()
