"""QBK paper replay: no wallet, RPC, signing or live execution."""
from __future__ import annotations
import argparse
import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, getcontext
from pathlib import Path

getcontext().prec = 40
D = Decimal
ZERO, ONE = D(0), D(1)
FIXTURE = Path(__file__).resolve().parents[1] / "tests/regression/recorded_pumpfun_prices_from_gettransaction.json"


def number(value):
    try:
        out = D(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Expected a finite decimal") from exc
    if not out.is_finite():
        raise ValueError("Expected a finite decimal")
    return out


@dataclass(frozen=True)
class Settings:
    capital: Decimal = D("2000")
    sol_usd: Decimal = D("150")
    order_usd: Decimal = D("20")
    fee_rate: Decimal = D("0.01")
    slippage_rate: Decimal = D("0.005")
    network_usd: Decimal = D("0.01")
    stop_loss: Decimal = D("0.10")
    take_profit: Decimal = D("0.15")
    max_hold_seconds: int = 30

    def validate(self):
        for name, value in asdict(self).items():
            if number(value) < 0:
                raise ValueError(f"Invalid {name}")
        if not self.capital > 0 or not self.sol_usd > 0:
            raise ValueError("Capital and SOL/USD must be positive")
        if not ZERO < self.order_usd <= self.capital * D("0.05"):
            raise ValueError("Paper order must be >0 and <=5% of initial capital")
        if self.order_usd + self.network_usd > self.capital:
            raise ValueError("Insufficient paper cash")
        for value in (self.fee_rate, self.slippage_rate, self.stop_loss):
            if not ZERO <= value < ONE:
                raise ValueError("Fee, slippage and stop loss must be in [0,1)")
        if min(self.take_profit, self.stop_loss, self.max_hold_seconds) <= 0:
            raise ValueError("Exit thresholds and hold time must be positive")


@dataclass(frozen=True)
class Tick:
    timestamp: int
    reserve_sol: Decimal
    reserve_tokens: Decimal
    signature: str

    def price(self, sol_usd):
        return self.reserve_sol / self.reserve_tokens * sol_usd


def load_ticks(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    mint = str(raw["mint"])
    ticks, seen = [], set()
    for row in raw["points"]:
        t = Tick(int(row["timestamp"]),
                 number(row["virtual_sol_reserves"]) / D(10**9),
                 number(row["virtual_token_reserves"]) / D(10**6),
                 str(row["signature"]))
        if min(t.reserve_sol, t.reserve_tokens) <= 0 or not t.signature:
            raise ValueError("Invalid reserves or signature")
        if t.signature in seen or (ticks and t.timestamp < ticks[-1].timestamp):
            raise ValueError("Duplicate or non-chronological input")
        ticks.append(t)
        seen.add(t.signature)
    if len(ticks) < 2:
        raise ValueError("At least two observations required")
    return mint, ticks


def buy_quote(tick, s):
    """Order budget includes assumed protocol fee, excludes network fee."""
    x = s.order_usd * (ONE - s.fee_rate) / s.sol_usd
    tokens = tick.reserve_tokens * x / (tick.reserve_sol + x)
    return tokens * (ONE - s.slippage_rate), s.order_usd + s.network_usd


def sell_quote(tick, tokens, s):
    """Constant-product estimate, not a real fill."""
    sol_out = tick.reserve_sol * tokens / (tick.reserve_tokens + tokens)
    return max(ZERO, sol_out * s.sol_usd * (ONE - s.slippage_rate)
               * (ONE - s.fee_rate) - s.network_usd)


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def replay(mint, ticks, s):
    s.validate()
    if len(ticks) < 2:
        raise ValueError("At least two observations required")
    tokens, cost = buy_quote(ticks[0], s)
    cash = s.capital - cost
    records = [{"side": "BUY", "index": 0, "timestamp": utc(ticks[0].timestamp),
                "reference_signature": ticks[0].signature, "cash_change_usd": -cost,
                "tokens": tokens, "reason": "baseline_entry"}]
    pending, closed = None, False
    curve = []
    peak, drawdown = s.capital, ZERO
    for i, tick in enumerate(ticks):
        if pending and not closed:
            received = sell_quote(tick, tokens, s)
            cash += received
            records.append({"side": "SELL", "index": i, "timestamp": utc(tick.timestamp),
                            "reference_signature": tick.signature,
                            "cash_change_usd": received, "tokens": tokens,
                            "reason": pending})
            closed = True
        liquidation = ZERO if closed else sell_quote(tick, tokens, s)
        equity = cash + liquidation
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak - equity) / peak)
        curve.append({"index": i, "timestamp": utc(tick.timestamp),
                      "mid_usd": tick.price(s.sol_usd),
                      "equity_usd": equity, "cash_usd": cash,
                      "pnl_usd": equity - s.capital,
                      "return_pct": (equity / s.capital - ONE) * 100,
                      "max_drawdown_pct": drawdown * 100,
                      "realized_pnl_usd": cash - s.capital if closed else ZERO,
                      "unrealized_pnl_usd": ZERO if closed else equity - s.capital,
                      "open_positions": int(not closed), "closed_positions": int(closed)})
        if i == 0 or closed:
            continue
        change = (liquidation - cost) / cost
        if change <= -s.stop_loss:
            pending = "stop_loss"
        elif change >= s.take_profit:
            pending = "take_profit"
        elif tick.timestamp - ticks[0].timestamp >= s.max_hold_seconds:
            pending = "time_limit"
    equity = curve[-1]["equity_usd"]
    return {"mode": "PAPER_REPLAY", "mint": mint, "initial_usd": s.capital,
            "final_cash_usd": cash, "final_equity_usd": equity,
            "pnl_usd": equity - s.capital,
            "return_pct": (equity / s.capital - ONE) * 100,
            "max_drawdown_pct": drawdown * 100,
            "closed_positions": int(closed), "open_positions": int(not closed),
            "realized_pnl_usd": cash - s.capital if closed else ZERO,
            "unrealized_pnl_usd": ZERO if closed else equity - s.capital,
            "pending_exit_at_end": pending if not closed else None,
            "observations": len(ticks), "assumptions": asdict(s),
            "trades": records, "equity_curve": curve,
            "limitations": [
                "One historical coin, short window; not proof of profitability.",
                "Fixed SOL/USD conversion and assumed fees/slippage.",
                "Virtual reserve estimate ignores real liquidity, taxes, failed fills, latency and competing trades.",
                "Unsold positions are marked at hypothetical liquidation, not forcibly sold.",
                "Reference signatures are historical observations, not QBK transactions."
            ]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    fields = (("capital", "2000"), ("sol-usd", "150"), ("order-usd", "20"),
              ("fee-rate", "0.01"), ("slippage-rate", "0.005"),
              ("network-usd", "0.01"), ("stop-loss", "0.10"),
              ("take-profit", "0.15"))
    for name, default in fields:
        p.add_argument("--" + name, default=default)
    p.add_argument("--max-hold-seconds", type=int, default=30)
    p.add_argument("--fixture", type=Path, default=FIXTURE)
    p.add_argument("--report", type=Path)
    a = p.parse_args()
    try:
        s = Settings(*(number(getattr(a, name.replace("-", "_")))
                       for name, _ in fields), a.max_hold_seconds)
        mint, ticks = load_ticks(a.fixture)
        r = replay(mint, ticks, s)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        p.error(str(exc))
    print("=== QBK PAPER TERMINAL | HISTORICAL REPLAY | NO REAL FUNDS ===")
    print(f"Mint: {mint}")
    print(f"Observations: {r['observations']} | fixed SOL/USD: {s.sol_usd}")
    print(f"Initial: {s.capital:,.2f} USD | order: {s.order_usd:,.2f} USD")
    for t in r["trades"]:
        print(f"{t['timestamp']} {t['side']:4} {t['cash_change_usd']:+,.4f} USD {t['reason']}")
    print(f"Cash: {r['final_cash_usd']:,.4f} | Equity: {r['final_equity_usd']:,.4f} USD")
    print(f"PnL: {r['pnl_usd']:+,.4f} USD | Return: {r['return_pct']:+.4f}%")
    print(f"Max drawdown: {r['max_drawdown_pct']:.4f}% | Open: {r['open_positions']}")
    for line in r["limitations"]:
        print(f"NOTE: {line}")
    if a.report:
        a.report.parent.mkdir(parents=True, exist_ok=True)
        a.report.write_text(json.dumps(r, default=str, indent=2) + "\n", encoding="utf-8")
        print(f"Paper report: {a.report}")


if __name__ == "__main__":
    main()
