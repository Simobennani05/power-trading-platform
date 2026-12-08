"""Battery (BESS) price-arbitrage dispatch as a mixed-integer linear programme.

For intervals ``t = 1..T`` of length ``dt`` hours, with charge power ``c_t``,
discharge power ``d_t`` (MW, grid side), stored energy ``e_t`` (MWh) and a
binary mode ``u_t``::

    max   sum_t  p_t (d_t - c_t) dt  -  k_deg d_t dt  -  k_fee (c_t + d_t) dt  +  v_T e_T
    s.t.  e_t = e_{t-1} + (eta_c c_t - d_t / eta_d) dt          (energy balance)
          0 <= c_t <= P u_t,   0 <= d_t <= P (1 - u_t)            (no simultaneous use)
          E soc_min <= e_t <= E soc_max
          sum_{t in day} d_t dt <= N_cyc E                        (cycle cap per local day)
          e_T  = E soc_target       (if a terminal level is fixed)

``p_t`` is the price the optimiser *believes* (actual prices only in the
perfect-foresight benchmark); ``v_T`` values energy left at the horizon end
(rolling horizon). Solved with PuLP and HiGHS.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import pulp

from powertrade.data.timeutils import BERLIN


@dataclass(frozen=True)
class BatteryParams:
    """Technical and economic parameters (all assumptions live in config)."""

    power_mw: float
    energy_mwh: float
    eta_charge: float
    eta_discharge: float
    soc_min: float = 0.0
    soc_max: float = 1.0
    soc_target: float = 0.5
    max_cycles_per_day: float | None = None
    degradation_eur_per_mwh: float = 0.0
    # Exchange fee and haircut per MWh bought or sold (both directions), the same
    # per-leg day-ahead cost the trading strategies pay.
    trading_fee_eur_per_mwh: float = 0.0

    def __post_init__(self) -> None:
        if self.power_mw <= 0 or self.energy_mwh <= 0:
            raise ValueError("power and energy must be positive")
        for name in ("eta_charge", "eta_discharge"):
            if not 0 < getattr(self, name) <= 1:
                raise ValueError(f"{name} must be in (0, 1]")
        if not 0 <= self.soc_min <= self.soc_target <= self.soc_max <= 1:
            raise ValueError("need 0 <= soc_min <= soc_target <= soc_max <= 1")

    @property
    def round_trip_efficiency(self) -> float:
        return self.eta_charge * self.eta_discharge

    def energy_bounds(self) -> tuple[float, float]:
        return self.energy_mwh * self.soc_min, self.energy_mwh * self.soc_max


class DispatchError(RuntimeError):
    """The optimiser did not return an optimal schedule."""


def interval_hours(index: pd.DatetimeIndex) -> float:
    """Interval length in hours of a regular UTC index (15 or 60 minutes)."""
    if len(index) < 2:
        return 1.0
    step = pd.Series(index[1:] - index[:-1]).dt.total_seconds().unique()
    if len(step) != 1:
        raise ValueError("price index must be regular")
    return float(step[0]) / 3600.0


def solve_dispatch(
    prices: pd.Series,
    params: BatteryParams,
    energy_start_mwh: float,
    *,
    terminal_energy_mwh: float | None = None,
    terminal_value_eur_per_mwh: float = 0.0,
    tz: str = BERLIN,
    time_limit_s: float = 60.0,
) -> pd.DataFrame:
    """Optimal schedule for the prices given (one or more local days).

    Returns a frame indexed like ``prices`` with ``charge_mw``,
    ``discharge_mw``, ``energy_mwh`` (end of interval) and ``price``.
    """
    if prices.isna().any():
        raise ValueError("prices contain NaN; skip the day instead of filling")
    idx = pd.DatetimeIndex(prices.index)
    n = len(idx)
    dt_h = interval_hours(idx)
    p = prices.to_numpy(dtype="float64")
    e_lo, e_hi = params.energy_bounds()
    if not e_lo - 1e-9 <= energy_start_mwh <= e_hi + 1e-9:
        raise ValueError("start energy outside the allowed state-of-charge range")
    start = min(max(energy_start_mwh, e_lo), e_hi)

    prob = pulp.LpProblem("bess_dispatch", pulp.LpMaximize)
    # PuLP 4 creates variables through the problem.
    c = [prob.add_variable(f"c_{t}", 0, params.power_mw) for t in range(n)]
    d = [prob.add_variable(f"d_{t}", 0, params.power_mw) for t in range(n)]
    e = [prob.add_variable(f"e_{t}", e_lo, e_hi) for t in range(n)]
    u = [prob.add_variable(f"u_{t}", cat="Binary") for t in range(n)]

    revenue = pulp.lpSum(
        (
            p[t] * (d[t] - c[t])
            - params.degradation_eur_per_mwh * d[t]
            - params.trading_fee_eur_per_mwh * (c[t] + d[t])
        )
        * dt_h
        for t in range(n)
    )
    prob += revenue + terminal_value_eur_per_mwh * e[n - 1]

    for t in range(n):
        prev = start if t == 0 else e[t - 1]
        prob += e[t] == prev + (params.eta_charge * c[t] - d[t] / params.eta_discharge) * dt_h
        prob += c[t] <= params.power_mw * u[t]
        prob += d[t] <= params.power_mw * (1 - u[t])

    if params.max_cycles_per_day is not None:
        days = idx.tz_convert(tz).date
        for day in pd.unique(days):
            members = [t for t in range(n) if days[t] == day]
            prob += (
                pulp.lpSum(d[t] * dt_h for t in members)
                <= params.max_cycles_per_day * params.energy_mwh
            )

    if terminal_energy_mwh is not None:
        prob += e[n - 1] == terminal_energy_mwh

    solver = pulp.HiGHS(msg=False, timeLimit=time_limit_s)
    stats = prob.solve(solver)
    if stats.status != pulp.LpSolveStatus.Optimal:
        raise DispatchError(f"solver status {stats.status.name}")

    def values(vs: list[Any]) -> np.ndarray:
        return np.array([v.value() or 0.0 for v in vs], dtype="float64")

    charge = values(c)
    discharge = values(d)
    # Clean solver noise so that the checker sees exact zeros.
    charge[np.abs(charge) < 1e-7] = 0.0
    discharge[np.abs(discharge) < 1e-7] = 0.0
    energy = start + np.cumsum(
        (params.eta_charge * charge - discharge / params.eta_discharge) * dt_h
    )
    return pd.DataFrame(
        {"price": p, "charge_mw": charge, "discharge_mw": discharge, "energy_mwh": energy},
        index=idx,
    )


def greedy_schedule(
    prices: pd.Series, params: BatteryParams, energy_start_mwh: float
) -> pd.DataFrame:
    """Charge-cheapest / discharge-dearest heuristic benchmark.

    The ``n`` cheapest intervals (n = hours to fill the usable energy at full
    power) are charge slots, the ``n`` dearest are discharge slots. The
    schedule is then simulated in time order and clipped to the state-of-charge
    limits, so it is always physically feasible.
    """
    idx = pd.DatetimeIndex(prices.index)
    dt_h = interval_hours(idx)
    e_lo, e_hi = params.energy_bounds()
    usable_h = (e_hi - e_lo) / params.power_mw
    n = max(1, math.ceil(usable_h / dt_h))
    order = np.argsort(prices.to_numpy(dtype="float64"), kind="stable")
    n = min(n, len(prices) // 2)
    charge_slots = set(order[:n].tolist())
    discharge_slots = set(order[len(order) - n :].tolist())
    energy = energy_start_mwh
    rows = []
    for t in range(len(prices)):
        c = d = 0.0
        if t in charge_slots:
            room = (e_hi - energy) / (params.eta_charge * dt_h)
            c = max(0.0, min(params.power_mw, room))
        elif t in discharge_slots:
            avail = (energy - e_lo) * params.eta_discharge / dt_h
            d = max(0.0, min(params.power_mw, avail))
        energy += (params.eta_charge * c - d / params.eta_discharge) * dt_h
        rows.append((c, d, energy))
    out = pd.DataFrame(rows, index=idx, columns=["charge_mw", "discharge_mw", "energy_mwh"])
    out.insert(0, "price", prices.to_numpy(dtype="float64"))
    return out


def settle(schedule: pd.DataFrame, actual: pd.Series, params: BatteryParams) -> dict[str, float]:
    """Value a committed schedule at realised prices (EUR)."""
    dt_h = interval_hours(pd.DatetimeIndex(schedule.index))
    a = actual.reindex(schedule.index).to_numpy(dtype="float64")
    if np.isnan(a).any():
        raise ValueError("realised prices missing for a committed interval")
    net = (schedule["discharge_mw"] - schedule["charge_mw"]).to_numpy()
    revenue = float(np.sum(a * net * dt_h))
    discharged = float(schedule["discharge_mw"].sum() * dt_h)
    degradation = params.degradation_eur_per_mwh * discharged
    charged = float(schedule["charge_mw"].sum() * dt_h)
    fees = params.trading_fee_eur_per_mwh * (charged + discharged)
    return {
        "revenue_eur": revenue,
        "degradation_eur": degradation,
        "fees_eur": fees,
        "pnl_eur": revenue - degradation - fees,
        "charged_mwh": charged,
        "discharged_mwh": discharged,
        "cycles": discharged / params.energy_mwh,
    }
