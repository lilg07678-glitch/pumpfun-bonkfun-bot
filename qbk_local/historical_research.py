"""Frozen chronological backtests for independent bounded Ollama hypotheses.

No forward/live execution; unknown holders and exit capacity keep trading blocked.
Only a training summary enters the model. Validation and test are never used to
revise that proposal. OHLCV prices and constant liquidity are proxies, not fills.
"""
import hashlib
import json
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D, localcontext, ROUND_DOWN
from dataclasses import dataclass
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime
from radar import valid_address
from local_ai import AGENTS,MODELS,validate
from transport import request_json

HISTORY_BASE="https://api.geckoterminal.com/api/v2/networks/solana/pools/"
CAPITAL=D("2000")
ORDER=D("40")
FEE=D(".005")
SLIP=D(".002")
NETWORK=D(".01")
LIQ=D("50000")
MIN_CANDLES=180
LIMIT=600
U8=D(".00000001")
PROTOCOL="chronological-60-20-20-next-open-v1"

@dataclass(frozen=True)
class CostScenario:
    name: str
    fee: D
    slippage: D
    network: D
    liquidity: D

BASELINE=CostScenario("BASELINE",FEE,SLIP,NETWORK,LIQ)
ELEVATED=CostScenario("ELEVATED",D(".0075"),D(".005"),D(".02"),D("25000"))
SEVERE=CostScenario("SEVERE",D(".01"),D(".01"),D(".05"),D("5000"))
SCENARIOS=(BASELINE,ELEVATED,SEVERE)


def decimal(v):
    if isinstance(v,bool):raise ValueError("boolean numeric")
    d=D(str(v))
    if not d.is_finite():raise ValueError("nonfinite")
    return d

def canonical(v):
    return json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False,ensure_ascii=False,default=str)

def sha(v):
    return hashlib.sha256(canonical(v).encode()).hexdigest()

