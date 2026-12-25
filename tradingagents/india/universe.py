"""Fixed 10-stock India evaluation universe and general .NS/.BO ticker helpers."""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_UNIVERSE_JSON = (
    Path(__file__).resolve().parents[2] / "data" / "reference" / "universe.json"
)


@dataclass(frozen=True)
class IndianInstrument:
    nse_symbol: str
    yf_ticker: str
    bse_code: str
    company_name: str
    sector: str
    taxonomy: str
    search_terms: tuple[str, ...]


@functools.lru_cache(maxsize=4)
def load_universe(path: str | Path | None = None) -> tuple[IndianInstrument, ...]:
    """Load the pre-registered 10-stock Indian large-cap universe."""
    target = Path(path) if path else _DEFAULT_UNIVERSE_JSON
    rows = json.loads(target.read_text(encoding="utf-8"))
    return tuple(
        IndianInstrument(
            nse_symbol=row["nse_symbol"].upper(),
            yf_ticker=row["yf_ticker"].upper(),
            bse_code=str(row["bse_code"]),
            company_name=row["company_name"],
            sector=row["sector"],
            taxonomy=row["taxonomy"],
            search_terms=tuple(row.get("search_terms") or (row["nse_symbol"],)),
        )
        for row in rows
    )


def is_indian_ticker(ticker: str) -> bool:
    """Return True if ``ticker`` carries an Indian exchange suffix (.NS or .BO) or matches BSE code."""
    s = (ticker or "").strip().upper()
    if s.endswith((".NS", ".BO")):
        return True
    return any(inst.bse_code == s for inst in load_universe())


def strip_indian_suffix(ticker: str) -> str:
    """Normalize ``RELIANCE.NS`` or ``RELIANCE.BO`` -> ``RELIANCE``."""
    s = (ticker or "").strip().upper()
    for suffix in (".NS", ".BO"):
        if s.endswith(suffix):
            return s[: -len(suffix)]
    return s


def resolve_indian_instrument(ticker: str) -> IndianInstrument | None:
    """Look up a ticker in the fixed universe (by .NS, .BO, bare NSE symbol, or BSE code)."""
    s = (ticker or "").strip().upper()
    bare = strip_indian_suffix(s)
    for inst in load_universe():
        if s == inst.yf_ticker or bare == inst.nse_symbol or s == inst.bse_code:
            return inst
    return None


def company_search_terms(ticker: str) -> tuple[str, ...]:
    """Return clean search terms for any .NS/.BO ticker (universe or ad-hoc single stock)."""
    inst = resolve_indian_instrument(ticker)
    if inst is not None:
        return inst.search_terms
    bare = strip_indian_suffix(ticker)
    return (bare,) if bare else ()
