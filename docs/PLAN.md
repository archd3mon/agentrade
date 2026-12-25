# Implementation Plan (Phases 0–6)

Every step follows the working rule: implement one small step -> run tests -> verify actual output -> update `docs/PROGRESS.md` -> scan for secrets -> commit & push (never push failing code).

---

## Phase 0: Plan & Research (Current Phase)
- [x] Clone/inspect upstream `v0.7.1` and `v1.0.4` in scratch; verify all Starting Facts.
- [x] Verify SEBI 30-day lag circular, NSE/BSE/Yahoo ToS, GDELT/RBI sources, free LLM quotas, and static hosting tiers.
- [x] Write `docs/PROBLEM.md`, `docs/RESEARCH.md`, `docs/ARCHITECTURE.md`, `docs/DATA.md`, `docs/EVAL.md`, `docs/PLAN.md`, `docs/RISKS.md`.
- **Definition of Done:** User reviews open questions & challenges and approves Phase 1 start. Zero product code written.

---

## Phase 1: Repository Setup & Upstream `v0.7.1` Baseline on One `.NS` Stock
1. **Step 1.1 — Fork, Pin & CI:**
   - Initialize `Tauric-India` repo at tag `v0.7.1` (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`), configure `origin` (user fork) + `upstream` (`TauricResearch/TradingAgents`), preserve `LICENSE`, add `docs/PROGRESS.md`, `docs/UPSTREAM_DIFF.md`, `.gitignore` (blocking `.env`, `data/inbox/`, `data/forward_private/`, `results/`), secret-scan pre-push check, and verify existing `.github/workflows/ci.yml` (`ruff` + `pytest -q` + clean-install smoke).
   - **Test:** `pytest -q` and `ruff check .` pass on clean `v0.7.1` checkout.
   - **DoD:** Green CI on first push.
2. **Step 1.2 — Free-Tier Smoke Run on `RELIANCE.NS`:**
   - Check user's configured free LLM provider limits (Google AI Studio / Groq / OpenRouter), add a deterministic LLM/tool call-counter & token-usage callback wrapper in `scripts/measure_run.py`, and run `v0.7.1` unchanged on **1 `.NS` stock** (`RELIANCE.NS`) for a recent date.
   - **Test:** Unit test for callback token/call counter with mocked LLM; live 1-stock smoke run completes and logs exact calls, tokens, latency, and failures (expected: withheld fundamentals on historical date, sparse/absent StockTwits/Reddit, US-centric news/macro prompts).
   - **DoD:** Recorded baseline report + cost/token/failure note in `docs/PROGRESS.md`.

---

## Phase 2: Point-in-Time India Data Layer + Leakage Tests
1. **Step 2.1 — Universe, Calendar & Cost Module (`tradingagents/india/universe.py`, `calendar.py`, `costs.py`):**
   - Commit `data/reference/universe.json` (10 stocks) and `data/reference/nse_holidays.csv`; implement IST `15:30` market-close cutoff and Indian equity delivery cost/tax calculator.
   - **Test:** Unit tests for NSE holiday skipping, `15:30 IST` boundary (15:29 vs 15:31), and exact INR delivery charges + 20.8% STCG math.
   - **DoD:** 100% unit test pass.
2. **Step 2.2 — Manual Inbox Ingestion & XBRL Parser (`tradingagents/india/xbrl_parser.py`, `store.py`, `scripts/ingest_india_inbox.py`):**
   - Author downloads 2–4 real sample XBRL filings (1 Ind-AS General e.g. `RELIANCE` + 1 Banking e.g. `HDFCBANK` + 1 Reg. 31 Shareholding Pattern) into `data/inbox/`.
   - Build deterministic XBRL parser handling Lakhs/Crores -> exact INR, `standalone`/`consolidated`, `audited`/`unaudited`, restatement versioning, and promoter holding/pledge %.
   - **Test:** Fixture-based unit tests (using synthetic/anonymized XBRL XML test fixtures in `tests/fixtures/`) verifying unit scaling, banking vs. Ind-AS tag extraction, restatement version selection `as_of`, and rejection of missing `broadcast_ts`.
   - **DoD:** Sample real filings ingest cleanly into SQLite PIT store with verified numbers.
3. **Step 2.3 — India Fundamentals Vendor & Router Integration (`tradingagents/india/fundamentals.py`, `dataflows/router.py`, `default_config.py`):**
   - Wire `india_xbrl` into `VENDOR_METHODS` (`get_fundamentals`, `get_balance_sheet`, `get_cashflow`, `get_income_statement`) plus `get_shareholding_pattern` and `get_corporate_actions`. Update `settlement.py`/`ohlcv.py` IST handling and `schemas.py` `₹` stripping.
   - **Test:** **Strict leakage tests** proving a filing with `broadcast_ts = 2026-01-16 16:42 IST` is invisible on `2026-01-16` and visible on `2026-01-19`, and a later restatement is invisible before its broadcast date.
   - **DoD:** `pytest -q` + leakage tests pass; `docs/UPSTREAM_DIFF.md` updated.
4. **Step 2.4 — RBI Macro, GDELT News & Social Coverage Audit (`tradingagents/india/macro.py`, `news_gdelt.py`):**
   - Implement `rbi_macro` (DBIE CSVs + RSS with exact release dates) and `news_gdelt` (GDELT DOC 2.0 with 5s pacing, disk cache, IST cutoff).
   - Run an empirical **Social Coverage Audit script** measuring actual 7-day StockTwits + Indian-subreddit Reddit hit counts across all 10 tickers; document result and disable `"social"` by default if median < 5 dated posts.
   - **Test:** Leakage tests for GDELT `seendate` and RBI CPI release lag (e.g., Nov CPI published Dec 12 is invisible on Dec 10); mocked HTTP tests for GDELT 429 retry and cache hits.
   - **DoD:** Coverage audit logged in `docs/PROGRESS.md`; all Phase 2 tests green.

---

## Phase 3: India-Aware Prompts & Risk Checks
1. **Step 3.1 — Config-Gated India Prompts (`india_prompts=True`):**
   - Add India-specific instructions to `context.py`, `fundamentals_analyst.py`, `news_analyst.py`, `market_analyst.py`, `research_manager.py`, `trader.py`, `portfolio_manager.py`, and risk debaters: `₹ Cr`, Apr–Mar FY, promoter pledging risk, audited vs. unaudited distinction, RBI rate cycle, NSE settlement/circuit/liquidity awareness, and suppression of US-only Polymarket/WallStreetBets references.
   - **Test:** Prompt integrity tests verifying `india_prompts=False` preserves upstream prompts identically, while `india_prompts=True` injects India rules and `schemas.py` parses `₹` amounts cleanly.
   - **DoD:** Full dry-run with mocked LLM + 1 live `.NS` run using India PIT data & prompts; inspect report quality manually.

---

## Phase 4: Evaluation Harness & Forward Paper-Trading Log
1. **Step 4.1 — Baselines, Metrics & Caching Harness (`tradingagents/eval/`):**
   - Implement deterministic baselines (Nifty 50 B&H, Stock B&H, Momentum, Random Monte Carlo, Single-Prompt LLM), Indian cost/tax calculator, date-clustered bootstrap CIs, and response caching wrapper.
   - **Test:** Unit tests on synthetic logs checking cost deduction, 20.8% STCG only on positive net gains, `Hold`/`REVIEW` handling, and bootstrap CI determinism.
   - **DoD:** Baselines run cleanly on dev period (40 cells).
2. **Step 4.2 — Dev Sanity Run & Held-Out Grid (Run Once):**
   - Author completes manual XBRL downloads for all 10 stocks across the dev + held-out quarters.
   - Run dev grid (verify parsing/errors/tokens, no alpha-tuning on held-out).
   - Freeze code/prompts, label model knowledge cutoff, and run the **held-out grid ONCE** across Arms A, B, C + Single-Prompt LLM.
   - **Test:** Integrity check verifying zero missing/corrupted cells and 100% grid completeness (all winners + losers included).
   - **DoD:** Evaluation report generated and committed (`docs/RESULTS.md` / JSON summary).
3. **Step 4.3 — Forward Paper-Trading Log (`tradingagents/eval/forward_log.py`):**
   - Start scheduled/manual forward runs on the 10-stock universe; immediately commit `data/forward_commitments.jsonl` (SHA-256 hashes only) after each run; keep raw decisions private until 45 days elapse.
   - **Test:** Unit test verifying SHA-256 hash determinism and that `export_site.py` strictly refuses any record with `(export_date - trade_date) < 45 days`.
   - **DoD:** First forward commitments pushed to GitHub.

---

## Phase 5: Static Public Website
1. **Step 5.1 — Safe JSON Exporter (`tradingagents/eval/export_site.py`):**
   - Export only `>= 45`-day-old runs into `site/data/`, stripping any `Entry Price` / `Stop Loss` price targets, raw Yahoo OHLCV series, and raw third-party article bodies.
   - **Test:** Automated compliance test asserting every exported JSON file has `age_days >= 45`, zero forbidden price-target keys, zero API keys, and includes all grid cells.
   - **DoD:** Validated `site/data/` JSON bundle.
2. **Step 5.2 — Plain-English Mobile-Friendly Static UI (`site/`):**
   - Pages: Overview (research-only disclaimer + summary stats), How It Works (plain-English diagram + jargon glossary), Past Analyses (filterable by stock/date across full grid: Bull vs. Bear debate, Risk view, Source citations, What happened afterwards), Evaluation (all baselines, ablations, failures, CIs), Limitations & Methodology.
   - **Test:** Responsive layout check + automated link/JSON validation check in CI; browser visual verification.
   - **DoD:** Local static build verified end-to-end.

---

## Phase 6: Deployment & Portfolio Packaging
1. **Step 6.1 — Deploy Static Site (User Approval Required):**
   - Deploy `site/` to Cloudflare Pages (or GitHub Pages) via automated CI build from `site/data/`.
   - **Test:** Live HTTPS check verifying 45-day filter, disclaimer on every page, mobile viewport, and zero leaked secrets.
   - **DoD:** Live public URL linkable from portfolio.
2. **Step 6.2 — Final Documentation:**
   - Polish `README.md` (with Apache-2.0 attribution to TauricResearch, non-affiliation notice), architecture diagram, and concise portfolio case study summarizing methodology, honest results (including negative/null findings if any), and engineering trade-offs.

---

## Future Scope (Phase 7+, Post-v1 Completion)
1. **Single-Stock On-Demand Local Viewer:** Private CLI/local HTML workflow for inspecting any single `.NS`/`.BO` ticker (with optional ad-hoc XBRL drop-in) against personal holdings.
2. **Futures & Options (F&O) Research Extension:** Separate module/asset mode (`asset_type="india_fno"`) covering NSE F&O expiry calendar, contract multipliers/lot sizes, futures basis/rollover, option chain / IV / PCR (sourced strictly via permitted/manual downloads, never NSE scraping), and F&O STT/margin accounting.
