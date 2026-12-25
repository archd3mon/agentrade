"""Tests for BSE XBRL parser, SQLite PIT store, restatement versioning, and inbox ingestion."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.ingest_india_inbox import ingest_manifest
from tradingagents.india.store import IndiaPITStore
from tradingagents.india.xbrl_parser import format_inr_crore, parse_results_xbrl, parse_shp_xbrl

_IND_AS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl
  xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:in-bse-fin="http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin">
  <xbrli:context id="Q3">
    <xbrli:entity><xbrli:identifier scheme="http://www.bseindia.com">500325</xbrli:identifier></xbrli:entity>
    <xbrli:period>
      <xbrli:startDate>2025-10-01</xbrli:startDate>
      <xbrli:endDate>2025-12-31</xbrli:endDate>
    </xbrli:period>
  </xbrli:context>
  <xbrli:context id="Q3_Instant">
    <xbrli:entity><xbrli:identifier scheme="http://www.bseindia.com">500325</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:unit id="INR"><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unit>
  <xbrli:unit id="INR_PER_SHARE"><xbrli:measure>inrPerShare</xbrli:measure></xbrli:unit>
  <in-bse-fin:NatureOfReportStandaloneConsolidated contextRef="Q3">Consolidated</in-bse-fin:NatureOfReportStandaloneConsolidated>
  <in-bse-fin:WhetherResultsAreAuditedOrUnaudited contextRef="Q3">Unaudited</in-bse-fin:WhetherResultsAreAuditedOrUnaudited>
  <in-bse-fin:RevenueFromOperations contextRef="Q3" unitRef="INR">2400000000000</in-bse-fin:RevenueFromOperations>
  <in-bse-fin:ProfitLossForPeriod contextRef="Q3" unitRef="INR">185000000000</in-bse-fin:ProfitLossForPeriod>
  <in-bse-fin:BasicEarningsPerShare contextRef="Q3" unitRef="INR_PER_SHARE">13.68</in-bse-fin:BasicEarningsPerShare>
  <in-bse-fin:Assets contextRef="Q3_Instant" unitRef="INR">17500000000000</in-bse-fin:Assets>
</xbrli:xbrl>
"""

_BANKING_LAKHS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl
  xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:in-bse-fin="http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin">
  <xbrli:context id="Q3">
    <xbrli:entity><xbrli:identifier scheme="http://www.bseindia.com">500180</xbrli:identifier></xbrli:entity>
    <xbrli:period>
      <xbrli:startDate>2025-10-01</xbrli:startDate>
      <xbrli:endDate>2025-12-31</xbrli:endDate>
    </xbrli:period>
  </xbrli:context>
  <xbrli:unit id="INR_LAKHS"><xbrli:measure>in-bse-fin:INRLakhs</xbrli:measure></xbrli:unit>
  <in-bse-fin:NatureOfReportStandaloneConsolidated contextRef="Q3">Standalone</in-bse-fin:NatureOfReportStandaloneConsolidated>
  <in-bse-fin:WhetherResultsAreAuditedOrUnaudited contextRef="Q3">Audited</in-bse-fin:WhetherResultsAreAuditedOrUnaudited>
  <in-bse-fin:InterestEarned contextRef="Q3" unitRef="INR_LAKHS">7500000</in-bse-fin:InterestEarned>
  <in-bse-fin:InterestExpended contextRef="Q3" unitRef="INR_LAKHS">4100000</in-bse-fin:InterestExpended>
  <in-bse-fin:ProfitLossForPeriod contextRef="Q3" unitRef="INR_LAKHS">1650000</in-bse-fin:ProfitLossForPeriod>
  <in-bse-fin:PercentageOfGrossNPA contextRef="Q3">1.38</in-bse-fin:PercentageOfGrossNPA>
