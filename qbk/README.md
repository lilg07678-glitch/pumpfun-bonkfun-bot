# QBK Paper Terminal

Offline replay only; no wallets, RPC or signed transactions. Defaults are
USD 2,000 simulated capital, USD 20 hypothetical order, fixed scenario
150 USD/SOL, 1% assumed protocol fee and 0.5% adverse execution per side,
plus USD 0.01 network fee per side. These are engineering test inputs.

In the repository root in Codespaces:

    git pull --ff-only origin qbk/offline-test
    python3 qbk/test_qbk_paper.py
    python3 qbk/qbk_paper.py --capital 2000 --report /tmp/qbk-paper-report.json

No additional dependencies. See --help to vary assumptions. Order capped at
5% of starting capital, at most one position, exit signal filled at next
recorded observation. Unsold positions are marked at estimated liquidation,
not realized as trades. The reference signatures are from the recorded
upstream fixture, not executed QBK transactions. One historical coin and
22 observations cannot establish a profitable trading strategy.

Terminal report and JSON ledger/equity history only. No realtime feed, AI
engine, live execution, wallet integration or claim of production readiness.
