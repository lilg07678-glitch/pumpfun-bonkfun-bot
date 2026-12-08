"""Browser acceptance checks for beginner UI and read-only wallet discovery."""
import os
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
from dashboard import Handler

OUT = Path(os.environ.get("QBK_UI_ARTIFACTS", "/tmp/qbk-ui-artifacts"))
OUT.mkdir(parents=True, exist_ok=True)
ADDRESS = "11111111111111111111111111111111"
MOCK = """
(() => {
 const calls=window.walletCalls={connect:0,disconnect:0,sign:0};
 const address="11111111111111111111111111111111";
 const account={address,chains:["solana:mainnet"],publicKey:new Uint8Array(32)};
 let onChange;
 const wallet={name:"QBK Test Wallet",chains:["solana:mainnet"],features:{
   "standard:connect":{connect:async()=>{calls.connect++;return {accounts:[account]}}},
   "standard:disconnect":{disconnect:async()=>{calls.disconnect++}},
   "standard:events":{on:(_event,cb)=>{onChange=cb;return ()=>{onChange=undefined}}},
   "solana:signTransaction":{signTransaction:async()=>{calls.sign++;throw Error("Forbidden")}},
   "solana:signAndSendTransaction":{signAndSendTransaction:async()=>{calls.sign++;throw Error("Forbidden")}},
   "solana:signMessage":{signMessage:async()=>{calls.sign++;throw Error("Forbidden")}}
 }};
 window.mockWalletChange=()=>onChange?.({accounts:[]});
 const unsupported={name:"Ethereum-only",chains:["eip155:1"],features:{"standard:connect":{connect:async()=>({accounts:[]})}}};
 window.addEventListener("wallet-standard:app-ready",e=>e.detail.register(wallet,unsupported));
})();
"""


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1150})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script(MOCK)
        page.goto(url)
        expect(page.locator("#healthState")).to_have_text("Engine mô phỏng sẵn sàng")
        expect(page.locator("#basicMode")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("[name=fee_rate]")).not_to_be_visible()
        assert page.evaluate("walletCalls.connect") == 0
        page.locator("#guideOpen").click()
        expect(page.locator("#helpDialog")).to_be_visible()
        page.locator('[data-close="helpDialog"]').click()
        page.locator("#walletOpen").click()
        expect(page.locator("#walletDialog")).to_be_visible()
        expect(page.locator("#walletList")).to_contain_text("QBK Test Wallet")
        expect(page.locator("#walletList")).not_to_contain_text("Ethereum-only")
        page.get_by_role("button", name="QBK Test Wallet").click()
        expect(page.locator("#walletAddress")).to_have_text(ADDRESS)
        assert page.evaluate("walletCalls.connect") == 1
        assert page.evaluate("walletCalls.sign") == 0
        page.screenshot(path=str(OUT / "06-wallet-read-only-mock.png"))
        page.evaluate("mockWalletChange()")
        expect(page.locator("#accountBox")).not_to_be_visible()
        page.get_by_role("button", name="QBK Test Wallet").click()
        expect(page.locator("#walletAddress")).to_have_text(ADDRESS)
        page.locator("#walletDisconnect").click()
        expect(page.locator("#accountBox")).not_to_be_visible()
        assert page.evaluate("walletCalls.disconnect") == 1
        page.locator(".wallet-manual summary").click()
        page.locator("#watchAddress").fill("not-a-wallet")
        page.locator("#watchForm button").click()
        expect(page.locator("#watchError")).to_be_visible()
        page.locator("#watchAddress").fill(ADDRESS)
        page.locator("#watchForm button").click()
        expect(page.locator("#walletMessage")).to_contain_text("chưa xác minh")
        page.locator("#walletDisconnect").click()
        page.locator('[data-close="walletDialog"]').click()
        page.locator("#quickStart").click()
        expect(page.locator("#tick")).to_have_text("1 / 22 quan sát")
        page.locator("#emergency").click()
        expect(page.locator("#status")).to_have_text("ĐÃ DỪNG")
        before = page.locator("#tick").inner_text()
        page.wait_for_timeout(900)
        assert page.locator("#tick").inner_text() == before
        expect(page.locator("#pause")).to_be_disabled()
        expect(page.locator("#run")).to_be_disabled()
        page.locator("#reset").click()
        expect(page.locator("#status")).to_have_text("SẴN SÀNG")
        page.locator("#proMode").click()
        expect(page.locator("[name=fee_rate]")).to_be_visible()
        page.locator("#basicMode").click()
        page.screenshot(path=str(OUT / "07-basic-home.png"), full_page=True)
        page.locator("#proMode").click()
        page.screenshot(path=str(OUT / "08-pro-home.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.locator("#basicMode").click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
        page.screenshot(path=str(OUT / "09-basic-mobile.png"), full_page=True)
        assert page.evaluate("walletCalls.sign") == 0
        assert not errors, errors
        print("BEGINNER UX PASS: help, mode switch, one-click replay, emergency stop, mobile", flush=True)
        print("WALLET MOCK PASS: discovered Solana, excluded Ethereum, explicit connect, account change, disconnect, watch-only, zero signing calls", flush=True)
        browser.close()
    server.shutdown()


if __name__ == "__main__":
    main()
