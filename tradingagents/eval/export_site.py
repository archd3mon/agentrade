"""SEBI-compliant (>=45-day lag) static JSON exporter for the Phase 5 public website."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from tradingagents.dataflows.date_window import get_current_date
from tradingagents.eval.forward_log import MIN_PUBLIC_LAG_DAYS, filter_publishable_calls
from tradingagents.eval.metrics import CellOutcome, compute_cell_net_return, compute_run_variance
from tradingagents.india.costs import IndiaDeliveryCostModel, round_trip_cost_bps
from tradingagents.india.universe import load_universe

# Regexes to scrub price targets, trading imperatives, and raw tables before public export.
_PRICE_TARGET_LINE_RE = re.compile(
    r"(?im)^[ \t>*-]*(?:\*\*|__)?(?:entry\s*price|stop[\s-]*loss|take[\s-]*profit|target\s*price|price\s*target)\b.*(?:\r?\n|$)"
)
_IMPERATIVE_PHRASE_RE = re.compile(
    r"\b(?:you\s+should\s+(?:buy|sell|enter|exit|short)|recommended\s+entry\s+price)\b",
    re.IGNORECASE,
)
_SOURCE_TAG_RE = re.compile(r"\[Source:\s*([^\]]+)\]")


def sanitize_public_text(text: str | None, *, max_chars: int = 2400) -> str:
    """Strip price targets, advisory imperatives, and excessive length from exported prose."""
    if not text:
        return ""
    cleaned = _PRICE_TARGET_LINE_RE.sub("", str(text))
    cleaned = _IMPERATIVE_PHRASE_RE.sub("[redacted directive]", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3].rstrip() + "..."
    return cleaned


def extract_sources(*texts: str | None) -> list[str]:
    """Extract unique ``[Source: ...]`` provenance strings from agent reports."""
    found: list[str] = []
    seen: set[str] = set()
    for t in texts:
        if not t:
            continue
        for m in _SOURCE_TAG_RE.finditer(str(t)):
            tag = m.group(1).strip()
            if tag and tag not in seen:
                seen.add(tag)
                found.append(tag)
    return found


def _load_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _compute_net_outcome(
    gross_return: float | None,
    bench_return: float | None,
    rating: str,
    cost_model: IndiaDeliveryCostModel,
) -> dict[str, float | None]:
    if gross_return is None or bench_return is None:
        return {
            "gross_return": None,
            "bench_return": None,
            "gross_alpha": None,
            "net_return": None,
            "net_alpha_vs_bench": None,
        }
    net_ret, _ = compute_cell_net_return(
        float(gross_return),
        rating,
        cost_model=cost_model,
        always_invested=False,
    )
    return {
        "gross_return": round(float(gross_return), 6),
        "bench_return": round(float(bench_return), 6),
        "gross_alpha": round(float(gross_return) - float(bench_return), 6),
        "net_return": round(net_ret, 6),
        "net_alpha_vs_bench": round(net_ret - float(bench_return), 6),
    }


def export_static_site_data(
    *,
    eval_dir: str | Path = Path("results/eval"),
    site_data_dir: str | Path = Path("site/data"),
    commitments_path: str | Path = Path("data/forward_commitments.jsonl"),
    private_dir: str | Path = Path("data/forward_private"),
    as_of_date: str | None = None,
    min_age_days: int = MIN_PUBLIC_LAG_DAYS,
) -> dict[str, Any]:
    """Export delayed (>=45d), price-target-free JSON datasets for the static website."""
    if min_age_days < MIN_PUBLIC_LAG_DAYS:
        raise ValueError(
            f"min_age_days={min_age_days} violates SEBI/project floor ({MIN_PUBLIC_LAG_DAYS} days)"
        )

    eval_path = Path(eval_dir)
    out_dir = Path(site_data_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ref_date_str = as_of_date or get_current_date()
    ref_date = date.fromisoformat(ref_date_str)
    cost_model = IndiaDeliveryCostModel()
    universe = load_universe()
    universe_map = {u.yf_ticker: u for u in universe}

    # 1. Collect evaluation summaries (price baselines + all LLM *_summary.json).
    baselines: dict[str, Any] = {}
    for split_name in ("dev", "held_out"):
        b_data = _load_json(eval_path / f"baselines_{split_name}.json")
        if b_data:
            # Strip raw per-cell price arrays if any; keep aggregate reports & grid metadata.
            baselines[split_name] = {
                "split": b_data.get("split"),
                "holding_days": b_data.get("holding_days"),
                "trade_dates": b_data.get("trade_dates", []),
                "n_settled": b_data.get("n_settled", 0),
                "n_skipped": b_data.get("n_skipped", 0),
                "reports": b_data.get("reports", {}),
            }

    llm_summaries: list[dict[str, Any]] = []
    for summary_file in sorted(eval_path.glob("*_summary.json")):
        s = _load_json(summary_file)
        if not s:
            continue
        llm_summaries.append(
            {
                "run_id": s.get("run_id"),
                "arm": s.get("arm"),
                "split": s.get("split"),
                "repeat_index": s.get("repeat_index", 0),
                "n_records": s.get("n_records", 0),
                "n_settled": s.get("n_settled", 0),
                "report": s.get("report", {}),
                "empirical_random_null": s.get("empirical_random_null"),
            }
        )

    # 2. Export past analyses strictly >= min_age_days old across repeat_index == 0 runs,
    #    and group settled cells by (arm, split, repeat_index) for repeatability variance.
    analyses: list[dict[str, Any]] = []
    withheld_under_45d = 0
    seen_ids: set[str] = set()
    repeat_buckets: dict[tuple[str, str], dict[int, list[CellOutcome]]] = defaultdict(lambda: defaultdict(list))

    for jsonl_file in sorted(eval_path.glob("*.jsonl")):
        stem = jsonl_file.stem  # e.g. dev_c_v1_C_dev_r0
        reports_subdir = eval_path / "reports" / stem
        for raw_line in jsonl_file.read_text(encoding="utf-8").splitlines():
            if not raw_line.strip():
                continue
            rec = json.loads(raw_line)
            trade_date_str = str(rec.get("trade_date") or "")
            if not trade_date_str:
                continue

            ticker = str(rec.get("ticker") or "").upper()
            arm = str(rec.get("arm") or "")
            split = str(rec.get("split") or "")
            rep_idx = int(rec.get("repeat_index") or 0)

            if rec.get("gross_return") is not None and rec.get("bench_return") is not None:
                repeat_buckets[(arm, split)][rep_idx].append(
                    CellOutcome(
                        ticker=ticker,
                        trade_date=trade_date_str,
                        rating=str(rec.get("rating") or "Hold"),
                        gross_return=float(rec["gross_return"]),
                        bench_return=float(rec["bench_return"]),
                        exit_date=str(rec.get("exit_date") or ""),
                        cutoff_status=str(rec.get("cutoff_status") or "POST_CUTOFF"),
                    )
                )

            # Skip repeat_index > 0 from Past calls timeline so repeatability doesn't duplicate dates.
            if rep_idx > 0:
                continue

            age_days = (ref_date - date.fromisoformat(trade_date_str)).days
            if age_days < min_age_days:
                withheld_under_45d += 1
                continue

            cell_id = f"{stem}__{ticker}__{trade_date_str}"
            if cell_id in seen_ids:
                continue
            seen_ids.add(cell_id)

            inst = universe_map.get(ticker)
            detail_path = reports_subdir / f"{ticker}_{trade_date_str}.json"
            detail = _load_json(detail_path) or {}

            decision_text = sanitize_public_text(detail.get("final_trade_decision"))
            bull_text = sanitize_public_text(detail.get("bull_history"), max_chars=1800)
            bear_text = sanitize_public_text(detail.get("bear_history"), max_chars=1800)
            inv_plan = sanitize_public_text(detail.get("investment_plan"), max_chars=1500)
            trader_plan = sanitize_public_text(detail.get("trader_investment_plan"), max_chars=1200)
            risk_judge = sanitize_public_text(detail.get("risk_judge_decision"), max_chars=1500)
            market_rep = sanitize_public_text(detail.get("market_report"), max_chars=1500)
            news_rep = sanitize_public_text(detail.get("news_report"), max_chars=1500)
            fund_rep = sanitize_public_text(detail.get("fundamentals_report"), max_chars=1800)

            sources = extract_sources(
                detail.get("fundamentals_report"),
                detail.get("news_report"),
                detail.get("market_report"),
                decision_text,
            )
            outcome = _compute_net_outcome(
                rec.get("gross_return"),
                rec.get("bench_return"),
                str(rec.get("rating") or "Hold"),
                cost_model,
            )

            analyses.append(
                {
                    "id": cell_id,
                    "run_id": stem,
                    "arm": arm,
                    "split": split,
                    "ticker": ticker,
                    "company_name": inst.company_name if inst else ticker,
                    "sector": inst.sector if inst else "",
                    "trade_date": trade_date_str,
                    "exit_date": rec.get("exit_date"),
                    "age_days": age_days,
                    "cutoff_status": rec.get("cutoff_status", "POST_CUTOFF"),
                    "model_id": rec.get("model_id"),
                    "model_cutoff_date": rec.get("model_cutoff_date"),
                    "rating": rec.get("rating"),
                    "llm_calls": rec.get("llm_calls"),
                    "tokens_in": rec.get("tokens_in"),
                    "tokens_out": rec.get("tokens_out"),
                    "wall_seconds": rec.get("wall_seconds"),
                    "gaps": rec.get("gaps", {}),
                    "sources": sources,
                    "outcome": outcome,
                    "summary": {
                        "decision": decision_text,
                        "investment_plan": inv_plan,
                        "trader_plan": trader_plan,
                        "risk_view": risk_judge,
                        "bull_case": bull_text,
                        "bear_case": bear_text,
                        "market_report": market_rep,
                        "news_report": news_rep,
                        "fundamentals_report": fund_rep,
                    },
                }
            )

    # 3. Export SHA-256 commitments (hashes public; private call bodies ONLY if >= min_age_days).
    raw_commitments: list[dict[str, Any]] = []
    comm_file = Path(commitments_path)
    if comm_file.is_file():
        for line in comm_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            age_days = (ref_date - date.fromisoformat(str(row["date"]))).days
            raw_commitments.append({**row, "age_days": age_days, "released": age_days >= min_age_days})

    released_forward = filter_publishable_calls(
        comm_file,
        private_dir,
        as_of_date=ref_date_str,
        min_age_days=min_age_days,
    )
    for item in released_forward:
        item["final_trade_decision"] = sanitize_public_text(item.get("final_trade_decision"))

    analyses.sort(key=lambda x: (x["trade_date"], x["arm"], x["ticker"]), reverse=True)

    overview = {
        "generated_utc": datetime.now(UTC).isoformat(),
        "as_of_date": ref_date_str,
        "min_public_lag_days": min_age_days,
        "round_trip_cost_bps": round_trip_cost_bps(cost_model),
        "stcg_tax_rate": cost_model.stcg_tax_rate,
        "holding_days": 20,
        "n_published_analyses": len(analyses),
        "withheld_under_45d": withheld_under_45d,
        "n_forward_commitments": len(raw_commitments),
        "n_forward_released": len(released_forward),
        "universe": [
            {
                "nse_symbol": u.nse_symbol,
                "yf_ticker": u.yf_ticker,
                "bse_code": u.bse_code,
                "company_name": u.company_name,
                "sector": u.sector,
                "taxonomy": u.taxonomy,
            }
            for u in universe
        ],
    }

    run_variance: dict[str, Any] = {}
    for (arm_key, split_key), rep_map in sorted(repeat_buckets.items()):
        if len(rep_map) >= 2:
            ordered_runs = [rep_map[idx] for idx in sorted(rep_map.keys())]
            var = compute_run_variance(ordered_runs)
            if var.get("n_shared_cells", 0) > 0:
                run_variance[f"{arm_key}_{split_key}"] = {
                    "arm": arm_key,
                    "split": split_key,
                    "n_repeats": len(ordered_runs),
                    **var,
                }

    (out_dir / "overview.json").write_text(json.dumps(overview, indent=2), encoding="utf-8")
    (out_dir / "evaluation.json").write_text(
        json.dumps(
            {"baselines": baselines, "llm_runs": llm_summaries, "run_variance": run_variance},
            indent=2,
        ),
        encoding="utf-8",
    )
    (out_dir / "analyses.json").write_text(json.dumps(analyses, indent=2), encoding="utf-8")
    (out_dir / "commitments.json").write_text(
        json.dumps({"commitments": raw_commitments, "released_forward": released_forward}, indent=2),
        encoding="utf-8",
    )
    return overview


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Export >=45-day-old static JSON for Phase 5 website.")
    parser.add_argument("--eval-dir", type=Path, default=Path("results/eval"))
    parser.add_argument("--site-data-dir", type=Path, default=Path("site/data"))
    parser.add_argument("--as-of-date", default=None)
    args = parser.parse_args(argv)
    summary = export_static_site_data(
        eval_dir=args.eval_dir,
        site_data_dir=args.site_data_dir,
        as_of_date=args.as_of_date,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())

