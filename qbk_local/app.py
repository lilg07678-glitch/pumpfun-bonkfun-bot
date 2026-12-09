"""Local research console. No wallet access, transaction signing, or live trades."""
import argparse
import json
import secrets
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from radar import Radar,Store
from launch_monitor import LaunchMonitor
from local_ai import LocalAI,MODELS
from mint_risk import RiskInspector
from historical_research import History,backtest_three
from replay_audit import audit_report
from pool_reserves import ReserveInspector

HERE=Path(__file__).resolve().parent

class Service:
    def __init__(self,root):
        self.root=Path(root);self.store=Store(self.root/"market.sqlite3")
        self.radar=Radar(self.store);self.ai=LocalAI();self.launch=LaunchMonitor(self.store);self.risk=RiskInspector();self.history=History();self.reserves=ReserveInspector()
        self.lock=threading.Lock();self.jobs={"scan":"IDLE","ai":"IDLE","risk":"IDLE","backtest":"IDLE","pool":"IDLE"};self.ai_results=[];self.risk_result=None;self.pool_result=None;self.backtest_result=None;self.errors={}
        self.ai_run=None;self.scan_status=None
    def begin(self,kind,model=None,mint=None):
        if kind in {"ai","backtest"} and model not in MODELS:raise ValueError("invalid model")
        candidate=None
        if kind in {"risk","backtest","pool"}:
            report=self.store.latest() or {};candidate=next((c for c in report.get("candidates",[]) if c["mint"]==mint),None)
            if candidate is None:raise ValueError("mint not in stored radar")
        with self.lock:
            if self.jobs[kind]=="RUNNING" or (kind in {"ai","backtest"} and any(self.jobs[k]=="RUNNING" for k in ("ai","backtest"))):raise ValueError("already running")
            self.jobs[kind]="RUNNING";self.errors.pop(kind,None)
            if kind=="ai":self.ai_results=[];self.ai_run=secrets.token_hex(8)
            if kind=="backtest":self.backtest_result=None
        def run():
            status="FAILED"
            try:
                if kind=="scan":
                    report=self.radar.scan(self.store.recent_launches(60))
                    with self.lock:self.scan_status=report["status"]
                elif kind=="backtest":
                    rows,meta=self.history.get(candidate)
                    result=backtest_three(self.ai,model,candidate,rows,meta)
                    run_id=secrets.token_hex(8);folder=self.root/"historical_reports"/run_id;folder.mkdir(parents=True,exist_ok=False)
                    (folder/"dataset.json").write_text(json.dumps({"context":result["context"],"candles":result["candles"]},ensure_ascii=False,indent=2),encoding="utf-8")
                    for row in result["agents"]:
                        (folder/(row["agent"]+".json")).write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding="utf-8")
                    stress=audit_report(result)
                    (folder/"stress_audit.json").write_text(json.dumps(stress,ensure_ascii=False,indent=2),encoding="utf-8")
                    # UI summary excludes full ledgers/candles; full reports remain in local files.
                    summary=[]
                    for row in result["agents"]:
                        summary.append({**row,"outcomes":{k:{x:y for x,y in v.items() if x not in {"ledger","equity_curve"}} for k,v in row.get("outcomes",{}).items()}})
                    with self.lock:self.backtest_result={"run_id":run_id,"context":result["context"],"agents":summary,"status":result["status"],"stress_audit":stress}
                elif kind=="pool":
                    result=self.reserves.inspect(candidate)
                    folder=self.root/"pool_reports";folder.mkdir(parents=True,exist_ok=True)
                    (folder/(secrets.token_hex(8)+".json")).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
                    with self.lock:self.pool_result=result
                elif kind=="risk":
                    result=self.risk.inspect(mint,candidate)
                    folder=self.root/"risk_reports";folder.mkdir(parents=True,exist_ok=True)
                    (folder/(secrets.token_hex(8)+".json")).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf-8")
                    with self.lock:self.risk_result=result
                else:
                    report=self.store.latest()
                    results=self.ai.three(model,report)
                    for row in results:
                        folder=self.root/"agent_reports"/row["agent"];folder.mkdir(parents=True,exist_ok=True)
                        (folder/(self.ai_run+".json")).write_text(json.dumps(row,ensure_ascii=False,indent=2),encoding="utf-8")
                    with self.lock:self.ai_results=results
                status="FINISHED"
            except Exception as exc:
                with self.lock:self.errors[kind]=type(exc).__name__
            finally:
                with self.lock:self.jobs[kind]=status
        threading.Thread(target=run,daemon=True).start()
    def state(self):
        with self.lock:state={"jobs":dict(self.jobs),"ai_results":list(self.ai_results),"scan_status":self.scan_status,"risk":self.risk_result,"pool":self.pool_result,"backtest":self.backtest_result,"errors":dict(self.errors)}
        return {**state,"radar":self.store.latest(),"launch":self.launch.status(),"launches":self.store.recent_launches(),"stream_gaps":self.store.gaps(),"paper_only":True,"now":time.time()}

class Handler(BaseHTTPRequestHandler):
    service=None
    def send(self,code,body,mime="application/json"):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code);self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff");self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers();self.wfile.write(body)
    def valid_host(self):
        port=self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}",f"localhost:{port}"}
    def do_GET(self):
        if not self.valid_host():self.send(403,{"error":"local host only"});return
        if self.path=="/api/state":self.send(200,self.service.state());return
        if self.path=="/api/ai/health":self.send(200,self.service.ai.health());return
        files={"/":("index.html","text/html"),"/local.js":("local.js","text/javascript"),"/local.css":("local.css","text/css")}
        if self.path in files:
            filename,mime=files[self.path];self.send(200,(HERE/"web"/filename).read_bytes(),mime);return
        self.send(404,{"error":"not found"})
    def do_POST(self):
        if not self.valid_host() or self.headers.get("Sec-Fetch-Site")=="cross-site" or self.headers.get("Origin") not in (None,"http://"+self.headers.get("Host","")):
            self.send(403,{"error":"cross-site request"});return
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=256 or self.headers.get_content_type()!="application/json":raise ValueError("invalid body")
            d=json.loads(self.rfile.read(n))
            if self.path=="/api/scan" and d=={}:self.service.begin("scan")
            elif self.path=="/api/research" and isinstance(d,dict) and set(d)=={"model"}:self.service.begin("ai",d["model"])
            elif self.path=="/api/backtest" and isinstance(d,dict) and set(d)=={"mint","model"}:self.service.begin("backtest",model=d["model"],mint=d["mint"])
            elif self.path=="/api/pool" and isinstance(d,dict) and set(d)=={"mint"}:self.service.begin("pool",mint=d["mint"])
            elif self.path=="/api/risk" and isinstance(d,dict) and set(d)=={"mint"}:self.service.begin("risk",mint=d["mint"])
            elif self.path=="/api/launch/start" and d=={}:self.service.launch.start()
            elif self.path=="/api/launch/stop" and d=={}:self.service.launch.close()
            else:raise ValueError("invalid request")
            self.send(202,{"accepted":True})
        except (ValueError,TypeError):self.send(400,{"error":"invalid or busy request"})
    def log_message(self,*args):pass

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--port",type=int,default=8002);p.add_argument("--data",default=str(Path.home()/".qbk-local"))
    a=p.parse_args();service=Service(a.data);Handler.service=service
    with ThreadingHTTPServer(("127.0.0.1",a.port),Handler) as server:
        print(f"QBK LOCAL AI RADAR http://127.0.0.1:{a.port}/ — PAPER RESEARCH ONLY",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:service.launch.close()

if __name__=="__main__":main()
