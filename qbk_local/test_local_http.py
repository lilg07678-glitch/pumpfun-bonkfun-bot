"""Offline HTTP integration on a real loopback socket; no market source calls."""
import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from app import Service,Handler
from test_local import MINT,POOL

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.service=Service(self.tmp.name);Handler.service=self.service
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler);self.port=self.server.server_port
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2);self.tmp.cleanup()
    def request(self,path,method="GET",body=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=3)
        try:
            h={"Content-Type":"application/json",**(headers or {})}
            c.request(method,path,body=None if body is None else json.dumps(body),headers=h)
            r=c.getresponse();return r.status,r.read(),dict(r.getheaders())
        finally:c.close()
    def test_loopback_and_assets(self):
        code,b,h=self.request("/");self.assertEqual(code,200);self.assertIn(b"Pool &amp; Vault Evidence",b)
        self.assertIn("frame-ancestors 'none'",h["Content-Security-Policy"])
        self.assertEqual(self.request("/local.js")[0],200);self.assertEqual(self.request("/local.css")[0],200)
        code,b,_=self.request("/api/state");state=json.loads(b)
        self.assertEqual(code,200);self.assertTrue(state["paper_only"]);self.assertIsNone(state["pool"])
        self.assertEqual(self.request("/api/wallet")[0],404)
        self.assertEqual(self.request("/api/state",headers={"Host":"evil.invalid"})[0],403)
    def test_cross_site_and_invalid_body(self):
        self.assertEqual(self.request("/api/scan","POST",{},{"Origin":"https://evil.invalid"})[0],403)
        self.assertEqual(self.request("/api/scan","POST",{},{"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.request("/api/pool","POST",{"mint":MINT})[0],400)
        self.assertEqual(self.request("/api/research","POST",{"model":"cloud:latest"})[0],400)
        self.assertEqual(self.request("/api/scan","POST",{"extra":True})[0],400)
        self.assertEqual(self.request("/api/trade","POST",{})[0],400)
    def test_pool_endpoint_with_injected_fixture(self):
        self.service.store.save({"at":time.time(),"status":"OK","candidates":[{"mint":MINT,"pool":POOL}]})
        calls=[]
        def inspect(candidate):
            calls.append(candidate);return {"mint":candidate["mint"],"status":"UNIT_FIXTURE","trade_allowed":False}
        self.service.reserves.inspect=inspect
        self.assertEqual(self.request("/api/pool","POST",{"mint":MINT})[0],202)
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            _,b,_=self.request("/api/state");state=json.loads(b)
            if state["jobs"]["pool"]=="FINISHED":break
            time.sleep(.02)
        self.assertEqual(state["jobs"]["pool"],"FINISHED")
        self.assertEqual(state["pool"]["status"],"UNIT_FIXTURE");self.assertFalse(state["pool"]["trade_allowed"])
        self.assertEqual(len(calls),1)
        files=list((Path(self.tmp.name)/"pool_reports").glob("*.json"));self.assertEqual(len(files),1)
if __name__=="__main__":unittest.main(verbosity=2)
