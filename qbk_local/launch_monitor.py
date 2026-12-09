"""Two read-only public RPC log subscriptions and bounded transaction enrichment."""
import base64
import hashlib
import json
import re
import struct
import threading
import time
import math
from collections import OrderedDict
from queue import Queue,Empty,Full
from urllib.error import HTTPError
from email.utils import parsedate_to_datetime
from pathlib import Path
from protocol_events import PUMP,LAB,MARKERS,CREATE_MARKERS,routed_markers,valid_signature,decode_transaction,RPC_HTTP
from transport import request_json
from radar import ALPHABET,valid_address

IDL=json.loads((Path(__file__).resolve().parents[1]/"idl/pump_fun_idl.json").read_text(encoding="utf-8"))
PROGRAM=IDL["address"]
DISCRIMINATOR=bytes(next(e["discriminator"] for e in IDL["events"] if e["name"]=="CreateEvent"))
FIELDS=next(t["type"]["fields"] for t in IDL["types"] if t["name"]=="CreateEvent")
assert [(x["name"],x["type"]) for x in FIELDS[:5]]==[("name","string"),("symbol","string"),("uri","string"),("mint","pubkey"),("bonding_curve","pubkey")]
RPC="wss://api.mainnet-beta.solana.com"
INVOKE=re.compile(r"Program ([1-9A-HJ-NP-Za-km-z]+) invoke \[(\d+)\]")
END=re.compile(r"Program ([1-9A-HJ-NP-Za-km-z]+) (?:success|failed:.*)")
SIG=re.compile(r"[1-9A-HJ-NP-Za-km-z]{64,88}\Z")


def b58(data):
    x=int.from_bytes(data,"big");out=""
    while x:x,rem=divmod(x,58);out=ALPHABET[rem]+out
    return "1"*(len(data)-len(data.lstrip(b"\0")))+out


def parse_create(raw):
    if len(raw)>4096 or not raw.startswith(DISCRIMINATOR):return None
    try:
        off=8;strings=[]
        for _ in range(3):
            size=struct.unpack_from("<I",raw,off)[0];off+=4
            if size>1024 or off+size>len(raw):return None
            strings.append(raw[off:off+size].decode("utf-8"));off+=size
        if off+64>len(raw):return None
        mint=b58(raw[off:off+32]);curve=b58(raw[off+32:off+64])
        if not valid_address(mint) or not valid_address(curve):return None
        return {"name":strings[0][:80],"symbol":strings[1][:40],"mint":mint,"bonding_curve":curve,"event_sha256":hashlib.sha256(raw).hexdigest()}
    except (ValueError,UnicodeDecodeError,struct.error):return None


def decode_notification(message,subscription,received=None):
    if not isinstance(message,dict) or message.get("method")!="logsNotification":return []
    try:
        p=message["params"];res=p["result"];v=res["value"];slot=res["context"]["slot"];sig=v["signature"]
        if p["subscription"]!=subscription or v["err"] is not None or type(slot) is not int or slot<0 or not isinstance(sig,str) or not SIG.fullmatch(sig):return []
        logs=v["logs"]
        if not isinstance(logs,list) or len(logs)>2000:return []
    except (KeyError,TypeError):return []
    stack=[];events=[]
    for line in logs:
        if not isinstance(line,str):continue
        i=INVOKE.fullmatch(line);e=END.fullmatch(line)
        if i:
            if int(i[2])!=len(stack)+1:return []
            stack.append((i[1],[]))
        elif e:
            if not stack or stack[-1][0]!=e[1]:return []
            _,buffer=stack.pop()
            if line.endswith(" success"):
                if stack:stack[-1][1].extend(buffer)
                else:events.extend(buffer)
        elif stack and stack[-1][0]==PROGRAM and line.startswith("Program data: "):
            try:raw=base64.b64decode(line[14:],validate=True)
            except ValueError:continue
            found=parse_create(raw)
            if found:stack[-1][1].append({**found,"signature":sig,"slot":slot,"program":PROGRAM,"source":RPC,
                                    "commitment":"confirmed","received_unix":received if received is not None else time.time(),
                                    "classification":"PUMP_CREATE_EVENT","platform":"pump.fun","verification":"PROGRAM_LOG_EVENT","trade_allowed":False})
    # Truncated log frames are not accepted as verified observations.
    return events if not stack else []


