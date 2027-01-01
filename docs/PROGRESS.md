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

## 2026-12-27 — Phase 4 Harness & Zero-LLM Baselines Completed (branch `feat/phase4-evaluation`)
- Built `tradingagents/eval/`:
  - `metrics.py`: `classify_cutoff` (`PRE_CUTOFF` / `POST_CUTOFF` / `FORWARD`), `evaluate_cells` (Indian delivery costs + `20.8%` STCG on realized gains only, per-rating hit rates, turnover, `compute_max_drawdown`, 10,000-draw `date_clustered_bootstrap_ci`), and `compute_run_variance`.
  - `baselines.py`: NSE holiday-aware monthly grid (`DEV`: `2026-01-01, 2026-02-02, 2026-03-02, 2026-04-01` = 40 cells; `HELD_OUT`: `2026-05-04, 2026-06-01, 2026-07-01, 2026-08-03, 2026-09-01, 2026-10-01` = 60 cells), `Nifty 50 Buy & Hold`, `Stock Buy & Hold`, strict-PIT `Momentum Rule` (`20d > 60d & Close > 50SMA`), seeded 1,000-draw `Random Null`, and `run_single_prompt_llm_baseline`.
  - `cache.py`: Thread-safe SQLite `DiskLLMCache` + `CachedChatModel` (`invoke`, `bind_tools`, `with_structured_output`) + `cached_tier_clients` wrapper for zero-upstream-diff replay across ablation runs.
  - `forward_log.py`: `commit_forward_call` (git-ignored private JSON + public `data/forward_commitments.jsonl` SHA-256 digest), `verify_commitment`, and `filter_publishable_calls` enforcing the strict `>= 45`-day release floor.
- Added CLI runner `scripts/run_eval_grid.py` and unit suite `tests/test_eval_harness.py` (`9` tests + `test_layering.py` verified passing).
- **Executed Real 2026 Price Baselines (`holding_days=20`, `--baselines-only`, zero LLM calls):**
  - **Dev Split (40/40 settled, 0 skipped):**
    - Nifty 50 B&H: mean net return `-2.48%`, max drawdown `-14.93%`
    - Stock B&H (EW): mean net return `-2.62%`, alpha vs bench `-0.14%` (95% CI `[-1.11%, +0.81%]`), max DD `-15.96%`
    - Momentum Rule (3 `Buy`, 37 `Hold`, turnover `7.5%`): mean net alpha vs bench `-0.15%`, `Buy` hit rate `66.67%`
    - Random Uniform Null (1,000 draws): mean net alpha `-0.40%` (std `0.08%`, 5th–95th `[-0.53%, -0.27%]`)
  - **Held-Out Split (60/60 settled, 0 skipped):**
    - Nifty 50 B&H: mean net return `-0.46%`, max drawdown `-8.37%`
    - Stock B&H (EW): mean net return `-0.72%`, alpha vs bench `-0.27%` (95% CI `[-1.41%, +0.91%]`), max DD `-10.38%`
    - Momentum Rule (12 `Buy`, 48 `Hold`, turnover `20.0%`): mean net alpha vs bench `-0.34%`, `Buy` hit rate `41.67%`
    - Random Uniform Null (1,000 draws): mean net alpha `-0.56%` (std `0.08%`, 5th–95th `[-0.69%, -0.44%]`)
- Next: Continue Phase 4 batched Held-Out runs + forward log, then Phase 5 static site.

