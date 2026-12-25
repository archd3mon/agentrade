# Risk Register & Mitigations

## 1. Legal & Regulatory Risks

| Risk | Severity | Details | Mitigation |
|---|---|---|---|
| **SEBI Unregistered Investment Adviser / Finfluencer Rules** | High | SEBI Circular `HO/47/17/12(11)2025-MRD-POD3/I/11107/2026` (effective July 1, 2026) mandates $\ge 30$-day lag on price data for education; even delayed data cannot be framed as live recommendations or price targets. | 1) Enforce a hard **45-day lag** in `export_site.py` (tested in CI). 2) Suppress `Entry Price`, `Stop Loss`, and buy/sell imperatives on the public site. 3) Display a clear **"Educational & Research Benchmark Only — Not Investment Advice"** banner on every page. 4) Zero monetization/subscriptions. |
| **NSE / Screener / BSE Scraping & IT Act Sec. 43** | High | NSE explicitly prohibits automated collection; `screener.in` scraping violates site norms; mass scraping BSE risks ToS breach. | Ban `nsepython`, `jugaad-data`, `nselib`, and HTML scrapers. Use **manual user downloads** of official BSE XBRL XMLs into `data/inbox/` with `manifest.csv`. |
| **Yahoo Finance Data Redistribution** | High | Yahoo ToS limits `yfinance` feeds to personal, non-commercial research with no redistribution rights. | Use `yfinance` locally only to compute indicators and aggregate return/alpha figures. Never publish raw OHLCV tables, Yahoo quotes, or Yahoo news snippets on the public site. |
| **Upstream License / Trademark Misrepresentation** | Medium | Upstream is Apache-2.0 (`TauricResearch/TradingAgents`). | Keep `LICENSE`, credit original authors (`Xiao et al., 2024`), document edits in `docs/UPSTREAM_DIFF.md`, and explicitly state no affiliation with Tauric Research. |

---

## 2. Data Integrity & Look-Ahead Risks

| Risk | Severity | Details | Mitigation |
|---|---|---|---|
| **XBRL Filing Broadcast Time vs. Period End** | High | Q3FY26 ends Dec 31, but companies file mid-Jan to mid-Feb (often after 15:30 IST). Using `period_end` leaks future earnings by 3–6 weeks. | Require `broadcast_ts_ist` in `manifest.csv` for every ingested XML; filter `broadcast_ts_ist <= trade_date 15:30 IST` and prove with unit tests. |
| **BSE XBRL Taxonomy Divergence (Ind-AS vs. Banking)** | High | Banks (`HDFCBANK`, `SBIN`) and NBFCs (`BAJFINANCE`) use different XBRL tag hierarchies (e.g., Interest Earned vs. Revenue from Operations) than manufacturing/IT companies. | Build explicit schema adapters per taxonomy in `xbrl_parser.py` and validate on real sample filings in Phase 2 before full ingestion. |
| **Restatements & Retrospective Split Adjustment** | Medium | Yahoo `auto_adjust=True` adjusts historical prices using future splits/dividends; comparing adjusted price to unadjusted historical EPS breaks P/E ratios. | Store filings with versioned `broadcast_ts` (never overwrite), log corporate actions separately, and never compute naive `Price / unadjusted_EPS` across a subsequent split without adjusting shares. |
| **RBI Macro Publication Lag** | Medium | Indian CPI for Month $M$ is published around the 12th of Month $M+1$. | Key RBI DBIE series by **release date**, not reference month, and test with unit tests. |
| **GDELT Relevance Noise / Missing Indian Headlines** | Medium | GDELT DOC 2.0 indexes titles/URLs, not full text, and can return off-topic global articles or `429` errors. | Pace requests ($\ge 5$ s), cache responses locally, filter tightly by company name + Indian business terms, and measure hit rate in Phase 2. |
| **Sparse Indian Social Sentiment** | Medium | StockTwits has minimal `.NS` activity; Reddit RSS only searches the *last 7 days* (`t=week`) and cannot serve historical dates. | Measure actual coverage in Phase 2; disable `"social"` analyst by default if coverage is below threshold rather than fabricating sentiment. |

---

## 3. Model & Evaluation Risks

| Risk | Severity | Details | Mitigation |
|---|---|---|---|
| **LLM Training-Data Leakage on Historical Dates** | High | Pre-trained LLMs know 2024–early 2026 Indian market outcomes and earnings surprises. | Label every run `PRE_CUTOFF` vs. `POST_CUTOFF` / `FORWARD`. Treat only post-cutoff and SHA-256-committed forward runs as valid evidence. |
| **Small Sample Size & Cross-Sectional Correlation** | High | 10 stocks evaluated on the same date move together with Nifty 50; treating 60 cells as 60 independent samples overstates significance. | Report date-clustered bootstrap 95% CIs, explicit sample size `n`, and compare against Empirical-Frequency Random + Single-Prompt LLM baselines. |
| **LLM Non-Determinism** | Medium | Free-tier models (especially reasoning models) vary run-to-run on identical inputs. | Set `temperature=0.0` where supported, cache responses by input hash for reproducibility, and measure 3-repeat variance on a fixed 10-cell subset. |
| **Prompt Injection via External News/Social Text** | Medium | Adversarial strings in fetched headlines/posts could hijack analyst outputs. | Keep `safe_ticker_component` validation, wrap external text in delimiters, and use structured Pydantic output (`PortfolioDecision`) with deterministic fallback. |

---

## 4. Cost, Rate-Limit & Hosting Risks

| Risk | Severity | Details | Mitigation |
|---|---|---|---|
| **Free-Tier LLM Exhaustion (RPD/RPM Caps)** | High | A full multi-agent cell takes ~15–20 LLM calls. OpenRouter free tier allows only 50 RPD (unfunded); Groq allows 100 RPD / 8K TPM. | Measure exact calls/tokens in Phase 1 on 1 stock; cache all LLM & data calls; use `max_tool_rounds=4`, `max_debate_rounds=1`, disable `"social"` if sparse; use `--run-id` resumable grid batches across days or Google AI Studio free tier; seek user approval before any paid API. |
| **Free Hosting Restrictions** | Low | HF Spaces Docker/CPU-Basic Gradio requires \$9/mo PRO; GitHub Pages/Vercel Hobby forbid commercial use. | Export purely static JSON + HTML/JS/CSS and host on **Cloudflare Pages** (free, unlimited bandwidth) or **GitHub Pages** (non-commercial portfolio). Zero backend compute or API keys in hosting. |
| **Secret Exposure in Git** | High | `.env` keys or private forward logs accidentally committed. | Strict `.gitignore`, pre-push secret scan (`detect-secrets` / regex grep), and storing keys outside repo or in ignored `.env`. |
