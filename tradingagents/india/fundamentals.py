"""Point-in-time Indian fundamentals, shareholding, and corporate-action vendor."""

from __future__ import annotations

from tradingagents.dataflows.config import get_config
from tradingagents.dataflows.date_window import as_of
from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.india.store import IndiaPITStore
from tradingagents.india.universe import (
    is_indian_ticker,
    resolve_indian_instrument,
    strip_indian_suffix,
)
from tradingagents.india.xbrl_parser import format_inr_crore


def _store() -> IndiaPITStore:
    cfg = get_config()
    db_path = cfg.get("india_pit_db_path") or "data/cache/india_pit.sqlite"
    return IndiaPITStore(db_path)


def _require_indian(ticker: str) -> str:
    if not is_indian_ticker(ticker):
        raise NoMarketDataError(ticker, ticker, "not an Indian (.NS/.BO) listing")
    return strip_indian_suffix(ticker)


def _effective_date(as_of_date: str | None) -> str:
    resolved = as_of(as_of_date, "")
    if resolved:
        return resolved
    from tradingagents.dataflows.date_window import get_current_date

    return get_current_date()


def _fmt_pct(val: float | None) -> str:
    return f"{val}%" if val is not None else "N/A (CSV export omits detail)"


def _format_metric(name: str, value: float | None, *, scope: str = "consolidated") -> str:
    if value is None:
        return "N/A"
    if name in ("basic_eps", "diluted_eps"):
        return f"₹{value:,.2f}"
    if name in ("gross_npa_pct", "net_npa_pct"):
        if scope == "consolidated" and value == 0.0:
            return "N/A in consolidated banking XBRL (check standalone filing)"
        return f"{value:.2f}%"
    return format_inr_crore(value)


def _render_statement(
    ticker: str,
    title: str,
    freq: str,
    as_of_date: str | None,
    metric_keys: tuple[str, ...],
) -> str:
    bare = _require_indian(ticker)
    effective = _effective_date(as_of_date)
    freq_norm = "annual" if (freq or "").strip().lower() == "annual" else "quarterly"
    filings = _store().get_financial_history(bare, effective, period_type=freq_norm, limit=6)
    if not filings:
        raise NoMarketDataError(
            ticker,
            bare,
            f"no PIT {freq_norm} {title.lower()} filing disseminated on or before {effective} 15:30 IST",
        )

    lines = [
        f"# {title} for {ticker.upper()} ({freq_norm}, point-in-time as of {effective} 15:30 IST)",
        "Units: Monetary values in ₹ crore (stored internally in exact INR); FY April–March.",
        "",
    ]
    for f in filings:
        metrics = f["metrics_inr"]
        present = [(k, metrics[k]) for k in metric_keys if k in metrics]
        if not present:
            continue
        restated_note = " | RESTATED" if f.get("is_restatement") else ""
        lines.append(
            f"## Period ending {f['period_end']} ({f['scope']}, {f['audited']}{restated_note})"
        )
        lines.append(
            f"[Source: {f['source_file']} | Broadcast: {f['broadcast_ts']} | Taxonomy: {f['taxonomy']}]"
        )
        for k, v in present:
            lines.append(f"- {k}: {_format_metric(k, v, scope=f['scope'])}")
        lines.append("")

    if len(lines) <= 3:
        raise NoMarketDataError(
            ticker,
            bare,
            f"no {title.lower()} line items found in PIT filings as of {effective}",
        )
    return "\n".join(lines).strip()