## 2026-12-28 — Cleanup, Full Inbox Ingestion, Dev `single_prompt` (40/40) & `Arm C` Smoke (10/10)
- **Full 10-Stock Filing Ingestion:** Added NSE Integrated Filing CSV support (`CF-Integrated-Filing-*`) in `ingest_india_inbox.py` & `inbox_status.py` (`7745fd1`), fixed `build_india_config()` PIT DB path & `N/A` formatting (`26a063e`), isolated eval memory logs (`c7bb5b5`), and allowed `&` in `safe_ticker_component()` for `M&M.NS` (`049a251`). Ingested **50/50** consolidated financial quarters (`2025-09-30`..`2026-09-30`) + **10** FY26 audited annuals (`62` periods total) + `417` SHP rows into `data/cache/india_pit.sqlite`.
- **Repo & Docs Audit Cleanup:** Removed stale `smoke_sp_*` artifacts, empty eval artifact dir, duplicate `CF-FR-equities-HDFCBANK-25-Dec-2026.csv`, and 4 merged local feature branches; updated `EVAL.md`, `PLAN.md`, `DATA.md`, `ARCHITECTURE.md` to reflect completed Phases 0–3 and frozen dates/cutoff (`gemini-3.5-flash-lite`, `2026-03-31`).
- **Completed Dev `single_prompt` Baseline (`dev_sp_v1`, `40/40` cells, `gemini-3.5-flash-lite`, `40` LLM calls):**
  - Cutoff split: `10 POST_CUTOFF` (`2026-04-01`), `30 PRE_CUTOFF`.
  - Ratings: `Hold: 19`, `Overweight: 10`, `Underweight: 10`, `Buy: 1` (`turnover: 27.5%`).
  - Mean net return `-2.74%` vs Nifty 50 `-2.48%` (`-0.26%` net alpha vs Nifty, 95% CI `[-1.28%, +0.68%]`; `-0.12%` vs Stock B&H); max drawdown `-16.26%`.
  - By rating: `Underweight` hit rate `60.0%` (`-1.29%` gross alpha), `Overweight` `40.0%` (`+0.09%`), `Buy` (`n=1`) `0.0%`, `Hold` (`n=19`) `+0.56%`; Empirical Random Null `p = 0.2438`.
- **Completed Dev `Arm C` Smoke (`dev_c_v1`, `2026-04-01`, `10/10` cells, all `POST_CUTOFF`, `238` LLM calls, `1,349,464` in / `99,497` out tokens, `24m45s`):**
  - Ratings: `Overweight: 6`, `Hold: 4` (`turnover: 60.0%`).
  - Mean net return `+5.66%` vs Nifty 50 `+5.81%` (`-0.15%` net alpha vs Nifty; `-0.73%` vs Stock B&H); `Overweight` hit rate `50.0%` (`-1.07%` gross alpha), `Hold` `+3.04%` gross alpha; Empirical Random Null `p = 0.2577`.
- **Completed Held-Out `single_prompt` Baseline (`heldout_sp_v1`, `60/60` cells, all `POST_CUTOFF`, `gemini-3.5-flash-lite`, `60` LLM calls, `38m19s`):**
  - Ratings: `Hold: 31`, `Overweight: 17`, `Buy: 8`, `Underweight: 4` (`turnover: 41.67%`).
  - Mean net return `-0.95%` vs Nifty 50 `-0.46%` (`-0.49%` net alpha vs Nifty, 95% CI `[-1.57%, +0.54%]`; `-0.22%` vs Stock B&H); max drawdown `-11.24%`.
  - By rating: `Buy` hit rate `37.5%` (`-1.91%` gross alpha), `Overweight` `58.82%` (`-0.04%`), `Underweight` `50.0%` (`+2.00%`), `Hold` (`n=31`) `-0.26%`; Empirical Random Null `p = 0.1379`.
- **Built & Exported Phase 5 Static Website (`site/`, `export_site.py`, `scripts/export_site.py`):** Verified `110` published analyses exported into `site/data/` (`>= 45`-day lag, price targets scrubbed, winners + losers preserved) and rewrote `README.md`.
- Next: Batch Held-Out multi-agent ablations (`Arms A, B, C × 60` + `10 × 3` repeatability) across daily `500 RPD` free-tier windows on `gemini-3.5-flash-lite` (`--model-cutoff 2026-03-31`) and start post-15:30 IST `FORWARD` SHA-256 commitments.

## 2026-12-30 — Forward Commitments Completed (`10/10`) & Held-Out `Arm C` Started
- **Completed & Verified First Live `FORWARD` Batch (`fwd_20261228`, `10/10` stocks, `Arm C`, `gemini-3.5-flash-lite`):**
  - Added transient HTTP disconnect & `503 UNAVAILABLE` retry logic inside `CachedChatModel.invoke` (`b744d49`, `9377a72`).
  - Verified `10/10` SHA-256 commitments (`data/forward_commitments.jsonl`) against private dossiers in `data/forward_private/` (git-ignored).
  - Re-exported `site/data/`: `110` published analyses (`>=45d`), `10` forward commitments withheld (`withheld_under_45d: 10`, `n_forward_released: 0` until >= 45 days elapse).
