"""Indian equity delivery transaction cost and STCG tax calculator."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IndiaDeliveryCostModel:
    """Statutory Indian equity delivery charges (NSE cash market, 2025-2026).

    Defaults reflect a zero-brokerage discount broker for equity delivery,
    charged on a reference ₹1,00,000 lot size for fixed per-sell DP charges.
    """

    stt_rate: float = 0.0010          # 0.10% on both buy and sell turnover
    stamp_duty_rate: float = 0.00015  # 0.015% on buy turnover only
    exchange_txn_rate: float = 0.0000325  # 0.00325% NSE cash each side
    sebi_fee_rate: float = 0.000001   # ₹10 per crore = 0.0001% each side
    gst_rate: float = 0.18            # 18% on (brokerage + exchange + SEBI)
    brokerage_rate: float = 0.0       # Discount-broker equity delivery default
    dp_charge_inr: float = 15.93      # ₹13.50 + 18% GST per sell order
    stcg_tax_rate: float = 0.208      # 20% STCG + 4% Health & Education cess
    reference_lot_inr: float = 100_000.0

    def buy_cost_rate(self, notional_inr: float | None = None) -> float:
        """Total buy-side statutory cost as a fraction of buy notional."""
        del notional_inr  # All buy-side statutory components scale linearly.
        taxable_fee = self.brokerage_rate + self.exchange_txn_rate + self.sebi_fee_rate
        return (
            self.stt_rate
            + self.stamp_duty_rate
            + taxable_fee * (1.0 + self.gst_rate)
        )

    def sell_cost_rate(self, notional_inr: float | None = None) -> float:
        """Total sell-side statutory cost as a fraction of sell notional."""
        lot = notional_inr if notional_inr and notional_inr > 0 else self.reference_lot_inr
        taxable_fee = self.brokerage_rate + self.exchange_txn_rate + self.sebi_fee_rate
        dp_rate = self.dp_charge_inr / lot if self.dp_charge_inr > 0 else 0.0
        return self.stt_rate + taxable_fee * (1.0 + self.gst_rate) + dp_rate

    def net_return(
        self,
        gross_return: float,
        *,
        traded: bool = True,
        apply_stcg: bool = True,
        notional_inr: float | None = None,
    ) -> float:
        """Convert a gross holding-period return into post-cost, post-STCG net return.

        When ``traded`` is False (e.g. Hold / passive baseline without turnover),
        zero transaction cost and zero realized STCG are deducted.
        """
        if not traded:
            return gross_return
        buy_cost = self.buy_cost_rate(notional_inr)
        sell_cost = self.sell_cost_rate(notional_inr) * (1.0 + gross_return)
        net_before_tax = (1.0 + gross_return - sell_cost) - (1.0 + buy_cost)
        if apply_stcg and net_before_tax > 0:
            return net_before_tax * (1.0 - self.stcg_tax_rate)
        return net_before_tax


def round_trip_cost_bps(model: IndiaDeliveryCostModel | None = None) -> float:
    """Approximate round-trip pre-tax delivery drag in basis points on a 0% return trade."""
    m = model or IndiaDeliveryCostModel()
    return round((m.buy_cost_rate() + m.sell_cost_rate()) * 10_000, 2)
