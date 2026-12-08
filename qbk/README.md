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
