"""Point-in-time leakage and vendor routing tests for India data layer."""

from __future__ import annotations

from unittest import mock

import pytest

from tradingagents.dataflows import date_window, router
from tradingagents.dataflows.config import set_config
from tradingagents.default_config import build_india_config
from tradingagents.india import news_gdelt
from tradingagents.india.store import IndiaPITStore


def _setup_india_db(tmp_path):
    db_path = tmp_path / "india_pit.sqlite"
    cfg = build_india_config()
    cfg["india_pit_db_path"] = str(db_path)
    cfg["data_cache_dir"] = str(tmp_path / "cache")
    set_config(cfg)

    store = IndiaPITStore(db_path)
    # Q2 FY26 published Nov 1, 2025 14:00 IST (visible from Nov 1)
    store.upsert_financial_filing(
        ticker="RELIANCE.NS",
        period_end="2025-09-30",
        period_type="quarterly",
        scope="consolidated",
        audited="unaudited",
        taxonomy="ind_as_general",
        broadcast_ts="2025-11-01T14:00:00+05:30",
        source_file="rel_q2.xml",
        metrics_inr={"revenue_from_operations": 2_300_000_000_000.0, "net_profit": 165_000_000_000.0},
    )
    # Q3 FY26 published Jan 16, 2026 16:42 IST (AFTER 15:30 IST close!)
    store.upsert_financial_filing(
        ticker="RELIANCE.NS",
        period_end="2025-12-31",
        period_type="quarterly",
        scope="consolidated",
        audited="unaudited",
        taxonomy="ind_as_general",
        broadcast_ts="2026-01-16T16:42:00+05:30",
        source_file="rel_q3.xml",
        metrics_inr={"revenue_from_operations": 2_480_000_000_000.0, "net_profit": 199_990_000_000.0},
    )
    # Shareholding pattern published Jan 20, 2026 11:00 IST
    store.upsert_shareholding(
        ticker="RELIANCE.NS",
        quarter_end="2025-12-31",
        broadcast_ts="2026-01-20T11:00:00+05:30",
        source_file="rel_shp_q3.xml",
        promoter_pct=50.31,
        public_pct=49.69,
        fii_pct=21.45,
        dii_pct=16.10,
        pledged_pct_of_promoter=0.0,
    )
    # Nov 2026 CPI released Dec 14, 2026 17:30 IST (after close)
    store.upsert_rbi_observation(
        series_id="india_cpi_yoy",
        obs_date="2026-11-30",
        release_ts="2026-12-14T17:30:00+05:30",
        value=5.48,
        units="%",
        source_label="MoSPI Press Release",
    )
    return db_path


@pytest.mark.unit
def test_future_indian_filing_never_reaches_agent_via_router(tmp_path):
    _setup_india_db(tmp_path)

    # On 2026-01-16 (before 16:42 IST filing), Q3 result (19,999 Cr) MUST NOT appear!
    out_jan16 = router.route_to_vendor("get_income_statement", "RELIANCE.NS", "quarterly", "2026-01-16")
    assert "2025-09-30" in out_jan16
    assert "2025-12-31" not in out_jan16
    assert "19,999.00" not in out_jan16

    # On 2026-01-19 (next trading day), Q3 result IS visible
    out_jan19 = router.route_to_vendor("get_income_statement", "RELIANCE.NS", "quarterly", "2026-01-19")
    assert "2025-12-31" in out_jan19
    assert "₹19,999.00 Cr" in out_jan19
    assert "Broadcast: 2026-01-16T16:42:00+05:30" in out_jan19


@pytest.mark.unit
def test_historical_indian_ticker_without_xbrl_withholds_yahoo_safely(tmp_path):
    _setup_india_db(tmp_path)
    with mock.patch.object(date_window, "get_current_date", return_value="2026-12-25"):
        out = router.route_to_vendor("get_fundamentals", "INFY.NS", "2026-01-16")
    assert "withheld" in out.lower()


@pytest.mark.unit
def test_shareholding_tool_respects_broadcast_date(tmp_path):
    _setup_india_db(tmp_path)
    before = router.route_to_vendor("get_shareholding_pattern", "RELIANCE.NS", "2026-01-19")
    assert "NO_DATA_AVAILABLE" in before

    after = router.route_to_vendor("get_shareholding_pattern", "RELIANCE.NS", "2026-01-20")
    assert "50.31%" in after
    assert "Pledged(% of promoter)=0.0%" in after