class TransactionEnricher:
    """One RPC request per two seconds, bounded queue and dedup; no unlimited backfill."""
    def __init__(self,store,fetch=request_json):
        self.store=store;self.fetch=fetch;self.next_allowed=0
    def get(self,signature,slot,program,received):
        if time.time()<self.next_allowed:return "COOLDOWN",[]
        if not valid_signature(signature) or program not in MARKERS:return "INVALID",[]
        self.next_allowed=time.time()+2
        body={"jsonrpc":"2.0","id":1,"method":"getTransaction","params":[signature,{"encoding":"json","commitment":"confirmed","maxSupportedTransactionVersion":1}]}
        try:
            raw,meta=self.fetch(RPC_HTTP,body,timeout=8)
            if not isinstance(raw,dict) or raw.get("id")!=1 or "error" in raw or not isinstance(raw.get("result"),dict):return "UNAVAILABLE",[]
            events=decode_transaction(raw["result"],signature,slot,program,received,meta)
            return "DECODED" if events else "NO_SUPPORTED_EVENT",events
        except HTTPError as exc:
            if exc.code==429:
                value=exc.headers.get("Retry-After","60") if exc.headers else "60"
                try:delay=float(value)
                except (ValueError,TypeError):
                    try:delay=parsedate_to_datetime(value).timestamp()-time.time()
                    except (ValueError,TypeError,OverflowError,AttributeError):delay=60
                self.next_allowed=time.time()+max(60,delay if math.isfinite(delay) else 60)
                return "RATE_LIMITED",[]
            return "UNAVAILABLE",[]
        except Exception:return "UNAVAILABLE",[]


