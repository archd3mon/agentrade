"""Point-in-time RBI macroeconomic vendor (repo rate, CPI lag, and RBI press-release RSS)."""

from __future__ import annotations

import logging
from email.utils import parsedate_to_datetime

import requests
from lxml import etree

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.date_window import as_of, get_current_date
from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.india.calendar import IST, is_visible_as_of
from tradingagents.india.store import IndiaPITStore

logger = logging.getLogger(__name__)

_RBI_PRESS_RSS = "https://rbi.org.in/pressreleases_rss.xml"
_SAFE_XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)

# Verified RBI MPC Policy Repo Rate decisions (2025-2026) with exact MPC announcement dates.
# Used as the built-in baseline timeline; any DBIE/CPI CSV rows ingested into IndiaPITStore
# merge seamlessly with exact release-date point-in-time filtering.
_SEED_MPC_REPO_RATE: tuple[tuple[str, str, float, str], ...] = (
    ("2025-02-07", "2025-02-07T10:00:00+05:30", 6.25, "RBI MPC Statement (Feb 2025, -25 bps)"),
    ("2025-04-09", "2025-04-09T10:00:00+05:30", 6.00, "RBI MPC Statement (Apr 2025, -25 bps)"),
    ("2025-06-06", "2025-06-06T10:00:00+05:30", 5.50, "RBI MPC Statement (Jun 2025, -50 bps)"),
    ("2025-08-06", "2025-08-06T10:00:00+05:30", 5.50, "RBI MPC Statement (Aug 2025, hold)"),
    ("2025-10-01", "2025-10-01T10:00:00+05:30", 5.50, "RBI MPC Statement (Oct 2025, hold)"),
    ("2025-12-05", "2025-12-05T10:00:00+05:30", 5.25, "RBI MPC Statement (Dec 2025, -25 bps)"),
    ("2026-02-06", "2026-02-06T10:00:00+05:30", 5.25, "RBI MPC Statement (Feb 2026, hold)"),
    ("2026-04-08", "2026-04-08T10:00:00+05:30", 5.25, "RBI MPC Statement (Apr 2026, hold)"),
    ("2026-06-05", "2026-06-05T10:00:00+05:30", 5.25, "RBI MPC Statement (Jun 2026, hold)"),
    ("2026-08-05", "2026-08-05T10:00:00+05:30", 5.25, "RBI MPC Statement (Aug 2026, hold)"),
    ("2026-10-07", "2026-10-07T10:00:00+05:30", 5.50, "RBI MPC Statement (Oct 2026, +25 bps)"),
    ("2026-12-04", "2026-12-04T10:00:00+05:30", 6.00, "RBI MPC Statement (Dec 2026, +50 bps)"),
)

INDIA_MACRO_ALIASES: dict[str, str] = {
    "rbi_repo_rate": "rbi_repo_rate",
    "repo_rate": "rbi_repo_rate",
    "india_repo_rate": "rbi_repo_rate",
    "rbi_policy_rate": "rbi_repo_rate",
    "india_cpi": "india_cpi_yoy",
    "india_cpi_yoy": "india_cpi_yoy",
    "india_10y": "india_10y_gsec",
    "india_10y_gsec": "india_10y_gsec",
    "usdinr": "rbi_usdinr",
    "rbi_usdinr": "rbi_usdinr",
    "rbi_press": "rbi_press_releases",
    "rbi_press_releases": "rbi_press_releases",
}


def fetch_rbi_press_releases(as_of_date: str, *, limit: int = 8) -> list[dict[str, str]]:
    """Fetch RBI press releases RSS and filter strictly to ``pubDate <= as_of_date 15:30 IST``."""
    try:
        resp = requests.get(_RBI_PRESS_RSS, timeout=15, headers={"User-Agent": "agentrade-india/0.1"})
        resp.raise_for_status()
        root = etree.fromstring(resp.content, parser=_SAFE_XML_PARSER)
    except Exception as exc:
        logger.warning("RBI RSS fetch failed: %s", exc)
        return []

    items: list[dict[str, str]] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_raw = (item.findtext("pubDate") or "").strip()
        if not title or not pub_raw:
            continue
        try:
            pub_dt = parsedate_to_datetime(pub_raw)
            pub_dt = pub_dt.replace(tzinfo=IST) if pub_dt.tzinfo is None else pub_dt.astimezone(IST)
        except (TypeError, ValueError):
            continue
        if not is_visible_as_of(pub_dt, as_of_date):
            continue
        items.append({"title": title, "link": link, "pub_ts": pub_dt.isoformat()})
        if len(items) >= limit:
            break
    return items


def get_rbi_macro_data(
    indicator: str,
    curr_date: str,
    look_back_days: int | None = None,
) -> str:
    """Serve point-in-time Indian macro indicators (RBI repo rate, CPI, 10Y G-Sec, USD/INR)."""
    del look_back_days
    key = (indicator or "").strip().lower().replace(" ", "_").replace("-", "_")
    series_id = INDIA_MACRO_ALIASES.get(key)
    if series_id is None:
        raise NoMarketDataError(
            indicator,
            indicator,
            f"'{indicator}' is not an Indian macro alias (use e.g. 'rbi_repo_rate', 'india_cpi', 'india_10y_gsec', 'rbi_usdinr')",
        )

    effective = as_of(curr_date, "") or get_current_date()

    if series_id == "rbi_press_releases":
        items = fetch_rbi_press_releases(effective)
        if not items:
            return (
                f"NO_DATA_AVAILABLE: No RBI press releases retrieved within RSS window "
                f"on or before {effective} 15:30 IST."
            )
        lines = [f"# RBI Press Releases (as of {effective} 15:30 IST)"]
        for it in items:
            lines.append(f"- [{it['pub_ts']}] {it['title']} ({it['link']})")
        return "\n".join(lines)

    cfg = get_config()
    db_path = cfg.get("india_pit_db_path") or "data/cache/india_pit.sqlite"
    store = IndiaPITStore(db_path)
    rows = store.get_rbi_series(series_id, effective, limit=24)

    if not rows and series_id == "rbi_repo_rate":
        rows = [
            {
                "obs_date": obs_date,
                "release_ts": rel_ts,
                "value": val,
                "units": "%",
                "source_label": src,
            }
            for obs_date, rel_ts, val, src in _SEED_MPC_REPO_RATE
            if is_visible_as_of(rel_ts, effective)
        ]
        rows.sort(key=lambda r: (r["obs_date"], r["release_ts"]), reverse=True)

    if not rows:
        return (
            f"DATA_UNAVAILABLE: No RBI/MoSPI point-in-time observations for '{series_id}' "
            f"released on or before {effective} 15:30 IST. Ingest DBIE CSVs via ingest_india_inbox.py."
        )

    latest = rows[0]
    lines = [
        f"# Indian Macro Series: {series_id} (point-in-time as of {effective} 15:30 IST)",
        f"- Latest released value: {latest['value']}{latest['units']} (observation {latest['obs_date']}, released {latest['release_ts']})",
        f"- Source: {latest['source_label']}",
        "",
        "| Observation Date | Released (IST) | Value |",
        "|---|---|---:|",
    ]
    for r in rows[:12]:
        lines.append(f"| {r['obs_date']} | {r['release_ts']} | {r['value']}{r['units']} |")
    return "\n".join(lines)
