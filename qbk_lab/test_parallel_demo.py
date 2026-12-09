"""Deterministic paper-demo ledger tests. Synthetic quotes are unit fixtures only."""
import time
import unittest
from decimal import Decimal as D, localcontext
from parallel_demo import ParallelDemo
from worker import CAPITAL

def q(p="1",liq="100000"):
    return {"price":D(p),"liquidity":D(liq),"symbol":"BONK","pair":"fixture"}

def m(t,h="same"):
    return {"received_unix":t,"received_at":"unit fixture","sha256":h,"http_status":200}

class TestDemo(unittest.TestCase):
    def test_three_round_trips(self):
        with localcontext() as ctx:
            ctx.prec=40
            now=time.time()
            for agent in "ABC":
                ev=[];x=ParallelDemo(agent,60,ev.append);x.next_entry=now-25
                x.demo_quote(q(),m(now-25),18)
                self.assertTrue(x.qty)
                x.demo_quote(q(),m(now-5),18)
                self.assertEqual(x.closed,1)
                self.assertEqual(x.trades,2)
                self.assertEqual(x.cash-CAPITAL,x.realized)
                self.assertLess(x.realized,0)
                self.assertEqual(x.qty,0)
                self.assertEqual([e["side"] for e in ev if e["kind"]=="trade"],["BUY","SELL"])
                self.assertTrue(all(e["mode"]=="SCHEDULED_PAPER_DEMO" for e in ev))
    def test_no_fills_invalid_or_low_liq(self):
        x=ParallelDemo("A",60,lambda e:None);x.next_entry=time.time()-1
        with self.assertRaises(ValueError):x.demo_quote(q(),m(time.time()-50),18)
        x.demo_quote(q(liq="10"),m(time.time()),18)
        self.assertEqual(x.trades,0)
    def test_no_new_entry_near_end(self):
        x=ParallelDemo("A",60,lambda e:None);x.next_entry=time.time()-1
        x.demo_quote(q(),m(time.time()),18,allow_buy=False)
        self.assertEqual(x.trades,0)

if __name__=="__main__":unittest.main(verbosity=2)
