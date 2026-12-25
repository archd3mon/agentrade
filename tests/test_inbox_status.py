"""Tests for local-only inbox coverage report and manual Downloads claim helper."""

from __future__ import annotations

import pytest

from scripts.inbox_status import (
    claim_manual_downloads,
    missing_xbrl_links,
    render_coverage_report,
)


@pytest.mark.unit
def test_claim_manual_downloads_and_missing_links(tmp_path):
    downloads = tmp_path / "Downloads"
    inbox = tmp_path / "inbox"
    downloads.mkdir()

    csv_file = downloads / "CF-FR-equities-RELIANCE-25-Dec-2026.csv"
    csv_file.write_text(
        '"COMPANY NAME","AUDITED / UNAUDITED","CUMULATIVE / NON-CUMULATIVE","CONSOLIDATED / NON-CONSOLIDATED","IND AS/ NON IND AS","PERIOD","PERIOD ENDED","RELATING TO","** XBRL","Exchange Received Time","Exchange Dissemination Time","Time Taken"\n'
        '"Reliance Industries Limited","Un-Audited","Non-cumulative","Consolidated","Ind-AS","Quarterly","31-Dec-2025","Third Quarter","https://nsearchives.nseindia.in/corporate/xbrl/IND_AS_999_20012026.xml","20-Jan-2026 17:00:00","20-Jan-2026 17:01:00","00:01:00"\n',
        encoding="utf-8",
    )
    xml_file = downloads / "SHP_1742991_21102026042504_WEB.xml"
    xml_file.write_text("<xbrl/>", encoding="utf-8")
    unrelated = downloads / "cat.png"
    unrelated.write_bytes(b"png")

    moved = claim_manual_downloads(downloads, inbox)
    assert len(moved) == 2
    assert (inbox / "CF-FR-equities-RELIANCE-25-Dec-2026.csv").is_file()
    assert (inbox / "shp" / "SHP_1742991_21102026042504_WEB.xml").is_file()
    assert unrelated.is_file()  # untouched

    db_path = tmp_path / "pit.sqlite"
    missing = missing_xbrl_links(inbox, db_path)
    assert "RELIANCE" in missing
    assert missing["RELIANCE"][0]["period_end"] == "2025-12-31"
    assert missing["RELIANCE"][0]["xml"] == "IND_AS_999_20012026.xml"

    report = render_coverage_report(inbox, db_path)
    assert "RELIANCE" in report
    assert "IND_AS_999_20012026.xml" in report
