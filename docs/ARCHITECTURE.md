# System Architecture

## 1. Design Principles
1. **Pin upstream at `v0.7.1`** (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`, Python 3.11+ / LangGraph). Do **not** merge upstream `v1.0.x` (TypeScript rewrite).
2. **Minimal core edits:** Extend `tradingagents/dataflows/router.py` and `tradingagents/default_config.py` rather than rewriting the graph or standing up a separate MCP server. Every upstream file modified will be tracked in `docs/UPSTREAM_DIFF.md`.
3. **Strict Point-in-Time Isolation:** All India data modules enforce the same `date_window.py` contract—no filing, corporate action, shareholding pattern, news item, or macro observation published after `(trade_date, 15:30 IST)` can reach an agent.
4. **Honest Missingness & Provenance:** Missing records emit structured `DATA_UNAVAILABLE` / `NO_DATA_AVAILABLE` sentinels; every parsed financial metric carries a `source_id` (filing filename, broadcast timestamp, standalone/consolidated, audited flag).
5. **Static Public Boundary:** Offline Python scripts run evaluations, hash commitments, and JSON exports. The public website is purely static HTML/JS/CSS with zero backend, zero API keys, and a hard **45-day publication lag filter** enforced in the exporter.

---

## 2. Upstream Components: Reuse, Extend, Replace

### Reused Unchanged (or Config-Driven)
- `tradingagents/graph/trading_graph.py`, `setup.py`, `propagation.py`, `conditional_logic.py`, `analyst_execution.py`, `checkpointer.py`: LangGraph parallel analyst orchestration, Bull/Bear debate, Research Manager, Trader, 3-way Risk debate, Portfolio Manager, and SQLite checkpointing.
- `tradingagents/memory/log.py`, `reflection.py`: Append-only decision log with `resolved:YYYY-MM-DD` look-ahead filtering (`get_past_context(..., as_of=...)`).
- `tradingagents/portfolio.py`: Broker-neutral portfolio state (`currency="INR"`).
- `tradingagents/dataflows/date_window.py`: `as_of`, `as_of_window`, `in_window`, `coverage_gap`, `withhold_live_profile`.
- `tradingagents/dataflows/vendors/yahoo/ohlcv.py`, `market.py`, `snapshot.py`: Split/dividend-adjusted price history, `stockstats` indicators, and deterministic `build_verified_market_snapshot` anti-hallucination anchor.

### Extended (Minimal Targeted Edits)
| Upstream File | Planned Extension | Reason |
|---|---|---|
| `tradingagents/default_config.py` | Add India config defaults (`india_inbox_dir`, `india_db_path`, `indian_transaction_cost_bps`, `india_stcg_tax_rate`, `nse_holiday_calendar`, `india_news_queries`, `reddit_subreddits`), new vendor keys (`india_xbrl`, `gdelt`, `rbi_macro`), and `TRADINGAGENTS_*` env overrides. | Single source of truth for reproducible runs and ablations. |
| `tradingagents/dataflows/router.py` | Register new vendors in `VENDOR_METHODS`: `india_xbrl` (`get_fundamentals`, `get_balance_sheet`, `get_cashflow`, `get_income_statement`), `gdelt` (`get_news`, `get_global_news`), `rbi_macro` (`get_macro_indicators`), and new optional/India tool methods (`get_shareholding_pattern`, `get_corporate_actions`). | Keeps upstream's exact vendor-chain + error-sentinel contract; avoids needing an MCP server. |
| `tradingagents/dataflows/symbols.py` | Add India ticker helpers (`is_indian_ticker`, BSE scrip-code / NSE symbol <-> ISIN / company-name lookup table for the 10-stock universe) alongside `normalize_symbol`. | Maps `.NS` / `.BO` tickers to XBRL inbox filenames, GDELT search queries, and Yahoo symbols cleanly. |
| `tradingagents/dataflows/vendors/yahoo/ohlcv.py` & `tradingagents/memory/settlement.py` | Ensure `Asia/Kolkata` timezone awareness for NSE `15:30 IST` close and NSE holiday calendar checks when checking `_by_day` and staleness; track split/dividend events via corporate-action ledger. | Prevents UTC vs. IST off-by-one-day bugs on CI/local runs. |
| `tradingagents/agents/schemas.py` | Update `_coerce_optional_float` to strip `"₹"` and `"Rs."` (`lstrip("$€£¥₹")`); add optional India-safe public rendering flags (suppress `Entry Price` / `Stop Loss` in exported public artifacts). | Fixes INR parsing and SEBI compliance for public exports. |
| `tradingagents/agents/context.py` | Inject Indian fiscal year (Apr–Mar), `₹ crore` display guidance, and offline identity lookup fallback (so historical `.NS` runs do not leak current `sector`/`industry` from Yahoo `Ticker.info`). | Grounding without look-ahead leakage. |
| `tradingagents/agents/analysts/*.py`, `managers/portfolio_manager.py`, `trader/trader.py` | Add config-gated `india_prompts` mode (ablation arm 3): India-specific analyst prompts (Ind-AS, promoter pledge, RBI repo/CPI, Indian FY, `₹ crore`, disabling US-only Polymarket/WallStreetBets assumptions). | Allows clean A/B/C ablation: upstream unchanged vs. +India data vs. +India prompts. |
| `tradingagents/dataflows/vendors/reddit.py` | Parameterize `DEFAULT_SUBREDDITS` from config (e.g., `IndiaInvestments`, `IndianStreetBets`, `IndianStockMarket`) and add a coverage threshold gate. | Allows empirical measurement of Indian social coverage before enabling/disabling. |
| `tradingagents/backtest.py` | Keep core `run_backtest` intact; add/pair with `tradingagents/eval/` for baselines, post-cost/post-tax metrics, CIs, and JSON artifact export. | Preserves upstream backtest tests while adding rigorous quant evaluation. |

### New Modules Added (`tradingagents/india/` & `tradingagents/eval/` & `site/`)
```
tradingagents/
  india/
    __init__.py
    universe.py          # Fixed 10-stock universe metadata (NSE symbol, BSE scrip code, ISIN, sector)
    calendar.py          # NSE trading holiday calendar & 15:30 IST cutoff helpers
    xbrl_parser.py       # Deterministic parser for BSE/MCA Ind-AS & Banking XBRL results + Reg 31 SHP XML
    store.py             # SQLite/JSONL point-in-time store (versioned filings, restatements, broadcast timestamps, corporate actions)
    fundamentals.py      # Vendor adapter implementing get_fundamentals / balance_sheet / cashflow / income_statement / shareholding / corporate_actions
    macro.py             # RBI DBIE + RBI RSS point-in-time macro vendor (repo rate, CPI, 10Y G-Sec, USD/INR)
    news_gdelt.py        # GDELT DOC 2.0 point-in-time India news vendor (with 5s pacing & disk cache)
    costs.py             # Indian equity delivery transaction cost (STT, stamp duty, exchange, SEBI, GST) & STCG tax calculator
  eval/
    __init__.py
    baselines.py         # Buy-and-hold (stock & Nifty 50), 20d/60d momentum, random rating, single-prompt LLM
    cache.py             # SQLite DiskLLMCache & CachedChatModel wrapper (tool-bound & structured output)
    metrics.py           # Post-cost/STCG alpha, hit rate by rating, max drawdown, date-clustered bootstrap CIs
    forward_log.py       # Private forward log + SHA-256 commit-hash writer + 45-day public release filter
    export_site.py       # (Phase 5) Static JSON exporter (enforces >=45-day lag, strips raw vendor text & price targets)
scripts/
  audit_social_coverage.py # Empirical StockTwits/Reddit/GDELT coverage audit across universe
  inbox_status.py          # Claim Downloads, inspect 10-stock filing coverage, list missing XML URLs
  ingest_india_inbox.py    # CLI to validate & ingest manually downloaded XBRL/CF-CSV/SHP/RBI files
  measure_baseline_run.py  # Single-ticker token/call/gap instrumentation runner
  run_eval_grid.py         # CLI to run baselines, ablations, repeatability, and forward logs
site/                      # (Phase 5) Static public website (plain HTML/CSS/JS -> dist/)
```

---

## 3. Data Flow Diagram (Point-in-Time)
```
Manual Downloads (data/inbox/)             Public APIs (keyless / cached)
  ├─ BSE Financial Results (.xml XBRL)       ├─ Yahoo Finance (OHLCV only, local)
  ├─ BSE Shareholding Pattern (.xml)         ├─ GDELT DOC 2.0 (dated headlines/URLs)
  └─ NSE Holiday / RBI DBIE CSVs             └─ RBI Press RSS (MPC repo rate)
               │                                           │
               ▼                                           ▼
     [ingest_india_inbox.py]                    [Local Disk Cache]
               │                                           │
               └──────────────► [SQLite PIT Store] ◄───────┘
                                  │
       Filter: broadcast_ts <= (trade_date, 15:30 IST)
                                  │
                                  ▼
                [dataflows/router.py] ──► [LangGraph Analysts & Debate]
                                  │
                                  ▼
             [eval/metrics.py + forward_log.py]
               ├─ Private SHA-256 hash committed immediately
               └─ Public JSON exported ONLY when (today - trade_date) >= 45 days
                                  │
                                  ▼
                        [Static Site (site/)]
```

---

## 4. Why No Separate MCP Server?
Upstream `v0.7.1` tools are LangChain `@tool` functions (`tradingagents/agents/tools.py`) calling `route_to_vendor()` synchronously in-process with `InjectedState("trade_date")`. Running a separate MCP server process would:
1. Break `InjectedState("trade_date")` simplicity and require IPC serialization for deterministic pandas/SQLite queries.
2. Add deployment/CI complexity without providing any cross-IDE benefit, since this is a self-contained Python research pipeline and static site generator.
Extending `router.py` keeps the architecture single-process, testable with `pytest` mocks, and faithful to upstream.

---

## 5. Static Site Hosting Comparison & Selection

| Criterion | GitHub Pages | Cloudflare Pages | Vercel (Hobby) |
|---|---|---|---|
| **Cost** | \$0 | \$0 | \$0 |
| **Bandwidth / Requests** | 100 GB/mo soft limit | **Unlimited** bandwidth & static requests | 100 GB/mo, 1M requests/mo |
| **Build / Size Limits** | 1 GB site, 10 builds/hr | 20,000 files, 500 builds/mo | Generous builds, strict abuse throttling |
| **ToS / Commercial Rules** | Personal / OSS / portfolio only | Commercial & non-commercial allowed | Strictly personal, non-commercial |
| **Custom Domain & SSL** | Free HTTPS | Free HTTPS, edge CDN | Free HTTPS |
| **Integration** | Native GitHub Actions in same repo | GitHub integration or Wrangler CLI | GitHub integration |

**Recommendation:** **Cloudflare Pages** (for unlimited bandwidth and clean separation from GitHub Pages repo-size limits) or **GitHub Pages** (if preferring zero external accounts and keeping everything inside GitHub Actions). We confirm the final choice with the user before Phase 5/6.
