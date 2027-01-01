# agentrade — Point-in-Time Multi-Agent Research for Indian Equities

> **Educational & Research Benchmark Only — Not Investment Advice.**
> This repository adapts [`TauricResearch/TradingAgents`](https://github.com/TauricResearch/TradingAgents) (pinned at Python **`v0.7.1`**, Apache-2.0) to Indian listed equities (`.NS` / `.BO`). It is an independent portfolio and research project by [@archd3mon](https://github.com/archd3mon) with **no affiliation** with Tauric Research. No live signals, no price targets, and no broker API integration.

---

## Why This Fork Exists

In upstream `TradingAgents v0.7.1`, historical runs for non-US stocks withhold company financials because Yahoo Finance lacks exchange filing timestamps. Without point-in-time Indian filings, agents either fly blind or leak future information.

**`agentrade` adds a deterministic, point-in-time (PIT) India data layer and an honest evaluation harness:**

1. **Zero-Leakage India PIT Data (`tradingagents/india/`):**
   - **Official XBRL Filings (`xbrl_parser.py`, `store.py`):** Parses manually downloaded NSE/BSE Integrated Filing & Financial Result `.xml` filings (`Ind-AS General`, `Banking`, `NBFC Ind-AS`) and Reg. 31 Shareholding Patterns (`CF-*.csv` + `SHP_*.xml`). Values are stored canonically in INR and formatted in `₹ crore` (`Apr–Mar` FY), versioned by exact **Exchange Dissemination Time (`15:30 IST` NSE close cutoff)** so post-close or restated filings never leak backward.
   - **NSE Holiday Calendar & Delivery Cost Model (`calendar.py`, `costs.py`):** Enforces 2025–2026 NSE equity holidays (`NSE/CMTR/65587`, `71775`), `15:30 IST` session cutoff, statutory NSE cash-delivery charges (`~23.8 bps` round-trip on a ₹1L lot: STT, stamp duty, exchange/SEBI fees, GST, DP), and `20.8%` STCG tax on positive net gains.
   - **RBI Macro & Dated India News (`macro.py`, `news_gdelt.py`):** Official RBI policy repo rate / MoSPI CPI release-lag timeline plus paced GDELT DOC 2.0 news (`yfinance` local fallback).
   - **Honest Social Coverage Audit:** Empirical 10-stock test (`scripts/audit_social_coverage.py`) measured `0/10` valid Indian StockTwits/Reddit coverage, so `"social"` is disabled by default rather than letting models hallucinate sentiment.
   - **Strict Exchange Terms Compliance:** Zero scraping of `nseindia.com`, `bseindia.com`, or `screener.in` (`nsepython`/`jugaad-data`/`nselib` banned).

2. **Pre-Registered Evaluation & Forward Integrity (`tradingagents/eval/`):**
   - Fixed **10-stock NSE universe** (`RELIANCE`, `TCS`, `HDFCBANK`, `SBIN`, `BHARTIARTL`, `ITC`, `LT`, `SUNPHARMA`, `M&M`, `BAJFINANCE`) and **`20`-trading-day** holding horizon fixed in [`docs/EVAL.md`](docs/EVAL.md) before viewing outcomes.
   - Baselines (`Nifty 50 B&H`, `Stock B&H`, strict-PIT `Momentum 20d>60d & Close>50SMA`, `1,000x Random Null`, `Single-Prompt LLM`), ablations (`Arm A` upstream vs `Arm B` +India PIT data vs `Arm C` +India prompts), date-clustered bootstrap 95% CIs, SQLite LLM response cache (`DiskLLMCache`), and `PRE_CUTOFF` vs `POST_CUTOFF` vs `FORWARD` labeling.
   - **Cryptographic Forward Paper-Trading Log (`forward_log.py`):** Live calls are kept private (`data/forward_private/`, git-ignored) while canonical `SHA-256` digests are committed immediately (`data/forward_commitments.jsonl`).

3. **Delayed Static Public Website (`site/`, `export_site.py`):**
   - Plain HTML/CSS/JS static site built offline from exported JSON (zero backend, zero exposed API keys, zero raw Yahoo OHLCV redistribution).
   - Hard **45-day publication embargo** (15-day buffer over SEBI Circular `HO/47/17/12(11)2025-MRD-POD3/I/11107/2026`'s 30-day rule), price targets (`Entry Price` / `Stop Loss`) scrubbed, and all grid runs (winners + losers) shown.

---

## Architecture Overview

```
Manual NSE/BSE CSV & XBRL Inbox (data/inbox/)      Public Feeds (Local Only)
  └─ CF-Integrated-Filing / CF-SHP CSVs + .xml       ├─ Yahoo Finance OHLCV (auto_adjust)
                       │                             ├─ RBI MPC & CPI Release Timeline
                       ▼                             └─ GDELT DOC 2.0 News (cached)
             [scripts/ingest_india_inbox.py]
                       │
                       ▼
           [SQLite PIT Store: data/cache/india_pit.sqlite]
             Filter: broadcast_ts <= (trade_date, 15:30 IST)
                       │
                       ▼
        [LangGraph Agents (TradingAgents v0.7.1 + India Prompts)]
          Analysts (Market, News, XBRL) -> Bull/Bear -> Trader -> Risk -> PM
                       │
                       ▼
           [tradingagents/eval/ + export_site.py]
             ├─ baselines, ablations, Indian STT/STCG costs, bootstrap CIs
             └─ Export to site/data/ ONLY when age >= 45 days & no targets
```

---

## Honest Results Snapshot (In Progress)

> *"Good calls" is a hypothesis to test, never a claim to assume.*

All runs below use `gemini-3.5-flash-lite` (verified cutoff `2026-03-31`), `20`-trading-day holding windows, Indian delivery costs (`~23.88 bps` on active `Buy`/`Overweight` trades), `20.8%` STCG tax on positive net gains, and `0.00%` cash return on `Hold`/`Underweight`/`Sell` (per the `2026-12-30` [scoring fix](docs/EVAL.md)):

| Benchmark / Run | Split | Settled | Net Return | Net Alpha vs Nifty | Notes |
|---|---|---:|---:|---:|---|
| Nifty 50 Buy & Hold (`^NSEI`) | Dev (`Jan–Apr 2026`) | `40/40` | `-2.48%` | `0.00%` | Always invested; Max DD `-14.93%` |
| Equal-Weight Stock B&H | Dev (`Jan–Apr 2026`) | `40/40` | `-2.62%` | `-0.14%` | Always invested; 95% CI `[-1.11%, +0.81%]` |
| Momentum (`20d>60d & Close>50SMA`) | Dev (`Jan–Apr 2026`) | `40/40` | `-0.45%` | `+2.03%` | `3 Buy`, `37 Hold` (cash); null `p=0.063` |
| Single-Prompt LLM Baseline | Dev (`Jan–Apr 2026`) | `40/40` | `-1.05%` | `+1.43%` | `10 POST_CUTOFF`; null `p=0.649` |
| **Multi-Agent `Arm C` Smoke** | Dev (`2026-04-01`) | `10/10` | `+2.11%` | `-3.70%` | All `POST_CUTOFF`; `238` calls; null `p=0.772` |
| Nifty 50 Buy & Hold (`^NSEI`) | Held-Out (`May–Oct 2026`) | `60/60` | `-0.46%` | `0.00%` | Always invested; Max DD `-8.37%` |
| Equal-Weight Stock B&H | Held-Out (`May–Oct 2026`) | `60/60` | `-0.72%` | `-0.27%` | Always invested; 95% CI `[-1.41%, +0.91%]` |
| Momentum (`20d>60d & Close>50SMA`) | Held-Out (`May–Oct 2026`) | `60/60` | `-0.75%` | `-0.29%` | `12 Buy`, `48 Hold` (cash); null `p=0.635` |
| Single-Prompt LLM Baseline | Held-Out (`May–Oct 2026`) | `60/60` | `-0.96%` | `-0.50%` | All `POST_CUTOFF`; 95% CI `[-2.94%, +1.88%]`; null `p=0.775` |
| Multi-Agent `Arm C` (Debate + India PIT) | Held-Out (`May–Oct 2026`) | `60/60` | `-0.97%` | `-0.51%` | All `POST_CUTOFF`; 95% CI `[-2.13%, +0.79%]`; null `p=0.660` |
| Live Forward Paper Log (`fwd_20261228`) | Forward (`2026-12-28`) | `0/10` | — | — | `10` SHA-256 commitments logged; embargoed `<45d` |

---

## Case Study & Engineering Trade-Offs

1. **Point-in-time data beat prompt complexity:** Upstream withheld Yahoo fundamentals on past non-US dates because exchange release timestamps were unknown. Parsing official XBRL quarters and Reg. 31 shareholding files keyed to exact `Exchange Dissemination Time` closed the data gap with `100%` leakage test coverage (`50/50` quarters + `10` FY26 annuals).
2. **Evidence-gated ablation:** Measuring StockTwits and Reddit coverage across all `10` NSE large caps yielded `0/10` valid signal, so social sentiment was turned off rather than letting agents hallucinate retail mood.
3. **Catching evaluation bugs before making claims:** An audit on `2026-12-30` caught that `Hold`, `Underweight`, `Sell`, and Momentum's `Hold` branch were previously receiving `100%` stock return when `traded=False`. Separating passive buy-and-hold (`always_invested=True`) and scoring inactive/avoid calls at `0.00%` cash without re-running LLMs moved Held-Out single-prompt AI from `-0.49%` (`p=0.138`) to `-0.50%` vs Nifty (`p=0.775`, indistinguishable from random ratings).
4. **Honest static publication boundary:** [export_site.py](tradingagents/eval/export_site.py) enforces a `45`-day embargo (`>=15`-day buffer over SEBI's `30`-day education threshold), strips entry/target prices, and publishes winners and losers equally to a build-free Swiss editorial static UI ([site/](site/)).

Full per-phase logs, token budgets, and limitations are documented in [`docs/PROGRESS.md`](docs/PROGRESS.md) and [`docs/RISKS.md`](docs/RISKS.md).

---

## Quick Start (Local Development)

### 1. Environment & Tests
```powershell
uv venv .venv --python 3.11
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env  # Add your GOOGLE_API_KEY (never commit .env)

.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\python.exe -m pytest -q
```

### 2. Ingest Official NSE/BSE Filings (`data/inbox/`)
```powershell
# Move CSVs/XMLs from ~/Downloads, ingest with exact Exchange Dissemination Time, and inspect coverage:
.\.venv\Scripts\python.exe -m scripts.inbox_status --claim-downloads
```

### 3. Run Baselines, Cached LLM Grids & Export Static Site
```powershell
# Zero-LLM 2026 Indian price baselines:
.\.venv\Scripts\python.exe -m scripts.run_eval_grid --baselines-only --split dev

# Cached LLM run (resumable via --run-id and --max-cells):
.\.venv\Scripts\python.exe -m scripts.run_eval_grid --arm C --split dev --date 2026-04-01 --provider google --model gemini-3.5-flash-lite --model-cutoff 2026-03-31 --run-id dev_c_v1

# Export >=45-day-old JSON for the static site and preview locally:
.\.venv\Scripts\python.exe -m scripts.export_site
.\.venv\Scripts\python.exe -m http.server 8080 --directory site
```

---

## Key Documentation
- [`docs/PROBLEM.md`](docs/PROBLEM.md) — Goals, target audience, non-goals, and success criteria
- [`docs/RESEARCH.md`](docs/RESEARCH.md) — Upstream `v0.7.1` vs `v1.0.x`, SEBI 30-day rule, ToS audit
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — Module layout and static public boundary
- [`docs/DATA.md`](docs/DATA.md) — Field-by-field PIT data contract & manual download checklist
- [`docs/EVAL.md`](docs/EVAL.md) — Pre-registered 10-stock universe, splits, costs, and metrics
- [`docs/UPSTREAM_DIFF.md`](docs/UPSTREAM_DIFF.md) — Complete list of modified upstream files
- [`docs/PROGRESS.md`](docs/PROGRESS.md) — Measured runs, bugs caught, and token/latency logs

---

## Upstream Attribution & Citation

Built upon **`TauricResearch/TradingAgents` (`v0.7.1`)**, licensed under [Apache-2.0](LICENSE).

```bibtex
@misc{xiao2025tradingagentsmultiagentsllmfinancial,
      title={TradingAgents: Multi-Agents LLM Financial Trading Framework},
      author={Yijia Xiao and Edward Sun and Di Luo and Wei Wang},
      year={2025},
      eprint={2412.20138},
      archivePrefix={arXiv},
      primaryClass={q-fin.TR},
      url={https://arxiv.org/abs/2412.20138},
}
```
