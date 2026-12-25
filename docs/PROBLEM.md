# Problem Statement: TradingAgents for Indian Equities

## 1. Purpose and Framing
This project adapts `TauricResearch/TradingAgents` (pinned at **`v0.7.1`**, Apache-2.0) to **Indian listed equities** (`.NS` / `.BO`) so that multi-agent LLM research outputs are:
1. **Point-in-time grounded** in India-specific public disclosures (official BSE/NSE XBRL filings, shareholding/pledging disclosures, corporate actions, RBI policy data, NSE calendar, and dated India news) that were demonstrably public on or before the analysis date.
2. **Honestly evaluated** against simple quantitative and single-prompt LLM baselines over a fixed, pre-registered universe and date grid, after Indian delivery transaction costs and short-term capital gains tax.
3. **Publicly explained** on a static, zero-server website showing only delayed historical runs (at least **45 days old**) in plain English for non-traders, with full evidence citations and both winning and losing calls.

**"Good calls" is a hypothesis to test, never a claim to assume.** A well-documented negative or null result (e.g., multi-agent debate adds cost without beating buy-and-hold or a single-prompt baseline) is an acceptable and valuable portfolio outcome. A cherry-picked or tuned positive result is not.

---

## 2. Target Users
| User Group | Need | How This Project Serves Them |
|---|---|---|
| **Technical Reviewers / ML & Quant Interviewers** | Evidence of engineering rigor: no look-ahead leakage, clean vendor abstraction, deterministic tests, statistical honesty (CIs, transaction costs, cutoff labeling, negative results shown). | Open-source fork with `tests/` proving point-in-time integrity, pre-registered `docs/EVAL.md`, full grid results, and `docs/UPSTREAM_DIFF.md`. |
| **Non-Trader Readers (Public Website Visitors)** | Understand how AI agents debate an Indian company's financials, news, and risks—without market jargon, live tips, or hype. | Static website with plain-English explanations, Bull vs. Bear debate summaries, Risk view, source links, and what actually happened afterwards (45+ days later). |
| **Author (CS Student / Researcher)** | Reproducible, zero-cost (free LLM tier) research testbed with a forward paper-trading log that cannot be retroactively edited. | Local CLI/backtest runner, manual filing inbox parser, commit-hash forward log, and static JSON exporter. |

---

## 3. Scope
### In Scope
- **Asset Class & Universe:** 10 liquid NSE large-cap equities across distinct sectors (fixed in `docs/EVAL.md` before any backtest), plus **personal live single-stock mode** allowing any `.NS` / `.BO` stock to be analyzed locally on demand.
- **Point-in-Time India Data Layer:** Extending upstream's `tradingagents/dataflows/` vendor interface with:
  - Official quarterly and annual financial results parsed from manually downloaded XBRL filings (storing exact broadcast timestamp, standalone vs. consolidated, audited vs. unaudited, and restatements as versioned records).
  - Promoter shareholding & pledging disclosures from official XBRL shareholding filings.
  - NSE trading holiday calendar and 15:30 IST market-close awareness.
  - Corporate actions (splits, bonuses, dividends) and split-adjusted vs. reported-unit reconciliation.
  - RBI monetary policy / CPI / macro data from official public RBI channels.
  - Dated Indian financial/macro news (evaluating GDELT DOC 2.0 and RSS/search alternatives).
  - Empirical measurement of StockTwits/Reddit coverage for Indian tickers (disabling social sentiment if sparse).
- **Evaluation Harness:** Fixed-grid backtesting + forward paper-trading log with cryptographic hash commitments, Indian delivery costs/taxes, confidence intervals, and ablations.
- **Static Public Website:** Exported JSON + static HTML/JS/CSS hosted on a free tier (deployed only after project completion when approved by the author), displaying only runs $\ge 45$ days old, never republishing raw exchange/vendor datasets.

### Future Scope (Post-v1 Roadmap, Out of Scope for Phases 1–6)
- **Single-Stock On-Demand Viewer:** Local UI/CLI view to inspect any single `.NS`/`.BO` stock run privately with optional ad-hoc XBRL upload.
- **Indian Futures & Options (F&O) Extension (Phase 7+):** Separate research track for index/stock derivatives (NSE F&O lot sizes, expiry calendars, option chain / IV / PCR / futures roll & basis, F&O ban status, and F&O-specific STT/margin rules) once the cash-equity core is evaluated and stable.

### Explicit Non-Goals (v1 Cash Equities)
- **Not investment advice or a live advisory service:** No public live analysis, no public buy/sell signals, no price targets (`Entry Price` / `Stop Loss` suppressed on public outputs), no "you should buy" language.
- **No automated scraping of prohibited sites:** No `nsepython`, `jugaad-data`, `nselib`, or `screener.in` scraping, and no automated mass-scraping of BSE/Yahoo HTML portals.
- **No broker integration or order execution:** No Trackk demat API assumptions, no order routing, no live portfolio management.
- **No paid LLM APIs or paid hosting** without explicit prior user approval.
- **No separate MCP server** unless a concrete architectural need arises (none exists in Phase 0; extending `router.py` is simpler and cleaner).
- **No intraday / F&O / small-cap coverage in v1** (F&O deferred to Phase 7+ after equity core completes).

---

## 4. Success Criteria
1. **Leakage-Free Data Guarantee:** Automated unit tests (`pytest`) prove that no filing, shareholding pattern, news item, macro print, or memory reflection published/resolved *after* `trade_date` (or after 15:30 IST cutoff where applicable) can reach any agent.
2. **Traceability & Honest Missingness:** Every numeric claim in generated reports traces to a source record (or explicit `DATA_UNAVAILABLE` / `NO_DATA_AVAILABLE` notice), stored in INR and displayed in ₹ crore where appropriate, respecting Indian FY (April–March).
3. **Complete, Pre-Registered Evaluation:** All 10 stocks × fixed date grid executed across all baselines and ablations without dropping losing runs, reporting post-cost/post-tax alpha, hit rates, drawdowns, turnover, rating distribution, run-to-run variance, and 95% confidence intervals, explicitly separating pre-cutoff vs. post-cutoff/forward evidence.
4. **Compliant Static Public Site:** Live free-tier static site showing all grid runs $\ge 45$ days old, research-only disclaimer on every page, zero exposed API keys, zero raw vendor data redistribution, and mobile-friendly plain-English presentation.
5. **Reproducible Engineering:** Clean CI (ruff + pytest + clean-install smoke check), minimal upstream diff documented in `docs/UPSTREAM_DIFF.md`, Apache-2.0 license and author attribution intact.
