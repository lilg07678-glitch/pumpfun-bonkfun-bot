# QBK Paper Terminal

Historical replay only; no wallet, RPC, AI engine or live execution.
Run in Codespaces from repository root:

    git pull --ff-only origin qbk/offline-test
    python3 qbk/test_qbk_paper.py
    python3 qbk/dashboard.py --port 8000

Open the forwarded PRIVATE port 8000 under the Codespaces Ports tab. Click
CHẠY PAPER REPLAY. Pause, single-step, speed and optional sound are supported.
Each run starts with its configured virtual capital, not the previous run's
balance. Download JSON after a run for the exact Decimal engine results.
Ctrl+C stops the server. Do not expose this development server publicly.

CLI alternative:

    python3 qbk/qbk_paper.py --capital 2000 --report /tmp/qbk-paper-report.json

Defaults: USD 2,000 simulated capital, USD 20 order, 150 USD/SOL fixed
scenario, 1% assumed protocol fee, 0.5% adverse execution, USD 0.01 network
fee per side. No more than 5% of initial capital per order. Single position.
Exit signals fill at the next recorded observation. Historical signature
references are not transactions submitted by QBK. One token and 22
observations are not evidence of profitability. The model ignores real
liquidity, failed fills, rent, taxes, latency and competing trades.

Browser E2E workflow uses Playwright and screenshots; check GitHub Actions.


## UX 2.0

Basic mode opens by default. Pro reveals fee, price chart and per-tick details.
Use the one-click 2,000 USD historical demo or the budget examples. Stop replay
freezes the current simulated position without creating a sell; reset starts
a new scenario. Scenario summaries (up to 20) persist in local browser storage.
The help center and status descriptions do not use an AI model.

Read-only wallet discovery uses the Wallet Standard window registration
protocol (https://github.com/wallet-standard/wallet-standard). Only wallets
advertising a Solana chain and standard:connect appear. The application asks
to connect only after user click, receives public account addresses and
never invokes signing features. An optional public address viewer does not
verify ownership. Addresses are kept in browser memory only. No on-chain
balance queries, WalletConnect QR, custom hardware adapters, live execution,
or unattended authorization are implemented. Individual real wallets and
hardware require separate testing. Do not enter secrets.


## Performance 2.1

Click FPS in the header to open the device's measured performance monitor.
Canvas layers paint axes/history on data changes, with a requestAnimationFrame
tail overlay only while a segment moves. Min/max bucket decimation keeps
spikes and dips for larger series, without modifying Python data. DPR capped at
2. Hidden charts are not painted. Effects use transform/opacity; reduced-motion
preference and manual toggle disable motion. No Web Worker or WebGL is required
for this measured workload.

The monitor samples rAF callback intervals over ~2 seconds, reports mean FPS,
p95 interval and percentage of intervals >25 ms (a late-gap proxy, not measured
GPU dropped frames). JS drawing p95 excludes browser paint. Hidden tabs stop
sampling. The 60 FPS target is >=58 measured FPS, p95 <=20 ms, <=1% late gaps.
No guarantee of physical screen FPS across devices.

CI runs actual replay and a separate 2-chart synthetic 10k+ visible-point stress with animated tails at
~20 updates/s for 6 seconds each. See performance.json in the workflow artifact.
Synthetic stress is not market data. The CI regression floor is 55 FPS,
p95 <=25 ms, late gaps <=5%; the stricter target is separately reported.
