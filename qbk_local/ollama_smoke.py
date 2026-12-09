"""Real local model + public history, deliberately no orders or wallet."""
import json
import argparse
import sys
from pathlib import Path
from radar import normalize,BASE,valid_address
from transport import request_json
from local_ai import LocalAI
from historical_research import History,backtest_three

BONK="DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--model",default="qwen3:0.6b")
    a=p.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    health=LocalAI().health()
    (out/"ollama-health.json").write_text(json.dumps(health,indent=2))
    assert a.model in health["installed"],"local model not installed"
    data,meta=request_json(BASE+"/tokens/v1/solana/"+BONK)
    candidates=[normalize(x,{BONK:{"benchmark_known_meme"}},meta) for x in data]
    candidate=max((x for x in candidates if x and x["liquidity_usd"]>=50000),key=lambda x:x["liquidity_usd"])
    rows,source=History().get(candidate)
    result=backtest_three(LocalAI(),a.model,candidate,rows,source)
    (out/"research.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    summary=[{k:v for k,v in x.items() if k!="outcomes"}|{"outcomes":{k:{i:j for i,j in v.items() if i not in ("ledger","equity_curve")} for k,v in x.get("outcomes",{}).items()}} for x in result["agents"]]
    print("QBK REAL OLLAMA HISTORICAL "+json.dumps({"model":a.model,"candles":len(rows),"context":result["context"],"agents":summary}),flush=True)
    assert all(x["status"]=="UNVALIDATED_HYPOTHESIS" for x in result["agents"]),"one or more actual model proposals rejected"
    print("QBK REAL OLLAMA 3/3 SCHEMA PASS; no real trades",flush=True)

if __name__=="__main__":main()
