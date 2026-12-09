"""Bounded JSON transport for fixed public endpoints and local Ollama."""
import hashlib
import json
import time
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def request_json(url, body=None, timeout=15, limit=2_000_000):
    # Callers construct URLs from constants and validated addresses only.
    payload=None if body is None else json.dumps(body,allow_nan=False).encode()
    req=Request(url,data=payload,headers={"User-Agent":"QBK-Local-Research/2.6","Accept":"application/json","Content-Type":"application/json"})
    start=time.monotonic()
    with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=timeout) as response:
        raw=response.read(limit+1)
        if len(raw)>limit:raise ValueError("response limit exceeded")
        received=time.time()
        meta={"url":url,"received_unix":received,"sha256":hashlib.sha256(raw).hexdigest(),
              "http_status":response.status,"http_age":response.headers.get("Age"),
              "latency_ms":round((time.monotonic()-start)*1000,2)}
    return json.loads(raw),meta
