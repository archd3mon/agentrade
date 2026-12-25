"""SQLite point-in-time store for Indian filings, shareholding, corporate actions, and RBI macro."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from tradingagents.india.calendar import market_cutoff_ist, parse_ist_timestamp
from tradingagents.india.universe import strip_indian_suffix


class IndiaPITStore:
    """Point-in-time SQLite database keyed by exact dissemination timestamp (``broadcast_ts``)."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS financial_filings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticker TEXT NOT NULL,
                    period_end TEXT NOT NULL,
                    period_type TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    audited TEXT NOT NULL,
                    taxonomy TEXT NOT NULL,
                    broadcast_ts TEXT NOT NULL,
                    broadcast_epoch REAL NOT NULL,
                    source_file TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    restated_from TEXT,
                    UNIQUE(ticker, period_end, period_type, scope, broadcast_ts, source_file)
                );

                CREATE INDEX IF NOT EXISTS idx_fin_lookup
                    ON financial_filings (ticker, period_type, broadcast_epoch);

                CREATE TABLE IF NOT EXISTS shareholding_filings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticker TEXT NOT NULL,
                    quarter_end TEXT NOT NULL,
                    broadcast_ts TEXT NOT NULL,
                    broadcast_epoch REAL NOT NULL,
                    promoter_pct REAL,
                    public_pct REAL,
                    fii_pct REAL,
                    dii_pct REAL,
                    pledged_pct_of_promoter REAL,
                    pledged_pct_of_total REAL,
                    has_pledge_flag INTEGER,
                    source_file TEXT NOT NULL,
                    UNIQUE(ticker, quarter_end, broadcast_ts, source_file)
                );

                CREATE INDEX IF NOT EXISTS idx_shp_lookup
                    ON shareholding_filings (ticker, broadcast_epoch);

                CREATE TABLE IF NOT EXISTS corporate_actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticker TEXT NOT NULL,
                    ex_date TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    broadcast_ts TEXT NOT NULL,
                    broadcast_epoch REAL NOT NULL,
                    source_file TEXT NOT NULL,
                    UNIQUE(ticker, ex_date, action_type, description, source_file)
                );

                CREATE TABLE IF NOT EXISTS rbi_macro_series (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    series_id TEXT NOT NULL,
                    obs_date TEXT NOT NULL,
                    release_ts TEXT NOT NULL,
                    release_epoch REAL NOT NULL,
                    value REAL NOT NULL,
                    units TEXT NOT NULL,
                    source_label TEXT NOT NULL,
                    UNIQUE(series_id, obs_date, release_ts)
                );

                CREATE INDEX IF NOT EXISTS idx_rbi_lookup
                    ON rbi_macro_series (series_id, release_epoch, obs_date);
                """
            )

    @staticmethod
    def _norm_ticker(ticker: str) -> str:
        return strip_indian_suffix(ticker)

    def upsert_financial_filing(
        self,
        *,
        ticker: str,
        period_end: str,
        period_type: str,
        scope: str,
        audited: str,
        taxonomy: str,
        broadcast_ts: str,
        source_file: str,
        metrics_inr: dict[str, float],
        restated_from: str | None = None,
    ) -> None:
        dt_ist = parse_ist_timestamp(broadcast_ts)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO financial_filings (
                    ticker, period_end, period_type, scope, audited, taxonomy,
                    broadcast_ts, broadcast_epoch, source_file, metrics_json, restated_from
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, period_end, period_type, scope, broadcast_ts, source_file)
                DO UPDATE SET
                    audited = excluded.audited,
                    taxonomy = excluded.taxonomy,
                    metrics_json = excluded.metrics_json,
                    restated_from = excluded.restated_from
                """,
                (
                    self._norm_ticker(ticker),
                    period_end,
                    period_type,
                    scope,
                    audited,
                    taxonomy,
                    dt_ist.isoformat(),
                    dt_ist.timestamp(),
                    source_file,
                    json.dumps(metrics_inr, sort_keys=True),
                    restated_from,
                ),
            )

    def get_financial_history(
        self,
        ticker: str,
        as_of_date: str,
        *,
        period_type: str = "quarterly",
        scope: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Return latest point-in-time version per ``period_end`` as of ``trade_date 15:30 IST``."""
        cutoff = market_cutoff_ist(as_of_date).timestamp()
        norm = self._norm_ticker(ticker)
        query = (
            "SELECT * FROM financial_filings "
            "WHERE ticker = ? AND period_type = ? AND broadcast_epoch <= ? "
        )
        params: list[Any] = [norm, period_type, cutoff]
        if scope:
            query += "AND scope = ? "
            params.append(scope)
        query += "ORDER BY period_end DESC, broadcast_epoch DESC, id DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        # Keep latest version (highest broadcast_epoch) per (period_end, scope)
        # Prefer consolidated over standalone when scope is unspecified.
        by_period: dict[str, dict[str, Any]] = {}
        seen_versions: dict[tuple[str, str], int] = {}
        for row in rows:
            ver_key = (row["period_end"], row["scope"])
            seen_versions[ver_key] = seen_versions.get(ver_key, 0) + 1
            if row["period_end"] not in by_period:
                by_period[row["period_end"]] = {
                    "ticker": row["ticker"],
                    "period_end": row["period_end"],
                    "period_type": row["period_type"],
                    "scope": row["scope"],
                    "audited": row["audited"],
                    "taxonomy": row["taxonomy"],
                    "broadcast_ts": row["broadcast_ts"],
                    "source_file": row["source_file"],
                    "metrics_inr": json.loads(row["metrics_json"]),
                    "restated_from": row["restated_from"],
                }
            elif scope is None and by_period[row["period_end"]]["scope"] == "standalone" and row["scope"] == "consolidated":
                # Prefer consolidated if both exist for the same period_end
                by_period[row["period_end"]] = {
                    "ticker": row["ticker"],
                    "period_end": row["period_end"],
                    "period_type": row["period_type"],
                    "scope": row["scope"],
                    "audited": row["audited"],
                    "taxonomy": row["taxonomy"],
                    "broadcast_ts": row["broadcast_ts"],
                    "source_file": row["source_file"],
                    "metrics_inr": json.loads(row["metrics_json"]),
                    "restated_from": row["restated_from"],
                }

        items = list(by_period.values())[:limit]
        for item in items:
            vcount = seen_versions.get((item["period_end"], item["scope"]), 1)
            item["is_restatement"] = vcount > 1 or bool(item["restated_from"])
        return items

    def upsert_shareholding(
        self,
        *,
        ticker: str,
        quarter_end: str,
        broadcast_ts: str,
        source_file: str,
        promoter_pct: float | None = None,
        public_pct: float | None = None,
        fii_pct: float | None = None,
        dii_pct: float | None = None,
        pledged_pct_of_promoter: float | None = None,
        pledged_pct_of_total: float | None = None,
        has_pledge_flag: bool | None = None,
    ) -> None:
        dt_ist = parse_ist_timestamp(broadcast_ts)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO shareholding_filings (
                    ticker, quarter_end, broadcast_ts, broadcast_epoch,
                    promoter_pct, public_pct, fii_pct, dii_pct,
                    pledged_pct_of_promoter, pledged_pct_of_total, has_pledge_flag, source_file
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, quarter_end, broadcast_ts, source_file)
                DO UPDATE SET
                    promoter_pct = excluded.promoter_pct,
                    public_pct = excluded.public_pct,
                    fii_pct = excluded.fii_pct,
                    dii_pct = excluded.dii_pct,
                    pledged_pct_of_promoter = excluded.pledged_pct_of_promoter,
                    pledged_pct_of_total = excluded.pledged_pct_of_total,
                    has_pledge_flag = excluded.has_pledge_flag
                """,
                (
                    self._norm_ticker(ticker),
                    quarter_end,
                    dt_ist.isoformat(),
                    dt_ist.timestamp(),
                    promoter_pct,
                    public_pct,
                    fii_pct,
                    dii_pct,
                    pledged_pct_of_promoter,
                    pledged_pct_of_total,
                    None if has_pledge_flag is None else int(has_pledge_flag),
                    source_file,
                ),
            )

    def get_shareholding_history(
        self, ticker: str, as_of_date: str, *, limit: int = 4
    ) -> list[dict[str, Any]]:
        cutoff = market_cutoff_ist(as_of_date).timestamp()
        norm = self._norm_ticker(ticker)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM shareholding_filings
                WHERE ticker = ? AND broadcast_epoch <= ?
                ORDER BY quarter_end DESC, broadcast_epoch DESC, id DESC
                """,
                (norm, cutoff),
            ).fetchall()
        seen: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row["quarter_end"] not in seen:
                seen[row["quarter_end"]] = dict(row)
        return list(seen.values())[:limit]

    def upsert_corporate_action(
        self,
        *,
        ticker: str,
        ex_date: str,
        action_type: str,
        description: str,
        broadcast_ts: str,
        source_file: str,
    ) -> None:
        dt_ist = parse_ist_timestamp(broadcast_ts)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO corporate_actions (
                    ticker, ex_date, action_type, description, broadcast_ts, broadcast_epoch, source_file
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, ex_date, action_type, description, source_file)
                DO UPDATE SET broadcast_ts = excluded.broadcast_ts, broadcast_epoch = excluded.broadcast_epoch
                """,
                (
                    self._norm_ticker(ticker),
                    ex_date,
                    action_type.lower(),
                    description,
                    dt_ist.isoformat(),
                    dt_ist.timestamp(),
                    source_file,
                ),
            )

    def get_corporate_actions(
        self, ticker: str, as_of_date: str, *, limit: int = 20
    ) -> list[dict[str, Any]]:
        cutoff = market_cutoff_ist(as_of_date).timestamp()
        norm = self._norm_ticker(ticker)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM corporate_actions
                WHERE ticker = ? AND broadcast_epoch <= ?
                ORDER BY ex_date DESC, broadcast_epoch DESC
                LIMIT ?
                """,
                (norm, cutoff, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def upsert_rbi_observation(
        self,
        *,
        series_id: str,
        obs_date: str,
        release_ts: str,
        value: float,
        units: str,
        source_label: str,
    ) -> None:
        dt_ist = parse_ist_timestamp(release_ts)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO rbi_macro_series (
                    series_id, obs_date, release_ts, release_epoch, value, units, source_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(series_id, obs_date, release_ts)
                DO UPDATE SET value = excluded.value, units = excluded.units, source_label = excluded.source_label
                """,
                (
                    series_id.lower(),
                    obs_date,
                    dt_ist.isoformat(),
                    dt_ist.timestamp(),
                    float(value),
                    units,
                    source_label,
                ),
            )

    def get_rbi_series(
        self, series_id: str, as_of_date: str, *, limit: int = 24
    ) -> list[dict[str, Any]]:
        cutoff = market_cutoff_ist(as_of_date).timestamp()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM rbi_macro_series
                WHERE series_id = ? AND release_epoch <= ?
                ORDER BY obs_date DESC, release_epoch DESC
                LIMIT ?
                """,
                (series_id.lower(), cutoff, limit),
            ).fetchall()
        return [dict(r) for r in rows]
