"""Offline consistency/tampering tests; fixtures are not real trade results."""
import copy
import unittest
from decimal import Decimal as D
from historical_research import backtest_three,evaluate,BASELINE,ELEVATED,SEVERE,buy,sell
from test_history import rows,meta,P
from replay_audit import audit_report,reconcile

class Fixed:
    def propose_history(self,a,m,f):
        return {"agent":a,"status":"UNVALIDATED_HYPOTHESIS","proposal":dict(P)}

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=backtest_three(Fixed(),"qwen3:0.6b",{"mint":"fixture","pool":"fixture"},rows(),meta())
    def test_baseline_replay_and_costs(self):
        result=audit_report(self.report)
        self.assertEqual(result["verified_agents"],3)
        self.assertFalse(result["trade_allowed"])
        self.assertEqual(set(result["agents"][0]["scenarios"]),{"BASELINE","ELEVATED","SEVERE"})
        q0,c0=buy(D("1"),D("2000"),BASELINE)
        q1,c1=buy(D("1"),D("2000"),SEVERE)
        self.assertLess(q1,q0);self.assertGreater(c1,c0)
        self.assertLess(sell(D("1"),q0,SEVERE),sell(D("1"),q0,BASELINE))
    def test_tampered_candle(self):
        r=copy.deepcopy(self.report);r["candles"][0][5]="42"
        with self.assertRaises(ValueError):audit_report(r)
    def test_tampered_proposal(self):
        r=copy.deepcopy(self.report);r["agents"][0]["proposal"]["window"]=9
        with self.assertRaises(ValueError):audit_report(r)
    def test_tampered_ledger(self):
        r=copy.deepcopy(self.report);r["agents"][0]["outcomes"]["train"]["ledger"][0]["cash_change"]="-1"
        with self.assertRaises(ValueError):audit_report(r)
    def test_tampered_assumptions_or_split(self):
        r=copy.deepcopy(self.report);r["context"]["assumptions"]["fee_each_side"]="0"
        with self.assertRaises(ValueError):audit_report(r)
        r=copy.deepcopy(self.report);r["context"]["splits"]["test"]["count"]=1
        with self.assertRaises(ValueError):audit_report(r)
    def test_ledger_reconciliation(self):
        r=rows();v=evaluate(r,P,ELEVATED);reconcile(v,r,ELEVATED)
        v["cash_usd"]="0"
        with self.assertRaises(ValueError):reconcile(v,r,ELEVATED)
    def test_missing_model_not_evaluated(self):
        class Missing:
            def propose_history(self,a,m,f):return {"agent":a,"status":"MODEL_UNAVAILABLE"}
        report=backtest_three(Missing(),"qwen3:0.6b",{"mint":"fixture","pool":"fixture"},rows(),meta())
        result=audit_report(report)
        self.assertEqual(result["verified_agents"],0)
        self.assertTrue(all(x["status"]=="NOT_EVALUATED" for x in result["agents"]))
    def test_skip_keeps_cash(self):
        v=evaluate(rows(),{**P,"family":"skip"},SEVERE)
        self.assertEqual(v["orders"],0);self.assertEqual(D(v["pnl_usd"]),0)
if __name__=="__main__":unittest.main(verbosity=2)
