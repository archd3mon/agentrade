# Evaluation Protocol (Pre-Registered Before Any Results)

> **Rule:** This protocol is fixed in Phase 0 before running any backtest or viewing any outcome. Changing the universe, date grid, horizon, cost model, or primary metric after seeing results requires explicit user approval and a dated protocol amendment.

---

## 1. Fixed 10-Stock Universe (Pre-Registered)

10 liquid Nifty 50 constituents spanning distinct sectors, chosen for high liquidity, clean BSE XBRL coverage, and representation of both Ind-AS general and banking taxonomies:

| # | NSE Ticker | BSE Code | Company | Sector | XBRL Taxonomy |
|---|---|---|---|---|---|
| 1 | `RELIANCE.NS` | `500325` | Reliance Industries Ltd. | Energy / Telecom / Retail | Ind-AS General |
| 2 | `TCS.NS` | `532540` | Tata Consultancy Services Ltd. | IT Services | Ind-AS General |
| 3 | `HDFCBANK.NS` | `500180` | HDFC Bank Ltd. | Banking (Private) | Banking / RBI |
| 4 | `SBIN.NS` | `500112` | State Bank of India | Banking (PSU) | Banking / RBI |
| 5 | `BHARTIARTL.NS` | `532454` | Bharti Airtel Ltd. | Telecom | Ind-AS General |
| 6 | `ITC.NS` | `500875` | ITC Ltd. | FMCG | Ind-AS General |
| 7 | `LT.NS` | `500510` | Larsen & Toubro Ltd. | Capital Goods / Infrastructure | Ind-AS General |
| 8 | `SUNPHARMA.NS` | `524715` | Sun Pharmaceutical Industries Ltd. | Pharmaceuticals | Ind-AS General |
| 9 | `M&M.NS` | `500520` | Mahindra & Mahindra Ltd. | Automobiles | Ind-AS General |
| 10 | `BAJFINANCE.NS` | `500034` | Bajaj Finance Ltd. | NBFC / Financial Services | Ind-AS NBFC |

*(Confirmed & frozen at Phase 0 completion on 2026-12-25. Exact resolved NSE dates: **Dev** = `2026-01-01`, `2026-02-02`, `2026-03-02`, `2026-04-01`; **Held-Out** = `2026-05-04`, `2026-06-01`, `2026-07-01`, `2026-08-03`, `2026-09-01`, `2026-10-01`. Primary free-tier model: `gemini-3.5-flash-lite`, verified cutoff `2026-03-31` -> all 60 Held-Out cells and `2026-04-01` are strictly `POST_CUTOFF`.)*

---

## 2. Date Grid, Splits & Knowledge-Cutoff Labeling

### Knowledge-Cutoff Discipline
LLMs can memorize historical price moves and earnings surprises from pre-training data. Every backtest cell MUST be tagged with:
- `model_id` and `model_cutoff_date` (verified from provider documentation at run time).
- `cutoff_status`:
  - `PRE_CUTOFF`: `trade_date <= model_cutoff_date` — **cannot** be treated as causal evidence of generalization; reported only as sanity/sanity-ablation diagnostics.
  - `POST_CUTOFF`: `trade_date > model_cutoff_date` (and settled before today).
  - `FORWARD`: Live-date paper call logged with a public SHA-256 commitment before the holding window trades.

**Only `POST_CUTOFF` and `FORWARD` results count as evidence.**

### Proposed Grid (Sized for Free-Tier LLM Quotas)
- **Development Period (prompt/parser tuning only):**
  - 4 monthly observation dates (e.g., first NSE trading day of **Jan, Feb, Mar, Apr 2026**) × 10 tickers = **40 cells** (or a 20-cell subset during rapid iteration).
  - Used only to verify XBRL parsing, prompt formatting, and cost accounting—never to optimize hyperparameters for alpha.
