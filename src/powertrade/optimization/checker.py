"""Independent physical check of a battery schedule before it is settled.

The checker does not trust the optimiser's energy column: it re-simulates the
state of charge from the power profile and the start energy, then checks every
constraint with a small numerical tolerance.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from powertrade.data.timeutils import BERLIN
from powertrade.optimization.battery import BatteryParams, interval_hours


class ScheduleViolationError(ValueError):
    """A schedule breaks the battery's physical limits."""


def check_schedule(
    schedule: pd.DataFrame,
    params: BatteryParams,
    energy_start_mwh: float,
    *,
    tz: str = BERLIN,
    tol: float = 1e-6,
) -> list[str]:
    """Return a list of violations (empty if the schedule is feasible)."""
    problems: list[str] = []
    idx = pd.DatetimeIndex(schedule.index)
    dt_h = interval_hours(idx)
    c = schedule["charge_mw"].to_numpy(dtype="float64")
    d = schedule["discharge_mw"].to_numpy(dtype="float64")
    if (c < -tol).any() or (d < -tol).any():
        problems.append("negative power")
    if (c > params.power_mw + tol).any() or (d > params.power_mw + tol).any():
        problems.append("power above rating")
    if ((c > tol) & (d > tol)).any():
        problems.append("simultaneous charge and discharge")
    energy = energy_start_mwh + np.cumsum((params.eta_charge * c - d / params.eta_discharge) * dt_h)
    e_lo, e_hi = params.energy_bounds()
    if (energy < e_lo - tol).any() or (energy > e_hi + tol).any():
        problems.append("state of charge outside limits")
    if "energy_mwh" in schedule and not np.allclose(
        energy, schedule["energy_mwh"].to_numpy(dtype="float64"), atol=1e-4
    ):
        problems.append("reported energy does not match re-simulation")
    if params.max_cycles_per_day is not None:
        per_day = pd.Series(d * dt_h, index=idx).groupby(idx.tz_convert(tz).date).sum()
        if (per_day > params.max_cycles_per_day * params.energy_mwh + 1e-4).any():
            problems.append("daily cycle cap exceeded")
    return problems


def assert_feasible(
    schedule: pd.DataFrame, params: BatteryParams, energy_start_mwh: float, tz: str = BERLIN
) -> float:
    """Raise ``ScheduleViolationError`` if infeasible; return the end energy (MWh)."""
    problems = check_schedule(schedule, params, energy_start_mwh, tz=tz)
    if problems:
        raise ScheduleViolationError("; ".join(problems))
    dt_h = interval_hours(pd.DatetimeIndex(schedule.index))
    flow = params.eta_charge * schedule["charge_mw"] - schedule["discharge_mw"] / (
        params.eta_discharge
    )
    return float(energy_start_mwh + (flow * dt_h).sum())
