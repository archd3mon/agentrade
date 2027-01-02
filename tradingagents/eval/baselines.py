"""Evaluation grid construction and non-agent / single-prompt baselines."""

from __future__ import annotations

import calendar
import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from tradingagents.agents.rating import parse_rating
from tradingagents.agents.tools import get_shareholding_pattern
from tradingagents.dataflows.router import route_to_vendor
from tradingagents.dataflows.vendors.yahoo.market import get_closes
from tradingagents.dataflows.vendors.yahoo.snapshot import build_verified_market_snapshot
from tradingagents.eval.metrics import (
    CellOutcome,
    EvalReport,
    compute_cell_net_return,
    evaluate_cells,
)
from tradingagents.india.calendar import is_nse_trading_day
from tradingagents.india.costs import IndiaDeliveryCostModel
from tradingagents.india.universe import IndianInstrument, load_universe
from tradingagents.memory import settlement

DEV_MONTHS: tuple[str, ...] = ("2026-01", "2026-02", "2026-03", "2026-04")
HELD_OUT_MONTHS: tuple[str, ...] = (
    "2026-05",
    "2026-06",
    "2026-07",
    "2026-08",
    "2026-09",
    "2026-10",
)


@dataclass(frozen=True)
class MarketOutcome:
    ticker: str
    trade_date: str
    stock_return: float
    bench_return: float
    holding_days: int
    exit_date: str


def first_nse_trading_days_of_month(months: tuple[str, ...] | list[str]) -> list[str]:
    """Return the first NSE trading day (YYYY-MM-DD) for each YYYY-MM month."""
    dates: list[str] = []
    for ym in months:
        year_s, month_s = ym.split("-")
        year, month = int(year_s), int(month_s)
        _, last_dom = calendar.monthrange(year, month)
        for day_num in range(1, last_dom + 1):
            candidate = date(year, month, day_num)
            if is_nse_trading_day(candidate):
                dates.append(candidate.isoformat())
                break
        else:
            raise ValueError(f"No NSE trading day found in month {ym}")
    return dates


def build_eval_grid(split: str = "dev") -> tuple[list[str], tuple[IndianInstrument, ...]]:
    """Return ``(trade_dates, universe)`` for ``dev``, ``held_out``, or ``all`` splits."""
    normalized = split.strip().lower()
    if normalized == "dev":
        months = DEV_MONTHS
    elif normalized in {"held_out", "held-out", "test"}:
        months = HELD_OUT_MONTHS
    elif normalized == "all":
        months = DEV_MONTHS + HELD_OUT_MONTHS
    else:
        raise ValueError(f"Unknown eval split {split!r}; expected 'dev', 'held_out', or 'all'")
    return first_nse_trading_days_of_month(months), load_universe()


def fetch_cell_market_outcome(
    ticker: str,
    trade_date: str,
    *,
    holding_days: int = 20,
    benchmark: str = "^NSEI",
) -> MarketOutcome | None:
    """Fetch realized stock and benchmark returns over ``holding_days`` after ``trade_date``."""
    raw, alpha, settled_days, exit_date = settlement.fetch_returns(
        ticker,
        trade_date,
        holding_days=holding_days,
        benchmark=benchmark,
    )
    if raw is None or alpha is None or settled_days is None or exit_date is None:
        return None
    bench_return = raw - alpha
    return MarketOutcome(
        ticker=ticker,
        trade_date=trade_date,
        stock_return=float(raw),
        bench_return=float(bench_return),
        holding_days=int(settled_days),
        exit_date=exit_date,
    )


def eval_nifty_buy_and_hold(
    outcomes: list[MarketOutcome],
    *,
    cutoff_status: str = "POST_CUTOFF",
    n_boot: int = 10_000,
    seed: int = 42,
) -> EvalReport:
    """Passive Nifty 50 buy-and-hold baseline (zero periodic churn)."""
    cells = [
        CellOutcome(
            ticker=o.ticker,
            trade_date=o.trade_date,
            rating="Hold",
            gross_return=o.bench_return,
            bench_return=o.bench_return,
            holding_days=o.holding_days,
            exit_date=o.exit_date,
            cutoff_status=cutoff_status,
            always_invested=True,
        )
        for o in outcomes
    ]
    return evaluate_cells(cells, label="Nifty 50 Buy & Hold (^NSEI)", n_boot=n_boot, seed=seed)


def eval_stock_buy_and_hold(
    outcomes: list[MarketOutcome],
    *,
    cutoff_status: str = "POST_CUTOFF",
    n_boot: int = 10_000,
    seed: int = 42,
) -> EvalReport:
    """Passive equal-weight buy-and-hold across the 10-stock universe (zero periodic churn)."""
    cells = [
        CellOutcome(
            ticker=o.ticker,
            trade_date=o.trade_date,
            rating="Hold",
            gross_return=o.stock_return,
            bench_return=o.bench_return,
            holding_days=o.holding_days,
            exit_date=o.exit_date,
            cutoff_status=cutoff_status,
            always_invested=True,
        )
        for o in outcomes
    ]
    return evaluate_cells(cells, label="Stock Buy & Hold (Equal Weight)", n_boot=n_boot, seed=seed)


