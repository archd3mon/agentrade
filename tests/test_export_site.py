"""Compliance and integrity tests for the Phase 5 static site JSON exporter."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from tradingagents.eval.export_site import export_static_site_data, sanitize_public_text
from tradingagents.eval.forward_log import commit_forward_call, compute_config_hash


def test_sanitize_public_text_strips_targets_and_directives():
    raw = (
        "Rating: Buy\n"
        "- Entry Price: ₹1,420\n"
        "- Stop-Loss: ₹1,350\n"
        "Target Price: ₹1,650\n"
        "Conclusion: You should buy this stock immediately.\n"
        "Revenue rose 12% YoY in ₹ Cr."
    )
    cleaned = sanitize_public_text(raw)
    assert "Entry Price" not in cleaned
    assert "Stop-Loss" not in cleaned
    assert "Target Price" not in cleaned
    assert "you should buy" not in cleaned.lower()
    assert "Revenue rose 12% YoY in ₹ Cr." in cleaned


def test_export_site_enforces_45_day_lag_and_preserves_losers(tmp_path: Path):
    eval_dir = tmp_path / "eval"
    reports_dir = eval_dir / "reports" / "run1_C_dev_r0"
    site_data = tmp_path / "site_data"
    priv_dir = tmp_path / "forward_private"
    comm_path = tmp_path / "forward_commitments.jsonl"
    eval_dir.mkdir(parents=True)
    reports_dir.mkdir(parents=True)

    ref_day = date(2026, 12, 28)
    day_45 = (ref_day - timedelta(days=45)).isoformat()
    day_44 = (ref_day - timedelta(days=44)).isoformat()

    # Record 1: 45 days old, LOSING Overweight call -> MUST be exported & preserved!
    rec_old = {
        "arm": "C",
        "split": "dev",
        "repeat_index": 0,
        "ticker": "RELIANCE.NS",
        "trade_date": day_45,
        "rating": "Overweight",
        "cutoff_status": "POST_CUTOFF",
        "model_id": "gemini-3.5-flash-lite",
        "model_cutoff_date": "2026-03-31",
        "llm_calls": 22,
        "tokens_in": 100000,
        "tokens_out": 8000,
        "wall_seconds": 120.0,
        "gaps": {},
        "gross_return": -0.04,
        "bench_return": 0.02,
        "exit_date": "2026-12-11",
    }
    # Record 2: 44 days old -> MUST be withheld!
    rec_recent = dict(rec_old, ticker="TCS.NS", trade_date=day_44, gross_return=0.09)

    # Record 3: Underweight avoided a rising stock -> gross preserved, net_return is 0.0 cash.
    rec_uw = dict(
        rec_old,
        ticker="HDFCBANK.NS",
        rating="Underweight",
        gross_return=0.05,
        bench_return=0.02,
    )
    # Repeat run r=1 on the same cells -> MUST compute run_variance without duplicating analyses.json.
    rec_old_r1 = dict(rec_old, repeat_index=1, rating="Hold")
    rec_uw_r1 = dict(rec_uw, repeat_index=1, rating="Underweight")

    (eval_dir / "run1_C_dev_r0.jsonl").write_text(
        json.dumps(rec_old) + "\n" + json.dumps(rec_uw) + "\n" + json.dumps(rec_recent) + "\n",
        encoding="utf-8",
    )
    (eval_dir / "run1_C_dev_r1.jsonl").write_text(
        json.dumps(rec_old_r1) + "\n" + json.dumps(rec_uw_r1) + "\n",
        encoding="utf-8",
    )
    (reports_dir / f"RELIANCE.NS_{day_45}.json").write_text(
        json.dumps(
            {
                "ticker": "RELIANCE.NS",
                "trade_date": day_45,
                "final_trade_decision": "Entry Price: ₹1400\nStop Loss: ₹1300\nRating: Overweight\nMargin pressure noted.",
                "bull_history": "Retail EBITDA resilient.",
                "bear_history": "Refining spread soft.",
                "fundamentals_report": "[Source: rel.xml | Broadcast: 2026-10-30] Revenue ₹3,32,861 Cr",
            }
        ),
        encoding="utf-8",
    )

    cfg_hash = compute_config_hash({"india_prompts": True})
    commit_forward_call(
        ticker="SBIN.NS",
        trade_date=day_44,
        rating="Buy",
        decision_text="Rating: Buy\nTarget Price: ₹999\nStrong NIM.",
        model_id="gemini-3.5-flash-lite",
        config_hash=cfg_hash,
        private_dir=priv_dir,
        commitments_path=comm_path,
    )

    with pytest.raises(ValueError, match="floor"):
        export_static_site_data(
            eval_dir=eval_dir,
            site_data_dir=site_data,
            commitments_path=comm_path,
            private_dir=priv_dir,
            as_of_date=ref_day.isoformat(),
            min_age_days=30,
        )

    overview = export_static_site_data(
        eval_dir=eval_dir,
        site_data_dir=site_data,
        commitments_path=comm_path,
        private_dir=priv_dir,
        as_of_date=ref_day.isoformat(),
    )
    assert overview["n_published_analyses"] == 2
    assert overview["withheld_under_45d"] == 1
    assert overview["n_forward_commitments"] == 1
    assert overview["n_forward_released"] == 0

    analyses = json.loads((site_data / "analyses.json").read_text(encoding="utf-8"))
    assert len(analyses) == 2
    by_ticker = {a["ticker"]: a for a in analyses}
    assert by_ticker["RELIANCE.NS"]["outcome"]["gross_return"] == pytest.approx(-0.04)  # Loser NOT filtered
    assert by_ticker["HDFCBANK.NS"]["outcome"]["gross_return"] == pytest.approx(0.05)
    assert by_ticker["HDFCBANK.NS"]["outcome"]["net_return"] == pytest.approx(0.0)
    assert by_ticker["HDFCBANK.NS"]["outcome"]["net_alpha_vs_bench"] == pytest.approx(-0.02)
    assert "Entry Price" not in by_ticker["RELIANCE.NS"]["summary"]["decision"]
    assert "Stop Loss" not in by_ticker["RELIANCE.NS"]["summary"]["decision"]
    assert "rel.xml | Broadcast: 2026-10-30" in by_ticker["RELIANCE.NS"]["sources"]

    evaluation = json.loads((site_data / "evaluation.json").read_text(encoding="utf-8"))
    rv = evaluation["run_variance"]["C_dev"]
    assert rv["n_repeats"] == 2
    assert rv["n_shared_cells"] == 2
    assert rv["exact_rating_agreement"] == pytest.approx(0.5)


def test_static_site_bundle_files_have_research_notice_and_no_secrets():
    repo_root = Path(__file__).resolve().parents[1]
    index_html = (repo_root / "site" / "index.html").read_text(encoding="utf-8")
    app_js = (repo_root / "site" / "app.js").read_text(encoding="utf-8")
    assert "Not Investment Advice" in index_html
    assert "45 calendar days" in index_html
    assert "TauricResearch/TradingAgents" in index_html
    assert "AIza" not in index_html + app_js
    assert (repo_root / "site" / "styles.css").is_file()
