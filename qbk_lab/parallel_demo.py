"""Explicit scheduled paper-fill demonstration, never a validated strategy or live order."""
import time
from decimal import Decimal as D
from worker import Trial, CAPITAL, ORDER, MIN_LIQ, FEE, SLIP, NETWORK, POLL, buy, sell, utc, dec
from market_stream import LogMonitor

PROFILE={"A":("BONK",18),"B":("WIF",23),"C":("POPCAT",28)}
MODE="SCHEDULED_PAPER_DEMO"


class ParallelDemo(Trial):
    def __init__(self,agent,seconds,emit,start_at=None,**kwargs):
        super().__init__(agent,seconds,emit,**kwargs)
        self.start_at=start_at
        self.entry_count=0
        self.last_receipt=None
        self.exit_due=None
        self.next_entry=None

    def emit(self,kind,**extra):
        super().emit(kind,mode=MODE,**extra)

    def state(self):
        return {**super().state(),"demo":True,"round_trips":self.closed}

    def run(self):
        preferred,hold=PROFILE[self.agent]
        self.emit("start",family="scheduled_demo",budget=CAPITAL,order=ORDER,
                  fee_each_side=FEE,slippage_each_side=SLIP,network_usd=NETWORK,
                  requested_seconds=self.seconds,poll_seconds=POLL,
                  limitations=["Scheduled paper fills for UI and ledger acceptance, not autonomous research.",
                               "New HTTP quote receipts may contain identical prices; simulated fills use the received quote and modeled costs.",
                               "No exchange execution, wallet signing, or guaranteed profit."])
        try:
            pairs,meta=self.fetch_discover()
            self.emit("source",phase="discovery",source=meta,pools=pairs)
            pair=next((p for p in pairs if p["symbol"]==preferred),max(pairs,key=lambda p:p["liquidity"]))
        except Exception as exc:
            self.errors+=1;self.emit("error",phase="discovery",message=str(exc)[:300])
            self.finish("BLOCKED","no real market source");return
        self.emit("strategy",status="DEMO",family="scheduled_demo",selected_pool=pair,
                  selected=None,finalists=[],variants_tested=0,research_compute_ms=0,
                  research_available=False,demo_hold_seconds=hold,
                  explanation="Scheduled BUY/SELL acceptance; independent paper ledger, not validated strategy.")
        self.monitor=LogMonitor(pair["pair"]);self.monitor.start()
        # A common launch epoch only synchronizes the presentation, not strategies or ledgers.
        if self.start_at:
            delay=self.start_at-time.time()
            if delay>0:time.sleep(min(20,delay))
        begin=time.monotonic();deadline=begin+self.seconds
        self.next_entry=time.time()
        try:
            while time.monotonic()<deadline:
                cycle=time.monotonic()
                try:
                    q,meta=self.fetch_quote(pair)
                    self.demo_quote(q,meta,hold,allow_buy=(deadline-time.monotonic())>hold+12)
                except Exception as exc:
                    self.errors+=1
                    if self.qty:self.last_mark_known=False
                    self.emit("error",phase="live_quote",message=str(exc)[:300],**self.state())
                delay=min(POLL-(time.monotonic()-cycle),deadline-time.monotonic())
                if delay>0:time.sleep(delay)
        finally:
            if self.monitor:
                self.emit("stream",**self.monitor.snapshot());self.monitor.close()
        status="COMPLETE" if self.closed and not self.qty else "STALE_MARK" if self.qty else "BLOCKED"
        self.finish(status,"scheduled paper demo ended; no real orders; no forced closing on missing quotes")

    def demo_quote(self,q,meta,hold,allow_buy=True):
        start=time.monotonic();p,liq=dec(q["price"]),dec(q["liquidity"]);ts=meta["received_unix"]
        if not 0<=time.time()-ts<=30 or p<=0 or liq<=0 or meta.get("http_status")!=200:
            raise ValueError("invalid or stale quote receipt")
        if self.last_receipt is not None and ts<=self.last_receipt:
            raise ValueError("non-increasing receipt time")
        self.last_receipt=ts;self.samples+=1;self.last_quote_at=meta["received_at"]
        h=meta["sha256"];duplicate=h in self.hashes;self.hashes.add(h)
        market_duplicate=(p,liq)==self.last_market_fingerprint
        self.duplicates+=int(duplicate);self.market_duplicates+=int(market_duplicate)
        if not market_duplicate:self.last_distinct_market_at=ts
        self.last_market_fingerprint=(p,liq)
        side=None;quantity=None;delta=None;realized=None
        if liq>=MIN_LIQ and self.qty and self.exit_due is not None and ts>=self.exit_due:
            quantity=self.qty;delta=sell(p,liq,self.qty);realized=delta-self.cost
            self.cash+=delta;self.realized+=realized;self.closed+=1;self.wins+=int(realized>0)
            self.qty=D(0);self.cost=D(0);self.exit_due=None;self.next_entry=ts+8
            self.trades+=1;side="SELL"
        elif liq>=MIN_LIQ and not self.qty and allow_buy and self.next_entry is not None and ts>=self.next_entry:
            self.qty,self.cost=buy(p,liq,self.cash);self.cash-=self.cost
            self.entered=ts;self.exit_due=ts+hold;self.entry_count+=1
            quantity=self.qty;delta=-self.cost;self.trades+=1;side="BUY"
        self.last_mark_known=not self.qty or liq>=MIN_LIQ
        if self.last_mark_known:
            self.last_value=sell(p,liq,self.qty) if self.qty else D(0)
            self.last_equity=self.cash+self.last_value;self.peak=max(self.peak,self.last_equity)
            self.dd=max(self.dd,(self.peak-self.last_equity)/self.peak)
        if side:
            self.emit("trade",side=side,symbol=q["symbol"],pool=q["pair"],price=p,quantity=quantity,
                      cash_change=delta,realized_pnl=realized,reason="scheduled_paper_entry" if side=="BUY" else "scheduled_paper_exit",
                      source=meta,duplicate_payload=duplicate,market_duplicate=market_duplicate,
                      **self.state())
        self.emit("snapshot",symbol=q["symbol"],pool=q["pair"],quote=q,source=meta,
                  venue_timestamp=None,duplicate_payload=duplicate,market_duplicate=market_duplicate,
                  compute_ms=round((time.monotonic()-start)*1000,3),**self.state())
