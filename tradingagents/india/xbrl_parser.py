"""Deterministic XML/XBRL parser for BSE financial results and Reg. 31 shareholding patterns."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from lxml import etree

_SAFE_XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)

# Period duration bands (days), aligned with sec_edgar.py
_PERIOD_SPANS: tuple[tuple[str, int, int], ...] = (
    ("quarterly", 60, 115),
    ("half_yearly", 150, 205),
    ("nine_months", 240, 295),
    ("annual", 300, 400),
)

# Priority-ordered line-item XBRL local element names (Ind-AS General + Banking/NBFC).
# First match wins per period; values are never summed across aliases.
FINANCIAL_LINE_ITEMS: dict[str, tuple[str, ...]] = {
    "revenue_from_operations": (
        "RevenueFromOperations",
        "IncomeFromOperations",
        "InterestEarned",
        "RevenueFromSaleOfProductsAndServices",
    ),
    "other_income": ("OtherIncome",),
    "total_income": ("TotalIncome", "Income", "TotalRevenue"),
    "total_expenses": (
        "Expenses",
        "TotalExpenses",
        "ExpenditureExcludingProvisionsAndContingencies",
    ),
    "finance_costs": ("FinanceCosts", "InterestExpended"),
    "depreciation": (
        "DepreciationDepletionAndAmortisationExpense",
        "DepreciationAndAmortisationExpense",
    ),
    "pbt": (
        "ProfitBeforeTax",
        "ProfitLossBeforeTax",
        "ProfitLossFromOrdinaryActivitiesBeforeTax",
        "ProfitBeforeExceptionalItemsAndTax",
    ),
    "net_profit": (
        "ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates",
        "ProfitLossForPeriod",
        "ProfitLossForThePeriod",
        "NetProfitLossForPeriod",
        "ProfitLossFromOrdinaryActivitiesAfterTax",
        "ProfitLossFromContinuingOperations",
    ),
    "basic_eps": (
        "BasicEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
        "BasicEarningsPerShare",
        "BasicEarningsPerShareAfterExtraordinaryItems",
        "BasicEarningsPerShareBeforeExtraordinaryItems",
        "BasicEarningsLossPerShareFromContinuingOperations",
    ),
    "diluted_eps": (
        "DilutedEarningsLossPerShareFromContinuingAndDiscontinuedOperations",
        "DilutedEarningsPerShare",
        "DilutedEarningsPerShareAfterExtraordinaryItems",
        "DilutedEarningsPerShareBeforeExtraordinaryItems",
        "DilutedEarningsLossPerShareFromContinuingOperations",
    ),
    "interest_earned": ("InterestEarned",),
    "interest_expended": ("InterestExpended",),
    "gross_npa_pct": ("PercentageOfGrossNPA", "PercentageOfGrossNpa", "GrossNPAPercentage"),
    "net_npa_pct": ("PercentageOfNetNPA", "PercentageOfNpa", "NetNPAPercentage"),
    "total_assets": ("Assets", "TotalAssets"),
    "total_equity": (
        "Equity",
        "TotalEquity",
        "EquityAttributableToOwnersOfParent",
        "CapitalAndReserves",
    ),
    "total_debt": ("BorrowingsNoncurrent", "Borrowings"),
    "cash_and_equivalents": (
        "CashAndCashEquivalents",
        "CashAndBalancesWithReserveBankOfIndia",
    ),
    "cfo": (
        "CashFlowsFromUsedInOperatingActivities",
        "NetCashUsedInOperatingActivities",
        "NetCashFlowFromOperatingActivities",
    ),
    "capex": (
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "PaymentsForPropertyPlantAndEquipment",
    ),
}

_INSTANT_ITEMS = frozenset(
    {"total_assets", "total_equity", "total_debt", "cash_and_equivalents"}
)
_PER_SHARE_OR_PCT_ITEMS = frozenset(
    {"basic_eps", "diluted_eps", "gross_npa_pct", "net_npa_pct"}
)


@dataclass(frozen=True)
class XBRLContext:
    context_id: str
    period_type: str  # "instant" or one of _PERIOD_SPANS names or "other"
    start_date: str | None
    end_date: str
    has_dimensions: bool
    dimension_text: str


@dataclass(frozen=True)
class ParsedFinancialPeriod:
    period_end: str
    period_type: str  # "quarterly", "annual", etc.
    scope: str        # "standalone" | "consolidated"
    audited: str      # "audited" | "unaudited"
    taxonomy: str     # "ind_as_general" | "banking"
    metrics_inr: dict[str, float]


@dataclass(frozen=True)
class ParsedShareholding:
    quarter_end: str | None
    promoter_pct: float | None
    public_pct: float | None
    fii_pct: float | None
    dii_pct: float | None
    pledged_pct_of_promoter: float | None
    pledged_pct_of_total: float | None
    has_pledge_flag: bool | None


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    if ":" in tag:
        return tag.split(":", 1)[1]
    return tag


def _classify_duration(start_str: str, end_str: str) -> str:
    days = (date.fromisoformat(end_str) - date.fromisoformat(start_str)).days
    for name, low, high in _PERIOD_SPANS:
        if low <= days <= high:
            return name
    return "other"


def _parse_contexts(root: etree._Element) -> dict[str, XBRLContext]:
    contexts: dict[str, XBRLContext] = {}
    for elem in root.iter():
        if _local_name(elem.tag) != "context":
            continue
        cid = elem.get("id")
        if not cid:
            continue
        start_val: str | None = None
        end_val: str | None = None
        instant_val: str | None = None
        dim_parts: list[str] = []

        for child in elem.iter():
            lname = _local_name(child.tag)
            text = (child.text or "").strip()
            if lname == "startDate" and text:
                start_val = text[:10]
            elif lname == "endDate" and text:
                end_val = text[:10]
            elif lname == "instant" and text:
                instant_val = text[:10]
            elif lname in ("explicitMember", "typedMember"):
                if text:
                    dim_parts.append(text)
                dim_attr = child.get("dimension")
                if dim_attr:
                    dim_parts.append(dim_attr)

        if instant_val:
            contexts[cid] = XBRLContext(
                context_id=cid,
                period_type="instant",
                start_date=None,
                end_date=instant_val,
                has_dimensions=bool(dim_parts),
                dimension_text=" ".join(dim_parts).lower(),
            )
        elif start_val and end_val:
            contexts[cid] = XBRLContext(
                context_id=cid,
                period_type=_classify_duration(start_val, end_val),
                start_date=start_val,
                end_date=end_val,
                has_dimensions=bool(dim_parts),
                dimension_text=" ".join(dim_parts).lower(),
            )
    return contexts


def _parse_unit_multipliers(root: etree._Element) -> dict[str, float]:
    """Inspect <xbrli:unit> measures to detect INR vs INR in Lakhs/Crores."""
    multipliers: dict[str, float] = {}
    for elem in root.iter():
        if _local_name(elem.tag) != "unit":
            continue
        uid = elem.get("id")
        if not uid:
            continue
        measures = " ".join(
            (c.text or "").strip().lower()
            for c in elem.iter()
            if _local_name(c.tag) == "measure"
        )
        if "crore" in measures:
            multipliers[uid] = 1e7
        elif "lakh" in measures:
            multipliers[uid] = 1e5
        else:
            multipliers[uid] = 1.0
    return multipliers


def _parse_number(raw: str | None) -> float | None:
    if raw is None:
        return None
    cleaned = raw.strip().replace(",", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _extract_text_metadata(root: etree._Element) -> dict[str, str]:
    meta: dict[str, str] = {}
    for elem in root.iter():
        lname = _local_name(elem.tag)
        val = (elem.text or "").strip()
        if not val:
            continue
        elif lname in (
            "DateOfEndOfReportingPeriod",
            "DateOfReport",
            "ReportingQuarter",
            "NatureOfReportStandaloneConsolidated",
            "NatureOfReport",
            "WhetherResultsAreAuditedOrUnaudited",
            "AuditedOrUnaudited",
        ):
            meta[lname] = val
    return meta


def parse_results_xbrl(
    xml_bytes: bytes | str | Path,
    *,
    default_scope: str = "consolidated",
    default_audited: str = "unaudited",
    unit_multiplier_override: float | None = None,
) -> list[ParsedFinancialPeriod]:
    """Parse a BSE financial results XBRL XML into canonical INR period records."""
    if isinstance(xml_bytes, Path):
        data = xml_bytes.read_bytes()
    elif isinstance(xml_bytes, str):
        data = xml_bytes.encode("utf-8")
    else:
        data = xml_bytes

    root = etree.fromstring(data, parser=_SAFE_XML_PARSER)
    contexts = _parse_contexts(root)
    unit_mults = _parse_unit_multipliers(root)
    meta = _extract_text_metadata(root)

    raw_scope = (
        meta.get("NatureOfReportStandaloneConsolidated")
        or meta.get("NatureOfReport")
        or default_scope
    ).lower()
    scope = "standalone" if "standalone" in raw_scope else "consolidated"

    raw_aud = (
        meta.get("WhetherResultsAreAuditedOrUnaudited")
        or meta.get("AuditedOrUnaudited")
        or default_audited
    ).lower()
    audited = "audited" if raw_aud.startswith("audit") or "audited" in raw_aud and "un" not in raw_aud else "unaudited"

    # Index numeric facts by local_name -> [(context, scaled_val, raw_val)]
    facts_by_tag: dict[str, list[tuple[XBRLContext, float, float]]] = {}
    has_banking_tags = False
    for elem in root.iter():
        cid = elem.get("contextRef")
        if not cid or cid not in contexts:
            continue
        val = _parse_number(elem.text)
        if val is None:
            continue
        lname = _local_name(elem.tag)
        if lname in ("InterestEarned", "InterestExpended", "PercentageOfGrossNPA"):
            has_banking_tags = True
        unit_id = elem.get("unitRef") or ""
        mult = unit_multiplier_override if unit_multiplier_override is not None else unit_mults.get(unit_id, 1.0)
        facts_by_tag.setdefault(lname, []).append((contexts[cid], val * mult, val))

    taxonomy = "banking" if has_banking_tags else "ind_as_general"

    # Group duration periods by (end_date, period_type) for quarterly and annual
    duration_keys = sorted(
        {
            (ctx.end_date, ctx.period_type)
            for ctx in contexts.values()
            if ctx.period_type in ("quarterly", "annual")
        }
    )

    results: list[ParsedFinancialPeriod] = []
    for period_end, ptype in duration_keys:
        metrics: dict[str, float] = {}
        for metric_name, tag_aliases in FINANCIAL_LINE_ITEMS.items():
            is_instant = metric_name in _INSTANT_ITEMS
            is_ratio = metric_name in _PER_SHARE_OR_PCT_ITEMS
            for tag in tag_aliases:
                candidates = facts_by_tag.get(tag, [])
                # Prefer non-dimensional contexts matching the target end_date & period_type
                matching = [
                    (ctx, scaled_val, raw_val)
                    for ctx, scaled_val, raw_val in candidates
                    if ctx.end_date == period_end
                    and ((is_instant and ctx.period_type == "instant") or (not is_instant and ctx.period_type == ptype))
                ]
                if not matching:
                    continue
                matching.sort(key=lambda item: item[0].has_dimensions)
                chosen_val = (
                    matching[0][2]
                    if (is_ratio and unit_multiplier_override is None)
                    else matching[0][1]
                )
                metrics[metric_name] = chosen_val
                break

        if metrics:
            results.append(
                ParsedFinancialPeriod(
                    period_end=period_end,
                    period_type=ptype,
                    scope=scope,
                    audited=audited,
                    taxonomy=taxonomy,
                    metrics_inr=metrics,
                )
            )
    return results


def parse_shp_xbrl(xml_bytes: bytes | str | Path) -> ParsedShareholding:
    """Parse a BSE Reg. 31 Shareholding Pattern XBRL XML."""
    if isinstance(xml_bytes, Path):
        data = xml_bytes.read_bytes()
    elif isinstance(xml_bytes, str):
        data = xml_bytes.encode("utf-8")
    else:
        data = xml_bytes

    root = etree.fromstring(data, parser=_SAFE_XML_PARSER)
    contexts = _parse_contexts(root)
    meta = _extract_text_metadata(root)
    quarter_end = meta.get("DateOfEndOfReportingPeriod") or meta.get("DateOfReport")

    if not quarter_end and contexts:
        instants = sorted(c.end_date for c in contexts.values() if c.end_date)
        if instants:
            quarter_end = instants[-1]

    promoter_pct: float | None = None
    public_pct: float | None = None
    fii_pct: float | None = None
    dii_pct: float | None = None
    pledged_pct_promoter: float | None = None
    pledged_pct_total: float | None = None
    has_pledge_flag: bool | None = None

    for elem in root.iter():
        lname = _local_name(elem.tag)
        text = (elem.text or "").strip()
        if not text:
            continue
        cid = elem.get("contextRef")
        dim = contexts[cid].dimension_text if cid and cid in contexts else ""
        unit_ref = (elem.get("unitRef") or "").lower()

        if lname in (
            "WhetherAnySharesHeldByPromotersAreEncumberedUnderPledge",
            "WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged",
            "WhetherAnySharesHeldByPromotersAreEncumberedUnderPledgedForPromoterAndPromoterGroup",
        ):
            has_pledge_flag = text.lower() in ("true", "1", "yes")
            continue

        num = _parse_number(text)
        if num is None:
            continue

        # XBRL unitRef="pure" encodes ratios as [0, 1] fractions (e.g. 0.5044 = 50.44%).
        pct_val = round(num * 100.0, 4) if (unit_ref == "pure" and 0.0 <= num <= 1.0) else num

        # Direct non-dimensional tags
        if lname in (
            "PercentageOfShareholdingOfPromoterAndPromoterGroup",
            "ShareholdingOfPromoterAndPromoterGroupPercentage",
        ):
            promoter_pct = pct_val
        elif lname in (
            "PercentageOfShareholdingOfPublic",
            "PublicShareholdingPercentage",
        ):
            public_pct = pct_val
        elif lname in ("ForeignPortfolioInvestorsPercentage", "FIIPercentage"):
            fii_pct = pct_val
        elif lname in ("MutualFundsOrUTIPercentage", "DomesticInstitutionalInvestorsPercentage"):
            dii_pct = pct_val
        elif lname in (
            "PledgedOrEncumberedSharesHeldAsPercentageOfTotalSharesHeldByPromoter",
            "SharesPledgedOrOtherwiseEncumberedAsPercentageOfTotalSharesHeldByPromoter",
        ):
            pledged_pct_promoter = pct_val
        elif lname in (
            "PledgedOrEncumberedSharesHeldAsPercentageOfTotalNumberOfShares",
            "SharesPledgedOrOtherwiseEncumberedAsPercentageOfTotalNumberOfShares",
        ):
            pledged_pct_total = pct_val
        # Dimensional BSE/NSE SHP elements (shareholding % keyed by CategoryOfShareholdersAxis member)
        elif lname in (
            "ShareholdingAsAPercentageOfTotalNumberOfShares",
            "ShareholdingAsAPercentageOfTotalNoOfShares",
        ):
            if ("shareholdingofpromoterandpromotergroupmember" in dim or (
                "promoter" in dim and "nonpromoter" not in dim and "otherthan" not in dim
            )) and promoter_pct is None:
                promoter_pct = pct_val
            elif "publicshareholdingmember" in dim or (
                "public" in dim and "nonpromoter" not in dim and public_pct is None
            ):
                if public_pct is None:
                    public_pct = pct_val
            elif "institutionsforeignmember" in dim or (
                ("foreignportfolio" in dim or "fii" in dim or "fpi" in dim) and fii_pct is None
            ):
                fii_pct = pct_val
            elif "institutionsdomesticmember" in dim or (
                ("mutualfund" in dim or "domesticinstitutional" in dim) and dii_pct is None
            ):
                dii_pct = pct_val
        elif lname in (
            "NumberOfSharesPledgedOrOtherwiseEncumberedAsPercentage",
            "SharesPledgedOrOtherwiseEncumberedPercentageOfTotalShares",
        ) and ("promoter" in dim or not dim):
            pledged_pct_promoter = pledged_pct_promoter if pledged_pct_promoter is not None else pct_val

    if has_pledge_flag is False and pledged_pct_promoter is None:
        pledged_pct_promoter = 0.0
        pledged_pct_total = pledged_pct_total if pledged_pct_total is not None else 0.0

    return ParsedShareholding(
        quarter_end=quarter_end[:10] if quarter_end else None,
        promoter_pct=promoter_pct,
        public_pct=public_pct,
        fii_pct=fii_pct,
        dii_pct=dii_pct,
        pledged_pct_of_promoter=pledged_pct_promoter,
        pledged_pct_of_total=pledged_pct_total,
        has_pledge_flag=has_pledge_flag,
    )


def format_inr_crore(value_inr: float | None) -> str:
    """Format an exact INR number as ₹ crore for agent/human display."""
    if value_inr is None:
        return "N/A"
    return f"₹{value_inr / 1e7:,.2f} Cr"