</xbrli:xbrl>
"""

_SHP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<xbrli:xbrl
  xmlns:xbrli="http://www.xbrl.org/2003/instance"
  xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
  xmlns:in-bse-shp="http://www.bseindia.com/xbrl/shp/2022-09-30/in-bse-shp">
  <xbrli:context id="PromoterCtx">
    <xbrli:entity>
      <xbrli:identifier scheme="http://www.bseindia.com">500325</xbrli:identifier>
      <xbrli:segment>
        <xbrldi:explicitMember dimension="in-bse-shp:ShareholdingPatternAxis">in-bse-shp:PromoterAndPromoterGroupMember</xbrldi:explicitMember>
      </xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
  </xbrli:context>
  <xbrli:context id="PublicCtx">
    <xbrli:entity>
      <xbrli:identifier scheme="http://www.bseindia.com">500325</xbrli:identifier>
      <xbrli:segment>
        <xbrldi:explicitMember dimension="in-bse-shp:ShareholdingPatternAxis">in-bse-shp:PublicShareholdingMember</xbrldi:explicitMember>
      </xbrli:segment>
    </xbrli:entity>
    <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period>
  </xbrli:context>
  <in-bse-shp:DateOfEndOfReportingPeriod contextRef="PromoterCtx">2025-12-31</in-bse-shp:DateOfEndOfReportingPeriod>
  <in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="PromoterCtx">50.31</in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares>
  <in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="PublicCtx">49.69</in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares>
  <in-bse-shp:ForeignPortfolioInvestorsPercentage contextRef="PublicCtx">21.45</in-bse-shp:ForeignPortfolioInvestorsPercentage>
  <in-bse-shp:WhetherAnySharesHeldByPromotersAreEncumberedUnderPledge contextRef="PromoterCtx">false</in-bse-shp:WhetherAnySharesHeldByPromotersAreEncumberedUnderPledge>
</xbrli:xbrl>
"""


@pytest.mark.unit
def test_parse_ind_as_general_and_format_crore():
    periods = parse_results_xbrl(_IND_AS_XML)
    assert len(periods) == 1
    p = periods[0]
    assert p.period_end == "2025-12-31"
    assert p.period_type == "quarterly"
    assert p.scope == "consolidated"
    assert p.audited == "unaudited"
    assert p.taxonomy == "ind_as_general"
    assert p.metrics_inr["revenue_from_operations"] == 2.4e12
    assert p.metrics_inr["basic_eps"] == 13.68
    assert format_inr_crore(p.metrics_inr["net_profit"]) == "₹18,500.00 Cr"


@pytest.mark.unit
def test_parse_banking_xbrl_lakhs_unit_and_npa():
    periods = parse_results_xbrl(_BANKING_LAKHS_XML)
    assert len(periods) == 1
    p = periods[0]
    assert p.taxonomy == "banking"
    assert p.scope == "standalone"
    assert p.audited == "audited"
    # 7,500,000 Lakhs = 75,000 Cr = 750,000,000,000 INR
    assert p.metrics_inr["interest_earned"] == 7_500_000 * 1e5
    assert p.metrics_inr["revenue_from_operations"] == 7_500_000 * 1e5
    # Percentage ratio must NOT be scaled by Lakhs!
    assert p.metrics_inr["gross_npa_pct"] == 1.38


@pytest.mark.unit
def test_parse_shp_xbrl_extracts_promoter_fii_and_pledge():
    shp = parse_shp_xbrl(_SHP_XML)
    assert shp.quarter_end == "2025-12-31"
    assert shp.promoter_pct == 50.31
    assert shp.public_pct == 49.69
    assert shp.fii_pct == 21.45
    assert shp.has_pledge_flag is False
    assert shp.pledged_pct_of_promoter == 0.0


@pytest.mark.unit
def test_pit_store_enforces_broadcast_cutoff_and_restatement_versions(tmp_path):
    store = IndiaPITStore(tmp_path / "pit.sqlite")

    # Original filing disseminated after close on Friday 2026-01-16 (16:42 IST)
    store.upsert_financial_filing(
        ticker="RELIANCE.NS",
        period_end="2025-12-31",
        period_type="quarterly",
        scope="consolidated",
        audited="unaudited",
        taxonomy="ind_as_general",
        broadcast_ts="2026-01-16T16:42:00+05:30",
        source_file="orig.xml",
        metrics_inr={"net_profit": 185_000_000_000.0},
    )
    # Restated filing published 2026-05-10 10:00 IST
    store.upsert_financial_filing(
        ticker="RELIANCE.NS",
        period_end="2025-12-31",
        period_type="quarterly",
        scope="consolidated",
        audited="audited",
        taxonomy="ind_as_general",
        broadcast_ts="2026-05-10T10:00:00+05:30",
        source_file="restated.xml",
        metrics_inr={"net_profit": 182_000_000_000.0},
        restated_from="orig.xml",
    )

    # On 2026-01-16 (15:30 IST close), filing at 16:42 IST MUST NOT leak!
    assert store.get_financial_history("RELIANCE.NS", "2026-01-16") == []

    # On 2026-01-19, only original figure (18500 Cr) is visible
    hist_jan = store.get_financial_history("RELIANCE.NS", "2026-01-19")
    assert len(hist_jan) == 1
    assert hist_jan[0]["metrics_inr"]["net_profit"] == 185_000_000_000.0
    assert hist_jan[0]["is_restatement"] is False

    # On 2026-05-11, restated figure (18200 Cr) is served and marked restated
    hist_may = store.get_financial_history("RELIANCE.NS", "2026-05-11")
    assert len(hist_may) == 1
    assert hist_may[0]["metrics_inr"]["net_profit"] == 182_000_000_000.0
    assert hist_may[0]["is_restatement"] is True


