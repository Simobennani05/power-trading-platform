"""Transaction cost assumptions, in EUR per MWh traded (each leg counted)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CostModel(BaseModel):
    """Per-MWh costs. Values are assumptions set in ``config/trading.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    exchange_fee_eur_mwh: float = Field(ge=0)
    bid_ask_haircut_eur_mwh: float = Field(ge=0)
    slippage_eur_mwh: float = Field(default=0.0, ge=0)

    @property
    def per_leg(self) -> float:
        """Cost of one MWh bought or sold in the day-ahead auction."""
        return self.exchange_fee_eur_mwh + self.bid_ask_haircut_eur_mwh

    @property
    def intraday_leg(self) -> float:
        """Cost of closing one MWh at the intraday index (fee plus slippage)."""
        return self.exchange_fee_eur_mwh + self.slippage_eur_mwh
