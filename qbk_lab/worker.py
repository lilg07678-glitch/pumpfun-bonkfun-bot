"""Independent public-market paper trial. No model keys, wallet, signing, or live orders."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
import statistics
import time
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from datetime import datetime, timezone
from decimal import Decimal as D, localcontext, ROUND_DOWN
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from market_stream import LogMonitor

MINTS = {
    "BONK": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263",
    "WIF": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm",
    "POPCAT": "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr",
}
FAMILIES = {"A": "momentum", "B": "mean_reversion", "C": "breakout"}
QUOTE_MINTS = {"So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"}
DEX = "https://api.dexscreener.com"
GECKO = "https://api.geckoterminal.com/api/v2"
CAPITAL = D("2000")
ORDER = D("40")
FEE = D("0.005")  # assumed all-in protocol fee, each side
SLIP = D("0.002")  # assumed additional adverse execution, each side
NETWORK = D("0.01")
MIN_LIQ = D("50000")
POLL = 5
MAX_BODY = 2_000_000
BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}\Z")


def utc(ts=None):
    return datetime.fromtimestamp(time.time() if ts is None else ts, timezone.utc).isoformat()


def dec(v):
    x = D(str(v))
    if not x.is_finite():
        raise ValueError("nonfinite number")
    return x


def valid_address(v):
    return isinstance(v, str) and bool(BASE58.fullmatch(v))


def dump(v):
    return json.dumps(v, default=str, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get_json(url):
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname not in {"api.dexscreener.com", "api.geckoterminal.com"} or u.username or u.password or u.port:
        raise ValueError("source not permitted")
    if not (u.path.startswith("/tokens/v1/solana/") or
            u.path.startswith("/latest/dex/pairs/solana/") or
            u.path.startswith("/api/v2/networks/solana/pools/")):
        raise ValueError("source path not permitted")
    start = time.monotonic()
    req = Request(url, headers={"User-Agent": "QBK-Paper-Research/1.0", "Accept": "application/json", "Cache-Control": "no-cache"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=12) as r:
        raw = r.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise ValueError("response too large")
        received = time.time()
        meta = {"url": url, "received_at": utc(received), "received_unix": received,
                "http_status": r.status, "http_date": r.headers.get("Date"),
                "http_age": r.headers.get("Age"), "sha256": hashlib.sha256(raw).hexdigest(),
                "latency_ms": round((time.monotonic()-start)*1000, 2)}
    return json.loads(raw, parse_float=D), meta


def normalize_pair(row):
    if row.get("chainId") != "solana":
        raise ValueError("wrong chain")
    mint = row["baseToken"]["address"]
    if mint not in MINTS.values() or row.get("quoteToken", {}).get("address") not in QUOTE_MINTS or not valid_address(row.get("pairAddress")):
        raise ValueError("unrecognized base token or pair")
    price, liq = dec(row["priceUsd"]), dec(row["liquidity"]["usd"])
    if price <= 0 or liq <= 0:
        raise ValueError("nonpositive price/liquidity")
    return {"mint": mint, "symbol": next(k for k,v in MINTS.items() if v==mint),
            "pair": row["pairAddress"], "dex": str(row.get("dexId", ""))[:50],
            "price": price, "liquidity": liq,
            "volume_24h": dec(row.get("volume", {}).get("h24", 0) or 0),
            "market_change_5m": dec(row.get("priceChange", {}).get("m5", 0) or 0)}


def discover():
    url = DEX + "/tokens/v1/solana/" + ",".join(MINTS.values())
    raw, meta = get_json(url)
    if not isinstance(raw, list):
        raise ValueError("invalid pair discovery response")
    found = {}
    for row in raw:
        try:
            pair = normalize_pair(row)
            if pair["liquidity"] >= MIN_LIQ and (pair["mint"] not in found or pair["liquidity"] > found[pair["mint"]]["liquidity"]):
                found[pair["mint"]] = pair
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue
    if not found:
        raise ValueError("no eligible pool")
    return sorted(found.values(), key=lambda p:p["symbol"]), meta


def retry_after_seconds(value):
    if not value:return 15.0
    try:delay=float(value)
    except ValueError:
        try:delay=parsedate_to_datetime(value).timestamp()-time.time()
        except (ValueError,TypeError,OverflowError,AttributeError):return 15.0
    if not math.isfinite(delay):return 15.0
    return max(1.0,delay)


def history(pair):
    url = (GECKO + "/networks/solana/pools/" + pair["pair"] +
           "/ohlcv/minute?aggregate=1&limit=600&include_empty_intervals=true&currency=usd&token=" + pair["mint"])
    raw, meta = get_json(url)
    latest_closed = int(meta["received_unix"]//60)*60-60
    by_time = {}
    for row in raw["data"]["attributes"]["ohlcv_list"]:
        try:
            t, op, hi, lo, close, vol = row[:6]
            t = int(t); op, hi, lo, close, vol = map(dec, (op,hi,lo,close,vol))
            if t <= latest_closed and t%60==0 and min(op,hi,lo,close)>0 and vol>=0 and lo<=min(op,close)<=max(op,close)<=hi:
                by_time[t] = [t,op,hi,lo,close,vol]
        except (ValueError, TypeError, ArithmeticError):
            continue
    rows = sorted(by_time.values(), key=lambda r:r[0])
    # Work only with a recent contiguous suffix, no silently filled gaps.
    suffix = []
    for row in rows:
        if suffix and row[0]-suffix[-1][0]!=60:
            suffix=[]
        suffix.append(row)
    if len(suffix)<80 or latest_closed-suffix[-1][0]>180:
        raise ValueError("insufficient recent contiguous closed candles")
    return suffix, meta


def variants(family):
    for window in (4,8,12,20):
        for threshold in (D("0.002"),D("0.005"),D("0.010")):
            for stop,take,hold in ((D(".015"),D(".025"),6),(D(".025"),D(".05"),12)):
                yield {"family":family,"window":window,"threshold":threshold,
                       "stop":stop,"take":take,"hold_minutes":hold}


def signal(prices, cfg):
    w=cfg["window"]
    if len(prices)<w+1:
        return False
    previous=prices[-w-1:-1]
    p=prices[-1]
    if cfg["family"]=="momentum":
        return p/previous[0]-1>=cfg["threshold"] and p>sum(previous)/w
    if cfg["family"]=="mean_reversion":
        mean=sum(previous)/w
        return p/mean-1<=-cfg["threshold"] and p>previous[-1]
    return p/max(previous)-1>=cfg["threshold"]


def impact(order,liquidity):
    # Illustrative conservative liquidity proxy, not an executable AMM quote.
    return min(D(".05"), order*2/liquidity)


def buy(price,liquidity,cash):
    budget=min(ORDER,cash-NETWORK)
    if budget<=0:
        raise ValueError("no available cash")
    q=budget*(1-FEE)/(price*(1+SLIP+impact(budget,liquidity)))
    return q,budget+NETWORK


def sell(price,liquidity,qty):
    notional=price*qty
    return max(D(0),notional*(1-FEE)*(1-SLIP-impact(notional,liquidity))-NETWORK).quantize(D("0.00000001"),rounding=ROUND_DOWN)


def exit_reason(value,cost,elapsed,cfg):
    change=value/cost-1
    if change<=-cfg["stop"]:return "stop_loss"
    if change>=cfg["take"]:return "take_profit"
    if elapsed>=cfg["hold_minutes"]*60:return "time_limit"
    return None


def backtest(rows,cfg,start,end):
    # Training/validation use next candle close, never the signal candle.
    # Constant liquidity is a declared historical approximation.
    cash=CAPITAL;qty=D(0);cost=D(0);entered=0;pending=None;trades=0;peak=CAPITAL;dd=D(0)
    prices=[r[4] for r in rows]
    hist_liq=D("50000")
    for i in range(start,end):
        ts,p=rows[i][0],prices[i]
        if pending=="BUY" and qty==0:
            qty,cost=buy(p,hist_liq,cash);cash-=cost;entered=ts
        elif pending=="SELL" and qty:
            cash+=sell(p,hist_liq,qty);qty=D(0);trades+=1
        pending=None
        equity=cash+(sell(p,hist_liq,qty) if qty else 0);peak=max(peak,equity);dd=max(dd,(peak-equity)/peak)
        if qty:
            if exit_reason(sell(p,hist_liq,qty),cost,ts-entered,cfg):pending="SELL"
        elif signal(prices[max(0,i-cfg["window"]):i+1],cfg):pending="BUY"
    equity=cash+(sell(prices[end-1],hist_liq,qty) if qty else 0)
    return {"pnl":equity-CAPITAL,"drawdown_pct":dd*100,"closed":trades,"open":bool(qty)}


def choose(family,datasets):
    finalists=[]
    for pair,rows in datasets:
        split=int(len(rows)*.65)
        candidates=[]
        for cfg in variants(family):
            train=backtest(rows,cfg,cfg["window"]+1,split)
            score=train["pnl"]-train["drawdown_pct"]*D(".5")
            if train["closed"]>=1:candidates.append((score,cfg,train))
        for _,cfg,train in sorted(candidates,key=lambda x:x[0],reverse=True)[:3]:
            val=backtest(rows,cfg,split,len(rows))
            finalists.append({"pair":pair,"config":cfg,"train":train,"validation":val,
                              "training_candles":split,"validation_candles":len(rows)-split})
    finalists.sort(key=lambda r:r["validation"]["pnl"]-r["validation"]["drawdown_pct"]*D(".5"),reverse=True)
    if not finalists:return None,finalists
    # A strategy must demonstrate a positive net validation outcome with an actual round trip.
    eligible=[r for r in finalists if r["validation"]["pnl"]>0 and r["validation"]["closed"]>=1]
    return (eligible[0] if eligible else None),finalists


def quote(pair):
    url=DEX+"/latest/dex/pairs/solana/"+pair["pair"]
    raw,meta=get_json(url)
    for r in raw.get("pairs") or []:
        if r.get("pairAddress")==pair["pair"]:
            q=normalize_pair(r)
            if q["mint"]!=pair["mint"]:raise ValueError("mint changed")
            age=meta["http_age"]
            if age is not None and int(age)>30:raise ValueError("cached response too old")
            return q,meta
    raise ValueError("selected pair missing")


class Trial:
    def __init__(self,agent,seconds,emit,fetch_discover=discover,fetch_history=history,fetch_quote=quote):
        self.agent=agent;self.seconds=seconds;self.emit_fn=emit
        self.fetch_discover=fetch_discover;self.fetch_history=fetch_history;self.fetch_quote=fetch_quote
        self.cash=CAPITAL;self.qty=D(0);self.cost=D(0);self.realized=D(0)
        self.last_value=D(0);self.peak=CAPITAL;self.dd=D(0);self.entered=0
        self.trades=0;self.closed=0;self.wins=0;self.samples=0;self.errors=0;self.last_quote_at=None;self.last_equity=CAPITAL
        self.pending=None;self.pending_at=None;self.done=False;self.started=utc();self.frozen=None;self.last_mark_known=True
        self.hashes=set();self.forward={};self.duplicates=0
        self.last_market_fingerprint=None;self.last_distinct_market_at=None;self.market_duplicates=0
        self.monitor=None;self.last_signal_candle=None;self.closed_signal=None
    def emit(self,kind,**extra):
        self.emit_fn({"agent":self.agent,"kind":kind,"at":utc(),**extra})
    def state(self):
        return {"capital":CAPITAL,"cash":self.cash,"equity":self.last_equity,
                "pnl":self.last_equity-CAPITAL,"realized":self.realized,
                "unrealized":self.last_value-self.cost if self.qty else D(0),
                "drawdown_pct":self.dd*100,"position_open":bool(self.qty),
                "trades":self.trades,"closed":self.closed,"wins":self.wins,
                "samples":self.samples,"distinct_payloads":len(self.hashes),"duplicates":self.duplicates,
                "market_duplicates":self.market_duplicates,"last_market_change_unix":self.last_distinct_market_at,
                "stream":self.monitor.snapshot() if self.monitor else None,"errors":self.errors,"last_quote_at":self.last_quote_at,
                "mark_known":self.last_mark_known,"pending":self.pending}
    def finish(self,status,reason):
        self.done=True
        self.emit("complete",status=status,reason=reason,started=self.started,**self.state())
    def run(self):
        self.emit("start",mode="LIVE_PUBLIC_DATA_PAPER",family=FAMILIES[self.agent],
                  budget=CAPITAL,order=ORDER,fee_each_side=FEE,slippage_each_side=SLIP,
                  network_usd=NETWORK,poll_seconds=POLL,requested_seconds=self.seconds,
                  limitations=["Algorithmic research, not a generative AI or unrestricted web browser.",
                  "Bounded public APIs and fixed mint universe; no peer input.",
                  "Provider-supplied empty candle intervals are allowed; no local synthetic candles.",
                  "Repeated response hashes or unchanged price/liquidity cannot create fills; signals expire after 30 seconds.",
                  "Entry signals use closed historical candles, refreshed at most once/minute; next quote execution differs from next-candle backtest.",
                  "Rate limits are respected; no historical source means observe only and no orders.",
                  "On-chain WebSocket logs are independent telemetry, not executable prices.",
                  "Historical validation uses constant $50k liquidity proxy; not a real fill.",
                  "Quote receipt time, not exchange tick timestamp; source may cache.",
                  "No signing, real funds, or guaranteed exit."])
        try:
            pairs,meta=self.fetch_discover()
            self.emit("source",phase="discovery",source=meta,pools=pairs)
        except Exception as exc:
            self.errors+=1;self.emit("error",phase="discovery",message=str(exc)[:300]);self.finish("BLOCKED","market discovery unavailable");return
        datasets=[]
        # Stagger bounded provider traffic by agent id; no state or strategy exchange.
        time.sleep(("A","B","C").index(self.agent)*4)
        retried=False
        for index,p in enumerate(pairs):
            if index:time.sleep(1)
            try:
                rows,meta=self.fetch_history(p)
            except HTTPError as exc:
                self.errors+=1;self.emit("error",phase="history",symbol=p["symbol"],message=str(exc)[:300])
                if exc.code!=429:continue
                delay=retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
                self.emit("source_health",source="GeckoTerminal",status="RATE_LIMITED",retry_after_seconds=round(delay,2))
                # Honor the server's wait. If it exceeds our bounded research window, defer.
                if retried or delay>30:break
                retried=True;time.sleep(delay)
                try:rows,meta=self.fetch_history(p)
                except Exception as retry_exc:
                    self.errors+=1;self.emit("error",phase="history_retry",symbol=p["symbol"],message=str(retry_exc)[:300])
                    break
            except Exception as exc:
                self.errors+=1;self.emit("error",phase="history",symbol=p["symbol"],message=str(exc)[:300]);continue
            datasets.append((p,rows))
            self.emit("source",phase="history",symbol=p["symbol"],pool=p["pair"],source=meta,candles=rows,candle_count=len(rows))
        started=time.monotonic()
        selected,finalists=choose(FAMILIES[self.agent],datasets)
        research_available=bool(datasets)
        selected_pair=selected["pair"] if selected else max((p for p,_ in datasets) if datasets else pairs,key=lambda p:p["liquidity"])
        rows=next((rows for p,rows in datasets if p["pair"]==selected_pair["pair"]),[])
        cfg=selected["config"] if selected else None
        self.frozen=selected
        self.emit("strategy",status="ARMED" if cfg else "CASH_ONLY",family=FAMILIES[self.agent],
                  selected=selected,finalists=finalists,selected_pool=selected_pair,research_available=research_available,
                  variants_tested=24*len(datasets),research_compute_ms=round((time.monotonic()-started)*1000,2),
                  explanation="Positive net validation with at least one closed trade required; otherwise remain in cash." if research_available else "Historical provider unavailable; observation only, no strategy validated or orders permitted.")
        # Freeze the configuration before the forward observation window.
        self.monitor=LogMonitor(selected_pair['pair']);self.monitor.start()
        deadline=time.monotonic()+self.seconds
        next_history_refresh=time.monotonic()+60
        while time.monotonic()<deadline:
            cycle=time.monotonic()
            try:
                if cfg and cycle>=next_history_refresh:
                    next_history_refresh=cycle+60
                    try:
                        rows,hm=self.fetch_history(selected_pair)
                        self.emit('source',phase='history_refresh',symbol=selected_pair['symbol'],pool=selected_pair['pair'],source=hm,candle_count=len(rows),candles=rows)
                    except Exception as exc:
                        self.errors+=1;self.pending=None;self.pending_at=None;self.emit('error',phase='history_refresh',message=type(exc).__name__,**self.state())
                q,meta=self.fetch_quote(selected_pair)
                # Keep actual receive time and explicitly mark absent venue timestamp.
                self.on_quote(q,meta,rows,cfg)
            except Exception as exc:
                self.errors+=1;self.pending=None;self.pending_at=None
                if self.qty:self.last_mark_known=False
                self.emit("error",phase="live_quote",message=str(exc)[:300],**self.state())
            delay=min(POLL-(time.monotonic()-cycle),deadline-time.monotonic())
            if delay>0:time.sleep(delay)
        if self.monitor:
            self.emit('stream',**self.monitor.snapshot());self.monitor.close()
        if not self.samples:
            self.finish("BLOCKED","no successful forward observations")
        elif not research_available:
            self.finish("BLOCKED","historical source unavailable; real quotes observed, no strategy validated")
        else:
            self.finish("COMPLETE" if self.last_mark_known else "STALE_MARK",
                        "forward observation window ended; open positions marked, not forcibly sold")
    def on_quote(self,q,meta,rows,cfg):
        start=time.monotonic()
        p,liq=dec(q["price"]),dec(q["liquidity"])
        ts=meta["received_unix"]
        if time.time()-ts>30 or p<=0 or liq<=0:
            raise ValueError("stale or invalid quote")
        self.last_quote_at=meta["received_at"];self.samples+=1
        h=meta["sha256"]
        duplicate=h in self.hashes
        self.hashes.add(h)
        fingerprint=(p,liq)
        market_duplicate=fingerprint==self.last_market_fingerprint
        if duplicate:self.duplicates+=1
        if market_duplicate:self.market_duplicates+=1
        if duplicate or market_duplicate:
            if self.qty and self.last_distinct_market_at is not None and ts-self.last_distinct_market_at>30:self.last_mark_known=False
            if self.pending_at is not None and ts-self.pending_at>30:self.pending=None;self.pending_at=None
            self.emit("snapshot",symbol=q["symbol"],pool=q["pair"],quote=q,source=meta,
                      venue_timestamp=None,duplicate_payload=duplicate,market_duplicate=market_duplicate,compute_ms=round((time.monotonic()-start)*1000,3),**self.state())
            return
        self.last_market_fingerprint=fingerprint;self.last_distinct_market_at=ts
        # Fill only after a changed normalized market observation.
        action=self.pending if self.pending_at is not None and 0<=ts-self.pending_at<=30 else None
        self.pending=None;self.pending_at=None
        if liq>=MIN_LIQ and action=="BUY" and not self.qty and cfg:
            self.qty,self.cost=buy(p,liq,self.cash);self.cash-=self.cost;self.entered=ts;self.trades+=1
            self.emit("trade",side="BUY",symbol=q["symbol"],pool=q["pair"],price=p,quantity=self.qty,cash_change=-self.cost,reason="prior_observation_signal",source=meta)
        elif liq>=MIN_LIQ and action and action.startswith("SELL:") and self.qty:
            proceeds=sell(p,liq,self.qty);pnl=proceeds-self.cost;self.cash+=proceeds;self.realized+=pnl;self.closed+=1;self.wins+=int(pnl>0);self.trades+=1
            self.emit("trade",side="SELL",symbol=q["symbol"],pool=q["pair"],price=p,quantity=self.qty,cash_change=proceeds,realized_pnl=pnl,reason=action.split(":",1)[1],source=meta)
            self.qty=D(0);self.cost=D(0)
        if liq<MIN_LIQ and self.qty:
            self.last_mark_known=False
        else:
            self.last_mark_known=True
            self.last_value=sell(p,liq,self.qty) if self.qty else D(0)
            self.last_equity=self.cash+self.last_value;self.peak=max(self.peak,self.last_equity)
            self.dd=max(self.dd,(self.peak-self.last_equity)/self.peak)
        minute=int(ts//60)*60
        self.forward[minute]=p
        self.forward={t:v for t,v in self.forward.items() if t>=minute-3600}
        if cfg and self.last_mark_known and liq>=MIN_LIQ:
            if self.qty:
                reason=exit_reason(self.last_value,self.cost,ts-self.entered,cfg)
                if reason:self.pending="SELL:"+reason;self.pending_at=ts
            else:
                # Each forward quote is evaluated against historical closes and
                # completed minutes observed in this worker only.
                # Use only a new provider-closed candle, never an intraminute price as a candle close.
                if len(rows)>cfg['window'] and 0<=minute-60-rows[-1][0]<=180 and rows[-1][0]!=self.last_signal_candle:
                    self.last_signal_candle=rows[-1][0]
                    seq=[r[4] for r in rows[-cfg['window']-1:]]
                    if signal(seq,cfg):self.pending='BUY';self.pending_at=ts
        self.emit("snapshot",symbol=q["symbol"],pool=q["pair"],quote=q,source=meta,
                  venue_timestamp=None,duplicate_payload=False,market_duplicate=False,compute_ms=round((time.monotonic()-start)*1000,3),**self.state())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--agent",choices=FAMILIES,required=True)
    p.add_argument("--seconds",type=int,default=75)
    p.add_argument("--mode",choices=("research","demo"),default="research")
    p.add_argument("--start-at",type=float,default=None)
    a=p.parse_args()
    if not 10<=a.seconds<=3600:p.error("seconds must be 10-3600")
    with localcontext() as ctx:
        ctx.prec=40
        if a.mode=="demo":
            from parallel_demo import ParallelDemo
            trial=ParallelDemo(a.agent,a.seconds,lambda event:print(dump(event),flush=True),start_at=a.start_at)
        else:trial=Trial(a.agent,a.seconds,lambda event:print(dump(event),flush=True))
        try:trial.run()
        except Exception as exc:
            trial.errors+=1;trial.emit("error",phase="fatal",message=str(exc)[:300])
            if not trial.done:trial.finish("BLOCKED","unhandled research/execution error")
        finally:
            if trial.monitor:trial.monitor.close()


if __name__=="__main__":main()