def momentum_signal(ticker: str, trade_date: str) -> tuple[str, dict[str, float | None]]:
    """Compute point-in-time momentum rule strictly on closes ``<= trade_date``.

    Long (``Buy``) iff 20-session return > 60-session return AND last close > 50-session SMA.
    Otherwise ``Hold`` (0 turnover).
    """
    cutoff = date.fromisoformat(trade_date)
    start = (cutoff - timedelta(days=150)).isoformat()
    end_excl = (cutoff + timedelta(days=1)).isoformat()
    closes = get_closes(ticker, start, end_excl)
    if closes is None or closes.empty:
        return "Hold", {"ret_20d": None, "ret_60d": None, "sma_50": None, "last_close": None}

    if getattr(closes.index, "tz", None) is not None:
        closes = closes.tz_localize(None)
    closes = closes[closes > 0]
    closes = closes[closes.index.date <= cutoff]

    if len(closes) < 61:
        last_px = float(closes.iloc[-1]) if len(closes) > 0 else None
        return "Hold", {"ret_20d": None, "ret_60d": None, "sma_50": None, "last_close": last_px}

    last_close = float(closes.iloc[-1])
    px_20 = float(closes.iloc[-21])
    px_60 = float(closes.iloc[-61])
    ret_20d = (last_close - px_20) / px_20
    ret_60d = (last_close - px_60) / px_60
    sma_50 = float(closes.iloc[-50:].mean())

    rating = "Buy" if (ret_20d > ret_60d and last_close > sma_50) else "Hold"
    return rating, {
        "ret_20d": round(ret_20d, 6),
        "ret_60d": round(ret_60d, 6),
        "sma_50": round(sma_50, 4),
        "last_close": round(last_close, 4),
    }


def eval_momentum_rule(
    outcomes: list[MarketOutcome],
    *,
    cutoff_status: str = "POST_CUTOFF",
    n_boot: int = 10_000,
    seed: int = 42,
) -> tuple[EvalReport, list[dict[str, Any]]]:
    """Evaluate the 20d>60d + Close>50SMA momentum baseline on realized outcomes."""
    cells: list[CellOutcome] = []
    details: list[dict[str, Any]] = []
    for o in outcomes:
        rating, stats = momentum_signal(o.ticker, o.trade_date)
        cells.append(
            CellOutcome(
                ticker=o.ticker,
                trade_date=o.trade_date,
                rating=rating,
                gross_return=o.stock_return,
                bench_return=o.bench_return,
                holding_days=o.holding_days,
                exit_date=o.exit_date,
                cutoff_status=cutoff_status,
            )
        )
        details.append({"ticker": o.ticker, "trade_date": o.trade_date, "rating": rating, **stats})
    report = evaluate_cells(cells, label="Momentum Rule (20d>60d & Close>50SMA)", n_boot=n_boot, seed=seed)
    return report, details


def eval_random_null(
    outcomes: list[MarketOutcome],
    *,
    rating_weights: dict[str, float] | None = None,
    n_draws: int = 1_000,
    seed: int = 42,
    observed_net_alpha: float | None = None,
    cost_model: IndiaDeliveryCostModel | None = None,
) -> dict[str, Any]:
    """Run ``n_draws`` seeded Monte Carlo random-rating assignments to test luck vs skill."""
    if not outcomes:
        return {
            "mode": "empirical" if rating_weights else "uniform",
            "n_draws": n_draws,
            "n_cells": 0,
            "mean_net_alpha": 0.0,
            "std_net_alpha": 0.0,
            "p05_net_alpha": 0.0,
            "p95_net_alpha": 0.0,
            "p_value": None,
        }

    if rating_weights:
        population = list(rating_weights.keys())
        weights = [max(0.0, float(rating_weights[k])) for k in population]
        if sum(weights) <= 0:
            population = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
            weights = [1.0] * len(population)
        mode = "empirical"
    else:
        population = ["Buy", "Overweight", "Hold", "Underweight", "Sell"]
        weights = [1.0] * len(population)
        mode = "uniform"

    model = cost_model or IndiaDeliveryCostModel()
    long_set = {"Buy", "Overweight"}
    # Precompute net alpha per cell under active-long vs cash (Hold / Underweight / Sell).
    long_alphas = [
        compute_cell_net_return(o.stock_return, "Buy", cost_model=model)[0] - o.bench_return
        for o in outcomes
    ]
    cash_alphas = [
        compute_cell_net_return(o.stock_return, "Hold", cost_model=model)[0] - o.bench_return
        for o in outcomes
    ]

    rng = random.Random(seed)
    n_cells = len(outcomes)
    sim_means: list[float] = []
    for _ in range(n_draws):
        chosen = rng.choices(population, weights=weights, k=n_cells)
        total = 0.0
        for idx, r in enumerate(chosen):
            total += long_alphas[idx] if r in long_set else cash_alphas[idx]
        sim_means.append(total / n_cells)

    sim_means_sorted = sorted(sim_means)
    mean_val = sum(sim_means) / n_draws
    var_val = sum((x - mean_val) ** 2 for x in sim_means) / max(1, n_draws - 1)
    p05 = sim_means_sorted[max(0, int(0.05 * n_draws))]
    p95 = sim_means_sorted[min(n_draws - 1, int(0.95 * n_draws))]

    p_val: float | None = None
    if observed_net_alpha is not None:
        ge_count = sum(1 for x in sim_means if x >= observed_net_alpha)
        p_val = round((ge_count + 1) / (n_draws + 1), 4)

    return {
        "mode": mode,
        "n_draws": n_draws,
        "n_cells": n_cells,
        "mean_net_alpha": round(mean_val, 6),
        "std_net_alpha": round(math.sqrt(var_val), 6),
        "p05_net_alpha": round(p05, 6),
        "p95_net_alpha": round(p95, 6),
        "p_value": p_val,
    }