class LaunchMonitor:
    def __init__(self,store,fetch=request_json):
        self.store=store;self.stop_event=threading.Event();self.thread=None;self.enrich_thread=None
        self.lock=threading.Lock();self.lifecycle=threading.Lock()
        self.queue=Queue(maxsize=32);self.seen=OrderedDict();self.enricher=TransactionEnricher(store,fetch)
        self.last_slots={};self.pending_gaps=set();self.checkpoint_times={}
        self.state={"status":"IDLE","notifications":0,"creates":0,"migrations":0,"pump_creates":0,"pump_migrations":0,
                    "launchlab_creates":0,"launchlab_migrations":0,"reconnects":0,"error":None,
                    "programs":{"pump.fun":"IDLE","LaunchLab":"IDLE"},"rpc_requests":0,"rpc_unavailable":0,
                    "rpc_rate_limited":0,"rpc_no_supported_event":0,"dropped":0,"duplicate_events":0,
                    "duplicate_requests":0,"coverage":"OBSERVED_ONLY_NO_BACKFILL"}

    def status(self):
        with self.lock:
            return {**self.state,"programs":dict(self.state["programs"]),"last_slots":dict(self.last_slots),"pending_enrichment":self.queue.qsize()}

    def update(self,**values):
        with self.lock:self.state.update(values)

    def increment(self,key,n=1):
        with self.lock:self.state[key]+=n

    def start(self):
        with self.lifecycle:
            if self.thread and self.thread.is_alive():return
            if self.enrich_thread and self.enrich_thread.is_alive():raise ValueError("previous enrichment still stopping")
            self.stop_event.clear()
            self.queue=Queue(maxsize=32);self.seen.clear()
            with self.lock:self.last_slots=self.store.checkpoints()
            self.pending_gaps=set()
            for program,slot in self.last_slots.items():
                self.store.begin_gap(program,"MONITOR_RESTART",slot,time.time());self.pending_gaps.add(program)
            self.enrich_thread=threading.Thread(target=self.enrich_loop,daemon=True)
            self.thread=threading.Thread(target=self.run,daemon=True)
            self.enrich_thread.start();self.thread.start()

    def close(self):
        with self.lifecycle:
            self.stop_event.set()
            if self.thread:self.thread.join(timeout=3)
            if self.enrich_thread:self.enrich_thread.join(timeout=1)
            if self.thread and self.thread.is_alive():self.update(status="STOPPING")

    def record_events(self,events):
        labels={"PUMP_CREATE_EVENT":"pump_creates","PUMP_MIGRATION_EVENT":"pump_migrations",
                "LAUNCHLAB_CREATE":"launchlab_creates","LAUNCHLAB_MIGRATION":"launchlab_migrations"}
        for e in events:
            if self.store.add_launch(e):
                key=labels[e["classification"]]
                with self.lock:
                    self.state[key]+=1
                    self.state["migrations" if "migration" in key else "creates"]+=1
            else:self.increment("duplicate_events")

    def enqueue(self,signature,slot,program,received):
        key=(signature,program)
        if key in self.seen:
            self.increment("duplicate_requests");return
        self.seen[key]=None
        if len(self.seen)>4096:self.seen.popitem(last=False)
        try:self.queue.put_nowait((signature,slot,program,received))
        except Full:self.increment("dropped")

    def enrich_loop(self):
        while not self.stop_event.is_set():
            try:item=self.queue.get(timeout=.25)
            except Empty:continue
            try:
                wait=max(0,self.enricher.next_allowed-time.time())
                if wait and self.stop_event.wait(wait):break
                if time.time()-item[3]>90:self.increment("dropped");continue
                status,events=self.enricher.get(*item)
                if status not in {"INVALID","COOLDOWN"}:self.increment("rpc_requests")
                if status=="RATE_LIMITED":self.increment("rpc_rate_limited")
                elif status in {"UNAVAILABLE","INVALID","COOLDOWN"}:self.increment("rpc_unavailable")
                elif status=="NO_SUPPORTED_EVENT":self.increment("rpc_no_supported_event")
                self.record_events(events)
            except Exception:self.increment("rpc_unavailable")
            finally:self.queue.task_done()
        # Remaining queued candidates were not verified. Do not silently discard them.
        while True:
            try:self.queue.get_nowait();self.queue.task_done();self.increment("dropped")
            except Empty:break

    def checkpoint(self,program,slot,now):
        with self.lock:
            self.last_slots[program]=max(slot,self.last_slots.get(program,0))
            highest=self.last_slots[program]
        if program in self.pending_gaps:
            self.store.resume_gap(program,slot,now);self.pending_gaps.discard(program)
        if now-self.checkpoint_times.get(program,0)>=3:
            self.store.checkpoint(program,highest,now);self.checkpoint_times[program]=now

    def gap(self,reason):
        with self.lock:slots=dict(self.last_slots)
        now=time.time()
        for program in (PUMP,LAB):
            slot=slots.get(program)
            if slot is not None:self.store.checkpoint(program,slot,now)
            self.store.begin_gap(program,reason,slot,now);self.pending_gaps.add(program)

    def receive(self,message,subscriptions):
        if not isinstance(message,dict) or message.get("method")!="logsNotification":return
        try:
            p=message["params"];program=subscriptions[p["subscription"]];res=p["result"]
            v=res["value"];slot=res["context"]["slot"];signature=v["signature"];logs=v["logs"]
            if type(slot) is not int or slot<0 or not isinstance(logs,list) or len(logs)>2000:return
            # Most notifications are ordinary swaps; cheap marker tests before parsing.
            if not isinstance(signature,str) or not SIG.fullmatch(signature):return
            now=time.time();self.increment("notifications");self.checkpoint(program,slot,now)
            if v["err"] is not None:return
        except (KeyError,TypeError):return
        if program==PUMP and any(isinstance(line,str) and line in CREATE_MARKERS for line in logs):
            self.record_events(decode_notification(message,p["subscription"],now))
        if routed_markers(logs,program) and valid_signature(signature):
            self.enqueue(signature,slot,program,now)

    def run(self):
        try:from websockets.sync.client import connect
        except ImportError:self.update(status="UNAVAILABLE",error="install requirements.txt");self.stop_event.set();return
        delay=2
        while not self.stop_event.is_set():
            try:
                self.update(status="CONNECTING",programs={"pump.fun":"CONNECTING","LaunchLab":"CONNECTING"})
                with connect(RPC,proxy=None,open_timeout=8,close_timeout=1,ping_interval=15,ping_timeout=10,max_size=2_000_000,max_queue=64) as ws:
                    requests={1:PUMP,2:LAB};subscriptions={}
                    for req,program in requests.items():
                        ws.send(json.dumps({"jsonrpc":"2.0","id":req,"method":"logsSubscribe","params":[{"mentions":[program]},{"commitment":"confirmed"}]}))
                    deadline=time.monotonic()+10
                    while requests and not self.stop_event.is_set():
                        remaining=deadline-time.monotonic()
                        if remaining<=0:raise TimeoutError("subscription acknowledgement timeout")
                        msg=json.loads(ws.recv(timeout=min(remaining,2)))
                        if isinstance(msg,dict) and msg.get("id") in requests:
                            req=msg["id"];sub=msg.get("result")
                            if type(sub) is not int or sub in subscriptions:raise ValueError("subscription refused")
                            program=requests.pop(req);subscriptions[sub]=program
                        else:self.receive(msg,subscriptions)
                    if self.stop_event.is_set():break
                    self.update(status="CONNECTED",error=None,programs={"pump.fun":"CONNECTED","LaunchLab":"CONNECTED"});delay=2
                    while not self.stop_event.is_set():
                        try:raw=ws.recv(timeout=1)
                        except TimeoutError:continue
                        self.receive(json.loads(raw),subscriptions)
            except Exception as exc:
                if self.stop_event.is_set():break
                self.gap(type(exc).__name__)
                with self.lock:
                    self.state.update(status="DEGRADED",programs={"pump.fun":"DEGRADED","LaunchLab":"DEGRADED"},
                                      error=type(exc).__name__,reconnects=self.state["reconnects"]+1)
                self.stop_event.wait(delay);delay=min(30,delay*2)
        self.gap("MONITOR_STOPPED")
        self.update(status="STOPPED",programs={"pump.fun":"STOPPED","LaunchLab":"STOPPED"})
