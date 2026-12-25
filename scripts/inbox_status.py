"""Local-only helper to organize manual NSE downloads and track 10-stock XBRL coverage.

Performs ZERO network requests. Never downloads from exchange servers; only inspects
local ``data/inbox/``, ``data/cache/india_pit.sqlite``, and optionally moves files
the user manually downloaded into ``~/Downloads``.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from scripts.ingest_india_inbox import _parse_nse_date, ingest_manifest
from tradingagents.india.store import IndiaPITStore
from tradingagents.india.universe import load_universe

TARGET_QUARTERS: tuple[str, ...] = (
    "2025-09-30",
    "2025-12-31",
    "2026-03-31",
    "2026-06-30",
    "2026-09-30",
)


def _known_xml_basenames(inbox_dir: Path) -> tuple[set[str], set[str]]:
    """Return (results_xml_names, shp_xml_names) referenced in local CF-*.csv files."""
    fr_names: set[str] = set()
    shp_names: set[str] = set()
    for p in inbox_dir.glob("CF-FR-equities-*.csv"):
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                url = (row.get("** XBRL") or "").strip()
                if url:
                    fr_names.add(Path(urlparse(url).path).name)
    for p in inbox_dir.glob("CF-Shareholding-Pattern-equities-*.csv"):
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                url = (row.get("ACTION") or "").strip()
                if url:
                    shp_names.add(Path(urlparse(url).path).name)
    return fr_names, shp_names


def claim_manual_downloads(downloads_dir: Path, inbox_dir: Path) -> list[Path]:
    """Move manually downloaded NSE CF CSVs and XBRL XMLs from ``downloads_dir`` into ``inbox_dir``."""
    if not downloads_dir.is_dir():
        return []
    inbox_dir.mkdir(parents=True, exist_ok=True)
    results_dir = inbox_dir / "xbrl_results"
    shp_dir = inbox_dir / "shp"
    results_dir.mkdir(parents=True, exist_ok=True)
    shp_dir.mkdir(parents=True, exist_ok=True)

    moved: list[Path] = []
    # First claim CSVs so _known_xml_basenames sees newly downloaded CF-*.csv manifests too.
    for pattern in ("CF-FR-equities-*.csv", "CF-Shareholding-Pattern-equities-*.csv"):
        for src in sorted(downloads_dir.glob(pattern)):
            dst = inbox_dir / src.name
            if not dst.exists():
                shutil.move(str(src), str(dst))
                moved.append(dst)

    fr_names, shp_names = _known_xml_basenames(inbox_dir)
    for src in sorted(downloads_dir.glob("*.xml")):
        name = src.name
        if name in shp_names or name.upper().startswith("SHP_"):
            dst = shp_dir / name
        elif name in fr_names or name.upper().startswith(("BANKING_", "IND_AS_", "INSURANCE_")):
            dst = results_dir / name
        else:
            continue
        if not dst.exists():
            shutil.move(str(src), str(dst))
            moved.append(dst)

    return moved


def missing_xbrl_links(inbox_dir: Path, db_path: Path) -> dict[str, list[dict[str, str]]]:
    """Return missing Consolidated 2025-2026 XBRL URLs referenced by downloaded CF-FR CSVs."""
    store = IndiaPITStore(db_path)
    local_xmls = {p.name for p in inbox_dir.rglob("*.xml")}
    missing: dict[str, list[dict[str, str]]] = {}

    for csv_path in sorted(inbox_dir.glob("CF-FR-equities-*.csv")):
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                try:
                    period_end = _parse_nse_date(row.get("PERIOD ENDED"))
                except ValueError:
                    continue
                if period_end not in TARGET_QUARTERS:
                    continue
                scope_raw = (row.get("CONSOLIDATED / NON-CONSOLIDATED") or "").lower()
                if "non-consolidated" in scope_raw or "standalone" in scope_raw:
                    continue
                url = (row.get("** XBRL") or "").strip()
                if not url:
                    continue
                xml_name = Path(urlparse(url).path).name
                if xml_name in local_xmls:
                    continue
                company = (row.get("COMPANY NAME") or csv_path.name).strip()
                # Check if already ingested from another source
                ticker_match = next(
                    (u.nse_symbol for u in load_universe() if u.company_name.lower() == company.lower()),
                    company,
                )
                existing = {
                    f["period_end"]
                    for f in store.get_financial_history(ticker_match, "2099-12-31", limit=20)
                }
                if period_end in existing:
                    continue
                missing.setdefault(ticker_match, []).append(
                    {"period_end": period_end, "xml": xml_name, "url": url}
                )
    return missing


def render_coverage_report(inbox_dir: Path, db_path: Path) -> str:
    """Render a 10-stock coverage matrix and next-click checklist."""
    store = IndiaPITStore(db_path)
    lines = [
        "## 10-Stock India Filing Coverage (Target Quarters: 2025-09-30 .. 2026-09-30)",
        "",
        "| Ticker | 2025-09-30 | 2025-12-31 | 2026-03-31 | 2026-06-30 | 2026-09-30 | SHP Quarters |",
        "|---|---|---|---|---|---|---:|",
    ]
    for inst in load_universe():
        q_dates = {
            f["period_end"]
            for f in store.get_financial_history(inst.yf_ticker, "2099-12-31", period_type="quarterly", limit=20)
        }
        a_dates = {
            f["period_end"]
            for f in store.get_financial_history(inst.yf_ticker, "2099-12-31", period_type="annual", limit=10)
        }
        have = q_dates | a_dates
        cells = ["OK" if q in have else "-" for q in TARGET_QUARTERS]
        shp_cnt = len(store.get_shareholding_history(inst.yf_ticker, "2099-12-31", limit=10))
        lines.append(f"| {inst.nse_symbol} | {' | '.join(cells)} | {shp_cnt} |")

    missing = missing_xbrl_links(inbox_dir, db_path)
    if missing:
        lines += ["", "## Missing Consolidated XBRL Links From Your Downloaded CSVs"]
        for sym, items in missing.items():
            for it in items:
                lines.append(f"- {sym} ({it['period_end']}): {it['url']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Organize manual downloads and check India PIT coverage.")
    parser.add_argument("--inbox", default="data/inbox", help="Inbox directory")
    parser.add_argument("--db", default="data/cache/india_pit.sqlite", help="SQLite PIT DB path")
    parser.add_argument(
        "--claim-downloads",
        action="store_true",
        help="Move manually downloaded NSE CF CSVs & XBRL XMLs from ~/Downloads into data/inbox/",
    )
    parser.add_argument("--downloads-dir", default=str(Path.home() / "Downloads"), help="Downloads folder")
    args = parser.parse_args(argv)

    inbox = Path(args.inbox)
    db_path = Path(args.db)
    if args.claim_downloads:
        moved = claim_manual_downloads(Path(args.downloads_dir), inbox)
        print(f"Claimed {len(moved)} file(s) from {args.downloads_dir} into {inbox}.")
        if list(inbox.glob("CF-*.csv")) or (inbox / "manifest.csv").is_file():
            counts = ingest_manifest(inbox, db_path)
            print(f"Ingested: {counts}")

    print(render_coverage_report(inbox, db_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
