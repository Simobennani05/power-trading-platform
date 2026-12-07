"""Chart builders and colour rules."""

from __future__ import annotations

import numpy as np
import pandas as pd

from powertrade.visualization import charts, theme


def test_entity_keeps_its_colour_when_others_are_filtered_out() -> None:
    full = theme.colours_for(["xgboost", "expert_arx", "seasonal_naive"])
    one = theme.colours_for(["expert_arx"])
    assert one[0] == full[1]


def test_series_in_one_chart_never_share_a_colour() -> None:
    names = [
        "forecast_daily / xgboost",
        "rolling_horizon / xgboost",
        "greedy / xgboost",
        "forecast_daily / expert_arx",
        "perfect_foresight",
    ]
    colours = theme.colours_for(names)
    assert len(set(colours)) == len(colours)
    # The first claimant and other entities keep their own colours.
    assert colours[0] == theme.ENTITY_COLOURS["xgboost"]
    assert colours[3] == theme.ENTITY_COLOURS["expert_arx"]


def test_lines_marks_perfect_foresight_dashed() -> None:
    idx = pd.date_range("2024-01-01", periods=5, freq="D")
    frame = pd.DataFrame({"xgboost": range(5), "perfect_foresight": range(5)}, index=idx)
    fig = charts.lines(frame, "t", "EUR", dashed=("perfect_foresight",))
    dash = {t.name: t.line.dash for t in fig.data}
    assert dash == {"xgboost": "solid", "perfect_foresight": "dash"}
    assert fig.layout.showlegend


def test_diverging_heatmap_is_centred_on_zero() -> None:
    m = pd.DataFrame([[-3.0, 1.0], [2.0, 0.5]], index=["a", "b"], columns=["x", "y"])
    fig = charts.heatmap(m, "t", "z", diverging=True)
    assert fig.data[0].zmin == -3.0 and fig.data[0].zmax == 3.0


def test_signed_bars_colour_losses_only_when_asked() -> None:
    s = pd.Series([1.0, -1.0], index=["a", "b"])
    assert list(charts.bars(s, "t", "y").data[0].marker.color) == [theme.SERIES[0]] * 2
    assert list(charts.bars(s, "t", "y", signed=True).data[0].marker.color) == [
        theme.SERIES[0],
        theme.LOSS,
    ]


def test_drawdown_is_measured_from_zero() -> None:
    idx = pd.date_range("2024-01-01", periods=4, freq="D")
    pnl = pd.DataFrame({"s": [-10.0, 5.0, 20.0, -8.0]}, index=idx)
    fig = charts.drawdown(pnl, "dd")
    # Equity -10, -5, 15, 7; peak counted from zero: 0, 0, 15, 15.
    assert np.allclose(fig.data[0].y, [-10.0, -5.0, 0.0, -8.0])


def test_battery_schedule_draws_energy_at_interval_end() -> None:
    idx = pd.date_range("2024-06-01T22:00Z", periods=24, freq="h")
    sched = pd.DataFrame(
        {
            "actual_price": np.arange(24.0),
            "charge_mw": 1.0,
            "discharge_mw": 0.0,
            "energy_mwh": np.arange(1.0, 25.0),
        },
        index=idx,
    )
    fig = charts.battery_schedule(sched, "Europe/Berlin", "t")
    names = [t.name for t in fig.data]
    assert names == ["realised price", "charge", "discharge", "stored energy"]  # no forecast
    energy = fig.data[-1]
    assert pd.Timestamp(energy.x[0]) == idx[0].tz_convert("Europe/Berlin") + pd.Timedelta(hours=1)
    assert all(v <= 0 for v in fig.data[1].y)  # charging drawn below zero


def test_scatter_samples_large_inputs_and_says_so() -> None:
    x = pd.Series(np.arange(50_000.0))
    fig = charts.scatter(x, x, "t", "x", "y", max_points=1_000)
    assert len(fig.data[0].x) == 1_000
    assert "sample of 1,000" in fig.layout.title.text
