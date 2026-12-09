"""Actual public-source observation; not a synthetic test or trading report."""
import argparse
import json
import tempfile
import time
from pathlib import Path
from radar import Radar,Store
from launch_monitor import LaunchMonitor
from local_ai import LocalAI
from mint_risk import RiskInspector

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--seconds",type=int,default=25);p.add_argument("--model",default=None);a=p.parse_args()
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        store=Store(Path(tmp)/"market.sqlite3");monitor=LaunchMonitor(store);monitor.start()
        try:
            deadline=time.monotonic()+min(60,max(10,a.seconds))
            while time.monotonic()<deadline:time.sleep(1)
            launch=monitor.status();events=store.recent_launches(60);scan=Radar(store).scan(events)
            result={"radar":scan,"launch_status":launch,"launch_events":events,"stream_gaps":store.gaps(),"ollama_health":LocalAI().health(),"paper_only":True}
            if scan["candidates"]:
                candidate=scan["candidates"][0];result["risk"]=RiskInspector().inspect(candidate["mint"],candidate)
                print("QBK RISK LIVE",json.dumps({k:v for k,v in result["risk"].items() if k in ("status","token_program","flags","slot","error")}),flush=True)
            if a.model:result["proposals"]=LocalAI().three(a.model,scan)
            (out/"public-source-evidence.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
            print("QBK RADAR LIVE",json.dumps({"status":scan["status"],"candidates":len(scan["candidates"]),"unpriced":scan["unpriced_count"],"errors":scan["errors"],"launch":launch,"ollama":result["ollama_health"]["status"]}),flush=True)
            if scan["status"]=="NO_MARKET_DATA":raise SystemExit("public market data unavailable; inconclusive")
        finally:monitor.close()

if __name__=="__main__":main()
