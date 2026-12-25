"""Unit tests for scripts/measure_baseline_run.py with mocked graph/LLM."""

from __future__ import annotations

from pathlib import Path
from unittest import mock
from uuid import uuid4

import pytest

from scripts.measure_baseline_run import (
    RateLimitCallbackHandler,
    run_baseline_measurement,
    summarize_gaps,
)


@pytest.mark.unit
def test_rate_limit_callback_spaces_calls():
    pacer = RateLimitCallbackHandler(min_interval_seconds=0.05)
    pacer.on_chat_model_start({}, [[]])
    with mock.patch("scripts.measure_baseline_run.time.sleep") as sleep_mock:
        pacer.on_chat_model_start({}, [[]])
        assert sleep_mock.called


@pytest.mark.unit
def test_summarize_gaps_detects_sentinels_and_empty_reports():
    gaps = summarize_gaps(
        {
            "market_report": "RSI is 54.2 on 2026-12-18.",
            "fundamentals_report": "Profile fundamentals are withheld for this date.",
            "sentiment_report": "<stocktwits unavailable: URLError>",
            "news_report": "",
        }
    )
    assert "market_report" not in gaps
    assert "withheld" in gaps["fundamentals_report"]
    assert "unavailable" in gaps["sentiment_report"]
    assert "EMPTY_REPORT" in gaps["news_report"]


@pytest.mark.unit
def test_run_baseline_measurement_records_metrics_and_saves_json(tmp_path):
    fake_state = {
        "company_of_interest": "RELIANCE.NS",
        "trade_date": "2026-12-18",
        "market_report": "Price 1250.0 INR",
        "fundamentals_report": "Profile fundamentals are withheld for this date.",
        "sentiment_report": "DATA_UNAVAILABLE",
        "news_report": "No news found",
        "memory_note": "",
    }

    class FakeGraph:
        def __init__(self, selected_analysts=None, config=None, callbacks=None):
            self.selected_analysts = selected_analysts
            self.config = config
            self.callbacks = callbacks or []

        def propagate(self, ticker, trade_date):
            from langchain_core.messages import AIMessage

            for cb in self.callbacks:
                cb.on_chat_model_start({}, [[]])
            ai_msg = AIMessage(
                content="ok",
                usage_metadata={"input_tokens": 120, "output_tokens": 45, "total_tokens": 165},
            )
            gen = mock.Mock()
            gen.message = ai_msg
            resp = mock.Mock()
            resp.generations = [[gen]]
            for cb in self.callbacks:
                cb.on_llm_end(resp, run_id=uuid4())
            return fake_state, "Hold"

        def save_reports(self, final_state, ticker, html=True):
            out = tmp_path / "reports" / ticker
            out.mkdir(parents=True, exist_ok=True)
            return out

    with mock.patch("scripts.measure_baseline_run.TradingAgentsGraph", FakeGraph):
        summary = run_baseline_measurement(
            "RELIANCE.NS",
            "2026-12-18",
            results_dir=Path(tmp_path),
            min_interval_seconds=0.0,
        )

    assert summary["ticker"] == "RELIANCE.NS"
    assert summary["rating"] == "Hold"
    assert summary["llm_calls"] == 1
    assert summary["tokens_in"] == 120
    assert summary["tokens_out"] == 45
    assert summary["tokens_total"] == 165
    assert "fundamentals_report" in summary["gaps_detected"]
    assert (tmp_path / "RELIANCE.NS_2026-12-18_metrics.json").is_file()