@pytest.mark.unit
def test_inbox_ingest_manifest_roundtrip_and_leak_guard(tmp_path):
    inbox = tmp_path / "inbox"
    (inbox / "xbrl_results").mkdir(parents=True)
    (inbox / "shp").mkdir(parents=True)
    (inbox / "xbrl_results" / "rel.xml").write_text(_IND_AS_XML, encoding="utf-8")
    (inbox / "shp" / "rel_shp.xml").write_text(_SHP_XML, encoding="utf-8")

    (inbox / "manifest.csv").write_text(
        "filename,ticker,doc_type,period_end,scope,audited,broadcast_ts_ist,source_url\n"
        "xbrl_results/rel.xml,RELIANCE.NS,xbrl_results,2025-12-31,consolidated,unaudited,2026-01-16T16:42:00+05:30,https://www.bseindia.com\n"
        "shp/rel_shp.xml,RELIANCE.NS,shp,2025-12-31,,,2026-01-20T14:00:00+05:30,https://www.bseindia.com\n",
        encoding="utf-8",
    )

    db_path = Path(tmp_path / "india_pit.sqlite")
    counts = ingest_manifest(inbox, db_path)
    assert counts["results_periods"] == 1
    assert counts["shareholding"] == 1

    store = IndiaPITStore(db_path)
    assert store.get_shareholding_history("RELIANCE.NS", "2026-01-20") != []
    assert store.get_shareholding_history("RELIANCE.NS", "2026-01-19") == []


@pytest.mark.unit
def test_nse_cf_csv_ingest_and_xml_automatch(tmp_path):
    inbox = tmp_path / "inbox"
    (inbox / "xbrl_results").mkdir(parents=True)
    (inbox / "xbrl_results" / "BANKING_117525_1359016_23012025122721.xml").write_text(
        _BANKING_LAKHS_XML, encoding="utf-8"
    )
    (inbox / "CF-FR-equities-HDFCBANK-25-Dec-2026.csv").write_text(
        '"COMPANY NAME","AUDITED / UNAUDITED","CUMULATIVE / NON-CUMULATIVE","CONSOLIDATED / NON-CONSOLIDATED","IND AS/ NON IND AS","PERIOD","PERIOD ENDED","RELATING TO","** XBRL","Exchange Received Time","Exchange Dissemination Time","Time Taken"\n'
        '"HDFC Bank Limited","Un-Audited","Non-cumulative","Consolidated","Non-Ind-AS","Quarterly","31-Dec-2025","Third Quarter","https://nsearchives.nseindia.in/corporate/xbrl/BANKING_117525_1359016_23012025122721.xml","23-Jan-2026 12:27:21","23-Jan-2026 16:28:01","00:00:40"\n',
        encoding="utf-8",
    )
    (inbox / "CF-Shareholding-Pattern-equities-RELIANCE-25-12-2025-to-25-12-2026.csv").write_text(
        '"COMPANY","PROMOTER & PROMOTER GROUP (A)","PUBLIC (B)","SHARES HELD BY EMPLOYEE TRUSTS (C2)","STATUS","AS ON DATE","SUBMISSION DATE","REVISION DATE","ACTION","BROADCAST DATE/TIME","EXCHANGE DISSEMINATION TIME","TIME TAKEN"\n'
        '"Reliance Industries Limited","50.44","49.56","0","-","30-SEP-2026","21-OCT-2026",,"https://nsearchives.nseindia.in/corporate/xbrl/SHP_1742991_21102026042504_WEB.xml","21-OCT-2026 16:25:15","21-OCT-2026 16:25:19","00:00:04"\n',
        encoding="utf-8",
    )

    db_path = tmp_path / "pit.sqlite"
    counts = ingest_manifest(inbox, db_path)
    assert counts["shareholding"] == 1
    assert counts["results_periods"] == 1

    store = IndiaPITStore(db_path)
    # Disseminated 21-OCT-2026 16:25:19 IST (after 15:30 IST close) -> invisible on Oct 21, visible Oct 22
    assert store.get_shareholding_history("RELIANCE.NS", "2026-10-21") == []
    shp = store.get_shareholding_history("RELIANCE.NS", "2026-10-22")
    assert len(shp) == 1 and shp[0]["promoter_pct"] == 50.44

    # Disseminated 23-Jan-2026 16:28:01 IST -> invisible Jan 23, visible Jan 24
    assert store.get_financial_history("HDFCBANK.NS", "2026-01-23") == []
    assert len(store.get_financial_history("HDFCBANK.NS", "2026-01-24")) == 1


