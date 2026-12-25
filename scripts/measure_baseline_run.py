"""Measure an unchanged upstream v0.7.1 run on a single ticker.

Records LLM calls, token counts, wall-clock duration, rating, and data-gap
sentinels without modifying core graph/vendor behavior.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

from cli.stats_handler import StatsCallbackHandler
from tradingagents.dataflows.date_window import get_current_date
from tradingagents.default_config import build_default_config, build_india_config
from tradingagents.graph.trading_graph import TradingAgentsGraph


class RateLimitCallbackHandler(BaseCallbackHandler):
    """Thread-safe pacer so parallel LangGraph nodes respect free-tier RPM limits."""

    def __init__(self, min_interval_seconds: float = 0.0) -> None:
        super().__init__()
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def _pace(self) -> None:
        if self._min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait = self._next_allowed - now
            if wait > 0:
                time.sleep(wait)
                now = time.monotonic()
            self._next_allowed = now + self._min_interval

    def on_llm_start(self, serialized: dict[str, Any], prompts: list[str], **kwargs: Any) -> None:
        self._pace()

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[list[Any]], **kwargs: Any
    ) -> None:
        self._pace()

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
    max_retries: int = 8,
    temperature: float | None = 0.0,
    min_interval_seconds: float = 13.0,
    india_mode: bool = False,
    india_prompts: bool = False,
    pit_db_path: Path | None = None,
) -> dict[str, Any]:
    """Execute one unchanged v0.7.1 or India-configured run and return measured metrics."""
    config = build_india_config(india_prompts=india_prompts) if india_mode else build_default_config()
    config["llm_provider"] = provider
    config["quick_think_llm"] = quick_model
    config["deep_think_llm"] = deep_model
    config["llm_max_retries"] = max_retries
    config["checkpoint_enabled"] = True
    if temperature is not None:
        config["temperature"] = temperature
    config["results_dir"] = str(results_dir)
    config["data_cache_dir"] = str(results_dir / "cache")
    config["memory_log_path"] = str(results_dir / "trading_memory.md")
    if pit_db_path is not None:
        config["india_pit_db_path"] = str(pit_db_path)

    selected = config["india_default_analysts"] if india_mode else ("market", "social", "news", "fundamentals")
    stats = StatsCallbackHandler()
    pacer = RateLimitCallbackHandler(min_interval_seconds=min_interval_seconds)
    graph = TradingAgentsGraph(selected_analysts=selected, config=config, callbacks=[pacer, stats])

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
        "min_interval_seconds": min_interval_seconds,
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
    parser.add_argument(
        "--min-interval-seconds",
        type=float,
        default=13.0,
        help="Minimum seconds between LLM calls (default: 13.0 for 5 RPM free tier)",
    )
    parser.add_argument("--india", action="store_true", help="Use India PIT data vendors & 3 analysts")
    parser.add_argument("--india-prompts", action="store_true", help="Enable India domain prompts")
    parser.add_argument("--pit-db", default=None, help="Path to ingested India PIT SQLite database")
    args = parser.parse_args(argv)

    summary = run_baseline_measurement(
        args.ticker,
        args.date,
        provider=args.provider,
        quick_model=args.quick_model,
        deep_model=args.deep_model,
        results_dir=Path(args.results_dir),
        min_interval_seconds=args.min_interval_seconds,
        india_mode=args.india,
        india_prompts=args.india_prompts,
        pit_db_path=Path(args.pit_db) if args.pit_db else None,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
