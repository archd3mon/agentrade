"""Quantitative evaluation metrics, Indian post-cost/tax alpha, CIs, and cutoff labeling."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from tradingagents.india.costs import IndiaDeliveryCostModel

RATINGS_ORDER = ("Buy", "Overweight", "Hold", "Underweight", "Sell", "REVIEW")
LONG_RATINGS = frozenset({"Buy", "Overweight"})
SHORT_RATINGS = frozenset({"Underweight", "Sell"})


def classify_cutoff(
    trade_date: str,
    model_cutoff_date: str | None,
    *,
    is_forward: bool = False,
) -> str:
    """Label each cell as FORWARD, POST_CUTOFF, or PRE_CUTOFF."""
    if is_forward:
        return "FORWARD"
    if not model_cutoff_date:
        return "PRE_CUTOFF"
    return "POST_CUTOFF" if str(trade_date) > str(model_cutoff_date) else "PRE_CUTOFF"


@dataclass(frozen=True)
class CellOutcome:
    ticker: str
    trade_date: str
    rating: str
    gross_return: float
    bench_return: float
    holding_days: int = 20
    entry_date: str = ""
    exit_date: str = ""
    cutoff_status: str = "POST_CUTOFF"
    always_invested: bool = False

    @property
    def gross_alpha(self) -> float:
        return self.gross_return - self.bench_return


def compute_cell_net_return(
    gross_return: float,
    rating: str,
    *,
    cost_model: IndiaDeliveryCostModel | None = None,
    always_invested: bool = False,
) -> tuple[float, bool]:
    """Map a cell rating/position to ``(net_return, traded)``.

    Passive buy-and-hold benchmarks set ``always_invested=True`` and stay 100%
    invested with zero periodic turnover or charges. Active strategy calls enter
    a long delivery position (paying statutory charges + STCG) only on ``Buy``
    or ``Overweight``; ``Hold``, ``Underweight``, ``Sell``, and ``REVIEW`` stay
    in cash (0.0 return, 0 turnover, 0 charges/tax).
    """
    if always_invested:
        return float(gross_return), False
    if rating in LONG_RATINGS:
        model = cost_model or IndiaDeliveryCostModel()
        return model.net_return(float(gross_return), traded=True, apply_stcg=True), True
    return 0.0, False


@dataclass(frozen=True)
class RatingMetrics:
    rating: str
    count: int
    hit_rate: float | None
    mean_gross_alpha: float


@dataclass
class EvalReport:
    label: str
    n_cells: int
    n_dates: int
    cutoff_counts: dict[str, int]
    rating_distribution: dict[str, int]
    turnover: float
    mean_gross_alpha_vs_bench: float
    mean_net_return: float
    mean_net_alpha_vs_bench: float
    mean_net_alpha_vs_stock_bh: float
    net_alpha_ci95_low: float | None
    net_alpha_ci95_high: float | None
    max_drawdown: float
    by_rating: dict[str, RatingMetrics] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "n_cells": self.n_cells,
            "n_dates": self.n_dates,
            "cutoff_counts": self.cutoff_counts,
            "rating_distribution": self.rating_distribution,
            "turnover": round(self.turnover, 4),
            "mean_gross_alpha_vs_bench": round(self.mean_gross_alpha_vs_bench, 6),
            "mean_net_return": round(self.mean_net_return, 6),
            "mean_net_alpha_vs_bench": round(self.mean_net_alpha_vs_bench, 6),
            "mean_net_alpha_vs_stock_bh": round(self.mean_net_alpha_vs_stock_bh, 6),
            "net_alpha_ci95_low": None if self.net_alpha_ci95_low is None else round(self.net_alpha_ci95_low, 6),
            "net_alpha_ci95_high": None if self.net_alpha_ci95_high is None else round(self.net_alpha_ci95_high, 6),
            "max_drawdown": round(self.max_drawdown, 6),
            "by_rating": {
                k: {
                    "count": v.count,
                    "hit_rate": None if v.hit_rate is None else round(v.hit_rate, 4),
                    "mean_gross_alpha": round(v.mean_gross_alpha, 6),
                }
                for k, v in self.by_rating.items()
            },
        }


def compute_max_drawdown(period_returns: list[float]) -> float:
    """Compute maximum peak-to-trough drawdown over sequential equal-weight period returns."""
    if not period_returns:
        return 0.0
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in period_returns:
        equity *= 1.0 + r
        if equity > peak:
            peak = equity
        dd = (equity - peak) / peak
        if dd < max_dd:
            max_dd = dd
    return max_dd


def date_clustered_bootstrap_ci(
    by_date_values: dict[str, list[float]],
    *,
    n_boot: int = 10_000,
    seed: int = 42,
) -> tuple[float | None, float | None]:
    """95% bootstrap CI resampling whole ``trade_date`` clusters to respect cross-sectional correlation."""
    dates = sorted(by_date_values.keys())
    if len(dates) < 2:
        return None, None
    rng = random.Random(seed)
    date_means = [sum(by_date_values[d]) / len(by_date_values[d]) for d in dates]
    k = len(date_means)
    samples: list[float] = []
    for _ in range(n_boot):
        draw = [date_means[rng.randrange(k)] for _ in range(k)]
        samples.append(sum(draw) / k)
    samples.sort()
    lo_idx = max(0, int(0.025 * n_boot))
    hi_idx = min(n_boot - 1, int(0.975 * n_boot))
    return samples[lo_idx], samples[hi_idx]


def evaluate_cells(
    cells: list[CellOutcome],
    *,
    label: str,
    cost_model: IndiaDeliveryCostModel | None = None,
    n_boot: int = 10_000,
    seed: int = 42,
) -> EvalReport:
    """Score a grid of cells under Indian delivery costs, STCG tax, and date-clustered CIs."""
    model = cost_model or IndiaDeliveryCostModel()
    if not cells:
        return EvalReport(
            label=label,
            n_cells=0,
            n_dates=0,
            cutoff_counts={},
            rating_distribution={},
            turnover=0.0,
            mean_gross_alpha_vs_bench=0.0,
            mean_net_return=0.0,
            mean_net_alpha_vs_bench=0.0,
            mean_net_alpha_vs_stock_bh=0.0,
            net_alpha_ci95_low=None,
            net_alpha_ci95_high=None,
            max_drawdown=0.0,
        )

    cutoff_counts = dict(Counter(c.cutoff_status for c in cells))
    rating_dist = dict(Counter(c.rating for c in cells))

    net_returns: list[float] = []
    net_alphas_bench: list[float] = []
    net_alphas_stock_bh: list[float] = []
    gross_alphas: list[float] = []
    traded_flags: list[int] = []
    by_date_net_ret: dict[str, list[float]] = defaultdict(list)
    by_date_net_alpha: dict[str, list[float]] = defaultdict(list)
    grouped_rating: dict[str, list[CellOutcome]] = defaultdict(list)

    for c in cells:
        net_ret, is_traded = compute_cell_net_return(
            c.gross_return,
            c.rating,
            cost_model=model,
            always_invested=c.always_invested,
        )
        traded_flags.append(1 if is_traded else 0)
        net_alpha_b = net_ret - c.bench_return
        net_alpha_s = net_ret - c.gross_return
        net_returns.append(net_ret)
        net_alphas_bench.append(net_alpha_b)
        net_alphas_stock_bh.append(net_alpha_s)
        gross_alphas.append(c.gross_alpha)
        by_date_net_ret[c.trade_date].append(net_ret)
        by_date_net_alpha[c.trade_date].append(net_alpha_b)
        grouped_rating[c.rating].append(c)

    by_rating: dict[str, RatingMetrics] = {}
    for rating in [r for r in RATINGS_ORDER if r in grouped_rating] + [
        r for r in grouped_rating if r not in RATINGS_ORDER
    ]:
        items = grouped_rating[rating]
        if rating in LONG_RATINGS:
            hits = sum(1 for x in items if x.gross_alpha > 0) / len(items)
        elif rating in SHORT_RATINGS:
            hits = sum(1 for x in items if x.gross_alpha < 0) / len(items)
        else:
            hits = None
        by_rating[rating] = RatingMetrics(
            rating=rating,
            count=len(items),
            hit_rate=hits,
            mean_gross_alpha=sum(x.gross_alpha for x in items) / len(items),
        )

    ordered_dates = sorted(by_date_net_ret.keys())
    period_returns = [sum(by_date_net_ret[d]) / len(by_date_net_ret[d]) for d in ordered_dates]
    ci_lo, ci_hi = date_clustered_bootstrap_ci(by_date_net_alpha, n_boot=n_boot, seed=seed)

    n = len(cells)
    return EvalReport(
        label=label,
        n_cells=n,
        n_dates=len(ordered_dates),
        cutoff_counts=cutoff_counts,
        rating_distribution=rating_dist,
        turnover=sum(traded_flags) / n,
        mean_gross_alpha_vs_bench=sum(gross_alphas) / n,
        mean_net_return=sum(net_returns) / n,
        mean_net_alpha_vs_bench=sum(net_alphas_bench) / n,
        mean_net_alpha_vs_stock_bh=sum(net_alphas_stock_bh) / n,
        net_alpha_ci95_low=ci_lo,
        net_alpha_ci95_high=ci_hi,
        max_drawdown=compute_max_drawdown(period_returns),
        by_rating=by_rating,
    )


def compute_run_variance(runs: list[list[CellOutcome]]) -> dict[str, float]:
    """Measure rating agreement rate and alpha dispersion across repeated runs on the same cells."""
    if len(runs) < 2:
        return {"n_shared_cells": 0, "exact_rating_agreement": 1.0, "mean_alpha_std": 0.0}
    cost = IndiaDeliveryCostModel()
    by_cell: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for run in runs:
        for c in run:
            net_ret, _ = compute_cell_net_return(
                c.gross_return,
                c.rating,
                cost_model=cost,
                always_invested=c.always_invested,
            )
            net_a = net_ret - c.bench_return
            by_cell[(c.ticker, c.trade_date)].append((c.rating, net_a))

    shared = [v for v in by_cell.values() if len(v) == len(runs)]
    if not shared:
        return {"n_shared_cells": 0, "exact_rating_agreement": 0.0, "mean_alpha_std": 0.0}

    agreements = sum(1 for vals in shared if len({r for r, _ in vals}) == 1)
    stds: list[float] = []
    for vals in shared:
        alphas = [a for _, a in vals]
        mean_a = sum(alphas) / len(alphas)
        var = sum((a - mean_a) ** 2 for a in alphas) / (len(alphas) - 1)
        stds.append(math.sqrt(var))

    return {
        "n_shared_cells": len(shared),
        "exact_rating_agreement": agreements / len(shared),
        "mean_alpha_std": sum(stds) / len(stds),
    }
