# Parallel development worker contract

Four independent GitHub-hosted Linux VMs, matrix max-parallel 4, same pinned
source revision, no shared artifacts or peer feedback during execution.
Each performs fixed task-specific offline tests. Risk additionally reads
two known historical benchmark pool addresses from public RPC (current
finalized data, not a trading recommendation). Each installs a verified
Ollama runtime and pulls Qwen3 0.6B, then makes its own actual inference call
using a small numbered source excerpt from its assigned module.

Workers: radar (P1), risk (P2), research (P3/P4), UI/HTTP (P5). They produce
independent tests.json, logs, model manifest, source hash, timestamp and
ai-review.json. Source-quote validation is NOT proof of correctness. A
small model's output may be wrong or rejected. It is advisory and never
executed, merged, or granted tools. Code implementation remains under
review by the supervising assistant/Codex. These are separate real local
LLM review processes on CPU, NOT native Codex/ChatGPT autonomous subagents.
No credentials, no .env, no wallet, no paid AI APIs. GitHub public runner
availability and usage policies apply. Do not switch to paid resources.

Launch again from the workflow or execute a task locally:
    python qbk_local/parallel_workstreams.py --task radar --phase tests --out ./worker-radar
    python qbk_local/parallel_workstreams.py --task radar --phase review --out ./worker-radar

Local model review requires Ollama and the installed qwen3:0.6b model.
For 4GB VRAM serialize local model requests, do not load four model copies.
No claims of GTX 1050 Ti performance from CPU runner results.
