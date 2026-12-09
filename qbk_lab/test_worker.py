"""Synthetic offline verification; never a live trading report."""
import time
import unittest
from decimal import Decimal as D, localcontext
from worker import Trial, CAPITAL, MIN_LIQ, MINTS, QUOTE_MINTS, buy, sell, normalize_pair, variants, signal, backtest, choose

CFG={"family":"momentum","window":4,"threshold":D(".002"),"stop":D(".015"),"take":D(".025"),"hold_minutes":6}


def quote(price="1",liquidity="50000"):
    return {"price":D(price),"liquidity":D(liquidity),"symbol":"BONK","pair":"test-only"}


def meta(t,h):
    return {"received_unix":t,"received_at":"synthetic test","sha256":h}


class Tests(unittest.TestCase):
    def setUp(self):
        self.ctx=localcontext();self.ctx.__enter__().prec=40
        self.events=[];self.trial=Trial("A",10,self.events.append)
        self.now=time.time()
    def tearDown(self):self.ctx.__exit__(None,None,None)

    def test_costs_and_cash(self):
        q,cost=buy(D("1"),MIN_LIQ,CAPITAL)
        self.assertEqual(cost,D("40.01"))
        self.assertLess(sell(D("1"),MIN_LIQ,q),cost)

    def test_duplicate_never_fills(self):
        t=self.trial
        t.on_quote(quote(),meta(self.now-5,"same"),[],None)
        t.pending="BUY";t.pending_at=self.now-5
        t.on_quote(quote(),meta(self.now-4,"same"),[],CFG)
        self.assertEqual(t.trades,0)
        self.assertEqual(t.duplicates,1)
        t.on_quote(quote("1.01"),meta(self.now-3,"new"),[],CFG)
        self.assertEqual(t.trades,1)
        self.assertTrue(t.qty)
        self.assertEqual(t.cash,D("1959.99"))
        t.pending="SELL:stop_loss";t.pending_at=self.now-3
        t.on_quote(quote(".8"),meta(self.now-2,"new"),[],CFG)
        self.assertEqual(t.trades,1)
        t.on_quote(quote(".8"),meta(self.now-1,"third"),[],CFG)
        self.assertEqual(t.trades,2)
        self.assertEqual(t.qty,0)
        self.assertEqual(t.cash-CAPITAL,t.realized)
        self.assertLess(t.realized,0)
        self.assertEqual(t.state()["distinct_payloads"],3)

    def test_changed_payload_same_market_cannot_fill(self):
        t=self.trial;t.on_quote(quote(),meta(self.now-5,"a"),[],None)
        t.pending="BUY";t.pending_at=self.now-5
        t.on_quote(quote(),meta(self.now-4,"b"),[],CFG)
        self.assertEqual(t.trades,0);self.assertEqual(t.market_duplicates,1)

    def test_expired_signal(self):
        t=self.trial;t.pending="BUY";t.pending_at=self.now-35
        t.on_quote(quote(),meta(self.now,"new"),[],CFG)
        self.assertEqual(t.trades,0)

    def test_low_liquidity(self):
        t=self.trial;t.pending="BUY";t.pending_at=self.now-1
        t.on_quote(quote(liquidity="1000"),meta(self.now,"new"),[],CFG)
        self.assertEqual(t.cash,CAPITAL);self.assertEqual(t.trades,0)

    def test_cash_only_never_trades(self):
        self.trial.on_quote(quote("100"),meta(self.now,"unique"),[],None)
        self.assertEqual(self.trial.state()["pnl"],0)
        self.assertEqual(self.trial.trades,0)

    def test_stale_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            self.trial.on_quote(quote(),meta(self.now-60,"old"),[],CFG)

    def test_unsupported_pair_rejected(self):
        row={"chainId":"solana","baseToken":{"address":MINTS["BONK"]},
             "quoteToken":{"address":"bad"},"pairAddress":"1"*32,"priceUsd":"1","liquidity":{"usd":"100000"}}
        with self.assertRaises(ValueError):normalize_pair(row)
        row["quoteToken"]["address"]=next(iter(QUOTE_MINTS))
        self.assertEqual(normalize_pair(row)["symbol"],"BONK")

    def test_variants_and_constant_market(self):
        self.assertEqual(len(list(variants("momentum"))),24)
        rows=[[i*60,D(1),D(1),D(1),D(1),D(100)] for i in range(120)]
        p={"symbol":"BONK","pair":"test-only"}
        choice,finalists=choose("momentum",[(p,rows)])
        self.assertIsNone(choice)
        self.assertFalse(finalists)
        self.assertEqual(backtest(rows,CFG,5,120)["pnl"],0)

    def test_next_candle_execution(self):
        prices=[D("1")]*5+[D("1.1"),D("2"),D("2"),D("2")]
        rows=[[i*60,p,p,p,p,D(100)] for i,p in enumerate(prices)]
        r=backtest(rows,CFG,5,len(rows))
        self.assertLess(r["pnl"],0) # not bought at the previous cheaper signal close

    def test_failure_is_blocked(self):
        def bad():raise RuntimeError("test missing internet")
        t=Trial("A",10,self.events.append,fetch_discover=bad);t.run()
        self.assertEqual(self.events[-1]["status"],"BLOCKED")
        self.assertEqual(self.events[-1]["samples"],0)


if __name__=="__main__":unittest.main(verbosity=2)
