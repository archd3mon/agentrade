# Implementation Plan (Phases 0–6)

Every step follows the working rule: implement one small step -> run tests -> verify actual output -> update `docs/PROGRESS.md` -> scan for secrets -> commit & push (never push failing code).

---

## Phase 0: Plan & Research (Completed 2026-12-25)
- [x] Clone/inspect upstream `v0.7.1` and `v1.0.4` in scratch; verify all Starting Facts.
- [x] Verify SEBI 30-day lag circular, NSE/BSE/Yahoo ToS, GDELT/RBI sources, free LLM quotas, and static hosting tiers.
- [x] Write `docs/PROBLEM.md`, `docs/RESEARCH.md`, `docs/ARCHITECTURE.md`, `docs/DATA.md`, `docs/EVAL.md`, `docs/PLAN.md`, `docs/RISKS.md`.
- **Definition of Done:** User reviews open questions & challenges and approves Phase 1 start. Zero product code written.

---

## Phase 1: Repository Setup & Upstream `v0.7.1` Baseline (Completed 2026-12-25)
- [x] Verify existing `.github/workflows/ci.yml`, initialize `Tauric-India` at `v0.7.1`, run baseline tests (`1407 passed`), and log `RELIANCE.NS` unchanged run (`25` calls, `162,323` tokens, `175.06s`).

---

## Phase 2: Point-in-Time India Data Layer + Leakage Tests (Completed 2026-12-25)
- [x] **Step 2.1 — Universe, Calendar & Cost Module** (`universe.py`, `calendar.py`, `costs.py`)
- [x] **Step 2.2 — Manual Inbox Ingestion & XBRL Parser** (`xbrl_parser.py`, `store.py`, `ingest_india_inbox.py`, `inbox_status.py`; `50/50` 2025–2026 consolidated financial quarters + `10` FY26 annuals + `417` SHP rows ingested)
- [x] **Step 2.3 — India Fundamentals Vendor & Router Integration** (`fundamentals.py`, `router.py`, `default_config.py`)
- [x] **Step 2.4 — RBI Macro, GDELT News & Social Coverage Audit** (`macro.py`, `news_gdelt.py`, `audit_social_coverage.py`; `"social"` disabled by default after `0/10` audit)

---

## Phase 3: India-Aware Prompts & Risk Checks (Completed 2026-12-25)
- [x] **Step 3.1 — Config-Gated India Prompts (`india_prompts=True`)** and live `HDFCBANK.NS` verification (`Overweight`, `26` calls, `203,239` tokens).

---

## Phase 4: Evaluation Harness & Forward Paper-Trading Log (Current Phase)
1. **Step 4.1 — Baselines, Metrics & Caching Harness (`tradingagents/eval/`):** *(Done)*
   - [x] Implement metrics, Indian costs/taxes, date-clustered CIs, zero-LLM baselines, SQLite `DiskLLMCache`, and CLI runner (`scripts/run_eval_grid.py`).
   - [x] Execute real 2026 Dev (`40/40`) and Held-Out (`60/60`) price baselines.
2. **Step 4.2 — Dev Sanity Run & Held-Out Grid (Run Once):** *(In Progress)*
   - [x] Manual XBRL downloads complete for all 10 stocks (`2025-09-30`..`2026-09-30`).
   - [ ] Complete Dev sanity runs (`single_prompt` + `Arm C` Dev smoke) and batch Held-Out grid (`Arms A, B, C` + `single_prompt` + `3x` repeatability) under `gemini-3.5-flash-lite` free-tier daily quota.
3. **Step 4.3 — Forward Paper-Trading Log (`tradingagents/eval/forward_log.py`):**
   - [x] Implement SHA-256 commitment writer & 45-day publication filter (tested).
   - [ ] Commit & push first live post-close `FORWARD` predictions.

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
