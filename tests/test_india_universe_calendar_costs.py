"""Unit tests for India universe, NSE calendar, IST cutoffs, and delivery cost model."""

from __future__ import annotations

from datetime import date

import pytest

from tradingagents.india.calendar import (
    is_nse_trading_day,
    is_visible_as_of,
    market_cutoff_ist,
    next_nse_trading_day,
    previous_nse_trading_day,
)
from tradingagents.india.costs import IndiaDeliveryCostModel, round_trip_cost_bps
from tradingagents.india.universe import (
    company_search_terms,
    is_indian_ticker,
    load_universe,
    resolve_indian_instrument,
    strip_indian_suffix,
)


@pytest.mark.unit
def test_universe_has_10_unique_liquid_stocks():
    uni = load_universe()
    assert len(uni) == 10
    assert len({u.nse_symbol for u in uni}) == 10
    assert len({u.bse_code for u in uni}) == 10
    assert any(u.taxonomy == "banking" for u in uni)
    assert any(u.taxonomy == "ind_as_general" for u in uni)


@pytest.mark.unit
def test_universe_and_arbitrary_indian_ticker_resolution():
    assert is_indian_ticker("RELIANCE.NS")
    assert is_indian_ticker("500325")
    assert is_indian_ticker("INFY.NS")  # ad-hoc single stock outside fixed 10
    assert not is_indian_ticker("AAPL")

    rel = resolve_indian_instrument("500325")
    assert rel is not None and rel.nse_symbol == "RELIANCE"
    assert resolve_indian_instrument("INFY.NS") is None
    assert company_search_terms("INFY.NS") == ("INFY",)
    assert strip_indian_suffix("tcs.bo") == "TCS"


@pytest.mark.unit
def test_nse_holiday_calendar_and_trading_days():
    # 2026-01-26 is Republic Day (Monday), 2026-01-24/25 weekend
    assert not is_nse_trading_day("2026-01-26")
    assert not is_nse_trading_day("2026-01-25")
    assert is_nse_trading_day("2026-01-27")
    assert next_nse_trading_day("2026-01-23") == date(2026, 1, 27)
    assert previous_nse_trading_day("2026-01-27") == date(2026, 1, 23)
    # 2026-12-25 Christmas
    assert not is_nse_trading_day("2026-12-25")


@pytest.mark.unit
def test_ist_1530_cutoff_blocks_post_close_filings():
    cutoff = market_cutoff_ist("2026-01-16")
    assert cutoff.isoformat() == "2026-01-16T15:30:00+05:30"

    assert is_visible_as_of("2026-01-16T15:29:59+05:30", "2026-01-16")
    assert is_visible_as_of("2026-01-16T15:30:00+05:30", "2026-01-16")
    # Filed after market close (16:42 IST) -> must NOT be visible on 2026-01-16!
    assert not is_visible_as_of("2026-01-16T16:42:00+05:30", "2026-01-16")
    # Visible on next trading day (Monday 2026-01-19)
    assert is_visible_as_of("2026-01-16T16:42:00+05:30", "2026-01-19")
    # UTC equivalent of 16:42 IST is 11:12Z -> also blocked on 2026-01-16
    assert not is_visible_as_of("2026-01-16T11:12:00Z", "2026-01-16")


@pytest.mark.unit
def test_india_delivery_cost_and_stcg_tax():
    model = IndiaDeliveryCostModel()
    # Pre-tax round-trip cost on Rs 1L lot should be ~23-24 bps
    bps = round_trip_cost_bps(model)
    assert 22.0 <= bps <= 26.0

    # +10% gross gain -> deduct buy+sell costs, then 20.8% STCG tax on positive net
    net_gain = model.net_return(0.10, traded=True, apply_stcg=True)
    assert 0.075 < net_gain < 0.080

    # -5% gross loss -> deduct costs, NO STCG tax applied to losses
    net_loss = model.net_return(-0.05, traded=True, apply_stcg=True)
    assert net_loss < -0.05 and net_loss > -0.055

    # Untraded baseline -> unchanged
    assert model.net_return(0.10, traded=False) == 0.10
