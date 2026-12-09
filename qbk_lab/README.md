# QBK Independent Research Lab

Separate experiments, USD 2,000 virtual capital each. No signing, RPC wallet,
real money, shared agent state or LLM credentials. Three hypotheses are seeded
(momentum, mean reversion, breakout); each worker independently fetches public
DEX Screener and GeckoTerminal data, searches 24 parameter variants per
eligible pool, selects on historical train/validation, freezes the selection
and then observes fresh public quotes every five seconds. If no configuration
has a positive validation outcome and closed trade, it remains in cash.
Failed source access is recorded, never replaced by fake quotes.

This is **algorithmic bounded-source research**, not an unrestricted Internet
browsing or generative AI agent. Data universe is BONK, WIF and POPCAT Solana mints, with SOL/USDC quote assets. Quotes are public API snapshots with receive time; venue tick time is
unknown. Research uses one-minute candle closes and a $50k liquidity proxy;
forward evaluation uses intraminute public quote snapshots. Fees and market
impact are approximations, not executable prices. A 75-second pilot cannot
establish a profitable strategy. Source events include normalized candles,
URL, hash and request latency. Strategy decisions and all trades are exported.

## Codespaces: dedicated UI

    cd /workspaces/pumpfun-bonkfun-bot
    git pull --ff-only origin qbk/offline-test
    docker info
    docker build -t qbk-lab:local qbk_lab
    python3 qbk_lab/dashboard.py --port 8001

Forward port 8001 as PRIVATE. Choose duration and click start. This launches
three separate read-only Docker containers, each on its own bridge, with no
shared volumes, no Docker socket, no credentials passed, no inbound ports,
separate IPC, and one-way stdout consumed by the dashboard. The fixed worker
code only makes bounded GET requests to the two allowlisted public API hosts.
This is application-level egress restriction, not a network firewall or
formal adversarial isolation. GitHub matrix jobs use separate VMs and do not
download peers' artifacts. The dashboard can see results but does not feed
them back to agents.

If Docker is unavailable, the live-start button reports the problem; use the
cloud pilot evidence viewer instead. Stop the server with Ctrl+C; stop the
trials first. Local JSONL reports stored under ~/.qbk-lab/<run-id>, export
from each card. Keep port private. No background service after Codespaces
sleeps. The archived cloud button never represents an active live run.

## Protocol revision 2

Retains original pilot evidence. Requests up to 600 recent closed minute candles and provider-supplied empty intervals, adds POPCAT, requires a completed training round trip before validation, and requires a distinct public response hash for fills (30s pending expiration). Protocol changes after pilot 1, not a blind repeat. Cloud pilot 2 uses 120 seconds. No target-profit or trade-count override.


## 2.2/2.3 acceptance increment

- Completed/interrupted sessions remain in local JSONL directories and can be
  reopened; restart does not resume orders or mark interrupted agents complete.
  The supervisor is intended to be a single process per storage directory.
- Long polling waits on actual worker events instead of repeatedly fetching
  unchanged snapshots during an active run. Market REST remains at 5 seconds.
- Each worker separately subscribes to confirmed logs mentioning its selected
  pool via the public Solana WebSocket. This is telemetry, not a trade price
  stream. Public RPC may refuse or disconnect; reconnect is bounded and health
  is shown. Logs do not grant authority to execute trades.
- Normalized unchanged price/liquidity and duplicate response hashes cannot
  create fills. Marks become unknown after 30s without a changed observation
  while a position is open. Entry uses a newly closed provider candle, not a
  fabricated intraminute close; refresh once/minute when armed. Exit remains
  evaluated on quote updates. Historical next-candle vs forward next-quote
  execution is still a model mismatch. No real transaction or fee.
- The synthetic telemetry benchmark measures parser/dedup only, not end-to-end
  throughput or blockchain latency. Browser FPS reports callback cadence.

### Rate-limit handling

History requests are staggered by agent ID and sequential within each worker. On HTTP 429, honor Retry-After (default 15s), retry at most once when the wait is <=30s; otherwise defer. If all historical sources fail, no strategy is validated: the worker observes live REST quotes and WebSocket telemetry only, never opens a position, and ends BLOCKED even with successful observations. This preserves honest forward data and avoids a request storm.

## 2.4 parallel trade demonstration

The separate Demo 3 agent button executes scheduled paper entries and exits using independently requested DEX Screener snapshots. It deliberately allows distinct HTTP receipts containing identical normalized prices, since this is a scheduled fill acceptance scenario, NOT an autonomous strategy or a market tick feed. Assumed costs are unchanged. Each worker has $2,000 and $40 orders; preferred BONK/WIF/POPCAT, fallback to an eligible pool, holding 18/23/28 seconds respectively, 8 seconds minimum between cycles. Common launch epoch for presentation only. Missing/invalid quote or low liquidity never fabricates an order. Research mode retains all previous gates. The focus screen shows all 3 agents, order animation, BUY/SELL markers and aggregate PnL, without peer feedback. No real funds or signed orders. The 5-minute recording workflow tests overlapping positions and completed round trips. No promise of profitability.
