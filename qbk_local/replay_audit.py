"""Reproduce stored 2.8 paper ledgers and run declared cost sensitivities.

Hashes check internal consistency, not authenticity of an untrusted report.
No inference, networking, strategy selection, or real exchange execution.
"""
import argparse
import json
import time
from dataclasses import asdict
from decimal import Decimal as D, localcontext
from pathlib import Path
from historical_research import (CAPITAL, ORDER, PROTOCOL, LIMIT, BASELINE,
    SCENARIOS, canonical, decimal, evaluate, normalize_history, sha, splits,
    training_summary, sell)
from local_ai import AGENTS, validate

EXPECTED_ASSUMPTIONS={"capital_usd":"2000","order_usd":"40","fee_each_side":"0.005",
    "slippage_each_side":"0.002","network_usd":"0.01","liquidity_proxy_usd":"50000",
    "stop_pct":"2.5","take_pct":"5","max_hold_minutes":12,
    "fill":"next candle open on positive volume; no real AMM fill; final mark, no forced sale"}

def require(value,message):
    if not value:raise ValueError(message)

def reconcile(out,rows,scenario):
    """Independent cash/quantity reconciliation from the recorded fills."""
    with localcontext() as ctx:
        ctx.prec=40
        cash=CAPITAL;qty=D(0);cost=D(0);realized=D(0);closed=0;wins=0
        candles={r[0]:r for r in rows};last_t=-1
        for event in out["ledger"]:
            t=event["timestamp"]
            require(type(t) is int and t>last_t and t in candles,"ledger time mismatch")
            last_t=t
            candle=candles[t]
            require(candle[5]>0 and decimal(event["price_proxy"])==candle[1],"fill not from liquid next-open proxy")
            q=decimal(event["quantity"]);delta=decimal(event["cash_change"])
            require(q>0,"nonpositive quantity")
            if event["side"]=="BUY":
                require(not qty and -ORDER-scenario.network<=delta<0,"invalid buy")
                qty=q;cost=-delta
            elif event["side"]=="SELL":
                require(qty==q and delta>=0,"invalid sell")
                pnl=delta-cost
                require(pnl==decimal(event["realized_pnl"]),"realized PnL mismatch")
                realized+=pnl;closed+=1;wins+=int(pnl>0)
                qty=D(0);cost=D(0)
            else:raise ValueError("invalid side")
            cash+=delta;require(cash>=0,"negative cash")
        equity=cash+(sell(rows[-1][4],qty,scenario) if qty else D(0))
        require(cash==decimal(out["cash_usd"]) and qty==decimal(out["quantity"]),"cash or quantity mismatch")
        require(equity==decimal(out["equity_usd"]) and equity-CAPITAL==decimal(out["pnl_usd"]),"equity mismatch")
        require(realized==decimal(out["realized_pnl_usd"]) and closed==out["closed"] and wins==out["wins"],"round-trip mismatch")
        require(len(out["ledger"])==out["orders"] and bool(qty)==out["open_position"],"order count mismatch")
        require(len(out["equity_curve"])==len(rows) and decimal(out["equity_curve"][-1]["equity"])==equity,"curve mismatch")

def verify_dataset(report):
    context=report["context"]
    require(context["protocol"]==PROTOCOL and context["trade_allowed"] is False,"unknown protocol or permission")
    require(context["assumptions"]==EXPECTED_ASSUMPTIONS,"baseline assumptions mismatch")
    raw=report["candles"]
    require(isinstance(raw,list) and 0<len(raw)<=LIMIT,"invalid candle count")
    rows=[]
    for row in raw:
        require(isinstance(row,list) and len(row)==6 and all(isinstance(x,str) for x in row),"invalid stored candle")
        t=int(row[0])
        require(str(t)==row[0],"noncanonical timestamp")
        rows.append((t,*map(decimal,row[1:])))
    normalized=normalize_history({"data":{"attributes":{"ohlcv_list":[list(r) for r in rows]}}},context["source"])
    require(normalized==rows and sha(rows)==context["dataset_sha256"],"dataset integrity mismatch")
    parts=splits(rows)
    expected={k:{"count":len(v),"start":v[0][0],"end":v[-1][0],"sha256":sha(v)} for k,v in parts.items()}
    require(expected==context["splits"],"split integrity mismatch")
    require(training_summary(parts["train"])==context["train_summary"],"training summary mismatch")
    return rows,parts