- **Started Held-Out `Arm C` Grid (`heldout_c_v1`, `15/60` completed so far, all `POST_CUTOFF`, `426` LLM calls):**
  - Completed all `10` stocks on `2026-05-04` plus first `5` stocks (`RELIANCE.NS`..`BHARTIARTL.NS`) on `2026-06-01` before hitting `gemini-3.5-flash-lite`'s `500 RPD` daily free-tier ceiling on `ITC.NS` (`2026-06-01`). Partial `ITC.NS` calls are preserved in `data/cache/llm_eval_cache.sqlite`.
  - Re-exported `site/data/` (`scripts.export_site`): `125` published `>=45d` analyses (`withheld_under_45d: 10`).
- Next: Resume `heldout_c_v1 --max-cells 16` after midnight PT quota reset, then run `Arm B`, `Arm A`, and `3x` repeatability.

## 2026-12-30 (Afternoon) — Cash/Avoid Scoring Fix & Swiss Editorial UI Redesign
- **Scoring Fix (`tradingagents/eval/metrics.py`, `baselines.py`, `export_site.py`, `docs/EVAL.md`):**
  - Separated passive benchmarks (`CellOutcome.always_invested=True` for `Nifty 50 B&H` and `Stock B&H`) from active strategy ratings in `compute_cell_net_return()`, fixing a bug where `Hold`, `Underweight`, `Sell`, and Momentum's `Hold` branch received 100% stock return instead of `0.00%` cash.
  - Added regression tests in `tests/test_eval_harness.py` and `tests/test_export_site.py` (`13 passed`), re-scored all saved `results/eval/*.json` runs from stored ratings (zero LLM calls), re-exported `site/data/`, and documented before/after numbers in `docs/EVAL.md` §8 and on `#fine-print`.
  - Verified `BAJFINANCE.NS` `2026-10-01` `0.00%` gross return from real Yahoo closes (`₹970.00` on `2026-10-05` to `₹970.00` on `2026-11-03`).
- **Static Site Swiss Editorial Redesign (`site/index.html`, `site/styles.css`, `site/app.js`, `site/DESIGN.md`):**
  - Replaced card walls with alternating `#ffffff` / `#f4f4f7` full-width bands (`1040px` 12-col grid, `48/56`–`32/40`–`17/28`–`13` Inter type scale at weights `400`/`600`, thin `#e4e4ea` rules, `#4f5fe0` actions only).
  - Converted Past calls to a desktop ~`56px` keyboard-accessible table and mobile 2-line rows behind a `"Filter"` toggle, removed `Net α` in favor of plain directional verdicts (`Right call` / `Missed` / `Not graded`), and verified `1440px` and `375px` renders across all 5 views + popup modal.
- Next: Resume remaining `heldout_c_v1` (`45` cells left), `Arm B`, `Arm A`, and `3x` repeatability runs across daily free-tier windows, then re-export `site/data/` and deploy.

## 2026-12-30 (Evening) — Held-Out `Arm C` Resumed (`31/60` Complete)
- **Resumed `heldout_c_v1` (`--max-cells 16`, `52m15s`, `gemini-3.5-flash-lite`, `POST_CUTOFF`):**
  - Completed `2026-06-01` (`ITC.NS`..`BAJFINANCE.NS`), all `10` cells of `2026-07-01`, and `2026-08-03 RELIANCE.NS` — advancing Held-Out `Arm C` from `15/60` to **`31/60`** settled cells (`407` cache misses, `12` cache hits).
  - Interim `31/60` metrics (`heldout_c_v1_C_held_out_r0_summary.json`): ratings `Overweight: 15`, `Hold: 14`, `Underweight: 2` (`turnover: 48.39%`), mean net return `-0.09%`, net alpha vs Nifty `-0.09%` (95% CI `[-1.22%, +2.53%]`), max drawdown `-2.04%`, empirical random null `p = 0.3626`.
  - Attempted cells `32–33` (`task-1450`), hitting `500 RPD` (`429 RESOURCE_EXHAUSTED`, retry in `20h 03m` = next midnight PST reset) during `2026-08-03 TCS.NS`; partial calls are cached in `data/cache/llm_eval_cache.sqlite`.
  - Re-exported `site/data/` (`scripts.export_site`): **`141`** published `>=45d` analyses (`withheld_under_45d: 10`), `13/13` eval & site tests passing.
