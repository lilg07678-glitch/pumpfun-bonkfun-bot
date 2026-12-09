# QBK 2.5 / 2.6 Local AI & Radar increment

Base: QBK 2.4 commit 218749c. Independent branch qbk/local-ai-3; preserve
2.4 and the local Codex work. New read-only research service, port 8002.
Existing paper terminal port 8000 and lab port 8001 are unchanged.

Windows, Python 3.12:

    py -3.12 -m venv .qbk-local-venv
    .\.qbk-local-venv\Scripts\python.exe -m pip install -r qbk_local\requirements.txt
    .\.qbk-local-venv\Scripts\python.exe qbk_local\test_local.py
    .\.qbk-local-venv\Scripts\python.exe qbk_local\app.py

Open http://127.0.0.1:8002. Keep it private. Install Ollama from its official
Windows installer, turn off its cloud functionality in local settings
(OLLAMA_NO_CLOUD=1 and restart as appropriate). Pull a supported small model,
e.g. ollama pull qwen3:0.6b. Start Ollama. Check ollama ps and nvidia-smi.
No automatic install, cloud model fallback, or API keys in this application.
Only four local allowlisted model tags, localhost:11434; one generation
at a time, context 2048, output cap 192, independent request seed, no history.
Numeric features only, no external text in prompts, no executable output.
Model hypotheses are NOT validated or connected to trading. No claim of
GPU benchmark or actual autonomous Internet research. A shared inference
server is not adversarial isolation; hard isolation is a later task.

Radar uses two public DEX Screener discovery feeds (profiles and boosts)
and batches at most 60 candidates, <=30 per request, chooses deepest
eligible SOL/USDC pair. No proof of meme identity, liquidity safety or
exit capacity. Promoted candidates explicitly marked. Pool age is not
mint age. REST receipt time is not venue timestamp. Retain 1440 scans
and 5000 create records in SQLite WAL under ~/.qbk-local.
Thirty-second scan cooldown, HTTP 429 cooldown; no bypass. Click to
scan (no continuous polling of provider in initial version). UI polls
local state only. Cache age >90s blocks new model research.
Pump.fun on-chain monitor reads confirmed logs for program in vendored IDL,
decodes only CreateEvent prefix within matching invocation frames, no
signatures or orders sent. Full IDL instruction/migration and LaunchLab
decoders, missed event backfill, holder/authority/exit checks remain TODO.
Reorganizations, missing/truncated logs and RPC limits remain possible.
No claim of exhaustive launch discovery. No guarantee all candidates are
meme coins. No changes to existing independent worker or demo gates.

Public-source smoke (optional, network access):
    python qbk_local/live_smoke.py --out ./local-evidence --seconds 25
Actual Ollama smoke (requires installed model):
    python qbk_local/live_smoke.py --out ./local-evidence --model qwen3:0.6b

Roadmap:
- 2.5 local adapter/UI, schema gate, evidence: delivered initial increment.
  Real inference/hardware benchmark on owner's GTX 1050 Ti: pending.
- 2.6 bounded radar and confirmed Pump.fun CreateEvent telemetry: initial.
  LaunchLab/PumpSwap migration and continuous backfill: pending.
- 2.7 deterministic authority, holder concentration, liquidity/exit risk
  (fail closed; no claim of safe token).
- 2.8 separate agents with allowed external research and validated
  executable strategies; LLM proposals remain untrusted data.
- 2.9 reserve-aware paper fills, reproducible replay, out-of-sample testing.
- 3.0 unify UI; keep scheduled demo distinct from strategy validation.
- 3.1 long-duration tests; 3.2 installer.

No real funds, no .env access, no keys. Do not run pump_bot for acceptance.

## Initial 2.7 risk inspector

