"""Validate and ingest manually downloaded XBRL filings, NSE CF CSVs, RBI CSVs, and actions."""

from __future__ import annotations

import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from tradingagents.india.calendar import IST, parse_ist_timestamp
from tradingagents.india.store import IndiaPITStore
from tradingagents.india.universe import load_universe
from tradingagents.india.xbrl_parser import parse_results_xbrl, parse_shp_xbrl

_CF_FR_RE = re.compile(r"^CF-FR-equities-([A-Za-z0-9&]+?)(?:-\d{2}-|\.csv)", re.IGNORECASE)
_CF_IF_RE = re.compile(
    r"^CF-Integrated-Filing-.*?-([A-Za-z0-9&]+?)(?:-\d{2}-|\.csv)", re.IGNORECASE
)
_CF_SHP_RE = re.compile(
    r"^CF-Shareholding-Pattern-equities-([A-Za-z0-9&]+?)(?:-\d{2}-|\.csv)", re.IGNORECASE
)


def _parse_nse_dt(raw: str | None) -> str:
    """Parse NSE CSV timestamps like ``23-Jan-2025 12:28:01`` or ``21-OCT-2026 16:25:19`` to IST ISO."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("Empty NSE timestamp")
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%B-%Y %H:%M:%S", "%d-%b-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(text.title() if "%b" in fmt else text, fmt)
            return dt.replace(tzinfo=IST).isoformat()
        except ValueError:
            continue
    return parse_ist_timestamp(text).isoformat()


def _parse_nse_date(raw: str | None) -> str:
    text = (raw or "").strip()
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text.title() if "%b" in fmt else text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized NSE date format: {raw!r}")


def _parse_float(raw: str | None) -> float | None:
    text = (raw or "").strip().replace(",", "")
    if not text or text == "-":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _ticker_from_company_name(name: str | None) -> str | None:
    cleaned = (name or "").strip().lower()
    if not cleaned:
        return None
    for inst in load_universe():
        if inst.company_name.lower() == cleaned:
            return inst.nse_symbol
    return None


def _url_basename(url: str | None) -> str | None:
    raw = (url or "").strip()
    if not raw:
        return None
    name = Path(urlparse(raw).path).name
    return name or None


def _index_local_xmls(inbox_dir: Path) -> dict[str, Path]:
    """Index manually saved .xml files inside inbox_dir by basename."""
    found: dict[str, Path] = {}
    for path in inbox_dir.rglob("*.xml"):
        found[path.name] = path
    return found


def ingest_nse_cf_csvs(
    inbox_dir: Path,
    store: IndiaPITStore,
    *,
    verify_only: bool = False,
) -> dict[str, int]:
    """Ingest NSE Corporate Filings CSV exports (``CF-FR-*`` and ``CF-Shareholding-Pattern-*``).

    - ``CF-Shareholding-Pattern-equities-*.csv`` provides quarter-end, Promoter/Public %,
      and exact ``EXCHANGE DISSEMINATION TIME``, optionally enriched by local ``SHP_*.xml``.
    - ``CF-FR-equities-*.csv`` provides exact ``Exchange Dissemination Time``, scope, and
      audited flags for any matching financial results ``.xml`` saved into ``inbox_dir``.
    """
    counts = {"results_periods": 0, "shareholding": 0, "matched_fr_csv_rows": 0}
    local_xmls = _index_local_xmls(inbox_dir)

    for csv_path in sorted(inbox_dir.glob("CF-Shareholding-Pattern-equities-*.csv")):
        m = _CF_SHP_RE.match(csv_path.name)
        csv_ticker = m.group(1).upper() if m else None
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                ticker = csv_ticker or _ticker_from_company_name(row.get("COMPANY"))
                if not ticker:
                    continue
                q_end = _parse_nse_date(row.get("AS ON DATE"))
                bcast_raw = (
                    row.get("EXCHANGE DISSEMINATION TIME")
                    or row.get("BROADCAST DATE/TIME")
                    or row.get("SUBMISSION DATE")
                )
                bcast_iso = _parse_nse_dt(bcast_raw)
                promoter_pct = _parse_float(row.get("PROMOTER & PROMOTER GROUP (A)"))
                public_pct = _parse_float(row.get("PUBLIC (B)"))
                fii_pct = None
                dii_pct = None
                pledged_prom = None
                pledged_total = None
                has_pledge = None
                source_file = csv_path.name

                xml_name = _url_basename(row.get("ACTION"))
                if xml_name and xml_name in local_xmls:
                    shp = parse_shp_xbrl(local_xmls[xml_name])
                    promoter_pct = shp.promoter_pct if shp.promoter_pct is not None else promoter_pct
                    public_pct = shp.public_pct if shp.public_pct is not None else public_pct
                    fii_pct = shp.fii_pct
                    dii_pct = shp.dii_pct
                    pledged_prom = shp.pledged_pct_of_promoter
                    pledged_total = shp.pledged_pct_of_total
                    has_pledge = shp.has_pledge_flag
                    source_file = str(local_xmls[xml_name].relative_to(inbox_dir))

                if not verify_only:
                    store.upsert_shareholding(
                        ticker=ticker,
                        quarter_end=q_end,
                        broadcast_ts=bcast_iso,
                        source_file=source_file,
                        promoter_pct=promoter_pct,
                        public_pct=public_pct,
                        fii_pct=fii_pct,
                        dii_pct=dii_pct,
                        pledged_pct_of_promoter=pledged_prom,
                        pledged_pct_of_total=pledged_total,
                        has_pledge_flag=has_pledge,
                    )
                counts["shareholding"] += 1

    for csv_path in sorted(inbox_dir.glob("CF-FR-equities-*.csv")):
        m = _CF_FR_RE.match(csv_path.name)
        csv_ticker = m.group(1).upper() if m else None
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                counts["matched_fr_csv_rows"] += 1
                xml_name = _url_basename(row.get("** XBRL"))
                if not xml_name or xml_name not in local_xmls:
                    continue
                ticker = csv_ticker or _ticker_from_company_name(row.get("COMPANY NAME"))
                if not ticker:
                    continue
                bcast_raw = row.get("Exchange Dissemination Time") or row.get("Exchange Received Time")
                bcast_iso = _parse_nse_dt(bcast_raw)
                raw_scope = (row.get("CONSOLIDATED / NON-CONSOLIDATED") or "").strip().lower()
                scope = "standalone" if "non-consolidated" in raw_scope or "standalone" in raw_scope else "consolidated"
                raw_aud = (row.get("AUDITED / UNAUDITED") or "").strip().lower()
                audited = "unaudited" if "un-audit" in raw_aud or "unaudit" in raw_aud else "audited"
                xml_path = local_xmls[xml_name]
                periods = parse_results_xbrl(xml_path, default_scope=scope, default_audited=audited)
                for p in periods:
                    if not verify_only:
                        store.upsert_financial_filing(
                            ticker=ticker,
                            period_end=p.period_end,
                            period_type=p.period_type,
                            scope=p.scope,
                            audited=p.audited,
                            taxonomy=p.taxonomy,
                            broadcast_ts=bcast_iso,
                            source_file=str(xml_path.relative_to(inbox_dir)),
                            metrics_inr=p.metrics_inr,
                        )
                    counts["results_periods"] += 1

    for csv_path in sorted(inbox_dir.glob("CF-Integrated-Filing-*.csv")):
        m = _CF_IF_RE.match(csv_path.name)
        csv_ticker = m.group(1).upper() if m else None
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            for raw_row in csv.DictReader(fh):
                row = {k.strip(): (v or "").strip() for k, v in raw_row.items() if k}
                counts["matched_fr_csv_rows"] += 1
                xml_name = _url_basename(row.get("XBRL"))
                if not xml_name or xml_name not in local_xmls:
                    continue
                ticker = (
                    (row.get("SYMBOL") or "").upper()
                    or csv_ticker
                    or _ticker_from_company_name(row.get("COMPANY NAME"))
                )
                if not ticker:
                    continue
                bcast_raw = (
                    row.get("EXCHANGE DISSEMINATION TIME")
                    or row.get("REVISED DATE/TIME")
                    or row.get("BROADCAST DATE/TIME")
                )
                bcast_iso = _parse_nse_dt(bcast_raw)
                raw_scope = (row.get("CONSOLIDATED / STANDALONE") or "").lower()
                scope = (
                    "standalone"
                    if "non-consolidated" in raw_scope or "standalone" in raw_scope
                    else "consolidated"
                )
                raw_aud = (row.get("AUDITED / UNAUDITED") or "").lower()
                audited = "unaudited" if "un-audit" in raw_aud or "unaudit" in raw_aud else "audited"
                restated_from = "prior_filing" if "revision" in (row.get("TYPE OF SUBMISSION") or "").lower() else None
                xml_path = local_xmls[xml_name]
                periods = parse_results_xbrl(xml_path, default_scope=scope, default_audited=audited)
                for p in periods:
                    if not verify_only:
                        store.upsert_financial_filing(
                            ticker=ticker,
                            period_end=p.period_end,
                            period_type=p.period_type,
                            scope=p.scope,
                            audited=p.audited,
                            taxonomy=p.taxonomy,
                            broadcast_ts=bcast_iso,
                            source_file=str(xml_path.relative_to(inbox_dir)),
                            metrics_inr=p.metrics_inr,
                            restated_from=restated_from,
                        )
                    counts["results_periods"] += 1

    return counts


def ingest_manifest(
    inbox_dir: Path,
    db_path: Path,
    *,
    verify_only: bool = False,
) -> dict[str, int]:
    """Ingest ``manifest.csv`` (if present) plus any NSE Corporate Filings CSV exports."""
    manifest = inbox_dir / "manifest.csv"
    has_cf_csvs = bool(
        list(inbox_dir.glob("CF-Shareholding-Pattern-equities-*.csv"))
        or list(inbox_dir.glob("CF-FR-equities-*.csv"))
        or list(inbox_dir.glob("CF-Integrated-Filing-*.csv"))
    )
    if not manifest.is_file() and not has_cf_csvs:
        raise FileNotFoundError(f"Missing inbox manifest or NSE CF CSVs in: {inbox_dir}")

    store = IndiaPITStore(db_path)
    counts = {
        "results_periods": 0,
        "shareholding": 0,
        "corporate_actions": 0,
        "rbi_macro": 0,
        "matched_fr_csv_rows": 0,
    }

    if manifest.is_file():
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

    if has_cf_csvs:
        cf_counts = ingest_nse_cf_csvs(inbox_dir, store, verify_only=verify_only)
        counts["results_periods"] += cf_counts["results_periods"]
        counts["shareholding"] += cf_counts["shareholding"]
        counts["matched_fr_csv_rows"] += cf_counts["matched_fr_csv_rows"]

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest manual Indian filings into PIT SQLite store.")
    parser.add_argument("--inbox", default="data/inbox", help="Inbox folder containing manifest.csv / CF CSVs")
    parser.add_argument("--db", default="data/cache/india_pit.sqlite", help="SQLite PIT database path")
    parser.add_argument("--verify", action="store_true", help="Validate without writing to SQLite")
    args = parser.parse_args(argv)

    counts = ingest_manifest(Path(args.inbox), Path(args.db), verify_only=args.verify)
    print(f"Ingestion summary (verify_only={args.verify}): {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
