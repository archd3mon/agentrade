# Project Progress Log

## 2026-12-25 — Phase 0 Completed
- Inspected upstream `TauricResearch/TradingAgents` (`v0.7.1` vs `v1.0.4`). Confirmed `v1.0.0+` rewrote the repository in TypeScript/Ink and removed LangGraph/backtesting/pytest; pinned `v0.7.1` (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`).
- Verified SEBI 30-day lag circular (`HO/47/17/12(11)2025-MRD-POD3/I/11107/2026`), NSE/BSE/Yahoo Terms of Use, GDELT DOC 2.0, RBI DBIE/RSS, free LLM quotas, and Cloudflare/GitHub Pages tiers.
- Authored Phase 0 specs: `PROBLEM.md`, `RESEARCH.md`, `ARCHITECTURE.md`, `DATA.md`, `EVAL.md`, `PLAN.md`, `RISKS.md`.
- User confirmed: `v0.7.1` pin, 20-trading-day primary horizon, hybrid scope (10-stock fixed universe + single-stock local live view), private-until-complete workflow, `origin = https://github.com/archd3mon/agentrade`, Google AI Studio key, and F&O deferred to Phase 7+.

## 2026-12-25 — Phase 1 Completed
- Initialized `Tauric-India` from `upstream` tag `v0.7.1` with `origin = https://github.com/archd3mon/agentrade.git` and `upstream = https://github.com/TauricResearch/TradingAgents.git`.
- Created Python 3.11.17 virtual environment (`.venv`) and installed editable package with `[dev]` extras.
- Verified upstream baseline checks:
  - `ruff check .` passed (`All checks passed!`).
  - `pytest` passed: `1407 passed, 6 skipped, 1 deselected in 57.99s` (skips are POSIX-only tests on Windows and optional `bedrock` extra).
- Added `.gitignore` guards for private data/inbox/cache/DBs and `docs/UPSTREAM_DIFF.md`; pushed baseline commits `726773a` and `e751948` to `origin/main`.
- Added `RateLimitCallbackHandler` in `scripts/measure_baseline_run.py` (`3 passed in 4.60s`) to pace free-tier RPM without modifying core `tradingagents/`.
- **Live Unchanged `v0.7.1` Baseline Run (`RELIANCE.NS`, `2026-12-18`):**
  - `gemini-3.8-flash` hit Google AI Studio free-tier cap (**5 RPM / 20 RPD**) mid-run in News Analyst.
  - Completed end-to-end on **`gemini-3.5-flash-lite`** (`7.0s` pacing, `temperature=0.0` ignored with SDK warning):
    - **Rating:** `Hold`
    - **LLM calls:** `25` | **Tokens:** `153,243` in + `9,080` out = `162,323` total | **Wall time:** `175.06s`
    - **Observed Failures / Gaps:**
      1. `Fundamentals Analyst`: Yahoo statements & profile withheld (`withheld` sentinel) -> zero numeric financials; fell back to generic pre-trained knowledge.
      2. `Sentiment Analyst`: StockTwits returned `HTTP 404` and Reddit RSS (`r/wallstreetbets+stocks+investing`) returned `HTTP 404` for `RELIANCE.NS`; fell back solely to Yahoo news headlines.
      3. `News Analyst`: `FRED_API_KEY` unset -> `macro_data` unavailable twice; no Indian RBI macro series.
      4. Units/currency: technical prices lacked explicit `INR` tag; settlement figure quoted as `$1.8B (INR 163.71B)` rather than `₹ Cr`.
- Next: Phase 2 — build point-in-time India data layer (`universe`, `calendar`, `costs`, XBRL financial/shareholding parser, RBI macro, GDELT news, social coverage audit) with strict leakage tests.
