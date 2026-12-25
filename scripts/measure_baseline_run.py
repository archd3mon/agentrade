"""Measure an unchanged upstream v0.7.1 run on a single ticker.

Records LLM calls, token counts, wall-clock duration, rating, and data-gap
sentinels without modifying core graph/vendor behavior.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from cli.stats_handler import StatsCallbackHandler
from tradingagents.dataflows.date_window import get_current_date
from tradingagents.default_config import build_default_config
from tradingagents.graph.trading_graph import TradingAgentsGraph

SENTINEL_MARKERS = (
    "withheld",
    "DATA_UNAVAILABLE",
    "NO_DATA_AVAILABLE",
    "unavailable",
    "not available",
    "No news found",
)


def summarize_gaps(final_state: dict[str, Any]) -> dict[str, list[str]]:
    """Scan analyst report fields for explicit upstream data-gap notices."""
    gaps: dict[str, list[str]] = {}
    for key in ("market_report", "fundamentals_report", "sentiment_report", "news_report"):
        text = str(final_state.get(key) or "")
        found = [marker for marker in SENTINEL_MARKERS if marker.lower() in text.lower()]
        if not text.strip():
            found.append("EMPTY_REPORT")
        if found:
            gaps[key] = found
    return gaps


def run_baseline_measurement(
    ticker: str,
    trade_date: str,
    *,
    provider: str = "google",
    quick_model: str = "gemini-3.8-flash",
    deep_model: str = "gemini-3.8-flash",
    results_dir: Path = Path("results/phase1_baseline"),
    max_retries: int = 6,
    temperature: float | None = 0.0,
) -> dict[str, Any]:
    """Execute one unchanged v0.7.1 run and return measured usage & outcome metrics."""
    config = build_default_config()
    config["llm_provider"] = provider
    config["quick_think_llm"] = quick_model
    config["deep_think_llm"] = deep_model
    config["llm_max_retries"] = max_retries
    if temperature is not None:
        config["temperature"] = temperature
    config["results_dir"] = str(results_dir)
    config["memory_log_path"] = str(results_dir / "trading_memory.md")

    stats = StatsCallbackHandler()
    graph = TradingAgentsGraph(config=config, callbacks=[stats])

    t0 = time.perf_counter()
    final_state, rating = graph.propagate(ticker, trade_date)
    wall_seconds = round(time.perf_counter() - t0, 2)

    report_dir = graph.save_reports(final_state, ticker, html=True)
    usage = stats.get_stats()
    gaps = summarize_gaps(final_state)

    summary = {
        "ticker": ticker,
        "trade_date": trade_date,
        "provider": provider,
        "quick_model": quick_model,
        "deep_model": deep_model,
        "rating": rating,
        "wall_seconds": wall_seconds,
        "llm_calls": usage["llm_calls"],
        "tokens_in": usage["tokens_in"],
        "tokens_out": usage["tokens_out"],
        "tokens_total": usage["tokens_in"] + usage["tokens_out"],
        "gaps_detected": gaps,
        "report_dir": str(report_dir),
        "memory_note": final_state.get("memory_note", ""),
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = results_dir / f"{ticker}_{trade_date}_metrics.json"
    metrics_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run unchanged v0.7.1 baseline on one ticker.")
    parser.add_argument("--ticker", default="RELIANCE.NS", help="Ticker symbol (default: RELIANCE.NS)")
    parser.add_argument("--date", default=get_current_date(), help="Analysis date YYYY-MM-DD")
    parser.add_argument("--provider", default="google", help="LLM provider (default: google)")
    parser.add_argument("--quick-model", default="gemini-3.8-flash", help="Quick-think model ID")
    parser.add_argument("--deep-model", default="gemini-3.8-flash", help="Deep-think model ID")
    parser.add_argument("--results-dir", default="results/phase1_baseline", help="Output directory")
    args = parser.parse_args(argv)

    summary = run_baseline_measurement(
        args.ticker,
        args.date,
        provider=args.provider,
        quick_model=args.quick_model,
        deep_model=args.deep_model,
        results_dir=Path(args.results_dir),
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
