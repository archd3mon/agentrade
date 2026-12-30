"""Unit tests for Phase 4 evaluation metrics, baselines, LLM disk cache, and forward log."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.tools import tool
from pydantic import BaseModel

from tradingagents.eval import (
    CachedChatModel,
    CellOutcome,
    DiskLLMCache,
    MarketOutcome,
    build_eval_grid,
    classify_cutoff,
    commit_forward_call,
    compute_config_hash,
    compute_max_drawdown,
    compute_run_variance,
    eval_momentum_rule,
    eval_nifty_buy_and_hold,
    eval_random_null,
    eval_stock_buy_and_hold,
    evaluate_cells,
    filter_publishable_calls,
    first_nse_trading_days_of_month,
    momentum_signal,
    run_single_prompt_llm_baseline,
    verify_commitment,
)
from tradingagents.india.costs import IndiaDeliveryCostModel


def test_classify_cutoff_labels():
    assert classify_cutoff("2026-06-01", "2026-03-31") == "POST_CUTOFF"
    assert classify_cutoff("2026-03-31", "2026-03-31") == "PRE_CUTOFF"
    assert classify_cutoff("2026-02-01", "2026-03-31") == "PRE_CUTOFF"
    assert classify_cutoff("2026-02-01", None) == "PRE_CUTOFF"
    assert classify_cutoff("2026-12-27", "2026-03-31", is_forward=True) == "FORWARD"


def test_evaluate_cells_indian_costs_and_stcg():
    cost = IndiaDeliveryCostModel()
    cells = [
        # Long with positive return -> delivery charges + 20.8% STCG applied.
        CellOutcome("RELIANCE.NS", "2026-05-04", "Buy", gross_return=0.10, bench_return=0.02),
        # Hold -> zero turnover, zero costs, zero realized STCG.
        CellOutcome("TCS.NS", "2026-05-04", "Hold", gross_return=0.04, bench_return=0.02),
        # Sell -> in long-only delivery, cash/avoid -> 0 turnover; bearish hit measured on gross_alpha < 0.
        CellOutcome("ITC.NS", "2026-06-01", "Sell", gross_return=-0.03, bench_return=0.01),
        # Long with negative return -> delivery charges apply, NO negative STCG credit.
        CellOutcome("SBIN.NS", "2026-06-01", "Overweight", gross_return=-0.05, bench_return=0.01),
    ]
    report = evaluate_cells(cells, label="Test", cost_model=cost, n_boot=500, seed=7)

    assert report.n_cells == 4
    assert report.n_dates == 2
    assert report.turnover == pytest.approx(0.5)
    assert report.rating_distribution == {"Buy": 1, "Hold": 1, "Sell": 1, "Overweight": 1}
    assert report.by_rating["Buy"].hit_rate == pytest.approx(1.0)
    assert report.by_rating["Sell"].hit_rate == pytest.approx(1.0)
    assert report.by_rating["Overweight"].hit_rate == pytest.approx(0.0)
    assert report.by_rating["Hold"].hit_rate is None

    expected_buy_net = cost.net_return(0.10, traded=True, apply_stcg=True)
    # Hold / Underweight / Sell map to 0.0 cash (no trade, zero cost, zero STCG).
    expected_hold_net = 0.0
    expected_sell_net = 0.0
    expected_ow_net = cost.net_return(-0.05, traded=True, apply_stcg=True)
    assert expected_buy_net < 0.10 * (1 - 0.208)  # Costs + STCG both deducted
    assert expected_ow_net < -0.05  # Costs worsen loss; no STCG refund
    assert report.mean_net_return == pytest.approx(
        (expected_buy_net + expected_hold_net + expected_sell_net + expected_ow_net) / 4
    )
    assert report.mean_net_alpha_vs_bench == pytest.approx(
        ((expected_buy_net - 0.02) + (0.0 - 0.02) + (0.0 - 0.01) + (expected_ow_net - 0.01)) / 4
    )
    assert report.net_alpha_ci95_low is not None
    assert report.net_alpha_ci95_high is not None
    assert report.net_alpha_ci95_low <= report.net_alpha_ci95_high


def test_max_drawdown_and_run_variance():
    dd = compute_max_drawdown([0.10, -0.20, -0.10, 0.30])
    # Peak at 1.10 -> trough at 1.10 * 0.80 * 0.90 = 0.792 -> -0.28 drawdown
    assert dd == pytest.approx((0.792 - 1.10) / 1.10)

    r1 = [
        CellOutcome("RELIANCE.NS", "2026-05-04", "Buy", 0.05, 0.01),
        CellOutcome("TCS.NS", "2026-05-04", "Hold", 0.02, 0.01),
    ]
    r2 = [
        CellOutcome("RELIANCE.NS", "2026-05-04", "Buy", 0.05, 0.01),
        CellOutcome("TCS.NS", "2026-05-04", "Buy", 0.02, 0.01),
    ]
    var = compute_run_variance([r1, r2])
    assert var["n_shared_cells"] == 2
    assert var["exact_rating_agreement"] == pytest.approx(0.5)
    assert var["mean_alpha_std"] > 0.0


def test_eval_grid_dates_respect_nse_calendar():
    dev_dates, dev_univ = build_eval_grid("dev")
    held_dates, held_univ = build_eval_grid("held_out")
    assert len(dev_dates) == 4
    assert len(held_dates) == 6
    assert len(dev_univ) == 10
    assert len(held_univ) == 10
    # 2026-05-01 is Maharashtra Day (NSE closed), so May 2026 must roll to 2026-05-04!
    assert held_dates[0] == "2026-05-04"
    assert first_nse_trading_days_of_month(["2026-01"]) == ["2026-01-01"]


def test_momentum_signal_strict_no_lookahead(monkeypatch):
    # Construct synthetic daily closes from 2025-10-01 through 2026-02-15.
    # Price gently trends UP through 2026-01-01, then crashes 50% on 2026-01-02 (future!).
    idx = pd.bdate_range("2025-10-01", "2026-02-15")
    prices = []
    cutoff = pd.Timestamp("2026-01-01")
    for i, ts in enumerate(idx):
        if ts <= cutoff:
            # Mild dip across earlier sessions so 20d return strictly beats 60d return,
            # then steady rally in the final 15 sessions before cutoff.
            if i < 50:
                prices.append(105.0 - i * 0.15)
            else:
                prices.append(98.0 + (i - 49) * 2.5)
        else:
            prices.append(50.0)  # Future crash must NEVER affect 2026-01-01 signal
    series = pd.Series(prices, index=idx, dtype=float)

    monkeypatch.setattr(
        "tradingagents.eval.baselines.get_closes",
        lambda symbol, start, end: series,
    )

    rating, stats = momentum_signal("RELIANCE.NS", "2026-01-01")
    assert rating == "Buy"
    assert stats["last_close"] > stats["sma_50"]
    assert stats["ret_20d"] > stats["ret_60d"]


def test_price_baselines_and_random_null(monkeypatch):
    outcomes = [
        MarketOutcome("RELIANCE.NS", "2026-05-04", 0.06, 0.02, 20, "2026-06-01"),
        MarketOutcome("TCS.NS", "2026-06-01", -0.02, 0.01, 20, "2026-06-29"),
    ]
    nifty = eval_nifty_buy_and_hold(outcomes)
    stock = eval_stock_buy_and_hold(outcomes)
    assert nifty.mean_net_return == pytest.approx(0.015)
    assert stock.mean_net_return == pytest.approx(0.02)

    monkeypatch.setattr(
        "tradingagents.eval.baselines.momentum_signal",
        lambda t, d: ("Buy" if t == "RELIANCE.NS" else "Hold", {"ret_20d": 0.05}),
    )
    mom_report, details = eval_momentum_rule(outcomes)
    assert len(details) == 2
    assert mom_report.turnover == pytest.approx(0.5)
    # Hold sits in 0.0 cash; Buy takes long RELIANCE net return.
    expected_mom_buy = IndiaDeliveryCostModel().net_return(0.06, traded=True, apply_stcg=True)
    assert mom_report.mean_net_return == pytest.approx((expected_mom_buy + 0.0) / 2)

    null1 = eval_random_null(outcomes, n_draws=200, seed=123, observed_net_alpha=0.05)
    null2 = eval_random_null(outcomes, n_draws=200, seed=123, observed_net_alpha=0.05)
    assert null1 == null2
    assert null1["mode"] == "uniform"
    assert 0.0 < null1["p_value"] <= 1.0
    # 100% weight on Underweight -> always 0.0 cash return -> mean net alpha = mean(0 - bench).
    uw_null = eval_random_null(outcomes, rating_weights={"Underweight": 1.0}, n_draws=50, seed=9)
    assert uw_null["mean_net_alpha"] == pytest.approx(-(0.02 + 0.01) / 2)


def test_single_prompt_llm_baseline_mocked(monkeypatch):
    monkeypatch.setattr(
        "tradingagents.eval.baselines.build_verified_market_snapshot",
        lambda t, d, lb=30: "Close: Rs 2900.00",
    )
    monkeypatch.setattr(
        "tradingagents.eval.baselines.route_to_vendor",
        lambda method, *args, **kwargs: f"MOCK_{method}",
    )
    monkeypatch.setattr(
        "tradingagents.eval.baselines.get_shareholding_pattern",
        type("T", (), {"invoke": staticmethod(lambda arg: "Promoter: 50.3%")})(),
    )
    fake_llm = FakeListChatModel(responses=["Rating: Overweight\n1. Strong Q3 revenue."])
    res = run_single_prompt_llm_baseline("RELIANCE.NS", "2026-05-04", fake_llm)
    assert res["rating"] == "Overweight"
    assert "MOCK_get_fundamentals" not in res["response_text"]
    assert res["bundle_chars"] > 50


def test_disk_llm_cache_hits_and_structured_and_tools(tmp_path: Path):
    calls = {"plain": 0, "tool": 0, "struct": 0}

    @tool
    def dummy_tool(x: str) -> str:
        """Dummy tool."""
        return x

    class DecisionSchema(BaseModel):
        rating: str
        reason: str

    class FakeModel:
        def invoke(self, inp, config=None, **kwargs):
            calls["plain"] += 1
            return AIMessage(content="Rating: Hold\nCached answer.")

        def bind_tools(self, tools, **kwargs):
            class Bound:
                def invoke(self, inp, config=None, **kw):
                    calls["tool"] += 1
                    return AIMessage(
                        content="",
                        tool_calls=[{"name": "dummy_tool", "args": {"x": "hi"}, "id": "call_1"}],
                    )

            return Bound()

        def with_structured_output(self, schema, **kwargs):
            class Struct:
                def invoke(self, inp, config=None, **kw):
                    calls["struct"] += 1
                    return schema(rating="Buy", reason="Mocked structured output")

            return Struct()

    cache = DiskLLMCache(tmp_path / "cache.sqlite")
    llm_r0 = CachedChatModel(FakeModel(), cache, model_id="fake-1", repeat_index=0)
    llm_r1 = CachedChatModel(FakeModel(), cache, model_id="fake-1", repeat_index=1)

    prompt = ChatPromptTemplate.from_messages([("human", "Analyze {ticker}")])
    chain = prompt | llm_r0

    out1 = chain.invoke({"ticker": "RELIANCE.NS"})
    out2 = chain.invoke({"ticker": "RELIANCE.NS"})
    assert out1.content == out2.content
    assert calls["plain"] == 1
    assert cache.hits == 1
    assert cache.misses == 1

    # Different repeat_index must NOT collide on cached entry.
    _ = llm_r1.invoke([HumanMessage(content="Analyze RELIANCE.NS")])
    assert calls["plain"] == 2

    # bind_tools caching
    bound = llm_r0.bind_tools([dummy_tool])
    t1 = bound.invoke([HumanMessage(content="Call dummy")])
    t2 = bound.invoke([HumanMessage(content="Call dummy")])
    assert t1.tool_calls == t2.tool_calls
    assert calls["tool"] == 1

    # with_structured_output caching
    struct_llm = llm_r0.with_structured_output(DecisionSchema)
    s1 = struct_llm.invoke([HumanMessage(content="Decide")])
    s2 = struct_llm.invoke([HumanMessage(content="Decide")])
    assert isinstance(s1, DecisionSchema)
    assert s1 == s2
    assert calls["struct"] == 1


def test_disk_llm_cache_retries_transient_disconnect(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("tradingagents.eval.cache.time.sleep", lambda *_: None)
    attempts = {"n": 0}

    class FlakyModel:
        def invoke(self, inp, config=None, **kwargs):
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise ConnectionError("Server disconnected without sending a response.")
            return AIMessage(content="Rating: Hold\nRecovered.")

    cache = DiskLLMCache(tmp_path / "flaky.sqlite")
    llm = CachedChatModel(FlakyModel(), cache, model_id="fake-1")
    out = llm.invoke([HumanMessage(content="Ping")])
    assert out.content == "Rating: Hold\nRecovered."
    assert attempts["n"] == 2


def test_forward_log_sha256_and_45_day_filter(tmp_path: Path):
    priv_dir = tmp_path / "forward_private"
    comm_path = tmp_path / "forward_commitments.jsonl"
    cfg_hash = compute_config_hash({"india_prompts": True, "holding_period_days": 20})

    priv_file, comm_row = commit_forward_call(
        ticker="RELIANCE.NS",
        trade_date="2026-11-01",
        rating="Overweight",
        decision_text="Rating: Overweight\nQ2 EBITDA resilient.",
        model_id="gemini-3.5-flash-lite",
        config_hash=cfg_hash,
        private_dir=priv_dir,
        commitments_path=comm_path,
    )
    priv_data = json.loads(priv_file.read_text(encoding="utf-8"))
    assert verify_commitment(priv_data, comm_row) is True

    # Tampering with rating or prose breaks verification.
    tampered = dict(priv_data, rating="Buy")
    assert verify_commitment(tampered, comm_row) is False
    tampered_text = dict(priv_data, final_trade_decision="Rating: Overweight\nAltered text.")
    assert verify_commitment(tampered_text, comm_row) is False

    # Day 44 (< 45) MUST be withheld; Day 45 (>= 45) MUST be released.
    call_day = date.fromisoformat("2026-11-01")
    day_44 = (call_day + timedelta(days=44)).isoformat()
    day_45 = (call_day + timedelta(days=45)).isoformat()

    assert filter_publishable_calls(comm_path, priv_dir, as_of_date=day_44) == []
    released = filter_publishable_calls(comm_path, priv_dir, as_of_date=day_45)
    assert len(released) == 1
    assert released[0]["commitment_sha256"] == comm_row["commitment_sha256"]
    assert released[0]["age_days"] == 45

    with pytest.raises(ValueError, match="floor"):
        filter_publishable_calls(comm_path, priv_dir, as_of_date=day_44, min_age_days=30)