def _safe_vendor_call(fn, *args, **kwargs) -> str:
    try:
        res = fn(*args, **kwargs)
        return str(res) if res is not None else "DATA_UNAVAILABLE"
    except Exception as exc:
        return f"DATA_UNAVAILABLE ({type(exc).__name__}: {exc})"


def build_single_prompt_bundle(ticker: str, trade_date: str) -> str:
    """Assemble strictly point-in-time market, XBRL, shareholding, RBI, and GDELT context."""
    cutoff = date.fromisoformat(trade_date)
    seven_days_ago = (cutoff - timedelta(days=7)).isoformat()

    market_snap = _safe_vendor_call(build_verified_market_snapshot, ticker, trade_date, 30)
    fundamentals = _safe_vendor_call(route_to_vendor, "get_fundamentals", ticker, trade_date)
    shareholding = _safe_vendor_call(
        get_shareholding_pattern.invoke, {"ticker": ticker, "curr_date": trade_date}
    )
    repo_rate = _safe_vendor_call(route_to_vendor, "get_macro_indicators", "rbi_repo_rate", trade_date)
    cpi = _safe_vendor_call(route_to_vendor, "get_macro_indicators", "india_cpi_yoy", trade_date)
    news = _safe_vendor_call(route_to_vendor, "get_news", ticker, seven_days_ago, trade_date)

    return (
        f"Ticker: {ticker}\n"
        f"Analysis Date (15:30 IST cutoff): {trade_date}\n\n"
        f"=== MARKET SNAPSHOT ===\n{market_snap}\n\n"
        f"=== FUNDAMENTALS (XBRL / PIT) ===\n{fundamentals}\n\n"
        f"=== SHAREHOLDING PATTERN ===\n{shareholding}\n\n"
        f"=== RBI MACRO ===\n{repo_rate}\n{cpi}\n\n"
        f"=== NEWS (GDELT / VENDOR) ===\n{news}\n"
    )


def run_single_prompt_llm_baseline(
    ticker: str,
    trade_date: str,
    llm: Any,
    *,
    holding_days: int = 20,
) -> dict[str, Any]:
    """Single-prompt LLM baseline given the exact PIT India evidence bundle without multi-agent debate."""
    bundle = build_single_prompt_bundle(ticker, trade_date)
    system = (
        "You are an Indian equity research analyst operating on a strict point-in-time cutoff. "
        "Use ONLY the provided evidence bundle (amounts in ₹ crore, Indian FY Apr-Mar). "
        "Do not invent missing figures; if an item is marked unavailable or not available, treat it as unknown. "
        f"Choose one rating for a {holding_days}-trading-day horizon from: Buy, Overweight, Hold, Underweight, Sell. "
        "Open your response with exact formatting:\nRating: <Buy|Overweight|Hold|Underweight|Sell>\n"
        "Then summarize the 3 strongest supporting or opposing facts citing exact numbers from the bundle."
    )
    response = llm.invoke(
        [
            SystemMessage(content=system),
            HumanMessage(content=bundle),
        ]
    )
    text = str(getattr(response, "content", response) or "")
    rating = parse_rating(text)
    return {
        "ticker": ticker,
        "trade_date": trade_date,
        "rating": rating,
        "response_text": text,
        "bundle_chars": len(bundle),
    }
