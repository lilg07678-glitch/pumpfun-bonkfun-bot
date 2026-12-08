"""Offline tests for the separate QBK paper ledger."""
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
from qbk_paper import FIXTURE, Settings, Tick, buy_quote, load_ticks, replay, sell_quote


def tick(i, sol="30"):
    return Tick(i, D(sol), D("1000000000"), f"fixture-{i}")


class PaperTests(unittest.TestCase):
    def test_recorded_fixture_and_accounting(self):
        mint, ticks = load_ticks(FIXTURE)
        r = replay(mint, ticks, Settings())
        self.assertEqual(r["initial_usd"], D("2000"))
        self.assertEqual(r["observations"], 22)
        self.assertEqual(r["final_equity_usd"] - D("2000"), r["pnl_usd"])
        self.assertEqual(r["pnl_usd"], r["realized_pnl_usd"] + r["unrealized_pnl_usd"])
        self.assertGreaterEqual(r["final_cash_usd"], 0)
        self.assertLessEqual(len(r["trades"]), 2)

    def test_flat_price_costs_money(self):
        r = replay("synthetic", [tick(0), tick(1), tick(2)], Settings())
        self.assertLess(r["pnl_usd"], 0)
        self.assertEqual(r["open_positions"], 1)

    def test_stop_loss_next_tick(self):
        r = replay("synthetic", [tick(0), tick(1, "10"), tick(2, "9")], Settings())
        self.assertEqual(r["trades"][-1]["reason"], "stop_loss")
        self.assertEqual(r["trades"][-1]["index"], 2)
        self.assertEqual(r["open_positions"], 0)
        self.assertLess(r["pnl_usd"], 0)

    def test_take_profit_next_tick(self):
        r = replay("synthetic", [tick(0), tick(1, "50"), tick(2, "48")], Settings())
        self.assertEqual(r["trades"][-1]["reason"], "take_profit")
        self.assertEqual(r["trades"][-1]["index"], 2)
        self.assertGreater(r["pnl_usd"], 0)

    def test_no_fabricated_last_tick_sale(self):
        r = replay("synthetic", [tick(0), tick(1, "5")], Settings())
        self.assertEqual(r["open_positions"], 1)
        self.assertEqual(r["pending_exit_at_end"], "stop_loss")
        self.assertEqual(len(r["trades"]), 1)

    def test_time_exit(self):
        r = replay("synthetic", [tick(0), tick(1), tick(2)],
                   replace(Settings(), max_hold_seconds=1))
        self.assertEqual(r["trades"][-1]["reason"], "time_limit")
        self.assertEqual(r["trades"][-1]["index"], 2)

    def test_order_cap(self):
        for invalid in (D("101"), D("0"), D("NaN"), D("Infinity")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                replay("synthetic", [tick(0), tick(1)], replace(Settings(), order_usd=invalid))

    def test_cost_and_impact(self):
        s, t = Settings(), tick(0)
        units, cost = buy_quote(t, s)
        self.assertLess(units, s.order_usd / t.price(s.sol_usd))
        self.assertEqual(cost, s.order_usd + s.network_usd)
        self.assertLess(sell_quote(t, units, s), cost)

    def test_invalid_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"mint":"x","points":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_ticks(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
