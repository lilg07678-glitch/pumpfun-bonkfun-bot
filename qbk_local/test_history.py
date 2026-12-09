"""Deterministic history fixtures; no fake model result represented as live."""
import time
import unittest
from decimal import Decimal as D
from historical_research import normalize_history,splits,evaluate,backtest_three,sha
from local_ai import LocalAI

P={"family":"momentum","window":4,"threshold_bps":20,"rationale":"fixture only"}
NOW=int(time.time()//60)*60
def rows(n=240):
    return [(NOW-(n-i)*60,D("1.01")**i,D("1.01")**i,D("1.01")**i,D("1.01")**i,D("1000")) for i in range(n)]
def meta():return {"received_unix":NOW+2,"url":"fixture","sha256":"f"*64}
class Tests(unittest.TestCase):
    def test_closed_and_contiguous(self):
        r=rows()
        data={"data":{"attributes":{"ohlcv_list":[list(x) for x in r]+[[NOW,1,1,1,1,1]]}}}
        actual=normalize_history(data,meta());self.assertEqual(actual,r)
        data["data"]["attributes"]["ohlcv_list"].pop(100)
        with self.assertRaises(ValueError):normalize_history(data,meta())
    def test_split_and_next_open(self):
        r=rows();parts=splits(r)
        self.assertEqual([len(v) for v in parts.values()],[144,48,48])
        out=evaluate(parts["test"],P)
        self.assertGreater(out["closed"],0)
        self.assertGreaterEqual(out["ledger"][0]["timestamp"],parts["test"][5][0])
        self.assertEqual(out["ledger"][0]["price_proxy"],str(parts["test"][5][1]))
        self.assertGreaterEqual(D(out["cash_usd"]),0)
    def test_skip_cash(self):
        out=evaluate(rows(),{**P,"family":"skip"});self.assertEqual(out["orders"],0);self.assertEqual(D(out["pnl_usd"]),0)
    def test_zero_volume_no_fills(self):
        r=[(*x[:5],D(0)) for x in rows()];out=evaluate(r,P)
        self.assertEqual(out["orders"],0)
    def test_all_peers_frozen_and_holdout_never_in_prompt(self):
        class Fake:
            def __init__(self):self.inputs=[]
            def propose_history(self,a,m,f):
                self.inputs.append((a,dict(f)));return {"agent":a,"model":m,"status":"UNVALIDATED_HYPOTHESIS","proposal":dict(P)}
        f=Fake();r=rows();candidate={"mint":"fixture","pool":"fixture"}
        a=backtest_three(f,"qwen3:0.6b",candidate,r,meta())
        self.assertEqual(len(f.inputs),3)
        self.assertTrue(all(x[1]["last_timestamp"]==r[143][0] for x in f.inputs))
        self.assertTrue(all(x["frozen_proposal_sha256"]==sha(P) and not x["forward_allowed"] for x in a["agents"]))
        # Alter only holdout: training inputs and validation results cannot change.
        altered=r[:192]+[(x[0],x[1]*2,x[2]*2,x[3]*2,x[4]*2,x[5]) for x in r[192:]]
        g=Fake();b=backtest_three(g,"qwen3:0.6b",candidate,altered,meta())
        self.assertEqual(sorted(f.inputs),sorted(g.inputs))
        self.assertEqual(a["agents"][0]["outcomes"]["validation"],b["agents"][0]["outcomes"]["validation"])
    def test_no_model_no_backtest(self):
        class Missing:
            def propose_history(self,a,m,f):return {"agent":a,"status":"MODEL_UNAVAILABLE"}
        v=backtest_three(Missing(),"qwen3:0.6b",{"mint":"fixture","pool":"fixture"},rows(),meta())
        self.assertTrue(all(x["research_status"]=="NO_VALID_MODEL_PROPOSAL" and "outcomes" not in x for x in v["agents"]))
if __name__=="__main__":unittest.main(verbosity=2)
