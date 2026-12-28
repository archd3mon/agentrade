"""Point-in-time dated India news via GDELT DOC 2.0 API with pacing and disk cache."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.india.calendar import IST, is_visible_as_of
from tradingagents.india.universe import company_search_terms, is_indian_ticker

logger = logging.getLogger(__name__)

GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
_MIN_PACING_SECONDS = 6.0
_PACING_LOCK = threading.Lock()
_NEXT_ALLOWED_TS = 0.0


def _pace_gdelt(min_interval: float = _MIN_PACING_SECONDS) -> None:
    global _NEXT_ALLOWED_TS
    with _PACING_LOCK:
        now = time.monotonic()
        wait = _NEXT_ALLOWED_TS - now
        if wait > 0:
            time.sleep(wait)
            now = time.monotonic()
        _NEXT_ALLOWED_TS = now + min_interval


def _mark_gdelt_done(min_interval: float = _MIN_PACING_SECONDS) -> None:
    global _NEXT_ALLOWED_TS
    with _PACING_LOCK:
        _NEXT_ALLOWED_TS = time.monotonic() + min_interval


def _parse_gdelt_seendate(raw: str | None) -> datetime | None:
    """Parse GDELT ``seendate`` (e.g. ``20261218T101500Z`` or ``20261218101500``) to IST."""
    if not raw:
        return None
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) < 14:
        return None
    from datetime import UTC

    try:
        utc_dt = datetime.strptime(digits[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None
    return utc_dt.astimezone(IST)


def _query_gdelt(
    query: str,
    start_date: str,
    end_date: str,
    *,
    max_records: int = 50,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    cfg = get_config()
    cache_dir = Path(cfg.get("data_cache_dir") or "data/cache") / "gdelt"
    params = {
        "query": query,
        "mode": "ArtList",
        "format": "json",
        "maxrecords": str(max(1, min(int(max_records), 250))),
        "sort": "DateDesc",
        "startdatetime": start_date.replace("-", "") + "000000",
        "enddatetime": end_date.replace("-", "") + "235959",
    }
    cache_key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    cache_file = cache_dir / f"{cache_key}.json"
    if use_cache and cache_file.is_file():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except ValueError:
            pass

    last_exc: Exception | None = None
    for attempt in range(2):
        _pace_gdelt()
        try:
            resp = requests.get(
                GDELT_DOC_URL,
                params=params,
                timeout=15,
                headers={"User-Agent": "agentrade-india/0.1"},
            )
            _mark_gdelt_done()
            if resp.status_code == 429:
                last_exc = RuntimeError("HTTP 429 rate limited by GDELT DOC 2.0")
                if attempt == 0:
                    time.sleep(4.0)
                continue
            resp.raise_for_status()
            body = (resp.text or "").strip()
            if not body:
                articles = []
            else:
                payload = resp.json()
                articles = payload.get("articles") or []
            if use_cache:
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps(articles), encoding="utf-8")
            return articles
        except (requests.RequestException, ValueError) as exc:
            _mark_gdelt_done()
            last_exc = exc
            time.sleep(2.0 * (attempt + 1))

    raise VendorUnavailableError(f"GDELT DOC 2.0 request failed: {last_exc}")


def get_news_gdelt(ticker: str, start_date: str, end_date: str) -> str:
    """Retrieve dated India equity news from GDELT DOC 2.0, strictly <= ``end_date 15:30 IST``."""
    if not is_indian_ticker(ticker):
        raise NoMarketDataError(ticker, ticker, "GDELT India news vendor serves .NS/.BO tickers")

    terms = company_search_terms(ticker)
    term_expr = " OR ".join(f'"{t}"' for t in terms[:3])
    query = f"({term_expr}) sourcelang:eng (India OR NSE OR BSE OR stock OR profit OR RBI)"
    limit = int(get_config().get("news_article_limit", 20))
    raw_articles = _query_gdelt(query, start_date, end_date, max_records=max(limit * 2, 30))

    filtered: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    for art in raw_articles:
        pub_ist = _parse_gdelt_seendate(art.get("seendate"))
        if pub_ist is None:
            continue
        if pub_ist.date().isoformat() < start_date:
            continue
        if not is_visible_as_of(pub_ist, end_date):
            continue
        title = (art.get("title") or "").strip()
        if not title or title in seen_titles:
            continue
        seen_titles.add(title)
        filtered.append(
            {
                "title": title,
                "domain": (art.get("domain") or "unknown").strip(),
                "url": (art.get("url") or "").strip(),
                "pub_ist": pub_ist.strftime("%Y-%m-%d %H:%M IST"),
            }
        )
        if len(filtered) >= limit:
            break

    if not filtered:
        return (
            f"NO_DATA_AVAILABLE: No GDELT DOC 2.0 English India articles found for "
            f"{ticker.upper()} in [{start_date}, {end_date} 15:30 IST]."
        )

    lines = [
        f"## {ticker.upper()} News via GDELT DOC 2.0 ({start_date} to {end_date} 15:30 IST):",
        "",
    ]
    for a in filtered:
        lines.append(f"### {a['title']} ({a['domain']}, {a['pub_ist']})")
        if a["url"]:
            lines.append(f"Link: {a['url']}")
        lines.append("")
    lines.append("Attribution: GDELT Project (https://www.gdeltproject.org/)")
    return "\n".join(lines).strip()


def get_global_news_gdelt(
    as_of_date: str,
    look_back_days: int | None = None,
    limit: int | None = None,
) -> str:
    """Retrieve dated India macro/market news from GDELT DOC 2.0."""
    cfg = get_config()
    days = int(look_back_days or cfg.get("global_news_lookback_days", 7))
    max_items = int(limit or cfg.get("global_news_article_limit", 10))
    start_date = (datetime.strptime(as_of_date, "%Y-%m-%d") - timedelta(days=days)).strftime("%Y-%m-%d")

    query = '(RBI OR "Reserve Bank of India" OR "Nifty 50" OR SEBI OR "India GDP" OR "India CPI") sourcelang:eng'
    raw_articles = _query_gdelt(query, start_date, as_of_date, max_records=max(max_items * 2, 25))

    filtered: list[dict[str, str]] = []
    seen: set[str] = set()
    for art in raw_articles:
        pub_ist = _parse_gdelt_seendate(art.get("seendate"))
        if pub_ist is None or pub_ist.date().isoformat() < start_date:
            continue
        if not is_visible_as_of(pub_ist, as_of_date):
            continue
        title = (art.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        filtered.append(
            {
                "title": title,
                "domain": (art.get("domain") or "unknown").strip(),
                "url": (art.get("url") or "").strip(),
                "pub_ist": pub_ist.strftime("%Y-%m-%d %H:%M IST"),
            }
        )
        if len(filtered) >= max_items:
            break

    if not filtered:
        return (
            f"NO_DATA_AVAILABLE: No GDELT DOC 2.0 India macro articles found in "
            f"[{start_date}, {as_of_date} 15:30 IST]."
        )

    lines = [f"## India Macro & Market News via GDELT DOC 2.0 ({start_date} to {as_of_date} 15:30 IST):", ""]
    for a in filtered:
        lines.append(f"### {a['title']} ({a['domain']}, {a['pub_ist']})")
        if a["url"]:
            lines.append(f"Link: {a['url']}")
        lines.append("")
    lines.append("Attribution: GDELT Project (https://www.gdeltproject.org/)")
    return "\n".join(lines).strip()