@pytest.mark.unit
def test_rbi_macro_enforces_mpc_and_cpi_release_dates(tmp_path):
    _setup_india_db(tmp_path)

    # Dec 4, 2026 RBI MPC hiked repo rate to 6.00% at 10:00 IST -> Oct 15 must see 5.50% latest and no Dec 4 row
    oct_repo = router.route_to_vendor("get_macro_indicators", "rbi_repo_rate", "2026-10-15")
    assert "Latest released value: 5.5%" in oct_repo
    assert "2026-12-04" not in oct_repo

    dec_repo = router.route_to_vendor("get_macro_indicators", "rbi_repo_rate", "2026-12-04")
    assert "Latest released value: 6.0%" in dec_repo
    assert "2026-12-04" in dec_repo

    # Nov CPI released 2026-12-14 17:30 IST -> must NOT be visible on 2026-12-14!
    cpi_same_day = router.route_to_vendor("get_macro_indicators", "india_cpi", "2026-12-14")
    assert "DATA_UNAVAILABLE" in cpi_same_day
    cpi_next_day = router.route_to_vendor("get_macro_indicators", "india_cpi", "2026-12-15")
    assert "5.48%" in cpi_next_day


@pytest.mark.unit
def test_gdelt_news_filters_post_close_articles_and_caches(tmp_path):
    _setup_india_db(tmp_path)
    sample_articles = [
        {
            "title": "Reliance before close",
            "domain": "economictimes.indiatimes.com",
            "url": "https://example.com/1",
            "seendate": "20261218T090000Z",  # 14:30 IST -> visible on 2026-12-18
        },
        {
            "title": "Reliance after close leak",
            "domain": "livemint.com",
            "url": "https://example.com/2",
            "seendate": "20261218T113000Z",  # 17:00 IST -> AFTER 15:30 IST close!
        },
        {
            "title": "Reliance future day",
            "domain": "business-standard.com",
            "url": "https://example.com/3",
            "seendate": "20261219T060000Z",  # future date -> MUST NOT appear!
        },
    ]
    fake_resp = mock.Mock(status_code=200)
    fake_resp.json.return_value = {"articles": sample_articles}
    fake_resp.raise_for_status.return_value = None

    with mock.patch("tradingagents.india.news_gdelt._pace_gdelt"), mock.patch(
        "tradingagents.india.news_gdelt.requests.get", return_value=fake_resp
    ) as get_mock:
        out = news_gdelt.get_news_gdelt("RELIANCE.NS", "2026-12-11", "2026-12-18")
        # Second identical call must serve disk cache without hitting requests.get again
        out_cached = news_gdelt.get_news_gdelt("RELIANCE.NS", "2026-12-11", "2026-12-18")

    assert get_mock.call_count == 1
    assert out == out_cached
    assert "Reliance before close" in out
    assert "Reliance after close leak" not in out
    assert "Reliance future day" not in out


@pytest.mark.unit
def test_gdelt_429_surfaces_explicit_error_message(tmp_path):
    from tradingagents.dataflows.errors import VendorUnavailableError

    _setup_india_db(tmp_path)
    rate_resp = mock.Mock(status_code=429, text="Please limit requests")
    with (
        mock.patch("tradingagents.india.news_gdelt._pace_gdelt"),
        mock.patch("tradingagents.india.news_gdelt.time.sleep"),
        mock.patch("tradingagents.india.news_gdelt.requests.get", return_value=rate_resp),
        pytest.raises(VendorUnavailableError, match="HTTP 429"),
    ):
        news_gdelt.get_news_gdelt("RELIANCE.NS", "2026-12-11", "2026-12-18")


@pytest.mark.unit
def test_schemas_coerce_strips_rupee_symbol():
    from tradingagents.agents.schemas import _coerce_optional_float

    assert _coerce_optional_float("₹1,246.50") == 1246.50
    assert _coerce_optional_float("Rs. 1,246.50") == 1246.50


@pytest.mark.unit
def test_consolidated_banking_zero_npa_marked_na(tmp_path):
    db_path = _setup_india_db(tmp_path)
    store = IndiaPITStore(db_path)
    store.upsert_financial_filing(
        ticker="HDFCBANK.NS",
        period_end="2024-12-31",
        period_type="quarterly",
        scope="consolidated",
        audited="unaudited",
        taxonomy="banking",
        broadcast_ts="2025-01-23T12:28:01+05:30",
        source_file="hdfc_consol.xml",
        metrics_inr={"interest_earned": 850_401_700_000.0, "gross_npa_pct": 0.0},
    )
    out = router.route_to_vendor("get_fundamentals", "HDFCBANK.NS", "2025-02-03")
    assert "N/A in consolidated banking XBRL" in out
