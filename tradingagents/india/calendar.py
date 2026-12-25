"""NSE trading holiday calendar and 15:30 IST market-close point-in-time rules."""

from __future__ import annotations

import csv
import functools
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
NSE_CLOSE_TIME = time(15, 30, 0)

_DEFAULT_HOLIDAYS_CSV = (
    Path(__file__).resolve().parents[2] / "data" / "reference" / "nse_holidays.csv"
)


@functools.lru_cache(maxsize=8)
def load_nse_holidays(csv_path: str | Path | None = None) -> frozenset[date]:
    """Load closed NSE trading dates from CSV."""
    path = Path(csv_path) if csv_path else _DEFAULT_HOLIDAYS_CSV
    if not path.is_file():
        return frozenset()
    holidays: set[date] = set()
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("market_status") or "").strip().lower() != "closed":
                continue
            raw_date = (row.get("date") or "").strip()
            if raw_date:
                holidays.add(date.fromisoformat(raw_date))
    return frozenset(holidays)


def is_nse_trading_day(day: date | str, csv_path: str | Path | None = None) -> bool:
    """Return True if ``day`` is a weekday and not a closed NSE equity holiday."""
    d = date.fromisoformat(day) if isinstance(day, str) else day
    if d.weekday() >= 5:
        return False
    return d not in load_nse_holidays(csv_path)


def next_nse_trading_day(day: date | str, csv_path: str | Path | None = None) -> date:
    """Return the first NSE trading day strictly after ``day``."""
    cursor = (date.fromisoformat(day) if isinstance(day, str) else day) + timedelta(days=1)
    while not is_nse_trading_day(cursor, csv_path):
        cursor += timedelta(days=1)
    return cursor


def previous_nse_trading_day(day: date | str, csv_path: str | Path | None = None) -> date:
    """Return the most recent NSE trading day strictly before ``day``."""
    cursor = (date.fromisoformat(day) if isinstance(day, str) else day) - timedelta(days=1)
    while not is_nse_trading_day(cursor, csv_path):
        cursor -= timedelta(days=1)
    return cursor


def parse_ist_timestamp(value: str | datetime) -> datetime:
    """Parse an ISO timestamp string or datetime into timezone-aware ``Asia/Kolkata``.

    Naive datetimes or date-only strings (``YYYY-MM-DD``) are treated as ``15:30 IST``
    only when explicitly parsed via ``market_cutoff_ist``; naive ``datetime`` objects
    passed here are assumed to be IST.
    """
    if isinstance(value, datetime):
        return value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)
    raw = str(value).strip()
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        # Date-only timestamps are treated as end-of-day unless caller specifies time.
        d = date.fromisoformat(raw)
        return datetime.combine(d, time(23, 59, 59), tzinfo=IST)
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    dt = datetime.fromisoformat(normalized)
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def market_cutoff_ist(trade_date: str | date) -> datetime:
    """Return the NSE cash market close instant ``YYYY-MM-DD 15:30:00+05:30``."""
    d = date.fromisoformat(trade_date) if isinstance(trade_date, str) else trade_date
    return datetime.combine(d, NSE_CLOSE_TIME, tzinfo=IST)


def is_visible_as_of(
    broadcast_ts: str | datetime,
    trade_date: str | date,
    *,
    cutoff_at_close: bool = True,
) -> bool:
    """Return True iff ``broadcast_ts`` was public on or before ``trade_date``'s cutoff.

    When ``cutoff_at_close`` is True (default for exchange filings/news), a record
    published at 16:42 IST on ``trade_date`` is NOT visible on ``trade_date`` because
    the 15:30 IST cash session had already closed.
    """
    pub = parse_ist_timestamp(broadcast_ts)
    if cutoff_at_close:
        cutoff = market_cutoff_ist(trade_date)
    else:
        d = date.fromisoformat(trade_date) if isinstance(trade_date, str) else trade_date
        cutoff = datetime.combine(d, time(23, 59, 59), tzinfo=IST)
    return pub <= cutoff
