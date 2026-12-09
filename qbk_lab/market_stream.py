"""Read-only Solana pool log telemetry, independent per worker; never a price feed."""
from collections import deque
from threading import Event, Lock, Thread
import json
import re
import time

URL = "wss://api.mainnet-beta.solana.com"
SIGNATURE = re.compile(r"[1-9A-HJ-NP-Za-km-z]{64,88}\Z")


class LogMonitor:
    def __init__(self, pool):
        self.pool=pool
        self.lock=Lock()
        self.stop_event=Event()
        self.thread=None
        self.seen=set()
        self.order=deque()
        self.status="CONNECTING"
        self.total=0
        self.duplicates=0
        self.failed=0
        self.last_slot=None
        self.last_signature=None
        self.last_received=None
        self.reconnects=0
        self.error=None

    def accept(self, message, subscription):
        if message.get("method")!="logsNotification":return False
        p=message.get("params",{})
        if p.get("subscription")!=subscription:return False
        r=p.get("result",{});v=r.get("value",{});slot=r.get("context",{}).get("slot");sig=v.get("signature")
        if type(slot) is not int or slot<0 or not isinstance(sig,str) or not SIGNATURE.fullmatch(sig) or "err" not in v:return False
        with self.lock:
            if sig in self.seen:
                self.duplicates+=1;return False
            if len(self.order)>=8192:self.seen.remove(self.order.popleft())
            self.order.append(sig);self.seen.add(sig)
            self.total+=1;self.failed+=int(v["err"] is not None)
            self.last_slot=slot;self.last_signature=sig;self.last_received=time.time()
        return True

    def snapshot(self):
        with self.lock:
            return {"source":URL,"pool":self.pool,"status":self.status,"notifications":self.total,
                    "duplicates":self.duplicates,"failed_transactions":self.failed,"last_slot":self.last_slot,
                    "last_signature":self.last_signature,"last_received_unix":self.last_received,
                    "reconnects":self.reconnects,"error":self.error,"price_feed":False}

    def start(self):
        self.thread=Thread(target=self.run,daemon=True);self.thread.start()

    def close(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=2)

    def run(self):
        try:
            from websockets.sync.client import connect
        except ImportError:
            with self.lock:self.status="UNAVAILABLE";self.error="websockets runtime not installed"
            return
        delay=1
        while not self.stop_event.is_set():
            try:
                with self.lock:self.status="CONNECTING"
                with connect(URL,proxy=None,open_timeout=8,close_timeout=1,ping_interval=15,ping_timeout=10,max_size=1048576,max_queue=64) as ws:
                    ws.send(json.dumps({"jsonrpc":"2.0","id":1,"method":"logsSubscribe","params":[{"mentions":[self.pool]},{"commitment":"confirmed"}]}))
                    ack=json.loads(ws.recv(timeout=8))
                    sub=ack.get("result")
                    if ack.get("id")!=1 or type(sub) is not int:raise ValueError("subscription rejected")
                    with self.lock:self.status="CONNECTED";self.error=None
                    delay=1
                    while not self.stop_event.is_set():
                        try:raw=ws.recv(timeout=1)
                        except TimeoutError:continue
                        try:
                            obj=json.loads(raw)
                            if isinstance(obj,dict):self.accept(obj,sub)
                        except (ValueError,TypeError,AttributeError):continue
            except Exception as exc:
                with self.lock:
                    self.status="DEGRADED";self.error=type(exc).__name__;self.reconnects+=1
                self.stop_event.wait(delay);delay=min(15,delay*2)
        with self.lock:self.status="STOPPED"
