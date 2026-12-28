"""CLI wrapper to export >=45-day-old static JSON datasets into site/data/."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tradingagents.eval.export_site import export_static_site_data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export >=45-day-old static JSON for Phase 5 website.")
    parser.add_argument("--eval-dir", type=Path, default=Path("results/eval"))
    parser.add_argument("--site-data-dir", type=Path, default=Path("site/data"))
    parser.add_argument("--as-of-date", default=None)
    args = parser.parse_args(argv)
    summary = export_static_site_data(
        eval_dir=args.eval_dir,
        site_data_dir=args.site_data_dir,
        as_of_date=args.as_of_date,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
