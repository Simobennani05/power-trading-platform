"""Strategy B: day-ahead vs intraday (ID-AEP) spread.

Spread per quarter-hour: ``s = ID-AEP - DA`` (EUR/MWh). A long DA position
(buy in the auction, sell back at the intraday index) earns ``s``; a short one
earns ``-s``.

Decision at D-1 12:00 (day-ahead gate closure). ID-AEP of day D' is published
at D'+1 12:00, so the latest spread day known at the decision is D-2. Neither
the day-D DA price (published D-1 ~13:00) nor any ID-AEP of D-1 or D is used.

Products follow the auction: hourly blocks before 2025-10-01, quarter-hours
after. A position is taken in a product when the expected spread, averaged
over its quarter-hours, exceeds the round-trip cost plus a threshold.

ID-AEP is a volume-weighted index of continuous intraday trades. It is not a
price at which a given order is sure to fill; results carry a slippage
haircut on the intraday leg (see ``CostModel``).
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from powertrade.data.preprocessing import HOURLY_MTU, market_regime
from powertrade.data.timeutils import BERLIN
from powertrade.trading.costs import CostModel

logger = logging.getLogger(__name__)

SPREAD_FEATURES = ("spread_d2", "spread_mean_7d", "spread_mean_28d")


@dataclass(frozen=True)
class SpreadTradeParams:
    threshold_eur_mwh: float
    position_mw: float


def spread_series(da_qh: pd.Series, id_qh: pd.Series) -> pd.Series:
    """ID-AEP minus DA on the quarter-hours where both exist."""
    both = pd.concat({"da": da_qh, "id": id_qh}, axis=1).dropna()
    return (both["id"] - both["da"]).rename("spread")


def _slot_keys(index: pd.DatetimeIndex, tz: str) -> tuple[np.ndarray, np.ndarray]:
    local = index.tz_convert(tz)
    return np.asarray(local.date), np.asarray(local.hour * 60 + local.minute)


def spread_features(
    spread: pd.Series, target_index: pd.DatetimeIndex, tz: str = BERLIN
) -> pd.DataFrame:
    """Lagged spread features for each target quarter-hour of day D.

    Built from a local day x time-of-day matrix shifted by two days, so a
    target on day D only sees spreads of D-2 and earlier (published by D-1
    12:00). On the repeated hour of a 25-hour day the two values are averaged.
    """
    days, slots = _slot_keys(pd.DatetimeIndex(spread.index), tz)
    flat = pd.Series(spread.to_numpy(), index=pd.MultiIndex.from_arrays([days, slots]))
    matrix = flat.groupby(level=[0, 1]).mean().unstack()
    t_days, t_slots = _slot_keys(target_index, tz)
    first = min(matrix.index.min(), t_days.min())
    last = max(matrix.index.max(), t_days.max())
    all_days = pd.Index([first + dt.timedelta(days=i) for i in range((last - first).days + 1)])
    matrix = matrix.reindex(all_days)
    lagged = matrix.shift(2)
    feats = {
        "spread_d2": lagged,
        "spread_mean_7d": lagged.rolling(7, min_periods=5).mean(),
        "spread_mean_28d": lagged.rolling(28, min_periods=20).mean(),
    }
    keys = pd.MultiIndex.from_arrays([t_days, t_slots])
    out = pd.DataFrame(index=target_index)
    for name, mat in feats.items():
        out[name] = mat.stack(future_stack=True).reindex(keys).to_numpy(dtype="float64")
    local = target_index.tz_convert(tz)
    hour = local.hour + local.minute / 60
    out["hour_sin"] = np.sin(2 * np.pi * hour / 24)
    out["hour_cos"] = np.cos(2 * np.pi * hour / 24)
    out["is_weekend"] = (local.day_of_week >= 5).astype("float64")
    return out


def expected_spread_mean(features: pd.DataFrame) -> pd.Series:
    """Seasonal-mean model: mean spread at the same time of day, last 28 known days."""
    return features["spread_mean_28d"].rename("expected_spread")


def expected_spread_ridge(
    features: pd.DataFrame,
    spread: pd.Series,
    test_days: list[dt.date],
    alpha: float = 10.0,
    min_train_days: int = 90,
    extra: pd.DataFrame | None = None,
    tz: str = BERLIN,
) -> pd.Series:
    """Ridge regression refitted at the start of every month (walk-forward).

    For a month starting on day F, training rows are target days up to F-2:
    their spread was published by F-1 12:00, the first decision of the month.
    """
    from sklearn.linear_model import Ridge  # noqa: PLC0415
    from sklearn.pipeline import make_pipeline  # noqa: PLC0415
    from sklearn.preprocessing import StandardScaler  # noqa: PLC0415

    X = features if extra is None else features.join(extra)
    y = spread.reindex(X.index)
    days = np.asarray(pd.DatetimeIndex(X.index).tz_convert(tz).date)
    ok = X.notna().all(axis=1).to_numpy()
    out = pd.Series(np.nan, index=X.index, name="expected_spread")
    months = sorted({(d.year, d.month) for d in test_days})
    test_set = set(test_days)
    for year, month in months:
        first = dt.date(year, month, 1)
        cutoff = first - dt.timedelta(days=2)
        train = ok & (days <= cutoff) & y.notna().to_numpy()
        if len(np.unique(days[train])) < min_train_days:
            logger.info("ridge: %s skipped, only %d training days", first, train.sum())
            continue
        nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
        pred_rows = ok & (days >= first) & (days < nxt) & np.isin(days, list(test_set))
        if not pred_rows.any():
            continue
        model = make_pipeline(StandardScaler(), Ridge(alpha=alpha))
        model.fit(X[train].to_numpy(), y[train].to_numpy())
        out[pred_rows] = model.predict(X[pred_rows].to_numpy())
    return out


def product_keys(index: pd.DatetimeIndex, quarter_hour_start: dt.date, tz: str) -> pd.Index:
    """Auction product of each quarter-hour: its hour before the MTU change, itself after."""
    is_hourly = market_regime(index, quarter_hour_start, tz).to_numpy() == HOURLY_MTU
    return index.floor("h").where(is_hourly, index)


def spread_trade(
    expected: pd.Series,
    da_qh: pd.Series,
    id_qh: pd.Series,
    params: SpreadTradeParams,
    costs: CostModel,
    quarter_hour_start: dt.date,
    tz: str = BERLIN,
) -> pd.DataFrame:
    """Quarter-hour P&L of the spread rule (rows only where all inputs exist)."""
    frame = pd.DataFrame({"expected": expected, "da": da_qh, "id": id_qh}).dropna()
    idx = pd.DatetimeIndex(frame.index)
    product = product_keys(idx, quarter_hour_start, tz)
    product_expected = frame["expected"].groupby(product).transform("mean")
    round_trip = costs.per_leg + costs.intraday_leg
    direction = np.where(
        product_expected.abs() > round_trip + params.threshold_eur_mwh,
        np.sign(product_expected),
        0.0,
    )
    energy = params.position_mw * 0.25  # MWh per quarter-hour
    spread = frame["id"] - frame["da"]
    traded = direction != 0
    pnl = direction * energy * spread - traded * energy * round_trip
    return pd.DataFrame(
        {
            "expected_spread": product_expected,
            "spread": spread,
            "direction": direction,
            "volume_mwh": traded * energy,
            "pnl_eur": pnl,
        },
        index=idx,
    )


def daily_pnl(trades: pd.DataFrame, tz: str = BERLIN) -> pd.DataFrame:
    days = pd.DatetimeIndex(trades.index).tz_convert(tz).date
    g = trades.groupby(days)
    daily = pd.DataFrame(
        {
            "pnl_eur": g["pnl_eur"].sum(),
            "volume_mwh": g["volume_mwh"].sum(),
            "products_traded": g["direction"].apply(lambda s: int((s != 0).sum())),
        }
    )
    daily["traded"] = daily["volume_mwh"] > 0
    daily.index.name = "day"
    return daily


def spread_statistics(spread: pd.Series, tz: str = BERLIN) -> pd.DataFrame:
    """Descriptive statistics of the ID-AEP minus DA spread, by year and overall."""
    local = pd.DatetimeIndex(spread.index).tz_convert(tz)

    def stats(s: pd.Series) -> pd.Series:
        return pd.Series(
            {
                "n": float(len(s)),
                "mean": s.mean(),
                "median": s.median(),
                "std": s.std(),
                "p05": s.quantile(0.05),
                "p95": s.quantile(0.95),
                "share_positive": (s > 0).mean(),
                "share_negative": (s < 0).mean(),
                "mean_abs": s.abs().mean(),
            }
        )

    by_year = spread.groupby(local.year).apply(stats).unstack()
    by_year.index = by_year.index.astype(str)
    by_year.loc["all"] = stats(spread)
    by_year.index.name = "year"
    return by_year
