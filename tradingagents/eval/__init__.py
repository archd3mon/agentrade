"""Evaluation, baselines, LLM caching, and forward paper-trading log for Indian equities."""

from tradingagents.eval.baselines import (
    DEV_MONTHS,
    HELD_OUT_MONTHS,
    MarketOutcome,
    build_eval_grid,
    eval_momentum_rule,
    eval_nifty_buy_and_hold,
    eval_random_null,
    eval_stock_buy_and_hold,
    fetch_cell_market_outcome,
    first_nse_trading_days_of_month,
    momentum_signal,
    run_single_prompt_llm_baseline,
)
from tradingagents.eval.cache import CachedChatModel, DiskLLMCache, cached_tier_clients
from tradingagents.eval.export_site import export_static_site_data, sanitize_public_text
from tradingagents.eval.forward_log import (
    MIN_PUBLIC_LAG_DAYS,
    commit_forward_call,
    compute_config_hash,
    filter_publishable_calls,
    verify_commitment,
)
from tradingagents.eval.metrics import (
    CellOutcome,
    EvalReport,
    RatingMetrics,
    classify_cutoff,
    compute_max_drawdown,
    compute_run_variance,
    date_clustered_bootstrap_ci,
    evaluate_cells,
)

__all__ = [
    "CachedChatModel",
    "CellOutcome",
    "DEV_MONTHS",
    "DiskLLMCache",
    "EvalReport",
    "HELD_OUT_MONTHS",
    "MIN_PUBLIC_LAG_DAYS",
    "MarketOutcome",
    "RatingMetrics",
    "build_eval_grid",
    "cached_tier_clients",
    "classify_cutoff",
    "commit_forward_call",
    "compute_config_hash",
    "compute_max_drawdown",
    "compute_run_variance",
    "date_clustered_bootstrap_ci",
    "eval_momentum_rule",
    "eval_nifty_buy_and_hold",
    "eval_random_null",
    "eval_stock_buy_and_hold",
    "evaluate_cells",
    "export_static_site_data",
    "fetch_cell_market_outcome",
    "filter_publishable_calls",
    "first_nse_trading_days_of_month",
    "momentum_signal",
    "run_single_prompt_llm_baseline",
    "sanitize_public_text",
    "verify_commitment",
]
