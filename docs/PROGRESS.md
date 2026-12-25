# Project Progress Log

## 2026-12-25 — Phase 0 Completed
- Inspected upstream `TauricResearch/TradingAgents` (`v0.7.1` vs `v1.0.4`). Confirmed `v1.0.0+` rewrote the repository in TypeScript/Ink and removed LangGraph/backtesting/pytest; pinned `v0.7.1` (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`).
- Verified SEBI 30-day lag circular (`HO/47/17/12(11)2025-MRD-POD3/I/11107/2026`), NSE/BSE/Yahoo Terms of Use, GDELT DOC 2.0, RBI DBIE/RSS, free LLM quotas, and Cloudflare/GitHub Pages tiers.
- Authored Phase 0 specs: `PROBLEM.md`, `RESEARCH.md`, `ARCHITECTURE.md`, `DATA.md`, `EVAL.md`, `PLAN.md`, `RISKS.md`.
- User confirmed: `v0.7.1` pin, 20-trading-day primary horizon, hybrid scope (10-stock fixed universe + single-stock local live view), private-until-complete workflow, `origin = https://github.com/archd3mon/agentrade`, Google AI Studio key, and F&O deferred to Phase 7+.

## 2026-12-25 — Phase 1 In Progress
- Initialized `Tauric-India` from `upstream` tag `v0.7.1` with `origin = https://github.com/archd3mon/agentrade.git` and `upstream = https://github.com/TauricResearch/TradingAgents.git`.
- Created Python 3.11.17 virtual environment (`.venv`) and installed editable package with `[dev]` extras.
- Verified upstream baseline checks:
  - `ruff check .` passed (`All checks passed!`).
  - `pytest` passed: `1407 passed, 6 skipped, 1 deselected in 57.99s` (skips are POSIX-only tests on Windows and optional `bedrock` extra).
- Added `.gitignore` guards for private data/inbox/cache/DBs and `docs/UPSTREAM_DIFF.md`; pushed baseline commit `726773a` to `origin/main`.
- Added `scripts/measure_baseline_run.py` and `tests/test_measure_baseline.py` to measure LLM calls, token usage, latency, and data-gap sentinels on an unchanged `v0.7.1` run.
- Next: populate `GOOGLE_API_KEY` in local `.env` (git-ignored) and execute the live `RELIANCE.NS` baseline run.
