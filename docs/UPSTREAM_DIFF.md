# Upstream Diff Tracker

Base upstream repository: `https://github.com/TauricResearch/TradingAgents`
Pinned tag: **`v0.7.1`** (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`)
License: Apache-2.0 (original `LICENSE` preserved; original authors credited; no affiliation implied).

## Modified Upstream Files
| File | Change Summary | Phase |
|---|---|---|
| `.gitignore` | Added ignore rules for `data/inbox/`, `data/forward_private/`, `data/cache/`, `results/`, `*.sqlite*`, `*.db`, and `.env.*` (keeping `.env.example`). | Phase 1 |
| `tradingagents/default_config.py` | Added `TRADINGAGENTS_INDIA_PIT_DB` override, `india_pit_db_path`, and `build_india_config()` (`holding_period_days=20`, India vendor chain, `"social"` disabled by default). Upstream `DEFAULT_CONFIG` defaults remain unchanged. | Phase 2 |
| `tradingagents/dataflows/router.py` | Registered `india_xbrl`, `gdelt`, `rbi_macro` in `VENDOR_METHODS` and added optional `india_enrichment` category (`get_shareholding_pattern`, `get_corporate_actions`). | Phase 2 |
| `tradingagents/agents/schemas.py` | Extended `_coerce_optional_float` to strip `₹` and `Rs.`. | Phase 2 |
| `tradingagents/agents/tools.py` | Added `@tool get_shareholding_pattern` and `@tool get_corporate_actions`. | Phase 2 |

## Added Project Files
- Docs: `docs/PROBLEM.md`, `docs/RESEARCH.md`, `docs/ARCHITECTURE.md`, `docs/DATA.md`, `docs/EVAL.md`, `docs/PLAN.md`, `docs/RISKS.md`, `docs/PROGRESS.md`, `docs/UPSTREAM_DIFF.md`
- Reference data: `data/reference/universe.json`, `data/reference/nse_holidays.csv`
- India data layer: `tradingagents/india/{__init__.py,universe.py,calendar.py,costs.py,xbrl_parser.py,store.py,fundamentals.py,macro.py,news_gdelt.py}`
- Scripts: `scripts/measure_baseline_run.py`, `scripts/ingest_india_inbox.py`, `scripts/audit_social_coverage.py`
- Tests: `tests/test_measure_baseline.py`, `tests/test_india_universe_calendar_costs.py`, `tests/test_india_xbrl_and_store.py`, `tests/test_india_pit_leakage.py`
