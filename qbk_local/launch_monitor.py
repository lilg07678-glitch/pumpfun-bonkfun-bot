"""Read-only, partial CreateEvent decoding against the repository's pinned Pump.fun IDL."""
import base64
import hashlib
import json
import re
import struct
import threading
import time
from pathlib import Path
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
            stack.append(i[1])
        elif e:
            if not stack or stack.pop()!=e[1]:return []
        elif stack and stack[-1]==PROGRAM and line.startswith("Program data: "):
            try:raw=base64.b64decode(line[14:],validate=True)
            except ValueError:continue
            found=parse_create(raw)
            if found:events.append({**found,"signature":sig,"slot":slot,"program":PROGRAM,"source":RPC,
                                    "commitment":"confirmed","received_unix":received if received is not None else time.time(),
                                    "classification":"PUMP_CREATE_EVENT","trade_allowed":False})
    # Truncated log frames are not accepted as verified observations.
    return events if not stack else []


class LaunchMonitor:
    def __init__(self,store):
        self.store=store;self.stop_event=threading.Event();self.thread=None
        self.lock=threading.Lock();self.state={"status":"IDLE","notifications":0,"creates":0,"reconnects":0,"error":None}

    def status(self):
        with self.lock:return dict(self.state)

    def update(self,**values):
        with self.lock:self.state.update(values)

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stop_event.clear();self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=3)

    def run(self):
        try:from websockets.sync.client import connect
        except ImportError:self.update(status="UNAVAILABLE",error="install websockets==15.0.1");return
        delay=2
        while not self.stop_event.is_set():
            try:
                self.update(status="CONNECTING")
                with connect(RPC,proxy=None,open_timeout=8,close_timeout=1,ping_interval=15,ping_timeout=10,max_size=2_000_000,max_queue=64) as ws:
                    ws.send(json.dumps({"jsonrpc":"2.0","id":1,"method":"logsSubscribe","params":[{"mentions":[PROGRAM]},{"commitment":"confirmed"}]}))
                    ack=json.loads(ws.recv(timeout=8));sub=ack.get("result")
                    if ack.get("id")!=1 or type(sub) is not int:raise ValueError("subscription refused")
                    self.update(status="CONNECTED",error=None);delay=2
                    while not self.stop_event.is_set():
                        try:raw=ws.recv(timeout=1)
                        except TimeoutError:continue
                        message=json.loads(raw)
                        if not isinstance(message,dict) or message.get("method")!="logsNotification":continue
                        events=decode_notification(message,sub)
                        added=sum(self.store.add_launch(e) for e in events)
                        with self.lock:
                            self.state["notifications"]+=1;self.state["creates"]+=added
            except Exception as exc:
                with self.lock:
                    self.state.update(status="DEGRADED",error=type(exc).__name__,reconnects=self.state["reconnects"]+1)
                self.stop_event.wait(delay);delay=min(30,delay*2)
        self.update(status="STOPPED")
