# QBK Meme Coin Terminal 3.0 — implementation plan

Baseline: qbk/offline-test 218749c (2.4) and qbk/local-ai-3 64f64ce (2.8).
Keep local Codex changes separate. No live wallet, no keys, no .env access,
no paid provider without explicit approval. Default paper research only.

## P0 / 2.9A — audit and cost stress
- Parameterize historical costs without altering 2.8 baseline.
- Reproduce recorded dataset/proposals/ledgers, test tampering, reconcile cash.
- Show BASELINE/ELEVATED/SEVERE with declared assumptions.
- Gate: all old unit tests and new offline tests pass; exact recorded 2.8
  results reproduced; missing model remains NOT_EVALUATED. Do not use the
  already viewed holdout as a fresh validation result.

## P1 / 2.6B — coverage and data quality
- Map supported program IDs and IDL versions; decode confirmed create and
  migration, retain signature/slot/commitment, separate finalized status.
- Use existing upstream Pump.fun and LaunchLab parser fixtures. Verify each
  protocol independently. No full mainnet historical completeness claim.
- Add bounded backfill/checkpoint, dedup and reconnect gaps; keep known-token
  controls and candidate origin. Respect provider Retry-After and request budgets.
- Record local series with actual receipt time and source hash, no fill-in of
  missing venue timestamps. Gate: replay existing fixtures, public source
  smoke and rate-limit/duplicate/disconnect tests.

## P2 / 2.7B — risk evidence
- Read initialized mint and token extensions, decode actual pool/vault
  accounts, validate ownership, decimals and token program per protocol.
- For holder concentration, distinguish token accounts from wallet owners
  and program/LP accounts; if provider disallows method or coverage incomplete,
  return UNKNOWN. No numeric score or assumption of decentralization.
- Validate transfer restrictions and sell quote/simulation; distinguish
  reserve proxy from executable quote. No real signing.
- Gate: unsupported or unknown holder/exit data fails closed. Reconcile
  reserve and fee calculations on archived fixtures, including Token-2022.

## P3 / 2.8B — research quality and isolation
- Benchmark 4 local models with fixed prompts, strict JSON, token/s,
  VRAM, CPU/RAM and UI impact; choose one by measured hardware evidence.
- Add bounded web research: approved domains, no credentials, time/size
  limits, strip active content, treat external text as untrusted, no code
  execution; save citations, source timestamps/hashes and failures.
- Separate worker processes and per-agent storage; shared public market
  feed and serialized Ollama server only, no peer result or conversation.
- Freeze one hypothesis and data manifest before validation; register
  experiment/time bounds, prevent overlap of future holdouts and record
  all attempts; cash baseline and deterministic non-LLM control.
- Gate: no peer files in worker, no prompt-injection execution, invalid
  output rejected, no hidden holdout reuse or cherry-picked winners.

## P4 / 2.9B — protocol-aware paper execution
- Start with one supported pool family and exact reserve/fee formulas,
  including token decimals and transfer-fee rules; extend only after tests.
- Keep $2,000 independent ledgers and no forced fills. Quote stale/missing,
  insufficient reserves, unsupported extensions or missing exit evidence
  must block entry; mark unliquidatable positions explicitly.
- Add measured latency/reject/drop and slippage model, compare simulated
  results with independent read-only quotes or archived on-chain swaps.
- Gate: deterministic replay, zero ledger discrepancies, no future leakage,
  no hidden assumption of executed trade; no live wallet.

## P5 / 3.0 — unified local terminal
- One dashboard: Radar, Risk, AI Research, historical backtest, Paper Lab,
  portfolio, audit export, System Monitor and Stop; retain scheduled demo
  as clearly separate mode.
- Use event-driven updates and bounded canvas history, mobile/reduced motion,
  animation only from actual event. Never show synthetic as market data.
- Real Chromium 5min 60fps capture with Vietnamese annotations. Separate
  browser rAF, encoded 60fps and hardware-specific tests.
- Gate: existing 74 offline regression suite, unit, browser/mobile,
  fail-closed and three-agent isolation tests; no real funds.

## P6 / 3.1–3.2 — local deployment and endurance
- Windows Python/Ollama setup, GPU check, localhost-only, dependency lock,
  automatic logs; no auto-download of unreviewed scripts, no cloud fallback.
- Run 1h resource, 24h data outage/restart, 7d and 30d paper tests with
  preregistered frozen strategies and unseen windows. Stop and inspect
  stale/unknown marks; no fake recovered trades. Longer tests are actual
  scheduled experiments only after host/user authorization.
- Package exact commit, manifest, Windows installer, test evidence and
  Codex handoff. Windows/GTX 1050 Ti acceptance needs local access or
  owner-run benchmark, not a cloud CPU claim.

## Release rules
Targets, not achieved measurements: p95 internal event processing <10ms,
UI around 60fps (p95 rAF gap <=20ms), 1000 synthetic events/sec,
zero ledger discrepancy and no peer strategy exchange. Report actual
hardware/data/limitations. A zero-trade or negative-PnL result is valid;
profitability is not a software acceptance requirement. Free software/API
tiers are not guaranteed availability; electricity, Internet and any real
blockchain fees are not zero. Keep live funds disabled.


### P1 increment (2.6B)
Implemented canonical Pump.fun migration event-CPI and LaunchLab top-level
instruction decoders, dual confirmed program subscriptions, bounded
getTransaction enrichment, typed SQLite dedup, durable unrecovered gaps
and UI indicators. This does not close P1: inner-only LaunchLab instructions,
full backfill, finality reconciliation and long-duration load tests remain.

### P2 initial reserve evidence
Read-only finalized pool/vault/mint batch and canonical checks, captured PumpSwap/CPMM fixtures; no execution permission, no holder coverage or executable exit quote yet.