- **Held-Out Evaluation Period (run ONCE after system freeze):**
  - **Post-cutoff historical grid:** 6 monthly dates (e.g., first NSE trading day of **May, Jun, Jul, Aug, Sep, Oct 2026**, settling by mid-Nov/Dec 2026) × 10 tickers = **60 cells**. *(Exact cutoff boundary depends on the selected free-tier model's published knowledge cutoff—verified and locked before Phase 4.)*
  - **Forward Paper-Trading Log:** Weekly or bi-weekly runs starting as soon as Phase 3 stabilizes (`>= 4` dates × 10 tickers = 40+ forward cells over 8 weeks).

### Holding Horizon & Entry/Exit Convention
- **Entry:** First NSE close *strictly after* `trade_date` (matching upstream `settlement.py`: a run dated `trade_date` may read news/filings up to `15:30 IST` on `trade_date` or post-close news if noted, so entry at $T+1$ close avoids same-day close leakage).
- **Primary Horizon (Challenge / Proposal to Confirm):** **20 NSE trading days** (~1 calendar month), matching quarterly fundamental + RBI macro horizons and preventing 5-day delivery round-trip costs (~0.23% + STCG) from dominating the signal. Upstream's `5 trading days` is reported as a secondary diagnostic only if requested.

---

## 3. Indian Transaction Cost & Tax Model

Every simulated directional trade (`Buy`/`Overweight` = long 1 unit; `Sell`/`Underweight` = cash/avoid in long-only delivery, or `-1` benchmark-relative notional in symmetric alpha; `Hold` = 0 turnover) applies explicit Indian equity delivery charges (zero-brokerage discount broker baseline, e.g. ₹0 equity delivery brokerage, or configurable brokerage):

| Component | Side | Rate | Basis |
|---|---|---|---|
| **STT (Securities Transaction Tax)** | Buy & Sell | `0.10%` each side | Trade value |
| **Stamp Duty** | Buy only | `0.015%` | Buy value |
| **NSE Exchange Transaction Charge** | Buy & Sell | `0.00325%` each side | Trade value |
| **SEBI Turnover Fee** | Buy & Sell | `0.0001%` (₹10/Cr) each side | Trade value |
| **GST** | Buy & Sell | `18%` | Applied to `(Brokerage + Exchange + SEBI)` |
| **DP Charges** | Sell only | ₹15.93 (₹13.50 + 18% GST) | Fixed per sell script (modeled on a ₹1,00,000 reference lot = ~`0.016%`, or reported per-lot) |
| **Total Round-Trip Pre-Tax Cost** | Buy + Sell | **~0.238% (23.8 bps)** on ₹1L lot (~22.2 bps ex-DP) | Sensitivity also checked at 50 bps (including slippage/impact). |
| **STCG Tax** | Net Profit (<12 mo) | **20.8%** (`20%` + `4%` cess) | Applied to positive net realized gains (loss carry-forward noted). |

---

## 4. Baselines & Ablations (Same Grid, Same Dates)

### Baselines (5)
1. **Nifty 50 Buy-and-Hold (`^NSEI`):** Passive index return over the exact same `[entry, exit]` sessions.
2. **Stock Buy-and-Hold (Equal-Weight Universe):** Always-long each of the 10 stocks over `[entry, exit]`.
3. **Simple Momentum Rule:** Long if 20-day return > 60-day return (or close > 50-DMA) as of `trade_date`, else Hold/Cash.
4. **Random Rating Null:** 1,000 Monte Carlo draws sampling ratings from (a) uniform `{Buy, Overweight, Hold, Underweight, Sell}` and (b) the empirical rating frequency emitted by the agent system (tests whether any apparent alpha comes purely from always saying "Buy" in a rising market!).
5. **Single-Prompt LLM:** One LLM call per `(ticker, trade_date)` given the exact same PIT data bundle (verified market snapshot + XBRL summary + shareholding + RBI macro + GDELT news) without multi-agent debate or reflection.

### Ablations (3 Arms, Same Grid & Model)
1. **Arm A — Upstream `v0.7.1` Unchanged:** Stock config + `.NS` ticker, `yfinance` prices/news only (Yahoo fundamentals withheld on historical dates).
2. **Arm B — Upstream + India PIT Data Layer:** Adds BSE XBRL results, Reg. 31 shareholding/pledging, NSE calendar, RBI macro, GDELT news (social gated by Phase 2 coverage test).
3. **Arm C — Upstream + India PIT Data + India Prompts & Risk Checks:** Adds India-aware analyst/risk/manager prompts (`₹ Cr`, FY Apr–Mar, pledge/audit checks).

---

## 5. Metrics & Statistical Rigor

For every arm and baseline, report:
1. **Gross & Net (Post-Cost, Post-Tax) Alpha** vs. `^NSEI` and vs. Stock Buy-and-Hold (mean & median).
2. **Hit Rate by Rating:** Fraction of `Buy`/`Overweight` calls with `alpha > 0` and `Sell`/`Underweight` calls with `alpha < 0` (against `^NSEI`). `Hold` and `REVIEW` reported separately with counts—never silently coerced.
3. **Rating Distribution:** Counts and percentages across `Buy`, `Overweight`, `Hold`, `Underweight`, `Sell`, `REVIEW`.
4. **Portfolio Risk & Turnover (Long-Only Strategy Simulation over Grid):** Annualized volatility, Sharpe (vs. RBI repo / 91-day T-bill proxy), **Maximum Drawdown**, and **Turnover**.
5. **Sample Size & Confidence Intervals:** `n` (total cells and effective independent date clusters), **95% Bootstrap CIs** clustered by `trade_date` (10,000 date-block resamples so cross-sectional correlation across 10 Nifty stocks on the same date does not falsely shrink CIs!).
6. **Run-to-Run Variance:** Re-run a fixed 10-cell subset (1 date × 10 stocks, or 2 dates × 5 stocks) **3 times** at the chosen temperature to measure rating flip rate and alpha dispersion.
7. **Token & Latency Audit:** Total LLM calls, prompt tokens, completion tokens, and wall-clock seconds per cell and per grid.

---

## 6. Forward Paper-Trading Log Protocol

As soon as Phase 3 is stable:
1. On each scheduled forward date `T` (after `15:30 IST` close):
   - Run the pipeline locally and store full outputs privately in `data/forward_private/` (git-ignored).
   - Compute `commitment_hash = SHA256(canonical_json({date, ticker, rating, decision_digest, model, config_hash}))`.
   - Append `(date, ticker, commitment_hash, model, git_sha)` to `data/forward_commitments.jsonl` and **commit + push to GitHub immediately** (public cryptographic timestamp proving the call existed on date `T`).
2. **Wait $\ge 45$ calendar days** (buffer over SEBI's 30-day rule).
3. Only after `today - date >= 45 days`, export the call, evidence summary, and realized `20d` outcome to `site/data/` and publish to the static site, where anyone can verify `SHA256` against the original git commit.

---

## 7. Free-Tier LLM Call & Token Budget

- Upstream `v0.7.1` full run per cell:
  - 4 analysts × (1–4 tool rounds + 1 report) ≈ 8–16 calls (or 6–10 if `social` is disabled and `max_tool_rounds=4`)
  - Bull + Bear (1 round = 2 calls) + Research Manager (1) + Trader (1) + 3 Risk Debaters (3) + Portfolio Manager (1) + Reflector (1) = 9 calls
  - **Estimated total per cell:** **~15–20 LLM calls** (at ~3k–8k tokens/call ≈ 60k–120k tokens/cell).
- **Phase 1 Gate:** Measure *exact* call count, input/output tokens, and wall-clock time on **1 `.NS` stock** before launching any multi-cell grid. If free-tier RPD (e.g., OpenRouter 50 RPD, Groq 100 RPD) cannot support 180 runs (3 ablations × 60 cells), either throttle over multi-day cached batches via `--run-id` resume or obtain explicit user approval for a scoped grid / Gemini AI Studio free project quota.

---

## 8. Protocol Amendment (2026-12-30): Cash / Avoid Position Scoring Fix

**Bug discovered on 2026-12-30:** `eval/metrics.py` (`evaluate_cells`, `compute_run_variance`), `eval/baselines.py` (`eval_random_null`), and `eval/export_site.py` (`_compute_net_outcome`) previously passed `traded=(rating in {"Buy", "Overweight"})` into `IndiaDeliveryCostModel.net_return()`. Because `net_return(..., traded=False)` returns `gross_return` unchanged, `Underweight`, `Sell`, `Hold`, and `REVIEW` cells—plus the `Hold` branch of `eval_momentum_rule`—were credited with 100% of the stock's holding-period return instead of `0.0%` cash. Meanwhile, passive `Nifty 50 Buy & Hold` and `Stock Buy & Hold` relied on `rating="Hold"` to remain 100% invested.

**Approved fix (2026-12-30):** Separated passive benchmarks (`CellOutcome.always_invested=True`, `position=1.0`, zero churn/cost/tax) from active strategy calls in `compute_cell_net_return()`:

| Strategy / Rating | Position Weight | Net Return & Cost Rule | Turnover |
|---|---|---|---|
| **Nifty 50 / Stock Buy & Hold** (`always_invested=True`) | `1.0` (always invested) | Index / stock gross return; zero periodic churn, charges, or tax | `0` |
| **`Buy` / `Overweight`** | `1.0` (long) | Stock return net of statutory delivery charges (~23.9 bps) + 20.8% STCG on gain | `1` |
| **`Hold` / `Underweight` / `Sell` / `REVIEW`** | `0.0` (cash / avoid) | `0.0%` return; zero delivery charges, zero STCG tax | `0` |

Directional hit rates (`gross_alpha > 0` for `Buy`/`Overweight`; `gross_alpha < 0` for `Underweight`/`Sell`; `None` for `Hold`/`REVIEW`) and `Random Null` draws follow the same cash mapping for non-long ratings.

**Before vs. After Re-Score (Computed 2026-12-30 From Saved Ratings, Zero LLM Calls):**

| Run / Baseline | Split (`n`) | Old Mean Net Ret | New Mean Net Ret | Old Net α vs Nifty | New Net α vs Nifty | Old Max DD | New Max DD |
|---|---|---|---|---|---|---|---|
| **Nifty 50 B&H** | Held-Out (`60`) | `-0.46%` | `-0.46%` | `0.00%` | `0.00%` | `-8.37%` | `-8.37%` |
| **Stock B&H** | Held-Out (`60`) | `-0.72%` | `-0.72%` | `-0.27%` | `-0.27%` | `-10.38%` | `-10.38%` |
| **Momentum Rule** | Held-Out (`60`) | `-0.80%` | **`-0.75%`** | `-0.34%` | **`-0.29%`** | `-10.51%` | **`-4.46%`** |
| **Single-prompt AI** | Held-Out (`60`) | `-0.95%` | **`-0.96%`** | `-0.49%` | **`-0.50%`** | `-11.24%` | **`-5.81%`** |
| **Nifty 50 B&H** | Dev (`40`) | `-2.48%` | `-2.48%` | `0.00%` | `0.00%` | `-14.93%` | `-14.93%` |
| **Stock B&H** | Dev (`40`) | `-2.62%` | `-2.62%` | `-0.14%` | `-0.14%` | `-15.96%` | `-15.96%` |
| **Momentum Rule** | Dev (`40`) | `-2.64%` | **`-0.45%`** | `-0.15%` | **`+2.03%`** | `-16.02%` | **`-1.79%`** |
| **Single-prompt AI** | Dev (`40`) | `-2.74%` | **`-1.05%`** | `-0.26%` | **`+1.43%`** | `-16.26%` | **`-4.53%`** |
| **Arm C (Agent Team)** | Dev (`10`) | `+5.66%` | **`+2.11%`** | `-0.15%` | **`-3.70%`** | `0.00%` | `0.00%` |
