"""Measure real StockTwits, Indian Reddit RSS, and GDELT DOC 2.0 coverage for the 10-stock universe."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen

from tradingagents.dataflows.vendors.reddit import _fetch_subreddit_rss
from tradingagents.india.news_gdelt import _query_gdelt
from tradingagents.india.universe import company_search_terms, load_universe

INDIAN_SUBREDDITS = ("IndianStreetBets", "IndiaInvestments", "IndianStockMarket")
_UA = "agentrade-india/0.1 (+https://github.com/archd3mon/agentrade)"


def count_stocktwits(symbol: str) -> tuple[int, str]:
    url = f"https://api.stocktwits.com/api/2/streams/symbol/{symbol}.json"
    req = Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=10.0) as resp:
            data = json.loads(resp.read())
        return len(data.get("messages") or []), "ok"
    except Exception as exc:
        return 0, type(exc).__name__


def count_indian_reddit(query_term: str) -> tuple[int, str]:
    subs = "+".join(INDIAN_SUBREDDITS)
    posts = _fetch_subreddit_rss(query_term, subs, limit=50, timeout=10.0)
    if posts is None:
        return 0, "fetch_failed"
    return len(posts), "ok"


def main() -> int:
    end_dt = datetime.now().date()
    start_dt = end_dt - timedelta(days=7)
    rows = []
    for inst in load_universe():
        st_ns, st_ns_status = count_stocktwits(inst.yf_ticker)
        st_bare, st_bare_status = count_stocktwits(inst.nse_symbol)
        rd_count, rd_status = count_indian_reddit(inst.nse_symbol)
        terms = company_search_terms(inst.yf_ticker)
        term_expr = " OR ".join(f'"{t}"' for t in terms[:2])
        q = f"({term_expr}) sourcelang:eng (India OR NSE OR BSE)"
        try:
            gdelt_arts = _query_gdelt(q, start_dt.isoformat(), end_dt.isoformat(), max_records=25)
            gdelt_count, gdelt_status = len(gdelt_arts), "ok"
        except Exception as exc:
            gdelt_count, gdelt_status = 0, str(exc)

        row = {
            "ticker": inst.yf_ticker,
            "stocktwits_ns": st_ns,
            "stocktwits_ns_status": st_ns_status,
            "stocktwits_bare": st_bare,
            "stocktwits_bare_status": st_bare_status,
            "reddit_india_7d": rd_count,
            "reddit_status": rd_status,
            "gdelt_7d": gdelt_count,
            "gdelt_status": gdelt_status,
        }
        rows.append(row)
        print(json.dumps(row))

    out_path = Path("results/phase2_coverage_audit.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
