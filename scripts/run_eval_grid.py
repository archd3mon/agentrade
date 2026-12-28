"""Run pre-registered Phase 4 baselines, ablations, and forward paper-trading cells."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from cli.stats_handler import StatsCallbackHandler
from scripts.measure_baseline_run import RateLimitCallbackHandler, summarize_gaps
from tradingagents.agents.rating import run_rating
from tradingagents.dataflows.config import set_config
from tradingagents.dataflows.symbols import safe_ticker_component
from tradingagents.default_config import build_default_config, build_india_config
from tradingagents.eval.baselines import (
    MarketOutcome,
    build_eval_grid,
    eval_momentum_rule,
    eval_nifty_buy_and_hold,
    eval_random_null,
    eval_stock_buy_and_hold,
    fetch_cell_market_outcome,
    run_single_prompt_llm_baseline,
)
from tradingagents.eval.cache import CachedChatModel, DiskLLMCache, cached_tier_clients
from tradingagents.eval.forward_log import commit_forward_call, compute_config_hash
from tradingagents.eval.metrics import CellOutcome, classify_cutoff, evaluate_cells
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.llm_clients.factory import create_tier_client

DEFAULT_OUT_DIR = Path("results/eval")
DEFAULT_CACHE_DB = Path("data/cache/llm_eval_cache.sqlite")


def _arm_config(arm: str, *, model: str | None, provider: str | None) -> tuple[dict[str, Any], tuple[str, ...]]:
    if arm == "A":
        cfg = build_default_config()
        cfg["holding_period_days"] = 20
        analysts = ("market", "social", "news", "fundamentals")
    elif arm == "B":
        cfg = build_india_config(india_prompts=False)
        analysts = tuple(cfg.get("india_default_analysts", ("market", "news", "fundamentals")))
    elif arm in {"C", "single_prompt"}:
        cfg = build_india_config(india_prompts=True)
        analysts = tuple(cfg.get("india_default_analysts", ("market", "news", "fundamentals")))
    else:
        raise ValueError(f"Unsupported arm: {arm}")

    if provider:
        cfg["llm_provider"] = provider
    if model:
        cfg["deep_think_llm"] = model
        cfg["quick_think_llm"] = model
    return cfg, analysts


def collect_market_outcomes(
    trade_dates: list[str],
    tickers: list[str],
    *,
    holding_days: int = 20,
) -> tuple[list[MarketOutcome], list[dict[str, str]]]:
    """Fetch realized market returns for settled cells; record unsettled/missing ones."""
    outcomes: list[MarketOutcome] = []
    skipped: list[dict[str, str]] = []
    for dt in trade_dates:
        for t in tickers:
            try:
                out = fetch_cell_market_outcome(t, dt, holding_days=holding_days, benchmark="^NSEI")
            except Exception as exc:
                skipped.append({"ticker": t, "trade_date": dt, "reason": f"{type(exc).__name__}: {exc}"})
                continue
            if out is None:
                skipped.append({"ticker": t, "trade_date": dt, "reason": "unsettled_window"})
            else:
                outcomes.append(out)
    return outcomes, skipped


def run_price_baselines(
    *,
    split: str,
    model_cutoff: str | None,
    holding_days: int = 20,
    out_dir: Path = DEFAULT_OUT_DIR,
    tickers_override: list[str] | None = None,
) -> dict[str, Any]:
    """Evaluate zero-LLM price baselines (Nifty B&H, Stock B&H, Momentum, Random Null)."""
    dates, universe = build_eval_grid(split)
    tickers = tickers_override or [inst.yf_ticker for inst in universe]
    outcomes, skipped = collect_market_outcomes(dates, tickers, holding_days=holding_days)

    cutoff_tag = "MIXED"
    if model_cutoff and dates:
        statuses = {classify_cutoff(d, model_cutoff) for d in dates}
        cutoff_tag = next(iter(statuses)) if len(statuses) == 1 else "MIXED"

    nifty = eval_nifty_buy_and_hold(outcomes, cutoff_status=cutoff_tag)
    stock_bh = eval_stock_buy_and_hold(outcomes, cutoff_status=cutoff_tag)
    momentum, momentum_details = eval_momentum_rule(outcomes, cutoff_status=cutoff_tag)
    rand_uniform = eval_random_null(
        outcomes,
        observed_net_alpha=momentum.mean_net_alpha_vs_bench,
    )

    payload = {
        "split": split,
        "holding_days": holding_days,
        "model_cutoff_date": model_cutoff,
        "trade_dates": dates,
        "tickers": tickers,
        "n_settled": len(outcomes),
        "n_skipped": len(skipped),
        "skipped": skipped,
        "reports": {
            "nifty_buy_and_hold": nifty.to_dict(),
            "stock_buy_and_hold": stock_bh.to_dict(),
            "momentum_rule": momentum.to_dict(),
            "random_uniform_null": rand_uniform,
        },
        "momentum_details": momentum_details,
        "outcomes": [
            {
                "ticker": o.ticker,
                "trade_date": o.trade_date,
                "stock_return": round(o.stock_return, 6),
                "bench_return": round(o.bench_return, 6),
                "holding_days": o.holding_days,
                "exit_date": o.exit_date,
            }
            for o in outcomes
        ],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"baselines_{split}.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def run_llm_arm(
    *,
    arm: str,
    split: str,
    model: str | None,
    provider: str | None,
    model_cutoff: str | None,
    min_interval_seconds: float,
    max_cells: int | None,
    repeat_index: int,
    run_id: str,
    cache_db: Path,
    out_dir: Path,
    holding_days: int = 20,
    is_forward: bool = False,
    tickers_override: list[str] | None = None,
    date_override: str | None = None,
) -> dict[str, Any]:
    """Execute an LLM ablation arm or single-prompt baseline with disk caching and resume."""
    if date_override:
        dates = [date_override]
        _, universe = build_eval_grid("dev")
    else:
        dates, universe = build_eval_grid(split)
    tickers = tickers_override or [inst.yf_ticker for inst in universe]

    cfg, analysts = _arm_config(arm, model=model, provider=provider)
    arm_work_dir = out_dir / "artifacts" / f"{run_id}_{arm}_{split}_r{repeat_index}"
    arm_work_dir.mkdir(parents=True, exist_ok=True)
    shared_vendor_cache = out_dir.parent / "vendor_cache"
    shared_vendor_cache.mkdir(parents=True, exist_ok=True)
    cfg["results_dir"] = str(arm_work_dir / "logs")
    cfg["data_cache_dir"] = str(shared_vendor_cache)
    cfg["memory_log_path"] = str(arm_work_dir / "trading_memory.md")
    cfg["checkpoint_enabled"] = False
    cfg_hash = compute_config_hash(cfg)
    model_id = str(cfg.get("deep_think_llm", "default"))
    set_config(cfg)

    cache = DiskLLMCache(cache_db)
    out_dir.mkdir(parents=True, exist_ok=True)
    records_path = out_dir / f"{run_id}_{arm}_{split}_r{repeat_index}.jsonl"
    reports_dir = out_dir / "reports" / f"{run_id}_{arm}_{split}_r{repeat_index}"
    reports_dir.mkdir(parents=True, exist_ok=True)

    completed_keys: set[tuple[str, str]] = set()
    existing_records: list[dict[str, Any]] = []
    if records_path.is_file():
        for line in records_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            existing_records.append(rec)
            completed_keys.add((rec["ticker"], rec["trade_date"]))

    planned_pairs = [(t, d) for d in dates for t in tickers if (t, d) not in completed_keys]
    if max_cells is not None:
        planned_pairs = planned_pairs[: max(0, max_cells)]

    for ticker, trade_date in planned_pairs:
        stats = StatsCallbackHandler()
        pacer = RateLimitCallbackHandler(min_interval_seconds=min_interval_seconds)
        t0 = time.monotonic()

        if arm == "single_prompt":
            client = create_tier_client(cfg, "quick", callbacks=[pacer, stats])
            cached_llm = CachedChatModel(
                client.get_llm(),
                cache,
                model_id=f"{cfg.get('llm_provider', 'unknown')}:{model_id}:single_prompt",
                repeat_index=repeat_index,
            )
            res = run_single_prompt_llm_baseline(ticker, trade_date, cached_llm, holding_days=holding_days)
            rating = res["rating"]
            decision_text = res["response_text"]
            gaps = {}
            report_payload: dict[str, Any] = {
                "ticker": ticker,
                "trade_date": trade_date,
                "arm": arm,
                "rating": rating,
                "final_trade_decision": decision_text,
            }
        else:
            with cached_tier_clients(cache, repeat_index=repeat_index):
                ta = TradingAgentsGraph(
                    selected_analysts=analysts,
                    debug=False,
                    config=cfg,
                    callbacks=[pacer, stats],
                )
                final_state, _ = ta.propagate(ticker, trade_date)
            rating = run_rating(final_state)
            decision_text = str(final_state.get("final_trade_decision") or "")
            gaps = summarize_gaps(final_state)
            inv_debate = final_state.get("investment_debate_state") or {}
            risk_debate = final_state.get("risk_debate_state") or {}
            report_payload = {
                "ticker": ticker,
                "trade_date": trade_date,
                "arm": arm,
                "rating": rating,
                "final_trade_decision": decision_text,
                "market_report": final_state.get("market_report", ""),
                "news_report": final_state.get("news_report", ""),
                "fundamentals_report": final_state.get("fundamentals_report", ""),
                "sentiment_report": final_state.get("sentiment_report", ""),
                "bull_history": inv_debate.get("bull_history", ""),
                "bear_history": inv_debate.get("bear_history", ""),
                "investment_plan": final_state.get("investment_plan", ""),
                "trader_investment_plan": final_state.get("trader_investment_plan", ""),
                "risk_judge_decision": risk_debate.get("judge_decision", ""),
                "risk_history": risk_debate.get("history", ""),
            }

        elapsed = round(time.monotonic() - t0, 2)
        outcome = None if is_forward else fetch_cell_market_outcome(ticker, trade_date, holding_days=holding_days)

        report_file = reports_dir / f"{safe_ticker_component(ticker)}_{trade_date}.json"
        report_file.write_text(
            json.dumps(
                {
                    **report_payload,
                    "gross_return": None if outcome is None else outcome.stock_return,
                    "bench_return": None if outcome is None else outcome.bench_return,
                    "exit_date": None if outcome is None else outcome.exit_date,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        record: dict[str, Any] = {
            "arm": arm,
            "split": split,
            "repeat_index": repeat_index,
            "ticker": ticker,
            "trade_date": trade_date,
            "rating": rating,
            "cutoff_status": classify_cutoff(trade_date, model_cutoff, is_forward=is_forward),
            "model_id": model_id,
            "model_cutoff_date": model_cutoff,
            "config_hash": cfg_hash,
            "llm_calls": stats.llm_calls,
            "tool_calls": stats.tool_calls,
            "tokens_in": stats.tokens_in,
            "tokens_out": stats.tokens_out,
            "wall_seconds": elapsed,
            "cache_hits": cache.hits,
            "cache_misses": cache.misses,
            "gaps": gaps,
            "gross_return": None if outcome is None else outcome.stock_return,
            "bench_return": None if outcome is None else outcome.bench_return,
            "exit_date": None if outcome is None else outcome.exit_date,
        }

        if is_forward:
            commit_forward_call(
                ticker=ticker,
                trade_date=trade_date,
                rating=rating,
                decision_text=decision_text,
                model_id=model_id,
                config_hash=cfg_hash,
                final_state_summary={"gaps": gaps, "llm_calls": stats.llm_calls},
            )

        with records_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        existing_records.append(record)

    settled_cells = [
        CellOutcome(
            ticker=r["ticker"],
            trade_date=r["trade_date"],
            rating=r["rating"],
            gross_return=float(r["gross_return"]),
            bench_return=float(r["bench_return"]),
            holding_days=holding_days,
            exit_date=str(r.get("exit_date") or ""),
            cutoff_status=str(r["cutoff_status"]),
        )
        for r in existing_records
        if r.get("gross_return") is not None and r.get("bench_return") is not None
    ]
    report = evaluate_cells(settled_cells, label=f"Arm {arm} ({split}, r={repeat_index})")

    empirical_counts = dict(Counter(r["rating"] for r in existing_records if r["rating"] != "REVIEW"))
    settled_outcomes = [
        MarketOutcome(
            ticker=c.ticker,
            trade_date=c.trade_date,
            stock_return=c.gross_return,
            bench_return=c.bench_return,
            holding_days=c.holding_days,
            exit_date=c.exit_date,
        )
        for c in settled_cells
    ]
    empirical_null = (
        eval_random_null(
            settled_outcomes,
            rating_weights=empirical_counts,
            observed_net_alpha=report.mean_net_alpha_vs_bench,
        )
        if settled_outcomes and empirical_counts
        else None
    )

    summary = {
        "run_id": run_id,
        "arm": arm,
        "split": split,
        "repeat_index": repeat_index,
        "n_records": len(existing_records),
        "n_settled": len(settled_cells),
        "report": report.to_dict(),
        "empirical_random_null": empirical_null,
        "cache": {"hits": cache.hits, "misses": cache.misses, "db_path": str(cache_db)},
        "records_path": str(records_path),
    }
    summary_path = out_dir / f"{run_id}_{arm}_{split}_r{repeat_index}_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Phase 4 Indian equity evaluation runner.")
    parser.add_argument("--baselines-only", action="store_true", help="Run zero-LLM price baselines only.")
    parser.add_argument("--arm", choices=["A", "B", "C", "single_prompt"], default="C")
    parser.add_argument("--split", choices=["dev", "held_out", "all"], default="dev")
    parser.add_argument("--model", default=None, help="Override deep & quick model name.")
    parser.add_argument("--provider", default=None, help="Override LLM provider.")
    parser.add_argument("--model-cutoff", default=None, help="Model cutoff YYYY-MM-DD for leakage labeling.")
    parser.add_argument("--min-interval-seconds", type=float, default=7.0)
    parser.add_argument("--max-cells", type=int, default=None)
    parser.add_argument("--repeat-index", type=int, default=0)
    parser.add_argument("--run-id", default="eval_run")
    parser.add_argument("--holding-days", type=int, default=20)
    parser.add_argument("--forward", action="store_true", help="Commit forward paper-trading calls.")
    parser.add_argument("--date", default=None, help="Single YYYY-MM-DD override (e.g. for forward date).")
    parser.add_argument("--tickers", default=None, help="Comma-separated ticker override.")
    parser.add_argument("--cache-db", type=Path, default=DEFAULT_CACHE_DB)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)

    tickers_override = (
        [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        if args.tickers
        else None
    )

    if args.baselines_only:
        result = run_price_baselines(
            split=args.split,
            model_cutoff=args.model_cutoff,
            holding_days=args.holding_days,
            out_dir=args.out_dir,
            tickers_override=tickers_override,
        )
    else:
        result = run_llm_arm(
            arm=args.arm,
            split=args.split,
            model=args.model,
            provider=args.provider,
            model_cutoff=args.model_cutoff,
            min_interval_seconds=args.min_interval_seconds,
            max_cells=args.max_cells,
            repeat_index=args.repeat_index,
            run_id=args.run_id,
            cache_db=args.cache_db,
            out_dir=args.out_dir,
            holding_days=args.holding_days,
            is_forward=args.forward,
            tickers_override=tickers_override,
            date_override=args.date,
        )

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
