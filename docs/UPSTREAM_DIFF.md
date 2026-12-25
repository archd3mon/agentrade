# Upstream Diff Tracker

Base upstream repository: `https://github.com/TauricResearch/TradingAgents`
Pinned tag: **`v0.7.1`** (`c4544913a14ed3df5f1ed7b9e8483270ce20682a`)
License: Apache-2.0 (original `LICENSE` preserved; original authors credited; no affiliation implied).

## Modified Upstream Files
| File | Change Summary | Phase |
|---|---|---|
| `.gitignore` | Added ignore rules for `data/inbox/`, `data/forward_private/`, `data/cache/`, `results/`, `*.sqlite*`, `*.db`, and `.env.*` (keeping `.env.example`). | Phase 1 |

## Added Project Files (Non-Core Docs / Tooling)
- `docs/PROBLEM.md`, `docs/RESEARCH.md`, `docs/ARCHITECTURE.md`, `docs/DATA.md`, `docs/EVAL.md`, `docs/PLAN.md`, `docs/RISKS.md`, `docs/PROGRESS.md`, `docs/UPSTREAM_DIFF.md`
- `scripts/measure_baseline_run.py`, `tests/test_measure_baseline.py` (Phase 1 baseline measurement & mocked unit test)