Select a candidate from Radar. Uses one finalized getAccountInfo (jsonParsed) call to identify supported initialized SPL Token/Token-2022 mint, raw supply, mint/freeze authorities and known extension categories. Records source hash and slot, flags unknown holder concentration and exit capacity, never permits trading. Public Solana RPC disables getTokenLargestAccounts (see https://solana.com/developers/docs/rpc/http/gettokenlargestaccounts); do not repeatedly retry it or fabricate holder concentration. No risk score, no guarantee of sellability. Token-2022 extension review and provider-backed holder/exit simulation are still required. Local HTTP Host/Origin restricted to loopback; no authentication, do not forward the port publicly.


## 2.8 bounded historical research (initial increment)

From Radar select one mint in the Risk Inspector selector and choose a local
Ollama model. "Chạy 3 backtest AI" fetches up to 600 contiguous closed minute
candles using the existing public GeckoTerminal pattern. At least 180 are
required; conflicting timestamps, gaps in recent suffix, future/open candles,
and provider errors are rejected. No locally invented missing prices.

Each of three logical workers receives only a numeric summary of the first
60% (train), distinct seed, same allowlisted schema, no peer result. A single
model server processes requests serially. The configuration is frozen and
hashed before the validation 20% and final holdout 20% are evaluated. The
holdout is reported, not used to rank, choose or optimize. Each split starts
with $2,000 independently, one $40 position, fixed modeled fee/slippage,
network cost, liquidity proxy, 2.5% stop, 5% take, 12 minute hold. Signals use
closed candles, fills use the next candle's open on positive volume. No
forced exit at end. A "validation pass" requires positive net validation,
two closed round trips, no open position and <=2% max drawdown. This is a
small-sample hypothesis filter, not evidence of profitability.

Dataset/source hash, split bounds, proposal hash, all ledgers/equity series
saved under ~/.qbk-local/historical_reports/<run_id>/. No inference fallback
when Ollama missing or schema invalid. No forward paper or real order may
be placed: holder/exit checks remain unresolved. This is bounded LLM
research, not free-form external website browsing or strong OS isolation.
Current 2.4 demo and research engines remain untouched.

Actual CPU inference workflow pins official Ollama v0.40.21 Linux release
archive by SHA256 and records the downloaded Qwen3 0.6B tag digest, real
market source and real model outputs. It does not measure owner's GPU.
Local use: python qbk_local/ollama_smoke.py --out ./local-evidence --model qwen3:0.6b
Benchmark uses BONK as a known mature meme token, not a recommended trade.


## 2.9 initial replay and cost sensitivity

Every new historical run now reproduces all baseline outcomes, checks hashes,
split bounds, training summary, immutable proposal and cash/quantity ledger
reconciliation before showing cost scenarios. Old 2.8 result compatible:
    python qbk_local/replay_audit.py --report research.json --out stress-audit.json
or give the local historical_reports/<id> folder. CLI is read-only except
the new output file. No provider access or LLM calls. Unavailable model is
NOT_EVALUATED, never a fabricated result.

Baseline unchanged: fee .5%, adverse slip .2%, liquidity proxy $50k,
network .01 USD. Elevated: .75%, .5%, $25k, .02. Severe: 1%, 1%, $5k,
.05. Fee and slip per side; additional impact proxy remains. All scenarios
are declared sensitivity assumptions, not historical reserves. Cost changes
can change exits and trade counts; no monotonic PnL guarantee.
Replay reuses the same historical holdout, not a new independent test.
No strategy selection, no trading permission. Report hashes are consistency
checks, not proof of authenticity. Future protocol-specific reserve-aware
execution and exit/holder gates remain unfinished.

The recorded evidence CI replays exact previous 2.8 Ollama run 48305163696
while the artifact remains available (7 days); after expiry it must fail
rather than silently replace the data. Standard offline regression is
independent of artifact availability. The local report file can be kept
permanently and replayed without network.
See ROADMAP_3_0.md for phase gates.


## P1 / 2.6B — observed launch and migration coverage

The local read-only monitor now opens separate mentions subscriptions for
Pump.fun and LaunchLab on one public Solana WebSocket. Pump.fun CreateEvent
still uses the log decoder (failed ancestor frames discarded). Pump.fun
Migrate/MigrateV2 and LaunchLab initialize/migrate markers route to bounded
confirmed getTransaction (encoding=json, max version 1, resolved ALT keys).
Pump migration requires actual CompletePumpAmmMigrationEvent event CPI,
matching migrate instruction, canonical bonding curve and PumpSwap pool PDAs.
A successful no-op migration has no event and is not counted. LaunchLab
accepts top-level initialize variants and migrate_to_cpswap only, reading
named accounts from pinned IDL and validating canonical pool addresses.
Platform config identifies letsbonk.fun/StonkFun known presets. Curve type,
holder ownership, exits and meme classification remain unverified.

solders 0.29.0 pinned for Pubkey PDA and Signature validation; no signing
objects or wallet use. Existing SQLite launches retained; new typed events
dedup by signature/mint/class/pool, up to 5000 rows per table. Candidate
origin retained in DEX batch scans. Enrichment is limited to 32 queued
signatures, one request per two seconds, 90s queue age, Retry-After cooldown.
Errors, stale/dropped requests and no supported event are counted. HTTP
failures do not trigger infinite retry. Observed confirmed events are not
finalized or a completeness guarantee. LaunchLab CPI-only create/migration,
AMM v4 migration, complete historical backfill and finality reconciliation
remain unsupported. Public RPC may reject requests or disconnect.

SQLite keeps latest observed slot and gap records on reconnect, intentional
stop and restart. Gaps are explicitly UNRECOVERED; a resumed slot is not
proof all intervening events were seen. No claim of backfill or complete
coverage. Offline fixtures test seven actual Pump.fun migrations (including
truncated logs), six LaunchLab CPMM migrations, two LaunchLab creates, failed
and no-op rejection, loaded addresses, queue cap and gap persistence. Actual
live observations are reported separately; zero live migrations during the
smoke is a valid observation.


## P2 / 2.7B — finalized reserve evidence (initial)

Pool Inspector supports canonical PumpSwap and canonical Raydium CPMM, verifies
program owner, account discriminator, mint pairing, canonical address and
vault mint/authority. First discovers addresses, then uses one finalized
getMultipleAccounts with minContextSlot to re-read pool, both vaults and both
mints at one context slot. Checks decimals, initialized/frozen states, token
programs and CPMM fee counters. PumpSwap reports physical balances and
virtual quote separately; no claim of fee-net reserves. CPMM subtracts
protocol, fund and creator accrued counters. Ratio is quote units/base unit,
not USD or executable quote. Token-2022 extension, holder and exit checks
remain unresolved. Reports always block forward/trade. No signing.
Captured account fixtures and actual benchmark pool reads are separate.