def get_fundamentals(ticker: str, as_of_date: str | None = None) -> str:
    """Overview of verified Indian filings, shareholding/pledging, and corporate actions."""
    bare = _require_indian(ticker)
    effective = _effective_date(as_of_date)
    store = _store()
    q_filings = store.get_financial_history(bare, effective, period_type="quarterly", limit=2)
    a_filings = store.get_financial_history(bare, effective, period_type="annual", limit=1)
    shp_list = store.get_shareholding_history(bare, effective, limit=2)
    actions = store.get_corporate_actions(bare, effective, limit=5)

    if not (q_filings or a_filings or shp_list):
        raise NoMarketDataError(
            ticker,
            bare,
            f"no Indian XBRL filings available on or before {effective} 15:30 IST",
        )

    inst = resolve_indian_instrument(ticker)
    header = f"# Indian Equity Fundamentals for {ticker.upper()} (as of {effective} 15:30 IST)\n"
    if inst:
        header += f"Company: {inst.company_name} | BSE: {inst.bse_code} | Sector: {inst.sector}\n"

    parts = [header]
    if q_filings:
        latest_q = q_filings[0]
        parts.append(
            f"## Latest Quarterly Result (period end {latest_q['period_end']}, "
            f"{latest_q['scope']}, {latest_q['audited']})"
        )
        parts.append(f"[Source: {latest_q['source_file']} | Broadcast: {latest_q['broadcast_ts']}]")
        for k, v in latest_q["metrics_inr"].items():
            parts.append(f"- {k}: {_format_metric(k, v, scope=latest_q['scope'])}")
        parts.append("")

    if a_filings:
        latest_a = a_filings[0]
        parts.append(
            f"## Latest Annual Result (period end {latest_a['period_end']}, "
            f"{latest_a['scope']}, {latest_a['audited']})"
        )
        parts.append(f"[Source: {latest_a['source_file']} | Broadcast: {latest_a['broadcast_ts']}]")
        for k, v in latest_a["metrics_inr"].items():
            parts.append(f"- {k}: {_format_metric(k, v, scope=latest_a['scope'])}")
        parts.append("")

    if shp_list:
        s = shp_list[0]
        parts.append(f"## Shareholding & Promoter Pledging (quarter end {s['quarter_end']})")
        parts.append(f"[Source: {s['source_file']} | Broadcast: {s['broadcast_ts']}]")
        parts.append(f"- Promoter & Promoter Group: {_fmt_pct(s['promoter_pct'])}")
        parts.append(f"- Public: {_fmt_pct(s['public_pct'])}")
        if s.get("fii_pct") is not None:
            parts.append(f"- FII/FPI: {s['fii_pct']}%")
        if s.get("dii_pct") is not None:
            parts.append(f"- DII/MF: {s['dii_pct']}%")
        parts.append(
            f"- Promoter Shares Pledged (% of promoter): {_fmt_pct(s.get('pledged_pct_of_promoter'))}"
        )
        parts.append("")

    if actions:
        parts.append("## Recent Corporate Actions (known on or before analysis date)")
        for ca in actions:
            parts.append(
                f"- {ca['ex_date']} [{ca['action_type']}]: {ca['description']} "
                f"(broadcast {ca['broadcast_ts']})"
            )

    return "\n".join(parts).strip()


def get_income_statement(
    ticker: str, freq: str = "quarterly", as_of_date: str | None = None
) -> str:
    return _render_statement(
        ticker,
        "Income Statement",
        freq,
        as_of_date,
        (
            "revenue_from_operations",
            "interest_earned",
            "other_income",
            "total_income",
            "total_expenses",
            "finance_costs",
            "interest_expended",
            "depreciation",
            "pbt",
            "net_profit",
            "basic_eps",
            "diluted_eps",
            "gross_npa_pct",
            "net_npa_pct",
        ),
    )


def get_balance_sheet(
    ticker: str, freq: str = "quarterly", as_of_date: str | None = None
) -> str:
    return _render_statement(
        ticker,
        "Balance Sheet",
        freq,
        as_of_date,
        ("total_assets", "total_equity", "total_debt", "cash_and_equivalents"),
    )


def get_cashflow(
    ticker: str, freq: str = "quarterly", as_of_date: str | None = None
) -> str:
    return _render_statement(
        ticker,
        "Cash Flow Statement",
        freq,
        as_of_date,
        ("cfo", "capex"),
    )


def get_shareholding_pattern(ticker: str, as_of_date: str | None = None) -> str:
    """Return Reg. 31 shareholding & promoter pledging history as of ``as_of_date``."""
    bare = _require_indian(ticker)
    effective = _effective_date(as_of_date)
    rows = _store().get_shareholding_history(bare, effective, limit=4)
    if not rows:
        return (
            f"NO_DATA_AVAILABLE: Shareholding / promoter pledge filing unavailable for "
            f"{ticker.upper()} on or before {effective} 15:30 IST."
        )
    lines = [f"# Shareholding Pattern for {ticker.upper()} (point-in-time as of {effective} 15:30 IST)"]
    for s in rows:
        lines.append(
            f"- Quarter {s['quarter_end']}: Promoter={_fmt_pct(s['promoter_pct'])}, "
            f"Public={_fmt_pct(s['public_pct'])}, FII={_fmt_pct(s['fii_pct'])}, "
            f"DII={_fmt_pct(s['dii_pct'])}, "
            f"Pledged(% of promoter)={_fmt_pct(s['pledged_pct_of_promoter'])} "
            f"[Source: {s['source_file']} | Broadcast: {s['broadcast_ts']}]"
        )
    return "\n".join(lines)


def get_corporate_actions(ticker: str, as_of_date: str | None = None) -> str:
    """Return corporate actions known on or before ``as_of_date``."""
    bare = _require_indian(ticker)
    effective = _effective_date(as_of_date)
    rows = _store().get_corporate_actions(bare, effective, limit=15)
    if not rows:
        return (
            f"NO_DATA_AVAILABLE: No corporate actions recorded in PIT store for "
            f"{ticker.upper()} on or before {effective} 15:30 IST "
            "(note: Yahoo price history uses auto_adjust=True)."
        )
    lines = [f"# Corporate Actions for {ticker.upper()} (as of {effective} 15:30 IST)"]
    for r in rows:
        lines.append(
            f"- Ex-date {r['ex_date']} ({r['action_type']}): {r['description']} "
            f"[Source: {r['source_file']} | Broadcast: {r['broadcast_ts']}]"
        )
    return "\n".join(lines)
