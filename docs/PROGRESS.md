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

## 2026-12-25 — Phase 2 Completed (branch `feat/phase2-india-data`)
- Researched and verified multi-source India specs: BSE `in-bse-fin` (Ind-AS vs. Banking `InterestEarned`) & `in-bse-shp` tags, NSE 2025/2026 holiday circulars (`NSE/CMTR/65587`, `NSE/CMTR/71775`), all 10 BSE scrip codes, and 2025–2026 RBI MPC repo rate timeline + MoSPI CPI release lag.
- Built `data/reference/universe.json`, `data/reference/nse_holidays.csv`, and `tradingagents/india/`:
  - `universe.py` (10-stock fixed universe + arbitrary `.NS`/`.BO` single-stock fallback)
  - `calendar.py` (`Asia/Kolkata` 15:30 IST cutoff & NSE holidays)
  - `costs.py` (`IndiaDeliveryCostModel`: ~23.8 bps round-trip statutory charges + 20.8% STCG)
  - `xbrl_parser.py` & `store.py` + `scripts/ingest_india_inbox.py` (Ind-AS & Banking XML parsing, Lakhs/Crores unit scaling, Reg. 31 shareholding/pledging, restatement versioning, SQLite PIT index)
  - `fundamentals.py`, `macro.py`, `news_gdelt.py` wired into `router.py` & `default_config.py` (`build_india_config()`).
- Ran live 10-stock social/GDELT audit (`scripts/audit_social_coverage.py`):
  - StockTwits: `0/10` `.NS` (`404`), `2/10` bare ticker false-positive collisions (`TCS`, `ITC`).
  - Indian Reddit RSS (`r/IndianStreetBets+IndiaInvestments+IndianStockMarket`): `0/10` (`404` / `429`).
  - Disabled `"social"` analyst by default for India (`("market", "news", "fundamentals")`).
  - GDELT DOC 2.0 hit shared-IP `429` throttling; added 6s post-response pacing, empty-body handling, and explicit error propagation to `yfinance` fallback.
- Added NSE Corporate Filings CSV auto-matching to `scripts/ingest_india_inbox.py` (`test_nse_cf_csv_ingest_and_xml_automatch`), verified against the 2 uploaded NSE CF CSVs in `data/inbox/` (`shareholding: 4`, `matched_fr_csv_rows: 103`).
- Validated `xbrl_parser.py` on **real** exchange XMLs uploaded to `data/inbox/`:
  - `SHP_1742991_21102026042504_WEB.xml` (Reliance): fixed `unitRef="pure"` fraction-to-% scaling (`50.44%` promoter, `49.56%` public, `16.67%` FII, `21.72%` DII, `0.0%` pledged) and `WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged`.
  - `BANKING_117525_1359016_23012025122721.xml` (HDFC Bank Q3 FY25): added exact banking PBT (`₹23,972.87 Cr`), PAT after minority interest (`₹17,656.61 Cr`), EPS (`23.11`), and `PercentageOfGrossNpa` tags (`7 passed in 7.05s`).
- Next: Phase 3 — India-aware analyst/manager/risk prompts (`india_prompts=True`) and live single-stock verification.

## 2026-12-25 — Phase 3 Completed (branch `feat/phase3-india-prompts`)
- Added config-gated `get_india_domain_instruction(role)` in `tradingagents/agents/context.py` (`₹ crore`, April–March FY, Consolidated/Standalone & Audited/Unaudited checks, promoter pledging/corporate actions, RBI macro series, NSE 15:30 IST & delivery cost/STCG tax checks), wired into all analysts, researchers/managers, trader, and risk debaters while leaving `india_prompts=False` identical to upstream.
- Wired `INDIA_TOOLS` (`get_shareholding_pattern`, `get_corporate_actions`) in `fundamentals_analyst.py` & `graph/setup.py` when `india_prompts=True`, and added offline `universe.json` historical identity resolution in `trading_graph.py` & `context.py`.
- Added prompt integrity & India graph unit tests in `tests/test_india_prompts.py` (`32 passed in 9.73s` alongside `test_prompt_integrity.py` & `test_graph_end_to_end.py`).
- **Live Phase 3 Verification (`HDFCBANK.NS`, `2025-02-03`, `gemini-3.5-flash-lite`):**
  - Rating: `Overweight` | LLM calls: `26` | Tokens: `193,649` in + `9,590` out = `203,239` total | Wall time: `179.95s`.
  - Verified Fundamentals Analyst cited exact ingested Q3 FY25 Banking XBRL figures (`₹85,040.17 Cr` Interest Earned, `₹112,193.94 Cr` Total Income, `₹23,972.87 Cr` PBT, `₹17,656.61 Cr` Net Profit, `₹23.11` Basic EPS) and honestly flagged withheld Balance Sheet / Cash Flow and `NO_DATA_AVAILABLE` Shareholding.
  - Caught & fixed a real banking XBRL quirk: consolidated banking filings report `0.00%` for Gross/Net NPA (which caused the LLM to praise "0.00% NPA"); `fundamentals.py` now renders `0.0%` consolidated NPA as `N/A in consolidated banking XBRL (check standalone filing)`.
- Next: Phase 4 — Evaluation harness (`tradingagents/eval/`), baselines, ablations, Indian cost/tax metrics, CIs, and SHA-256 forward paper-trading log.
