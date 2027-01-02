# Upstream Diff Tracker

Base upstream repository: `https://github.com/TauricResearch/TradingAgents`
Pinned tag: **`v0.7.1`** (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`)
License: Apache-2.0 (original `LICENSE` preserved; original authors credited; no affiliation implied).

## Modified Upstream Files
| File | Change Summary | Phase |
|---|---|---|
| `.gitignore` | Added ignore rules for `data/inbox/`, `data/forward_private/`, `data/cache/`, `results/`, `*.sqlite*`, `*.db`, `.env.*` (keeping `.env.example`), and narrowed upstream `/site` to `/site/data/` so `site/` UI is tracked. | Phase 1 / 5 |
| `tradingagents/default_config.py` | Added `TRADINGAGENTS_INDIA_PIT_DB` override, `india_pit_db_path`, and `build_india_config()` (`holding_period_days=20`, India vendor chain, `"social"` disabled by default). Upstream `DEFAULT_CONFIG` defaults remain unchanged. | Phase 2 |
| `tradingagents/dataflows/router.py` | Registered `india_xbrl`, `gdelt`, `rbi_macro` in `VENDOR_METHODS` and added optional `india_enrichment` category (`get_shareholding_pattern`, `get_corporate_actions`). | Phase 2 |
| `tradingagents/agents/schemas.py` | Extended `_coerce_optional_float` to strip `₹` and `Rs.`. | Phase 2 |
| `tradingagents/agents/tools.py` | Added `@tool get_shareholding_pattern` and `@tool get_corporate_actions`. | Phase 2 |
| `tradingagents/agents/context.py` | Added `is_india_prompts_enabled()`, `get_india_domain_instruction(role)`, and offline `universe.json` name fallback in `build_instrument_context`. | Phase 3 |
| `tradingagents/agents/analysts/{fundamentals,market,news}_analyst.py` | Appended config-gated `get_india_domain_instruction(...)` (empty when `india_prompts=False`); added `INDIA_TOOLS` (`get_shareholding_pattern`, `get_corporate_actions`) in `fundamentals_analyst.py`. | Phase 3 |
| `tradingagents/graph/{setup,trading_graph}.py` | Wired `INDIA_TOOLS` for `fundamentals` when `india_prompts=True`; added offline historical `universe.json` identity check in `resolve_instrument_context`. | Phase 3 |
| `tradingagents/agents/{managers/*,trader/trader,risk_mgmt/*}.py` | Appended config-gated `get_india_domain_instruction(...)` (`manager`, `trader`, `risk`). | Phase 3 |
| `tradingagents/dataflows/symbols.py` | Allowed `&` in `_TICKER_PATH_RE` so NSE symbols like `M&M.NS` pass path-component validation. | Phase 4 |
| `README.md` | Replaced upstream US README with India PIT project documentation, honest results snapshot, compliance notice, and Apache-2.0 upstream attribution. | Phase 5 |

## Added Project Files
- Docs: `docs/PROBLEM.md`, `docs/RESEARCH.md`, `docs/ARCHITECTURE.md`, `docs/DATA.md`, `docs/EVAL.md`, `docs/PLAN.md`, `docs/RISKS.md`, `docs/PROGRESS.md`, `docs/UPSTREAM_DIFF.md`
- Reference data: `data/reference/universe.json`, `data/reference/nse_holidays.csv`
- India data layer: `tradingagents/india/{__init__.py,universe.py,calendar.py,costs.py,xbrl_parser.py,store.py,fundamentals.py,macro.py,news_gdelt.py}`
- Evaluation & Exporter: `tradingagents/eval/{__init__.py,metrics.py,baselines.py,cache.py,forward_log.py,export_site.py}`
- Static Website: `site/{index.html,styles.css,app.js,DESIGN.md}` + generated `site/data/*.json` (>=45d lag verified)
- Scripts: `scripts/measure_baseline_run.py`, `scripts/ingest_india_inbox.py`, `scripts/audit_social_coverage.py`, `scripts/inbox_status.py`, `scripts/run_eval_grid.py`, `scripts/export_site.py`
- Tests: `tests/test_measure_baseline.py`, `tests/test_india_universe_calendar_costs.py`, `tests/test_india_xbrl_and_store.py`, `tests/test_india_pit_leakage.py`, `tests/test_india_prompts.py`, `tests/test_inbox_status.py`, `tests/test_eval_harness.py`, `tests/test_export_site.py`
