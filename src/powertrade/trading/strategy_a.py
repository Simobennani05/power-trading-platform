"""Strategy A: energy-neutral day-ahead shape trade on a price forecast.

A day-ahead position must be delivered or closed, so an outright long or short
cannot be booked on its own. Strategy A buys the ``k`` forecast-cheapest hours
and sells the ``k`` forecast-dearest hours of delivery day D, in equal volume,
so net energy over the day is zero. It trades only if the forecast spread
between the two groups exceeds the round-trip cost plus a threshold.

Decision: D-1 12:00, using only the forecast. Settlement: realised day-ahead
prices of day D. This is the value of the forecast for a perfectly flexible
asset with no storage losses (an upper-level view, not a battery).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd

from powertrade.data.timeutils import BERLIN
from powertrade.trading.costs import CostModel


@dataclass(frozen=True)
class ShapeTradeParams:
    k: int
    threshold_eur_mwh: float
    position_mw: float


def shape_trade(
    forecast: pd.Series,
    actual: pd.Series,
    params: ShapeTradeParams,
    costs: CostModel,
    tz: str = BERLIN,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run the rule day by day.

    ``forecast`` and ``actual`` are hourly series on a UTC index. Returns
    ``(daily, positions)``: one row per delivery day (traded or not) and the
    hourly positions in MW (+ buy, - sell) for traded days.
    """
    frame = pd.DataFrame({"forecast": forecast, "actual": actual}).dropna()
    idx = pd.DatetimeIndex(frame.index)
    days = idx.tz_convert(tz).date
    round_trip = 2 * costs.per_leg
    daily_rows: list[dict[str, object]] = []
    positions: list[pd.Series] = []
    for day, grp in frame.groupby(days):
        n = len(grp)
        if n < 2 * params.k:
            continue
        fc = grp["forecast"].to_numpy()
        order = np.argsort(fc, kind="stable")
        buy, sell = order[: params.k], order[n - params.k :]
        expected = float(fc[sell].mean() - fc[buy].mean())
        traded = expected > round_trip + params.threshold_eur_mwh
        act = grp["actual"].to_numpy()
        realised = float(act[sell].mean() - act[buy].mean())
        volume_mwh = 2 * params.k * params.position_mw  # each leg, 1-hour products
        pnl = 0.0
        if traded:
            gross = params.position_mw * (act[sell].sum() - act[buy].sum())
            pnl = float(gross - volume_mwh * costs.per_leg)
            pos = np.zeros(n)
            pos[buy] = params.position_mw
            pos[sell] = -params.position_mw
            positions.append(pd.Series(pos, index=grp.index))
        daily_rows.append(
            {
                "day": day,
                "traded": traded,
                "expected_spread": expected,
                "realised_spread": realised,
                "volume_mwh": volume_mwh if traded else 0.0,
                "pnl_eur": pnl,
            }
        )
    daily = pd.DataFrame(daily_rows).set_index("day")
    pos_all = pd.concat(positions).rename("position_mw") if positions else pd.Series(dtype=float)
    return daily, pos_all.to_frame()


def summarise(daily: pd.DataFrame) -> dict[str, float]:
    """Headline numbers (full risk metrics come in the backtest/risk phase)."""
    traded = daily[daily["traded"]]
    n = len(traded)
    return {
        "days": float(len(daily)),
        "days_traded": float(n),
        "total_pnl_eur": float(daily["pnl_eur"].sum()),
        "mean_pnl_per_traded_day_eur": float(traded["pnl_eur"].mean()) if n else float("nan"),
        "hit_rate": float((traded["pnl_eur"] > 0).mean()) if n else float("nan"),
        "volume_mwh": float(daily["volume_mwh"].sum()),
        "pnl_per_mwh_eur": float(daily["pnl_eur"].sum() / daily["volume_mwh"].sum())
        if daily["volume_mwh"].sum() > 0
        else float("nan"),
    }


def day_list(start: dt.date, end: dt.date) -> list[dt.date]:
    """Local delivery days in ``[start, end)``."""
    return [start + dt.timedelta(days=i) for i in range((end - start).days)]
