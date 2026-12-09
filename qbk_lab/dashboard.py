"""QBK independent live paper lab. The supervisor reads worker stdout only."""
from __future__ import annotations
import argparse
import json
import os
import re
import time
import secrets
import subprocess
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE=Path(__file__).resolve().parent
AGENTS=("A","B","C")
IMAGE="qbk-lab:local"


class Supervisor:
    def __init__(self,root=None):
        self.root=Path(root or Path.home()/".qbk-lab")
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.lock=threading.RLock()
        self.changed=threading.Condition(self.lock)
        self.run_id=None;self.status="IDLE";self.stopping=False;self.run_mode="research"
        self.events={a:[] for a in AGENTS}
        self.states={a:"IDLE" for a in AGENTS}
        self.names={};self.threads=[]
        self._recover_latest()

    def _persist(self):
        if not self.run_id:return
        p=self.root/self.run_id/"state.json"
        tmp=p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"run_id":self.run_id,"status":self.status,"states":self.states,"mode":self.run_mode}),encoding="utf-8")
        os.replace(tmp,p)

    def archives(self):
        return sorted([p.name for p in self.root.iterdir() if p.is_dir() and re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{6}",p.name)],reverse=True)[:100]

    def read_archive(self,run):
        if not isinstance(run,str) or not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{6}",run):raise ValueError("Invalid run")
        p=self.root/run
        if not p.is_dir() or p.is_symlink():raise ValueError("Run not found")
        events={}
        for a in AGENTS:
            f=p/(a+".jsonl");items=[]
            if f.exists() and not f.is_symlink():
                for line in f.read_text(encoding="utf-8").splitlines():
                    try:
                        row=json.loads(line)
                        if row.get("agent")==a:items.append(row)
                    except (ValueError,AttributeError):continue
            events[a]=items
        return events

    def _recover_latest(self):
        runs=self.archives()
        if not runs:return
        self.run_id=runs[0]
        self.events=self.read_archive(self.run_id)
        self.run_mode="demo" if any(e.get("mode")=="SCHEDULED_PAPER_DEMO" for rows in self.events.values() for e in rows[:1]) else "research"
        for a in AGENTS:
            rows=self.events[a];last=rows[-1] if rows else {}
            self.states[a]=last.get("status","INTERRUPTED") if last.get("kind") in {"complete","supervisor"} else "INTERRUPTED"
        self.status="FINISHED" if all(x in {"COMPLETE","BLOCKED","STALE_MARK"} for x in self.states.values()) else "INTERRUPTED"
        # Never pretend to resume execution or reconstruct an unknown fill.
        self._persist()

    def wait_view(self,run,cursors,wait):
        with self.changed:
            if wait and run==self.run_id and self.status in {"RUNNING","STOPPING"} and all(cursors.get(a,0)==len(self.events[a]) for a in AGENTS):
                self.changed.wait(timeout=wait)
            return self.view(run,cursors)

    def _record(self,run,agent,event):
        with self.lock:
            if run!=self.run_id:return
            event={**event,"agent":agent}
            self.events[agent].append(event)
            path=self.root/run/(agent+".jsonl")
            with path.open("a",encoding="utf-8") as f:f.write(json.dumps(event,ensure_ascii=False,allow_nan=False)+"\n")
            if event["kind"]=="complete":self.states[agent]=event["status"]
            elif event["kind"]=="strategy":self.states[agent]="OBSERVING"
            elif event["kind"]=="start":self.states[agent]="RESEARCHING"
            self.changed.notify_all()
    def start(self,seconds,mode="research"):
        if mode not in {"research","demo"}:raise ValueError("Invalid run mode")
        if type(seconds) is not int or not 60<=seconds<=3600:raise ValueError("Duration must be 60-3600 seconds")
        with self.lock:
            if self.status in {"RUNNING","STOPPING"}:raise ValueError("A trial is already active")
            probe=subprocess.run(["docker","image","inspect",IMAGE],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8)
            if probe.returncode:raise ValueError("Build qbk-lab:local first; see README")
            self.run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+secrets.token_hex(3)
            (self.root/self.run_id).mkdir(mode=0o700)
            self.events={a:[] for a in AGENTS};self.states={a:"STARTING" for a in AGENTS}
            self.status="RUNNING";self.stopping=False;self.names={};self.run_mode=mode
            self._persist();self.changed.notify_all()
            run=self.run_id
            start_at=time.time()+12 if mode=="demo" else None
            self.threads=[threading.Thread(target=self._worker,args=(run,a,seconds,mode,start_at),daemon=True) for a in AGENTS]
            for t in self.threads:t.start()
            return run
    def _worker(self,run,agent,seconds,mode="research",start_at=None):
        name="qbk-"+run.lower()+"-"+agent.lower()
        network=name+"-net"
        env={k:v for k,v in os.environ.items() if k in {"PATH","HOME","DOCKER_HOST","DOCKER_CONTEXT","XDG_RUNTIME_DIR","DOCKER_CONFIG"}}
        def command(args,timeout=20):
            return subprocess.run(args,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout)
        try:
            with self.lock:
                self.names[agent]=name
                if self.stopping:return
            c=command(["docker","network","create","--driver","bridge","--label","qbk.lab=true",network])
            if c.returncode:raise RuntimeError("Could not create private per-worker Docker bridge")
            with self.lock:
                if self.stopping:return
            args=["docker","run","--rm","--name",name,"--network",network,"--read-only",
                  "--cap-drop","ALL","--security-opt","no-new-privileges","--ipc","none",
                  "--pids-limit","64","--memory","256m","--cpus","0.75",
                  "--user","65534:65534","--tmpfs","/tmp:rw,noexec,nosuid,size=16m",
                  IMAGE,"--agent",agent,"--seconds",str(seconds),"--mode",mode]
            if start_at is not None:args+=["--start-at",str(start_at)]
            proc=subprocess.Popen(args,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1)
            with self.lock:
                stopped=self.stopping
            if stopped:command(["docker","stop","--time","2",name])
            for line in proc.stdout:
                try:
                    e=json.loads(line)
                    if not isinstance(e,dict) or e.get("agent")!=agent or e.get("kind") not in {"start","source","error","strategy","trade","snapshot","complete","stream","source_health"}:continue
                    self._record(run,agent,e)
                except (ValueError,TypeError):continue
            rc=proc.wait(timeout=15)
            with self.lock:
                final=self.states[agent] in {"COMPLETE","BLOCKED","STALE_MARK"}
                stopped=self.stopping
            if not final:
                self._record(run,agent,{"kind":"supervisor","status":"STOPPED" if stopped else "FAILED","message":"Container ended without final report","exit_code":rc})
        except Exception as exc:
            self._record(run,agent,{"kind":"supervisor","status":"FAILED","message":str(exc)[:250]})
        finally:
            try:command(["docker","rm","-f",name])
            except Exception:pass
            try:command(["docker","network","rm",network])
            except Exception:pass
            with self.lock:
                if self.states[agent] not in {"COMPLETE","BLOCKED","STALE_MARK"}:
                    self.states[agent]="STOPPED" if self.stopping else "FAILED"
                if all(s in {"COMPLETE","BLOCKED","STALE_MARK","STOPPED","FAILED"} for s in self.states.values()):
                    self.status="STOPPED" if self.stopping else "FINISHED"
                    self._persist();self.changed.notify_all()
    def stop(self):
        with self.lock:
            if self.status not in {"RUNNING","STOPPING"}:return
            self.stopping=True;self.status="STOPPING";names=list(self.names.values());self._persist();self.changed.notify_all()
        def stop_all():
            for name in names:
                try:subprocess.run(["docker","stop","--time","2",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
                except Exception:pass
        threading.Thread(target=stop_all,daemon=True).start()
    def view(self,run,cursors):
        with self.lock:
            return {"run_id":self.run_id,"status":self.status,"origin":"local_isolated_containers","mode":self.run_mode,
                    "agents":{a:{"status":self.states[a],"total":len(self.events[a]),
                    "events":self.events[a][max(0,min(len(self.events[a]),cursors.get(a,0))) if run==self.run_id else 0:]}
                    for a in AGENTS}}
    def export(self,agent):
        with self.lock:
            return "".join(json.dumps(e,ensure_ascii=False,allow_nan=False)+"\n" for e in self.events[agent])


class Handler(BaseHTTPRequestHandler):
    supervisor=None
    def reply(self,code,typ,body,filename=None):
        self.send_response(code);self.send_header("Content-Type",typ);self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        if filename:self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
        self.end_headers();self.wfile.write(body)
    def json(self,code,obj):self.reply(code,"application/json; charset=utf-8",json.dumps(obj,ensure_ascii=False,allow_nan=False).encode())
    def do_GET(self):
        u=urlsplit(self.path)
        assets={"/":("index.html","text/html"),"/lab.css":("lab.css","text/css"),"/lab.js":("lab.js","text/javascript")}
        if u.path in assets:
            path,mime=assets[u.path];self.reply(200,mime+"; charset=utf-8",(HERE/"web"/path).read_bytes());return
        if u.path=="/api/state":
            q=parse_qs(u.query);cursors={}
            try:
                for a in AGENTS:cursors[a]=int(q.get(a,["0"])[0])
            except ValueError:self.json(400,{"error":"Invalid cursor"});return
            try:wait=max(0,min(15,int(q.get("wait",["0"])[0])))
            except ValueError:self.json(400,{"error":"Invalid wait"});return
            self.json(200,self.supervisor.wait_view(q.get("run",[""])[0],cursors,wait));return
        if u.path=="/api/runs":
            self.json(200,{"runs":self.supervisor.archives()});return
        if u.path=="/api/archive":
            try:
                run=parse_qs(u.query).get("run",[""])[0]
                with self.supervisor.lock:reports=self.supervisor.read_archive(run)
                self.json(200,{"run_id":run,"reports":reports,"origin":"local_archive"});return
            except ValueError:self.json(404,{"error":"Run not found"});return
        if u.path.startswith("/api/export/") and u.path[-1:] in AGENTS and u.path=="/api/export/"+u.path[-1]:
            a=u.path[-1];self.reply(200,"application/x-ndjson; charset=utf-8",self.supervisor.export(a).encode(),a+".jsonl");return
        if u.path=="/api/pilot":
            base=HERE/"evidence"
            reports={}
            for a in AGENTS:
                p=base/(a+".jsonl")
                if p.exists():
                    reports[a]=[json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l]
            self.json(200,{"reports":reports,"origin":"archived_cloud_pilot"});return
        self.json(404,{"error":"Not found"})
    def do_POST(self):
        if self.headers.get("Sec-Fetch-Site")=="cross-site":
            self.close_connection=True;self.json(403,{"error":"Cross-site request rejected"});return
        if self.headers.get_content_type()!="application/json":
            self.close_connection=True;self.json(415,{"error":"Expected JSON"});return
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=256:raise ValueError("Invalid body")
            data=json.loads(self.rfile.read(n))
            if self.path=="/api/start" and isinstance(data,dict) and set(data) in ({"seconds"},{"seconds","mode"}):
                self.json(200,{"run_id":self.supervisor.start(data["seconds"],data.get("mode","research"))});return
            if self.path=="/api/stop" and data=={}:
                self.supervisor.stop();self.json(200,{"ok":True});return
            self.json(400,{"error":"Invalid request"})
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            self.close_connection=True;self.json(400,{"error":str(exc)[:300]})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--port",type=int,default=8001)
    a=p.parse_args()
    if not 1024<=a.port<=65535:p.error("Invalid port")
    s=Supervisor();Handler.supervisor=s
    with ThreadingHTTPServer(("127.0.0.1",a.port),Handler) as server:
        print(f"QBK LIVE LAB http://127.0.0.1:{a.port} — PRIVATE PORT ONLY",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            s.stop()
            for t in s.threads:t.join(timeout=20)

if __name__=="__main__":main()