def summarize(out):
    return {k:v for k,v in out.items() if k not in {"ledger","equity_curve"}}

def audit_report(report):
    rows,parts=verify_dataset(report)
    agents=report["agents"]
    require(isinstance(agents,list) and len(agents)==3 and {a["agent"] for a in agents}==set(AGENTS),"agent set mismatch")
    result=[]
    for row in sorted(agents,key=lambda r:r["agent"]):
        require(row["dataset_sha256"]==report["context"]["dataset_sha256"] and row["protocol"]==PROTOCOL and row["trade_allowed"] is False,"agent context mismatch")
        a={"agent":row["agent"],"trade_allowed":False,"forward_allowed":False}
        if row["status"]!="UNVALIDATED_HYPOTHESIS":
            require("outcomes" not in row and row["research_status"]=="NO_VALID_MODEL_PROPOSAL","unexpected outputs without model")
            result.append({**a,"status":"NOT_EVALUATED","reason":row["status"]});continue
        p=validate(row["proposal"])
        require(sha(p)==row["frozen_proposal_sha256"] and row["forward_allowed"] is False,"frozen proposal mismatch")
        require(set(row["outcomes"])==set(parts),"missing baseline results")
        for split,data in parts.items():
            out=evaluate(data,p,BASELINE)
            require(canonical(out)==canonical(row["outcomes"][split]),"baseline replay mismatch "+row["agent"]+" "+split)
            reconcile(out,data,BASELINE)
        scenarios={}
        # All scenarios are fixed, reported together; no parameter optimization.
        for scenario in SCENARIOS:
            outcomes={}
            for split,data in parts.items():
                out=evaluate(data,p,scenario);reconcile(out,data,scenario)
                outcomes[split]=summarize(out)
            scenarios[scenario.name]=outcomes
        a.update(status="BASELINE_REPRODUCED",frozen_proposal_sha256=sha(p),scenarios=scenarios)
        result.append(a)
    return {"status":"REPLAY_VERIFIED","protocol":PROTOCOL,"dataset_sha256":report["context"]["dataset_sha256"],
            "report_sha256":sha(report),"verified_agents":sum(x["status"]=="BASELINE_REPRODUCED" for x in result),
            "scenario_definitions":[{k:str(v) for k,v in asdict(s).items()} for s in SCENARIOS],
            "agents":result,"trade_allowed":False,"forward_allowed":False,
            "limitations":["Sensitivity assumptions only, not measured historical liquidity or executable quotes.",
                "Stop/exit timing changes with cost; PnL need not be monotone across scenarios.",
                "Same historical holdout reused for audit only; no new independent validation.",
                "Hashes detect inconsistency, not authenticity; no real transactions."]}

def load_report(path):
    p=Path(path)
    if p.is_dir():
        d=json.loads((p/"dataset.json").read_text(encoding="utf-8"))
        d["agents"]=[json.loads((p/(a+".json")).read_text(encoding="utf-8")) for a in AGENTS]
        return d
    return json.loads(p.read_text(encoding="utf-8"))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",required=True,help="research.json or historical_reports/<run_id>")
    p.add_argument("--out",required=True);args=p.parse_args()
    report=load_report(args.report);result=audit_report(report)
    path=Path(args.out);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp");tmp.write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8");tmp.replace(path)
    print("QBK REPLAY AUDIT "+json.dumps({"status":result["status"],"verified_agents":result["verified_agents"],"dataset_sha256":result["dataset_sha256"],
        "agents":[{"agent":a["agent"],"status":a["status"],"validation":{k:v["validation"]["pnl_usd"] for k,v in a.get("scenarios",{}).items()},"test":{k:v["test"]["pnl_usd"] for k,v in a.get("scenarios",{}).items()}} for a in result["agents"]]}),flush=True)

if __name__=="__main__":main()
