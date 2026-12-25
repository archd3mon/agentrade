# Research & Verification of Starting Facts

All starting facts from the project brief were independently verified on **2026-12-25** by inspecting the upstream Git repository (`https://github.com/TauricResearch/TradingAgents.git`) and checking primary regulatory, exchange, and platform documentation.

---

## 1. Upstream Repository & Version Verification

| Starting Fact | Verification Result (2026-12-25) | Evidence & Implications |
|---|---|---|
| "Upstream is Python 3.11+ on LangGraph, not TypeScript. Latest release seen: v0.7.1. Confirm and pin it." | **CRITICAL UPDATE — PINNING `v0.7.1` IS ESSENTIAL.** Upstream *has* since released `v1.0.0` (2026-11-24) through `v1.0.4` (2026-12-23), which **rewrote the entire repository in TypeScript/Ink** (`package.json`, `src/engine/`, `src/data/tauric/`) and removed LangGraph, `backtest.py`, `memory/settlement.py`, and the pytest suite. | **`v0.7.1`** (commit `c4544913a14ed3df5f1ed7b9e8483270ce20682a`, tagged 2026-10-27) is the **final Python 3.11+ / LangGraph release** (`pyproject.toml` requires `>=3.11`, `langgraph>=1.2.12`). We **must pin `v0.7.1`** and never merge `upstream/main` (`v1.0.x`). |
| "It already accepts `.NS` and `.BO` tickers, resolves a regional benchmark, has backtesting, a decision log and portfolio context." | **CONFIRMED in `v0.7.1`.** | `tradingagents/default_config.py` maps `".NS": "^NSEI"` and `".BO": "^BSESN"` in `benchmark_map`. `tradingagents/memory/settlement.py` (`resolve_benchmark`) resolves these automatically. `tradingagents/backtest.py`, `tradingagents/memory/log.py`, and `tradingagents/portfolio.py` implement grid backtesting, append-only markdown memory logs with `resolved:YYYY-MM-DD` look-ahead guards, and broker-neutral portfolio context. |
| "For past-dated runs it withholds non-SEC company statements from Yahoo, because their publication date is unknown. So Indian fundamentals are a real gap." | **CONFIRMED in `v0.7.1`.** | `tradingagents/dataflows/vendors/yahoo/fundamentals.py` calls `date_window.withhold_live_profile` (`get_fundamentals`) and `date_window.withhold_undated_statements` (`get_balance_sheet`, `get_cashflow`, `get_income_statement`), plus `withhold_undisclosed_trades` (`get_insider_transactions`). Only `sec_edgar.py` serves historical statements—and only for US CIK filers. For any `.NS`/`.BO` stock on a historical date, all fundamentals tools return a withheld notice. |

### Additional Upstream Implementation Findings (`v0.7.1`)
- **OHLCV look-ahead / adjustment quirk:** `tradingagents/dataflows/vendors/yahoo/ohlcv.py` calls `yf.Ticker(canonical).history(..., auto_adjust=True, actions=False)`. Corporate actions are suppressed (`actions=False`), and prices are retrospectively split/dividend-adjusted using *current* adjustment factors. When combined with as-reported historical XBRL EPS or book value per share, retrospective split adjustment can create unit mismatches unless corporate actions are tracked separately.
- **Currency symbol parsing:** `tradingagents/agents/schemas.py` (`_coerce_optional_float`) strips `"$€£¥"` but **does not strip `"₹"`** or `"Rs."`.
- **US-centric prompts & tools:** `news_analyst.py` instructs the agent to query FRED (`fed_funds_rate`, `cpi`, `10y_treasury`) and Polymarket; `sentiment_analyst.py` hardcodes `DEFAULT_SUBREDDITS = ("wallstreetbets", "stocks", "investing")` in `reddit.py`; `trader.py` prompts for `Entry Price` and `Stop Loss`; `portfolio_manager.py` outputs `Buy`/`Overweight`/`Hold`/`Underweight`/`Sell` with *"how to act on it"*.

---

## 2. Regulatory & Legal Terms Verification (Accessed 2026-12-25)