def normalize_history(raw,meta):
    latest=int(meta["received_unix"]//60)*60-60
    rows={}
    for row in raw["data"]["attributes"]["ohlcv_list"]:
        try:
            t,op,hi,lo,cl,vol=row[:6]
            if type(t) is not int or t%60 or t>latest or t<0:continue
            op,hi,lo,cl,vol=map(decimal,(op,hi,lo,cl,vol))
            if min(op,hi,lo,cl)<=0 or vol<0 or not lo<=min(op,cl)<=max(op,cl)<=hi:continue
            item=(t,op,hi,lo,cl,vol)
            if t in rows and rows[t]!=item:raise RuntimeError("conflicting candle timestamp")
            rows[t]=item
        except (ValueError,TypeError,ArithmeticError,IndexError):continue
    suffix=[]
    for t in sorted(rows):
        if suffix and t-suffix[-1][0]!=60:suffix=[]
        suffix.append(rows[t])
    if len(suffix)<MIN_CANDLES or latest-suffix[-1][0]>180:raise ValueError("insufficient recent contiguous closed candles")
    return suffix[-LIMIT:]

class History:
    def __init__(self,fetch=request_json):
        self.fetch=fetch;self.lock=threading.Lock();self.next_allowed=0
    def get(self,candidate):
        pool,mint=candidate["pool"],candidate["mint"]
        if not valid_address(pool) or not valid_address(mint):raise ValueError("invalid pool or mint")
        with self.lock:
            if time.time()<self.next_allowed:raise ValueError("history cooldown")
            self.next_allowed=time.time()+10
            url=HISTORY_BASE+pool+"/ohlcv/minute?aggregate=1&limit=600&include_empty_intervals=true&currency=usd&token="+mint
            try:raw,meta=self.fetch(url,timeout=20)
            except HTTPError as exc:
                if exc.code==429:
                    value=exc.headers.get("Retry-After","60") if exc.headers else "60"
                    try:delay=float(value)
                    except (ValueError,TypeError):
                        try:delay=parsedate_to_datetime(value).timestamp()-time.time()
                        except (ValueError,TypeError,AttributeError,OverflowError):delay=60
                    import math
                    self.next_allowed=time.time()+max(60,delay if math.isfinite(delay) else 60)
                raise
            age=meta.get("http_age")
            if age is not None and not 0<=float(age)<=60:raise ValueError("aged historical response")
            provider_meta=raw.get("meta")
            # The requested base asset must actually be in the returned pool when metadata is provided.
            if isinstance(provider_meta,dict) and ("base" in provider_meta or "quote" in provider_meta):
                addresses=[provider_meta.get(k,{}).get("address") for k in ("base","quote") if isinstance(provider_meta.get(k),dict)]
                if mint not in addresses:raise ValueError("provider pool token mismatch")
            rows=normalize_history(raw,meta)
            return rows,meta

def training_summary(rows):
    closes=[r[4] for r in rows]
    returns=[(b/a-1)*10000 for a,b in zip(closes,closes[1:])]
    return {"n_closed_minutes":len(rows),"return_bps":round(float((closes[-1]/closes[0]-1)*10000),2),
            "median_minute_return_bps":round(float(statistics.median(returns)),2),
            "mean_abs_minute_return_bps":round(float(sum(abs(x) for x in returns)/len(returns)),2),
            "up_minutes":sum(x>0 for x in returns),"down_minutes":sum(x<0 for x in returns),
            "zero_volume_minutes":sum(r[5]==0 for r in rows),
            "first_timestamp":rows[0][0],"last_timestamp":rows[-1][0],
            "cost_model_bps_each_side":70,"liquidity_proxy_usd":50000}

def signal(prices,p):
    w=p["window"]
    if len(prices)<w+1 or p["family"]=="skip":return False
    prev=prices[-w-1:-1];current=prices[-1];threshold=D(p["threshold_bps"])/10000
    if p["family"]=="momentum":return current/prev[0]-1>=threshold and current>sum(prev)/w
    if p["family"]=="mean_reversion":return current/(sum(prev)/w)-1<=-threshold and current>prev[-1]
    if p["family"]=="breakout":return current/max(prev)-1>=threshold
    raise ValueError("unknown strategy")

def buy(price,cash,scenario=BASELINE):
    cost=min(ORDER,cash-scenario.network)
    if cost<=0:return D(0),D(0)
    impact=min(D(".05"),cost*2/scenario.liquidity)
    return cost*(1-scenario.fee)/(price*(1+scenario.slippage+impact)),cost+scenario.network

def sell(price,qty,scenario=BASELINE):
    v=price*qty;impact=min(D(".05"),v*2/scenario.liquidity)
    return max(D(0),v*(1-scenario.fee)*(1-scenario.slippage-impact)-scenario.network).quantize(U8,rounding=ROUND_DOWN)

def evaluate(rows,proposal,scenario=BASELINE):
    """Signals from close; next candle open fills only with positive volume.

    No forced final trade; mark remaining units using last close less modeled
    costs. Each split starts with fresh $2000, no imported cash or positions.
    """
    validate(proposal)
    if scenario not in SCENARIOS:raise ValueError("unsupported cost scenario")
    with localcontext() as ctx:
        ctx.prec=40
        cash=CAPITAL;qty=D(0);cost=D(0);peak=CAPITAL;dd=D(0);entry=0;pending=None
        history=[];ledger=[];curve=[];closed=0;wins=0;realized=D(0)
        for t,op,hi,lo,cl,vol in rows:
            action=pending;pending=None
            if vol>0 and action=="BUY" and not qty:
                qty,cost=buy(op,cash,scenario)
                if qty:
                    cash-=cost;entry=t;ledger.append({"side":"BUY","timestamp":t,"price_proxy":str(op),"quantity":str(qty),"cash_change":str(-cost)})
            elif vol>0 and action and action.startswith("SELL:") and qty:
                proceeds=sell(op,qty,scenario);pnl=proceeds-cost;cash+=proceeds;realized+=pnl;closed+=1;wins+=int(pnl>0)
                ledger.append({"side":"SELL","timestamp":t,"price_proxy":str(op),"quantity":str(qty),"cash_change":str(proceeds),"realized_pnl":str(pnl),"reason":action[5:]})
                qty=D(0);cost=D(0)
            history.append(cl);history=history[-31:]
            mark=sell(cl,qty,scenario) if qty else D(0);equity=cash+mark
            peak=max(peak,equity);dd=max(dd,(peak-equity)/peak)
            curve.append({"timestamp":t,"equity":str(equity)})
            if qty:
                change=mark/cost-1
                if change<=D("-.025"):pending="SELL:stop"
                elif change>=D(".05"):pending="SELL:take"
                elif t-entry>=720:pending="SELL:time"
            elif vol>0 and signal(history,proposal):pending="BUY"
        equity=cash+(sell(rows[-1][4],qty,scenario) if qty else D(0))
        return {"pnl_usd":str(equity-CAPITAL),"equity_usd":str(equity),"cash_usd":str(cash),
                "realized_pnl_usd":str(realized),"drawdown_pct":str(dd*100),"orders":len(ledger),
                "closed":closed,"wins":wins,"open_position":bool(qty),"quantity":str(qty),
                "cash_baseline_pnl_usd":"0","ledger":ledger,"equity_curve":curve}

def splits(rows):
    a=int(len(rows)*.6);b=int(len(rows)*.8)
    if len(rows)<MIN_CANDLES or min(a,b-a,len(rows)-b)<32:raise ValueError("insufficient split length")
    if any(y[0]-x[0]!=60 for x,y in zip(rows,rows[1:])):raise ValueError("noncontiguous dataset")
    return {"train":rows[:a],"validation":rows[a:b],"test":rows[b:]}

def backtest_three(ai,model,candidate,rows,meta):
    if model not in MODELS:raise ValueError("invalid model")
    parts=splits(rows);facts=training_summary(parts["train"])
    context={"protocol":PROTOCOL,"candidate":{"mint":candidate["mint"],"pool":candidate["pool"]},
             "source":meta,"dataset_sha256":sha(rows),"train_summary":facts,
             "splits":{k:{"count":len(v),"start":v[0][0],"end":v[-1][0],"sha256":sha(v)} for k,v in parts.items()},
             "assumptions":{"capital_usd":"2000","order_usd":"40","fee_each_side":"0.005","slippage_each_side":"0.002","network_usd":"0.01",
                 "liquidity_proxy_usd":"50000","stop_pct":"2.5","take_pct":"5","max_hold_minutes":12,
                 "fill":"next candle open on positive volume; no real AMM fill; final mark, no forced sale"},
             "trade_allowed":False}
    def run(agent):
        proposal_result=ai.propose_history(agent,model,facts)
        row={**proposal_result,"dataset_sha256":context["dataset_sha256"],"protocol":PROTOCOL,"trade_allowed":False}
        p=proposal_result.get("proposal")
        if proposal_result.get("status")!="UNVALIDATED_HYPOTHESIS" or p is None:
            row["research_status"]="NO_VALID_MODEL_PROPOSAL";return row
        # Freeze before reading validation or holdout.
        validate(p);row["frozen_proposal_sha256"]=sha(p);row["frozen_at_unix"]=time.time()
        outcomes={k:evaluate(v,p) for k,v in parts.items()}
        row["outcomes"]=outcomes
        val=outcomes["validation"];test=outcomes["test"]
        # A test is reported, never used to choose a winner or optimize.
        eligible=p["family"]!="skip" and D(val["pnl_usd"])>0 and val["closed"]>=2 and not val["open_position"] and D(val["drawdown_pct"])<=D("2")
        row["research_status"]="VALIDATION_PASS_TEST_REPORTED" if eligible else "VALIDATION_NOT_PASSED"
        row["test_positive"]=D(test["pnl_usd"])>0 and test["closed"]>=1
        row["forward_allowed"]=False
        return row
    with ThreadPoolExecutor(max_workers=3) as executor:
        jobs=[executor.submit(run,a) for a in AGENTS];reports=[f.result() for f in jobs]
    return {"context":context,"agents":reports,"candles":[list(map(str,r)) for r in rows],
            "status":"COMPLETE","note":"Holdout is descriptive; no strategy selection or orders. Unknown exit and holder risk remain blocked."}
