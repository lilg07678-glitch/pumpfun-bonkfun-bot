"""Captured account data and explicit synthetic mismatch tests."""
import copy
import base64
import json
import time
import unittest
from pathlib import Path
from pool_reserves import pool_layout,vault_evidence,ReserveInspector,SWAP,CPMM
from urllib.error import HTTPError

DATA=json.loads((Path(__file__).resolve().parents[1]/"tests/regression/raw_graduated_markets_from_getaccountinfo.json").read_text())
def sample(name):
    f=DATA[name];pool=f.get("pool",f.get("cpmm_pool"));accounts=f["accounts"]
    layout=pool_layout(pool,f["mint"],accounts[pool])
    return f,layout,accounts[layout["base_vault"]],accounts[layout["quote_vault"]]
def mint(program,decimals):
    # Synthetic mint layout only, not represented as a live mint observation.
    data=bytearray(82);data[36:44]=(10**15).to_bytes(8,"little");data[44]=decimals;data[45]=1
    return {"owner":program,"data":base64.b64encode(data).decode()}
def modify(account,offset,raw):
    value=copy.deepcopy(account);data=bytearray(base64.b64decode(value["data"]))
    data[offset:offset+len(raw)]=raw;value["data"]=base64.b64encode(data).decode();return value
class Tests(unittest.TestCase):
    def test_recorded_pumpswap(self):
        f,l,b,q=sample("pumpfun");v=vault_evidence(l,b,q)
        self.assertEqual(v["base_vault_raw"],"193377869697216")
        self.assertEqual(v["quote_vault_raw"],"73700738380")
        self.assertEqual(v["virtual_quote_raw"],"17584505289")
        self.assertIsNone(v["quote_net_reserve_raw"])
        self.assertFalse(v["trade_allowed"])
    def test_recorded_cpmm(self):
        f,l,b,q=sample("launchlab");v=vault_evidence(l,b,q)
        self.assertEqual(v["base_vault_raw"],"135436875706332")
        self.assertEqual(v["quote_vault_raw"],"215674713437")
        self.assertEqual(v["base_net_reserve_raw"],str(135436875706332-3342652-24416752295))
        self.assertEqual(v["quote_net_reserve_raw"],str(215674713437-3558473-37323382-26258979))
        self.assertFalse(v["forward_allowed"])
    def test_mismatch_and_frozen(self):
        f,l,b,q=sample("launchlab")
        with self.assertRaises(ValueError):vault_evidence(l,q,b)
        with self.assertRaises(ValueError):vault_evidence(l,modify(b,32,b"\0"*32),q)
        with self.assertRaises(ValueError):vault_evidence(l,b,q,mint(b["owner"],9),mint(q["owner"],9))
        v=vault_evidence(l,modify(b,108,b"\x02"),q);self.assertIn("FROZEN_VAULT",v["flags"])
        self.assertFalse(v["trade_allowed"])
    def test_negative_fee_reserve_rejected(self):
        f,l,b,q=sample("launchlab")
        with self.assertRaises(ValueError):vault_evidence(l,modify(b,64,b"\0"*8),q)
    def test_same_context_batch(self):
        f,l,b,q=sample("launchlab");pool=f["cpmm_pool"];calls=[]
        values=[f["accounts"][pool],b,q,mint(b["owner"],6),mint(q["owner"],9)]
        def fetch(url,body,**kw):
            calls.append(body)
            result={"context":{"slot":123 if len(calls)==1 else 124},"value":values[0] if len(calls)==1 else values}
            return {"id":1,"result":result},{"url":"unit fixture","sha256":"a"*64}
        inspector=ReserveInspector(fetch);r=inspector.inspect({"mint":f["mint"],"pool":pool})
        self.assertEqual(r["status"],"RESERVE_OBSERVED",r);self.assertEqual(r["slot"],124)
        self.assertEqual(calls[1]["params"][1]["minContextSlot"],123)
        self.assertEqual(r["base_decimals"],6);self.assertEqual(r["quote_decimals"],9)
        self.assertIsNotNone(r["reserve_ratio_quote_per_base"])
        self.assertEqual(inspector.inspect({"mint":f["mint"],"pool":pool})["status"],"COOLDOWN")
    def test_stale_batch_or_changed_identity(self):
        f,l,b,q=sample("pumpfun");pool=f["pool"];calls=[]
        def fetch(url,body,**kw):
            calls.append(body);return {"id":1,"result":{"context":{"slot":100 if len(calls)==1 else 99},"value":f["accounts"][pool] if len(calls)==1 else []}},{}
        r=ReserveInspector(fetch).inspect({"mint":f["mint"],"pool":pool})
        self.assertEqual(r["status"],"UNAVAILABLE");self.assertFalse(r["trade_allowed"])
    def test_429(self):
        f,l,b,q=sample("pumpfun")
        def fetch(*a,**kw):raise HTTPError("rpc",429,"limit",{"Retry-After":"120"},None)
        i=ReserveInspector(fetch);r=i.inspect({"mint":f["mint"],"pool":f["pool"]})
        self.assertEqual(r["status"],"UNAVAILABLE")
        self.assertGreater(i.next_allowed,time.time()+115)
if __name__=="__main__":unittest.main(verbosity=2)
