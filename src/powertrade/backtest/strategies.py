"""Phase 4 strategies wrapped for the unified engine, plus benchmarks.

Series names used in ``MarketData`` (built by ``backtest.run``):

* ``price_da_h`` / ``price_da_q``: realised day-ahead price, hourly / 15-minute
* ``id_aep_q``: ID-AEP intraday index, 15-minute
* ``load_forecast_q``: day-ahead load forecast, 15-minute
* ``fc:<model>``: Phase 3 day-ahead forecasts, published at their origin
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import pandas as pd

from powertrade.backtest.engine import Decision, Settlement, Skip, Strategy
from powertrade.backtest.market import (
    MarketData,
    PointInTimeView,
    day_bounds,
    expected_intervals,
)
from powertrade.data.timeutils import previous_day_same_time
from powertrade.optimization.battery import (
    BatteryParams,
    greedy_schedule,
    interval_hours,
    settle,
    solve_dispatch,
)
from powertrade.optimization.checker import assert_feasible
from powertrade.trading import strategy_b
from powertrade.trading.costs import CostModel
from powertrade.trading.strategy_a import ShapeTradeParams


def _realised_complete(market: MarketData, name: str, day: dt.date, minutes: int) -> pd.Series:
    start, end = day_bounds(day, market.tz)
    real = market.realised(name, start, end)
    if len(real) != expected_intervals(day, minutes, market.tz):
        raise Skip(f"realised {name} incomplete")
    return real


class DoNothing(Strategy):
    """Zero position every day (the P&L floor)."""

    def __init__(self, name: str = "do_nothing", price: str = "price_da_h") -> None:
        self.name = name
        self.price = price

    def decide(self, day: dt.date, view: PointInTimeView) -> Decision:
        return Decision(pd.DataFrame())

    def settle(self, day: dt.date, decision: Decision, market: MarketData) -> Settlement:
        _realised_complete(market, self.price, day, 60)
        return Settlement(0.0, 0.0)


class ShapeTrade(Strategy):
    """Strategy A: buy the k forecast-cheapest hours, sell the k dearest."""

    def __init__(
        self,
        name: str,
        signal: str,
        params: ShapeTradeParams,
        costs: CostModel,
        perfect_foresight: bool = False,
    ) -> None:
        self.name = name
        self.signal = signal
        self.params = params
        self.costs = costs
        self.perfect_foresight = perfect_foresight

    def decide(self, day: dt.date, view: PointInTimeView) -> Decision:
        start, end = day_bounds(day, view.tz)
        fc = view.get(self.signal, start, end)
        k = self.params.k
        if len(fc) < 2 * k:
            raise Skip("forecast missing")
        values = fc.to_numpy()
        order = np.argsort(values, kind="stable")
        buy, sell = order[:k], order[len(order) - k :]
        expected = float(values[sell].mean() - values[buy].mean())
        pos = np.zeros(len(fc))
        if expected > 2 * self.costs.per_leg + self.params.threshold_eur_mwh:
            pos[buy] = self.params.position_mw
            pos[sell] = -self.params.position_mw
        return Decision(
            pd.DataFrame({"position_mw": pos}, index=fc.index), {"expected_spread": expected}
        )

    def settle(self, day: dt.date, decision: Decision, market: MarketData) -> Settlement:
        real = _realised_complete(market, "price_da_h", day, 60)
        pos = decision.positions["position_mw"].reindex(real.index).fillna(0.0)
        volume = float(pos.abs().sum())  # 1-hour products
        cost = volume * self.costs.per_leg
        pnl = float(-(pos * real).sum()) - cost
        return Settlement(pnl, volume, cost, pos.rename("exposure_mw"), dict(decision.info))


class SpreadTrade(Strategy):
    """Strategy B: DA position closed at ID-AEP, sized by the expected spread."""

    def __init__(
        self,
        name: str,
        model: str,
        params: strategy_b.SpreadTradeParams,
        costs: CostModel,
        quarter_hour_start: dt.date,
        ridge_alpha: float = 10.0,
        min_train_days: int = 90,
        history_days: int = 400,
        perfect_foresight: bool = False,
        exclude_outside: tuple[float, float] | None = None,
    ) -> None:
        if model not in {"seasonal_mean", "ridge", "actual"}:
            raise ValueError(f"unknown spread model {model!r}")
        self.name = name
        self.model = model
        self.params = params
        self.costs = costs
        self.qh_start = quarter_hour_start
        self.alpha = ridge_alpha
        self.min_train_days = min_train_days
        self.history_days = history_days
        self.perfect_foresight = perfect_foresight
        # Sensitivity only: settle nothing in quarter-hours whose day-ahead price
        # or ID-AEP lies outside this envelope (the values the validation flags).
        # This uses settlement prices, so such a run is not tradeable.
        self.exclude_outside = exclude_outside
        self._fitted: dict[tuple[int, int], Any] = {}

    def reset(self) -> None:
        self._fitted = {}

    def _history(self, view: PointInTimeView, end: pd.Timestamp, days: int) -> pd.Series:
        start = end - pd.Timedelta(days=days)
        da = view.get("price_da_q", start, end)
        idq = view.get("id_aep_q", start, end)
        return strategy_b.spread_series(da, idq)

    def _features(
        self, spread: pd.Series, target: pd.DatetimeIndex, view: PointInTimeView
    ) -> pd.DataFrame:
        feats = strategy_b.spread_features(spread, target, view.tz)
        load = view.get("load_forecast_q", target.min(), target.max() + pd.Timedelta(minutes=15))
        return feats.join(load.rename("load_forecast"))

    def _ridge(self, day: dt.date, view: PointInTimeView, target: pd.DatetimeIndex) -> pd.Series:
        from sklearn.linear_model import Ridge  # noqa: PLC0415
        from sklearn.pipeline import make_pipeline  # noqa: PLC0415
        from sklearn.preprocessing import StandardScaler  # noqa: PLC0415

        key = (day.year, day.month)
        if key not in self._fitted:
            # Fit once per month on everything published by this decision.
            spread = self._history(view, target.min(), 10_000)
            if spread.empty:
                raise Skip("no spread history")
            train_idx = pd.DatetimeIndex(spread.index)
            X = self._features(spread, train_idx, view)
            ok = X.notna().all(axis=1).to_numpy()
            n_days = len(set(train_idx[ok].tz_convert(view.tz).date))
            if n_days < self.min_train_days:
                raise Skip(f"only {n_days} training days")
            model = make_pipeline(StandardScaler(), Ridge(alpha=self.alpha))
            model.fit(X[ok].to_numpy(), spread[ok].to_numpy())
            self._fitted[key] = (model, list(X.columns))
        model, cols = self._fitted[key]
        spread = self._history(view, target.min(), self.history_days)
        X = self._features(spread, target, view)[cols]
        if X.isna().any().any():
            raise Skip("ridge features missing")
        return pd.Series(model.predict(X.to_numpy()), index=target)

    def decide(self, day: dt.date, view: PointInTimeView) -> Decision:
        start, end = day_bounds(day, view.tz)
        target = pd.date_range(start, end, freq="15min", inclusive="left")
        if self.model == "actual":
            expected = view.get("id_aep_q", start, end) - view.get("price_da_q", start, end)
            expected = expected.reindex(target)
        elif self.model == "seasonal_mean":
            spread = self._history(view, start, self.history_days)
            expected = strategy_b.spread_features(spread, target, view.tz)["spread_mean_28d"]
        else:
            expected = self._ridge(day, view, target)
        if expected.isna().any():
            raise Skip("expected spread missing")
        product = strategy_b.product_keys(target, self.qh_start, view.tz)
        product_expected = expected.groupby(product).transform("mean")
        round_trip = self.costs.per_leg + self.costs.intraday_leg
        direction = np.where(
            product_expected.abs() > round_trip + self.params.threshold_eur_mwh,
            np.sign(product_expected),
            0.0,
        )
        return Decision(
            pd.DataFrame({"position_mw": direction * self.params.position_mw}, index=target)
        )

    def settle(self, day: dt.date, decision: Decision, market: MarketData) -> Settlement:
        da = _realised_complete(market, "price_da_q", day, 15)
        start, end = day_bounds(day, market.tz)
        idq = market.realised("id_aep_q", start, end)
        if len(idq) != len(da):
            raise Skip("realised ID-AEP incomplete")
        pos = decision.positions["position_mw"].reindex(da.index).fillna(0.0)
        if self.exclude_outside is not None:
            lo, hi = self.exclude_outside
            idv = idq.reindex(da.index)
            flagged = (da < lo) | (da > hi) | (idv < lo) | (idv > hi)
            pos = pos.where(~flagged, 0.0)
        energy = pos * 0.25  # MWh per quarter-hour, + = long DA / short ID
        volume = float(energy.abs().sum())
        round_trip = self.costs.per_leg + self.costs.intraday_leg
        cost = volume * round_trip
        pnl = float((energy * (idq.reindex(da.index) - da)).sum()) - cost
        return Settlement(pnl, volume, cost, pos.rename("exposure_mw"))


class BatteryDispatch(Strategy):
    """Battery arbitrage on the day-ahead market (modes as in ``optimization.dispatch``)."""

    MODES = (
        "perfect_foresight",
        "perfect_foresight_rolling",
        "forecast_daily",
        "rolling_horizon",
        "greedy",
    )

    def __init__(
        self,
        name: str,
        mode: str,
        params: BatteryParams,
        signal: str,
        price: str = "price_da_h",
        minutes: int = 60,
    ) -> None:
        if mode not in self.MODES:
            raise ValueError(f"unknown mode {mode!r}")
        self.name = name
        self.mode = mode
        self.params = params
        self.signal = signal  # a forecast name, "naive_d1", or the price itself for PF
        self.price = price
        self.minutes = minutes
        # perfect_foresight resets to the target state of charge every night, like
        # forecast_daily. perfect_foresight_rolling runs the rolling-horizon rule on
        # realised prices (day D+1 included), so it bounds rolling_horizon.
        self.perfect_foresight = mode.startswith("perfect_foresight")
        self.energy = params.energy_mwh * params.soc_target

    def reset(self) -> None:
        self.energy = self.params.energy_mwh * self.params.soc_target

    def _forecast(self, day: dt.date, view: PointInTimeView) -> pd.Series:
        start, end = day_bounds(day, view.tz)
        n = expected_intervals(day, self.minutes, view.tz)
        if self.signal == "naive_d1":
            prev_start, prev_end = day_bounds(day - dt.timedelta(days=1), view.tz)
            prev = view.get(self.price, prev_start, prev_end)
            target = pd.date_range(start, end, freq=f"{self.minutes}min", inclusive="left")
            fc = previous_day_same_time(prev, target, view.tz)
        else:
            fc = view.get(self.signal, start, end)
        if len(fc) != n or fc.isna().any():
            raise Skip("forecast incomplete")
        return fc

    def decide(self, day: dt.date, view: PointInTimeView) -> Decision:
        p = self.params
        target = p.energy_mwh * p.soc_target
        fc = self._forecast(day, view)
        start_energy = self.energy
        if self.mode in ("perfect_foresight", "forecast_daily"):
            sched = solve_dispatch(fc, p, start_energy, terminal_energy_mwh=target, tz=view.tz)
        elif self.mode == "greedy":
            sched = greedy_schedule(fc, p, start_energy)
        else:
            idx = pd.DatetimeIndex(fc.index)
            step = idx[1] - idx[0]
            nxt_start, nxt_end = day_bounds(day + dt.timedelta(days=1), view.tz)
            nxt = pd.date_range(nxt_start, nxt_end, freq=step, inclusive="left")
            known_next = (
                view.get(self.price, nxt_start, nxt_end).reindex(nxt)
                if self.mode == "perfect_foresight_rolling"
                else None
            )
            if known_next is not None and not known_next.isna().any():
                next_values = known_next.to_numpy()
            else:
                local = idx.tz_convert(view.tz)
                profile = pd.Series(fc.to_numpy(), index=local.hour * 60 + local.minute)
                profile = profile.groupby(level=0).mean()
                nl = nxt.tz_convert(view.tz)
                next_values = profile.reindex(nl.hour * 60 + nl.minute).ffill().bfill().to_numpy()
            window = pd.concat([fc, pd.Series(next_values, index=nxt)])
            value = float(fc.mean()) * p.eta_discharge
            sched = solve_dispatch(
                window, p, start_energy, terminal_value_eur_per_mwh=value, tz=view.tz
            ).iloc[: len(fc)]
        return Decision(
            sched[["charge_mw", "discharge_mw", "energy_mwh"]].copy(),
            {"energy_start_mwh": start_energy},
        )

    def settle(self, day: dt.date, decision: Decision, market: MarketData) -> Settlement:
        real = _realised_complete(market, self.price, day, self.minutes)
        sched = decision.positions
        start_energy = float(decision.info["energy_start_mwh"])
        end_energy = assert_feasible(sched, self.params, start_energy, market.tz)
        outcome = settle(sched, real, self.params)
        self.energy = end_energy
        dt_h = interval_hours(pd.DatetimeIndex(sched.index))
        net = (sched["discharge_mw"] - sched["charge_mw"]).rename("exposure_mw")
        volume = float((sched["discharge_mw"] + sched["charge_mw"]).sum() * dt_h)
        return Settlement(
            outcome["pnl_eur"],
            volume,
            outcome["degradation_eur"] + outcome["fees_eur"],
            -net,  # exposure as a purchase position: + = buying (charging)
            {"cycles": outcome["cycles"], "energy_end_mwh": end_energy},
        )
