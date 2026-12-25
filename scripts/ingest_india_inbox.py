"""Validate and ingest manually downloaded BSE XBRL filings, RBI CSVs, and corporate actions."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from tradingagents.india.calendar import parse_ist_timestamp
from tradingagents.india.store import IndiaPITStore
from tradingagents.india.xbrl_parser import parse_results_xbrl, parse_shp_xbrl


def ingest_manifest(
    inbox_dir: Path,
    db_path: Path,
    *,
    verify_only: bool = False,
) -> dict[str, int]:
    """Read ``inbox_dir/manifest.csv`` and ingest all validated entries into ``db_path``."""
    manifest = inbox_dir / "manifest.csv"
    if not manifest.is_file():
        raise FileNotFoundError(f"Missing inbox manifest: {manifest}")

    store = IndiaPITStore(db_path)
    counts = {"results_periods": 0, "shareholding": 0, "corporate_actions": 0, "rbi_macro": 0}

    with manifest.open("r", encoding="utf-8", newline="") as fh:
        for idx, row in enumerate(csv.DictReader(fh), start=2):
            rel_file = (row.get("filename") or "").strip()
            ticker = (row.get("ticker") or "").strip().upper()
            doc_type = (row.get("doc_type") or "").strip().lower()
            broadcast_ts = (row.get("broadcast_ts_ist") or "").strip()

            if not rel_file or not doc_type or not broadcast_ts:
                raise ValueError(
                    f"Manifest row {idx}: filename, doc_type, and broadcast_ts_ist are required"
                )
            bcast_dt = parse_ist_timestamp(broadcast_ts)
            file_path = (inbox_dir / rel_file).resolve()
            if not file_path.is_file():
                raise FileNotFoundError(f"Manifest row {idx}: file not found: {file_path}")

            if doc_type == "xbrl_results":
                if not ticker:
                    raise ValueError(f"Manifest row {idx}: ticker required for xbrl_results")
                scope = (row.get("scope") or "consolidated").strip().lower()
                audited = (row.get("audited") or "unaudited").strip().lower()
                mult_raw = (row.get("unit_multiplier") or "").strip()
                mult = float(mult_raw) if mult_raw else None
                restated_from = (row.get("restated_from") or "").strip() or None
                periods = parse_results_xbrl(
                    file_path,
                    default_scope=scope,
                    default_audited=audited,
                    unit_multiplier_override=mult,
                )
                if not periods:
                    raise ValueError(f"Manifest row {idx}: no periods extracted from {rel_file}")
                for p in periods:
                    if bcast_dt.date().isoformat() < p.period_end:
                        raise ValueError(
                            f"Manifest row {idx}: broadcast_ts {broadcast_ts} precedes period_end {p.period_end}"
                        )
                    if not verify_only:
                        store.upsert_financial_filing(
                            ticker=ticker,
                            period_end=p.period_end,
                            period_type=p.period_type,
                            scope=p.scope,
                            audited=p.audited,
                            taxonomy=p.taxonomy,
                            broadcast_ts=bcast_dt.isoformat(),
                            source_file=rel_file,
                            metrics_inr=p.metrics_inr,
                            restated_from=restated_from,
                        )
                    counts["results_periods"] += 1

            elif doc_type == "shp":
                if not ticker:
                    raise ValueError(f"Manifest row {idx}: ticker required for shp")
                shp = parse_shp_xbrl(file_path)
                q_end = (row.get("period_end") or "").strip() or shp.quarter_end
                if not q_end:
                    raise ValueError(f"Manifest row {idx}: quarter_end missing in {rel_file}")
                if bcast_dt.date().isoformat() < q_end:
                    raise ValueError(
                        f"Manifest row {idx}: broadcast_ts {broadcast_ts} precedes quarter_end {q_end}"
                    )
                if not verify_only:
                    store.upsert_shareholding(
                        ticker=ticker,
                        quarter_end=q_end,
                        broadcast_ts=bcast_dt.isoformat(),
                        source_file=rel_file,
                        promoter_pct=shp.promoter_pct,
                        public_pct=shp.public_pct,
                        fii_pct=shp.fii_pct,
                        dii_pct=shp.dii_pct,
                        pledged_pct_of_promoter=shp.pledged_pct_of_promoter,
                        pledged_pct_of_total=shp.pledged_pct_of_total,
                        has_pledge_flag=shp.has_pledge_flag,
                    )
                counts["shareholding"] += 1

            elif doc_type == "corporate_actions":
                with file_path.open("r", encoding="utf-8", newline="") as cafh:
                    for ca in csv.DictReader(cafh):
                        ca_ticker = (ca.get("ticker") or ticker).strip().upper()
                        ex_date = (ca.get("ex_date") or "").strip()
                        action_type = (ca.get("action_type") or "").strip()
                        desc = (ca.get("description") or "").strip()
                        ca_bcast = (ca.get("broadcast_ts_ist") or broadcast_ts).strip()
                        if not verify_only:
                            store.upsert_corporate_action(
                                ticker=ca_ticker,
                                ex_date=ex_date,
                                action_type=action_type,
                                description=desc,
                                broadcast_ts=ca_bcast,
                                source_file=rel_file,
                            )
                        counts["corporate_actions"] += 1

            elif doc_type == "rbi_macro":
                with file_path.open("r", encoding="utf-8", newline="") as rfh:
                    for rrow in csv.DictReader(rfh):
                        if not verify_only:
                            store.upsert_rbi_observation(
                                series_id=rrow["series_id"].strip(),
                                obs_date=rrow["obs_date"].strip(),
                                release_ts=rrow["release_ts_ist"].strip(),
                                value=float(rrow["value"]),
                                units=rrow.get("units", "%").strip(),
                                source_label=rrow.get("source_label", rel_file).strip(),
                            )
                        counts["rbi_macro"] += 1

            else:
                raise ValueError(f"Manifest row {idx}: unsupported doc_type {doc_type!r}")

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest manual Indian filings into PIT SQLite store.")
    parser.add_argument("--inbox", default="data/inbox", help="Inbox folder containing manifest.csv")
    parser.add_argument("--db", default="data/cache/india_pit.sqlite", help="SQLite PIT database path")
    parser.add_argument("--verify", action="store_true", help="Validate without writing to SQLite")
    args = parser.parse_args(argv)

    counts = ingest_manifest(Path(args.inbox), Path(args.db), verify_only=args.verify)
    print(f"Ingestion summary (verify_only={args.verify}): {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