- Next: After the PST daily reset (`08:00 UTC` / `13:30 IST`), resume the remaining **`29` cells** of `heldout_c_v1` across two daily `500 RPD` windows (`--max-cells 16` + `--max-cells 13`).

## 2026-12-31 — Held-Out `Arm C` Reaches `50/60` (May–Sep 2026 Complete)
- **Completed Cells `32–50` of `heldout_c_v1` (`POST_CUTOFF`, `gemini-3.5-flash-lite`):**
  - Finished all `10` cells of `2026-08-03` and all `10` cells of `2026-09-01` across today's free-tier quota window (`task-1499` hit a brief DNS `ConnectError` after cell `40`, then `task-1538` and `task-1543` cleanly finished cells `41–50`).
  - Interim `50/60` metrics (`heldout_c_v1_C_held_out_r0_summary.json`): ratings `Overweight: 27` (hit rate `44.44%`), `Hold: 20`, `Underweight: 3` (hit rate `0.0%`), `turnover: 54.0%`, mean net return `-1.47%` (`-0.014734`), net alpha vs Nifty `+0.19%` (`+0.001892`, 95% CI `[-0.89%, +0.99%]`), max drawdown `-7.27%`, empirical random null `p = 0.5465`.
  - Re-exported `site/data/` (`scripts.export_site`): **`160`** published `>=45d` analyses (`withheld_under_45d: 10`), immediately live on `http://localhost:8081/`.
- Next: Run the final **`10` cells** (`2026-10-01`) after tomorrow's `13:30 IST` PST quota reset to hit **`60/60`** Held-Out `Arm C`, then re-export `site/data/`.

## 2027-01-01 — Held-Out `Arm C` Complete (`60/60` Settled, All `POST_CUTOFF`)
- **Completed Final `10` Cells (`2026-10-01`, `task-1562`, `29m20s`, `248` cache misses):**
  - Finished all **`60/60`** cells of `heldout_c_v1` (`May–Oct 2026`, `gemini-3.5-flash-lite`, `100% POST_CUTOFF`).
  - Final `60/60` metrics (`heldout_c_v1_C_held_out_r0_summary.json`):
    - Ratings: `Overweight: 31` (`41.94%` hit rate), `Hold: 25` (cash, ungraded), `Underweight: 4` (`25.0%` hit rate), `turnover: 51.67%`.
    - Mean net return: **`-0.97%`** (`-0.009704`) | Net α vs Nifty 50: **`-0.51%`** (`-0.005123`, `95% CI: [-2.13%, +0.79%]`) | Net α vs Stock B&H: `-0.25%` (`-0.002469`) | Max drawdown: `-7.27%`.
    - Empirical random null (`1,000` draws): mean net α `-0.32%`, **`p = 0.6603`** — multi-agent debate showed no statistically reliable edge over either single-prompt (`-0.50%`, `p = 0.7752`) or Nifty 50 B&H (`-0.46%`).
- **Site Re-Export & UI Update:**
  - Re-exported `site/data/` (`scripts.export_site --as-of-date 2027-01-01`): **`170`** published `>=45d` analyses (`withheld_under_45d: 10`).
  - Updated `site/app.js` Home (`01`/`02`/`03`) and Scorecard to include completed `60/60` `Arm C` alongside `Single-prompt AI` (`60/60`) and the 3 baselines.
- Next: Optional remaining Phase 4 grid items (`Arm B`, `Arm A`, `3x` repeatability) OR Phase 6 public static deployment (Cloudflare Pages / GitHub Pages, awaiting user approval).