### SEBI 30-Day Lag Rule on Price Data for Education
- **Verified:** SEBI issued Circular **Ref: HO/47/17/12(11)2025-MRD-POD3/I/11107/2026** on **May 8, 2026**, effective **July 1, 2026**, superseding earlier 1-day (May 2024) and 3-month (Jan 2025) circulars.
- **Provision:** Any entity providing educational or investor-awareness content must ensure market price data of listed securities referenced/displayed is delayed by **at least 30 days**. Using delayed or recent data to imply recommendations, price targets, or future price direction on named securities still risks classification as unregistered Investment Adviser / Research Analyst activity.
- **Project Guardrail:** Our **45-day public publication delay** provides a 15-day buffer over SEBI's 30-day rule, and the public site additionally removes price targets (`Entry Price`, `Stop Loss`), omits live analysis, avoids buy/sell imperatives, and displays a prominent research-only disclaimer on every page.
- **Sources:**
  - SEBI Circular / regulatory summaries: [sebi.gov.in](https://www.sebi.gov.in/), [Kotak Neo](https://www.kotakneo.com/), [TeamLease RegTech](https://www.teamleaseregtech.com/), [NiftyTrader](https://www.niftytrader.in/) (accessed 2026-12-25).

### NSE Website Terms of Use
- **Verified:** NSE India (`nseindia.com`) Terms of Use explicitly prohibit *"any systematic or automated data collection activities (including without limitation scraping, data mining, data extraction and data harvesting)"* without express written consent / licensing from NSE Data & Analytics; website access is limited to personal, non-commercial use.
- **Project Guardrail:** Strictly **no** `nsepython`, `jugaad-data`, `nselib`, or automated NSE scraping.
- **Sources:** [NSE India Terms of Use](https://www.nseindia.com/terms-of-use) (accessed 2026-12-25).

### BSE India Website Terms of Use & XBRL Filings
- **Verified:** BSE India (`bseindia.com`) governs site access under its Terms of Use, Copyright Policy, and Security/Monitoring policies; mass automated scraping or traffic bypassing controls risks ToS breach and Indian IT Act, 2000 Section 43 exposure. However, SEBI-mandated corporate filings (Ind-AS Financial Results, Reg. 31 Shareholding Patterns, Reg. 31 SAST pledge disclosures) are publicly published on BSE in downloadable **XBRL (`.xml`)** format.
- **Important Technical Finding:** Banks/NBFCs file under a **different XBRL taxonomy** (RBI/Banking format) than non-financial companies (Ind-AS General/Commercial & Industrial taxonomy). Our Phase 2 parser must explicitly support or validate against both schemas.
- **Project Guardrail:** Zero automated scraping of `bseindia.com`. The project author downloads official XBRL XML files manually into a local `inbox/` folder following the checklist in `docs/DATA.md`, and our code parses those local files deterministically.
- **Sources:** [BSE India](https://www.bseindia.com/), [XBRL India / BSE XBRL guidance](https://www.xbrl.org/), [Ikigai Law](https://www.ikigailaw.com/), [HJA Legal](https://hja.legal/) (accessed 2026-12-25).

### Yahoo Finance (`yfinance`) Terms of Service
- **Verified:** `yfinance` is Apache-2.0 software explicitly documented as an unofficial research/educational tool. Yahoo's Terms of Service prohibit automated scraping and limit Yahoo Finance data feeds to **personal, non-commercial research**, granting **no redistribution rights** for exchange price series or news articles.
- **Project Guardrail:** Use `yfinance` strictly locally for research backtesting and return calculations. **Never** republish raw Yahoo OHLCV tables, Yahoo news headlines/summaries, or Yahoo profile snapshots on the public static website. The public site displays only our own synthesized research prose, aggregate evaluation statistics, and derived percentage return/alpha outcomes.
- **Sources:** [PyPI `yfinance`](https://pypi.org/project/yfinance/), [Yahoo Terms of Service](https://legal.yahoo.com/) (accessed 2026-12-25).

### Trackk Demat Account
- **Verified:** Trackk (`trackk.in`, Tradebook Consultancy Services Pvt. Ltd.) is a retail SEBI-registered broker app with no public retail trading/data API.
- **Project Guardrail:** Completely excluded from architecture and code.

---

## 3. Free Data & Hosting Sources Research (Accessed 2026-12-25)

### Dated India News: GDELT DOC 2.0 API
- **Terms & Cost:** Free, keyless, explicitly permits unlimited academic/commercial/public use with attribution (`GDELT Project`).
- **Technical Limits:** Historical archive back to **2017-01-01** (`startdatetime`/`enddatetime` in UTC `YYYYMMDDHHMMSS`, up to `maxrecords=250`). **Returns metadata, URLs, titles, domains, and timestamps—not full article bodies.** Subject to dynamic `429` throttling; recommended pacing is $\ge 5$ seconds between requests.
- **Evaluation Plan:** Test GDELT DOC 2.0 query precision on Indian company names + `sourcelang:eng` (and Indian business domains) in Phase 2, alongside Yahoo search/RSS where permitted locally. Never republish third-party article headlines/URLs verbatim if restricted; store citations locally and summarize cleanly.
- **Sources:** [GDELT Project DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) (accessed 2026-12-25).

### RBI Macroeconomic Data (DBIE & RSS)
- **Terms & Access:** Reserve Bank of India Database on Indian Economy (`https://data.rbi.org.in`) and RBI Press Release RSS feeds (`https://www.rbi.org.in`) are publicly accessible for research and reporting with RBI attribution.
- **Coverage:** Policy Repo Rate (MPC decisions with exact press-release timestamp), CPI (Combined/Rural/Urban), WPI, USD/INR reference rates, and G-Sec yields.
- **Sources:** [RBI DBIE](https://data.rbi.org.in/), [RBI RSS](https://rbi.org.in/pressreleases_rss.xml), [MoSPI CPI Press Releases](https://www.mospi.gov.in/) (accessed 2026-12-25).

### Additional Phase 2 Verified References (Accessed 2026-12-25)
- **BSE XBRL Taxonomies (`in-bse-fin`, `in-bse-shp`):** Verified element conventions across [BSE India](https://www.bseindia.com/), [Datatracks](https://www.datatracks.com/), and [Tigzig](https://www.tigzig.com/): C&I companies report `<in-bse-fin:RevenueFromOperations>`, `<in-bse-fin:ProfitLossForPeriod>`, `<in-bse-fin:NatureOfReportStandaloneConsolidated>`; banks substitute `<in-bse-fin:InterestEarned>` / `<in-bse-fin:InterestExpended>`; Shareholding Pattern uses `in-bse-shp` (`PromoterAndPromoterGroup`, `WhetherAnySharesHeldByPromotersAreEncumberedUnderPledge`, `ForeignPortfolioInvestorsPercentage`).
- **NSE Trading Holidays (2025–2026):** Verified against NSE Equity Market circulars **NSE/CMTR/65587** (Dec 13, 2024) for 2025 and **NSE/CMTR/71775** (Dec 12, 2025) for 2026, plus ad-hoc Jan 15, 2026 Maharashtra municipal election closure ([NSE India](https://www.nseindia.com/), [Groww](https://groww.in/)).
- **RBI MPC Repo Rate Timeline (2025–2026):** Cross-checked across [RBI Press Releases](https://www.rbi.org.in/), [PIB](https://pib.gov.in/), and financial summaries: 6.25% (Feb 7, 2025), 6.00% (Apr 9, 2025), 5.50% (Jun 6, Aug 6, Oct 1, 2025), 5.25% (Dec 5, 2025; Feb 6, Apr 8, Jun 5, Aug 5, 2026), 5.50% (Oct 7, 2026), 6.00% (Dec 4, 2026).
- **Empirical Social & GDELT Coverage Audit (2026-12-25):** Tested all 10 universe tickers live:
  - StockTwits: `0/10` on `.NS` tickers (`HTTPError 404`); `8/10` `404` on bare symbols, with `TCS` and `ITC` colliding with unrelated foreign tickers (`The Container Store`, `ITC Holdings`).
  - Indian Reddit RSS (`r/IndianStreetBets+IndiaInvestments+IndianStockMarket`): `0/10` (`HTTP 404` + `429`).
  - Decision: Disable `"social"` analyst by default for India runs (`("market", "news", "fundamentals")`).
  - GDELT DOC 2.0: Confirmed strict `429` rate limit ("one every 5 seconds") on shared public IP; hardened `news_gdelt.py` with 6s post-response pacing, disk cache, and `yfinance` fallback chain.

### Hugging Face Spaces vs. Static Site Free Tiers
- **Hugging Face Spaces:** Confirmed—standard always-on Docker and CPU-Basic Gradio Spaces require a paid **PRO plan (\$9/month)** for personal accounts; free tier allows only Static Spaces or up to 2 ZeroGPU Gradio Spaces (requiring 30+ day account age and subject to daily GPU quotas).
- **Static Hosting Comparison:**
  - **GitHub Pages:** Free for public open-source/personal sites; 100 GB/month soft bandwidth, 1 GB site cap, 10 builds/hr, **non-commercial only**, pure static files.
  - **Cloudflare Pages:** Free; **unlimited bandwidth and static requests**, 500 builds/month, 20,000 files/deployment (25 MiB/file), commercial use allowed, optional Workers Functions (100k req/day).
  - **Vercel Hobby:** Free; 100 GB bandwidth/month, 1M requests/month, **strictly non-commercial**, optimized for Next.js/React.
- **Recommendation:** **Cloudflare Pages** (primary) or **GitHub Pages** (simplest zero-config fallback if kept strictly non-commercial portfolio). Full comparison in `docs/ARCHITECTURE.md` and open question to user.
- **Sources:** [Hugging Face Pricing/Spaces docs](https://huggingface.co/pricing), [GitHub Pages Limits](https://docs.github.com/en/pages), [Cloudflare Pages Limits](https://developers.cloudflare.com/pages/platform/limits/), [Vercel Fair Use](https://vercel.com/docs/limits/fair-use-guidelines) (accessed 2026-12-25).

### Free-Tier LLM Quotas (Accessed 2026-12-25)
- **Google Gemini API (AI Studio):** Free tier per Google Cloud project (resets 00:00 PT), no credit card required; typical RPM ~5–15 depending on model variant; specific newer models (e.g., Gemini Hydrogen/Flash variants) carry free quotas while heavy reasoning/Pro models may be paid-only or tightly capped.
- **Groq:** Free tier tightened to ~**10 RPM, 100 RPD per model, 8,000 TPM, 200,000 TPD** across organization; Llama free access largely replaced by open-weight alternatives (Qwen, GPT-OSS).
- **OpenRouter (`:free` models):** **20 RPM**; **50 RPD** on unfunded accounts (1,000 RPD only after \$10 lifetime credit).
- **Implication:** A single full `v0.7.1` run executes ~15–25 LLM calls. Grid sizes and caching must be designed explicitly around free-tier RPD/RPM ceilings (`docs/EVAL.md`, `docs/RISKS.md`).
- **Sources:** [Google AI Studio rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), [Groq rate limits](https://console.groq.com/docs/rate-limits), [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits) (accessed 2026-12-25).
