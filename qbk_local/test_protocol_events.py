"""Recorded mainnet fixture replay, rejection checks and bounded stream state."""
import base64
import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from protocol_events import (PUMP,LAB,decode_transaction,canonical_pump,canonical_lab,
    canonical_cpmm,resolve_keys,decode58,PUMP_MIGRATE,named_accounts,routed_markers)
from launch_monitor import LaunchMonitor,TransactionEnricher,decode_notification,PROGRAM,DISCRIMINATOR
from radar import Store,Radar

ROOT=Path(__file__).resolve().parents[1]
def fixture(name):
    return json.loads((ROOT/"tests/regression"/name).read_text(encoding="utf-8"))
PUMP_FIX=fixture("raw_pumpfun_migrations_from_gettransaction.json")["migrations"]
LAB_FIX=fixture("raw_launchlab_migrations_from_gettransaction.json")["migrations"]
LAB_CREATE=fixture("raw_launchlab_launches_from_gettransaction.json")
def parse(tx,program):
    return decode_transaction(tx,tx["transaction"]["signatures"][0],tx["slot"],program,time.time(),{"source":"tracked fixture"})
class Tests(unittest.TestCase):
    def test_real_pump_migrations(self):
        count=0
        for e in PUMP_FIX:
            tx=e["get_transaction"];events=parse(tx,PUMP)
            expect=not ("already migrated" in e["label"] or e["label"].startswith("failed"))
            self.assertEqual(len(events),int(expect),e["label"])
            if not expect:continue
            v=events[0];count+=1
            self.assertFalse(v["trade_allowed"]);self.assertEqual(v["classification"],"PUMP_MIGRATION_EVENT")
            self.assertEqual(v["pool"],canonical_pump(v["mint"],v["quote_mint"]))
            keys=resolve_keys(tx)
            named=[]
            for ix in tx["transaction"]["message"]["instructions"]:
                if keys[ix["programIdIndex"]]!=PUMP:continue
                data=decode58(ix["data"]);spec=PUMP_MIGRATE.get(data[:8])
                if spec:named.append(named_accounts(keys,ix,spec))
            self.assertTrue(any(x["pool"]==v["pool"] and x.get("base_mint",x.get("mint"))==v["mint"] for x in named))
        self.assertEqual(count,7)
    def test_real_launchlab_migrations(self):
        count=0
        for e in LAB_FIX:
            events=parse(e["get_transaction"],LAB);expected=e.get("expected")
            self.assertEqual(len(events),int(expected is not None),e["label"])
            if not expected:continue
            count+=1;v=events[0]
            for k in ("mint","pool","quote_mint","platform_config"):self.assertEqual(v[k],expected[k])
            self.assertEqual(v["bonding_curve"],expected["launchlab_pool"])
            self.assertEqual(v["pool"],canonical_cpmm(v["amm_config"],v["mint"],v["quote_mint"]))
        self.assertEqual(count,6)
    def test_real_launchlab_creates(self):
        for tx in LAB_CREATE:
            v=parse(tx,LAB);self.assertEqual(len(v),1)
            self.assertEqual(v[0]["classification"],"LAUNCHLAB_CREATE")
            self.assertEqual(v[0]["pool"],canonical_lab(v[0]["mint"],v[0]["quote_mint"]))
            self.assertFalse(v[0]["trade_allowed"])
    def test_reject_wrong_slot_signature_failed_and_missing_lookup(self):
        tx=LAB_FIX[0]["get_transaction"];sig=tx["transaction"]["signatures"][0]
        self.assertEqual(decode_transaction(tx,sig,tx["slot"]+1,LAB,0,{}),[])
        self.assertEqual(decode_transaction(tx,LAB_FIX[1]["signature"],tx["slot"],LAB,0,{}),[])
        bad=copy.deepcopy(tx);bad["meta"]["err"]={"InstructionError":[0,1]}
        self.assertEqual(parse(bad,LAB),[])
        bad=copy.deepcopy(tx);bad["meta"].pop("loadedAddresses")
        self.assertEqual(parse(bad,LAB),[])
        bad=copy.deepcopy(tx);bad["meta"]["logMessages"]=["Program log: Instruction: MigrateToCpswap"]
        self.assertEqual(parse(bad,LAB),[])
    def test_wrong_pool_or_marker_does_not_pass(self):
        tx=copy.deepcopy(LAB_FIX[0]["get_transaction"]);keys=resolve_keys(tx)
        ix=next(x for x in tx["transaction"]["message"]["instructions"] if keys[x["programIdIndex"]]==LAB)
        ix["accounts"][5]=ix["accounts"][1]
        self.assertEqual(parse(tx,LAB),[])
        foreign="11111111111111111111111111111111"
        self.assertEqual(routed_markers([f"Program {foreign} invoke [1]","Program log: Instruction: MigrateV2",f"Program {foreign} success"],PUMP),set())
    def test_pump_create_in_failed_cpi_not_reported(self):
        tx=json.loads((ROOT/"cookbook/pumpfun/decode/raw_create_tx_from_gettransaction.json").read_text())
        logs=tx["result"]["meta"]["logMessages"]
        payload=next(s for s in logs if s.startswith("Program data: ") and base64.b64decode(s[14:]).startswith(DISCRIMINATOR))
        outer="11111111111111111111111111111111"
        sig=LAB_FIX[0]["signature"]
        msg={"method":"logsNotification","params":{"subscription":1,"result":{"context":{"slot":123},"value":{"signature":sig,"err":None,
            "logs":[f"Program {outer} invoke [1]",f"Program {PROGRAM} invoke [2]",payload,f"Program {PROGRAM} failed: error",f"Program {outer} success"]}}}}
        self.assertEqual(decode_notification(msg,1),[])
    def test_enricher_and_rate_limit(self):
        tx=LAB_FIX[0]["get_transaction"];sig=LAB_FIX[0]["signature"];calls=[]
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/"db")
            def fetch(url,body,**kwargs):
                calls.append(body);return {"id":1,"result":tx},{"sha256":"fixture"}
            e=TransactionEnricher(s,fetch);state,events=e.get(sig,tx["slot"],LAB,time.time())
            self.assertEqual(state,"DECODED");self.assertEqual(len(events),1)
            self.assertEqual(calls[0]["method"],"getTransaction");self.assertEqual(calls[0]["params"][1]["maxSupportedTransactionVersion"],1)
            self.assertEqual(e.get(sig,tx["slot"],LAB,time.time())[0],"COOLDOWN")
            self.assertEqual(len(calls),1)
            def limited(*a,**kw):raise HTTPError("rpc",429,"limited",{"Retry-After":"120"},None)
            e=TransactionEnricher(s,limited)
            self.assertEqual(e.get(sig,tx["slot"],LAB,time.time())[0],"RATE_LIMITED")
            self.assertGreater(e.next_allowed,time.time()+115)
    def test_storage_identity_and_gap_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/"db");event=parse(LAB_FIX[0]["get_transaction"],LAB)[0]
            self.assertTrue(s.add_launch(event));self.assertFalse(s.add_launch(event))
            other={**event,"classification":"LAUNCHLAB_CREATE"}
            self.assertTrue(s.add_launch(other));self.assertEqual(len(s.recent_launches()),2)
            s.checkpoint(LAB,120,10);s.checkpoint(LAB,119,11)
            self.assertEqual(s.checkpoints()[LAB],120)
            g=s.begin_gap(LAB,"disconnect",120,12);self.assertEqual(g,s.begin_gap(LAB,"retry",120,13))
            s=Store(Path(tmp)/"db");s.resume_gap(LAB,125,14)
            row=s.gaps()[0];self.assertEqual(row["resumed_slot"],125);self.assertEqual(row["coverage"],"UNRECOVERED")
    def test_queue_bound_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=LaunchMonitor(Store(Path(tmp)/"db"))
            now=time.time()
            for i in range(33):m.enqueue("fixture"+str(i),i,PUMP,now)
            m.enqueue("fixture0",0,PUMP,now)
            d=m.status();self.assertEqual(d["pending_enrichment"],32);self.assertEqual(d["dropped"],1);self.assertEqual(d["duplicate_requests"],1)
if __name__=="__main__":unittest.main(verbosity=2)