@pytest.mark.unit
def test_real_nse_shp_pure_fraction_and_banking_extra_tags():
    shp_pure_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrli:xbrl
      xmlns:xbrli="http://www.xbrl.org/2003/instance"
      xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
      xmlns:in-bse-shp="http://www.bseindia.com/xbrl/shp/2025-10-31/in-bse-shp">
      <xbrli:context id="Prom">
        <xbrli:entity>
          <xbrli:identifier scheme="http://www.bseindia.com">500325</xbrli:identifier>
          <xbrli:segment>
            <xbrldi:explicitMember dimension="in-bse-shp:CategoryOfShareholdersAxis">in-bse-shp:ShareholdingOfPromoterAndPromoterGroupMember</xbrldi:explicitMember>
          </xbrli:segment>
        </xbrli:entity>
        <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period>
      </xbrli:context>
      <xbrli:context id="FII">
        <xbrli:entity>
          <xbrli:identifier scheme="http://www.bseindia.com">500325</xbrli:identifier>
          <xbrli:segment>
            <xbrldi:explicitMember dimension="in-bse-shp:CategoryOfShareholdersAxis">in-bse-shp:InstitutionsForeignMember</xbrldi:explicitMember>
          </xbrli:segment>
        </xbrli:entity>
        <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period>
      </xbrli:context>
      <xbrli:unit id="pure"><xbrli:measure>xbrli:pure</xbrli:measure></xbrli:unit>
      <in-bse-shp:DateOfReport contextRef="Prom">2026-09-30</in-bse-shp:DateOfReport>
      <in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="Prom" unitRef="pure">0.5044</in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares>
      <in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares contextRef="FII" unitRef="pure">0.1667</in-bse-shp:ShareholdingAsAPercentageOfTotalNumberOfShares>
      <in-bse-shp:WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged contextRef="Prom">false</in-bse-shp:WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged>
    </xbrli:xbrl>
    """
    shp = parse_shp_xbrl(shp_pure_xml)
    assert shp.quarter_end == "2026-09-30"
    assert shp.promoter_pct == 50.44
    assert shp.fii_pct == 16.67
    assert shp.has_pledge_flag is False
    assert shp.pledged_pct_of_promoter == 0.0

    bank_nse_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrli:xbrl
      xmlns:xbrli="http://www.xbrl.org/2003/instance"
      xmlns:in-bse-fin="http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin">
      <xbrli:context id="OneD">
        <xbrli:entity><xbrli:identifier scheme="http://www.bseindia.com">500180</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:startDate>2024-10-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period>
      </xbrli:context>
      <xbrli:unit id="INR"><xbrli:measure>iso4217:INR</xbrli:measure></xbrli:unit>
      <in-bse-fin:InterestEarned contextRef="OneD" unitRef="INR">850401700000</in-bse-fin:InterestEarned>
      <in-bse-fin:ProfitLossFromOrdinaryActivitiesBeforeTax contextRef="OneD" unitRef="INR">239728700000</in-bse-fin:ProfitLossFromOrdinaryActivitiesBeforeTax>
      <in-bse-fin:ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates contextRef="OneD" unitRef="INR">176566100000</in-bse-fin:ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates>
      <in-bse-fin:BasicEarningsPerShareAfterExtraordinaryItems contextRef="OneD">23.11</in-bse-fin:BasicEarningsPerShareAfterExtraordinaryItems>
      <in-bse-fin:PercentageOfGrossNpa contextRef="OneD">1.42</in-bse-fin:PercentageOfGrossNpa>
    </xbrli:xbrl>
    """
    periods = parse_results_xbrl(bank_nse_xml)
    assert len(periods) == 1
    m = periods[0].metrics_inr
    assert m["pbt"] == 239728700000.0
    assert m["net_profit"] == 176566100000.0
    assert m["basic_eps"] == 23.11
    assert m["gross_npa_pct"] == 1.42
