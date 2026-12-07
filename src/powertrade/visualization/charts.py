"""Plotly figure builders. Pure functions: data in, figure out (no Streamlit)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from powertrade.visualization import theme


def lines(
    frame: pd.DataFrame,
    title: str,
    y_title: str,
    unit: str = "",
    height: int = 380,
    dashed: tuple[str, ...] = (),
) -> go.Figure:
    """One line per column, coloured by entity; ``dashed`` columns are drawn dashed."""
    fig = go.Figure()
    palette = theme.colours_for([str(c) for c in frame.columns])
    for i, col in enumerate(frame.columns):
        fig.add_trace(
            go.Scatter(
                x=frame.index,
                y=frame[col],
                name=str(col),
                mode="lines",
                line={
                    "width": 2,
                    "color": palette[i],
                    "dash": "dash" if col in dashed else "solid",
                },
                hovertemplate=f"%{{y:,.1f}} {unit}<extra>{col}</extra>",
            )
        )
    fig.update_layout(**theme.base_layout(title, height), showlegend=len(frame.columns) > 1)
    fig.update_yaxes(title_text=y_title)
    return fig


def bars(
    values: pd.Series,
    title: str,
    y_title: str,
    unit: str = "",
    colour: str | None = None,
    height: int = 340,
    horizontal: bool = False,
    signed: bool = False,
) -> go.Figure:
    """Single-series bar chart; with ``signed`` (P&L), losses take the diverging red."""
    base = colour or theme.SERIES[0]
    loss = theme.LOSS
    colours = [loss if signed and v < 0 else base for v in values.fillna(0)]
    labels = [str(i) for i in values.index]
    trace = (
        go.Bar(
            y=labels,
            x=values.to_numpy(),
            orientation="h",
            marker_color=colours,
            hovertemplate=f"%{{y}}: %{{x:,.2f}} {unit}<extra></extra>",
        )
        if horizontal
        else go.Bar(
            x=labels,
            y=values.to_numpy(),
            marker_color=colours,
            hovertemplate=f"%{{x}}: %{{y:,.2f}} {unit}<extra></extra>",
        )
    )
    fig = go.Figure(trace)
    layout = theme.base_layout(title, height)
    layout["hovermode"] = "closest"
    fig.update_layout(**layout, showlegend=False, bargap=0.25)
    if horizontal:
        fig.update_xaxes(title_text=y_title)
        fig.update_yaxes(autorange="reversed")
    else:
        fig.update_yaxes(title_text=y_title)
    fig.update_traces(marker_line_width=0)
    return fig


def heatmap(
    matrix: pd.DataFrame,
    title: str,
    z_title: str,
    diverging: bool = False,
    height: int = 420,
) -> go.Figure:
    """Sequential (magnitude) or diverging (signed, centred on zero) heatmap."""
    z = matrix.to_numpy(dtype="float64")
    kwargs: dict[str, object] = {}
    if diverging:
        bound = float(np.nanmax(np.abs(z))) if np.isfinite(z).any() else 1.0
        kwargs = {"colorscale": theme.DIVERGING, "zmin": -bound, "zmax": bound}
    else:
        kwargs = {"colorscale": [[i / 6, c] for i, c in enumerate(theme.SEQUENTIAL)]}
    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=[str(c) for c in matrix.columns],
            y=[str(i) for i in matrix.index],
            colorbar={"title": {"text": z_title}},
            hovertemplate="%{y} / %{x}: %{z:,.1f}<extra></extra>",
            xgap=1,
            ygap=1,
            **kwargs,
        )
    )
    layout = theme.base_layout(title, height)
    layout["hovermode"] = "closest"
    fig.update_layout(**layout)
    fig.update_xaxes(type="category")
    fig.update_yaxes(type="category")
    return fig


def histogram(
    values: pd.Series,
    title: str,
    x_title: str,
    markers: dict[str, float] | None = None,
    bins: int = 60,
) -> go.Figure:
    """Distribution with labelled vertical markers (for example VaR)."""
    fig = go.Figure(
        go.Histogram(
            x=values.to_numpy(),
            nbinsx=bins,
            marker_color=theme.SERIES[0],
            marker_line_width=0,
            hovertemplate="%{x}: %{y} days<extra></extra>",
        )
    )
    for label, x in (markers or {}).items():
        fig.add_vline(
            x=x,
            line={"color": theme.TEXT, "width": 1.5, "dash": "dash"},
            annotation_text=label,
            annotation_position="top",
        )
    layout = theme.base_layout(title, 340)
    layout["hovermode"] = "closest"
    fig.update_layout(**layout, showlegend=False, bargap=0.05)
    fig.update_xaxes(title_text=x_title)
    fig.update_yaxes(title_text="days")
    return fig


def drawdown(pnl: pd.DataFrame, title: str) -> go.Figure:
    """Drawdown (EUR below the running peak of cumulative P&L, counted from zero)."""
    equity = pnl.cumsum()
    dd = equity - equity.cummax().clip(lower=0.0)
    return lines(dd, title, "EUR below peak", "EUR", 300)


def scatter(
    x: pd.Series, y: pd.Series, title: str, x_title: str, y_title: str, max_points: int = 20_000
) -> go.Figure:
    """Single-series scatter, sampled for speed (sample size stated in the title)."""
    frame = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(frame) > max_points:
        frame = frame.sample(max_points, random_state=0)
        title = f"{title} (random sample of {max_points:,} hours)"
    fig = go.Figure(
        go.Scattergl(
            x=frame["x"],
            y=frame["y"],
            mode="markers",
            marker={"size": 4, "color": theme.SERIES[0], "opacity": 0.35},
            hovertemplate=f"{x_title}: %{{x:,.0f}}<br>{y_title}: %{{y:,.1f}}<extra></extra>",
        )
    )
    layout = theme.base_layout(title, 400)
    layout["hovermode"] = "closest"
    fig.update_layout(**layout, showlegend=False)
    fig.update_xaxes(title_text=x_title)
    fig.update_yaxes(title_text=y_title)
    return fig


def battery_schedule(schedule: pd.DataFrame, tz: str, title: str) -> go.Figure:
    """Three aligned panels (no dual axis): prices, power, stored energy.

    Power is negative while charging and positive while discharging. Stored
    energy is the value at the end of each interval, so it is drawn at the
    interval's end time.
    """
    local = pd.DatetimeIndex(schedule.index).tz_convert(tz)
    step = local[1] - local[0] if len(local) > 1 else pd.Timedelta(hours=1)
    # Step lines need the end of the last interval to draw its full width.
    edges = local.append(pd.DatetimeIndex([local[-1] + step]))

    def stepped(values: pd.Series) -> np.ndarray:
        v = values.to_numpy(dtype="float64")
        return np.append(v, v[-1])

    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.05, row_heights=[0.4, 0.3, 0.3]
    )
    fig.add_trace(
        go.Scatter(
            x=edges,
            y=stepped(schedule["actual_price"]),
            name="realised price",
            line={"color": theme.TEXT, "width": 2},
            line_shape="hv",
        ),
        1,
        1,
    )
    if "decision_price" in schedule and not np.allclose(
        schedule["decision_price"], schedule["actual_price"], equal_nan=True
    ):
        fig.add_trace(
            go.Scatter(
                x=edges,
                y=stepped(schedule["decision_price"]),
                name="forecast used",
                line={"color": theme.SERIES[0], "width": 2, "dash": "dash"},
                line_shape="hv",
            ),
            1,
            1,
        )
    fig.add_trace(
        go.Bar(
            x=local,
            y=-schedule["charge_mw"],
            name="charge",
            marker_color=theme.SERIES[0],
            marker_line_width=0,
            offset=0,
            width=step.total_seconds() * 1000 * 0.9,
        ),
        2,
        1,
    )
    fig.add_trace(
        go.Bar(
            x=local,
            y=schedule["discharge_mw"],
            name="discharge",
            marker_color=theme.SERIES[1],
            marker_line_width=0,
            offset=0,
            width=step.total_seconds() * 1000 * 0.9,
        ),
        2,
        1,
    )
    fig.add_trace(
        go.Scatter(
            x=local + step,
            y=schedule["energy_mwh"],
            name="stored energy",
            line={"color": theme.SERIES[2], "width": 2},
        ),
        3,
        1,
    )
    layout = theme.base_layout(title, 660)
    fig.update_layout(
        **{k: v for k, v in layout.items() if k not in ("xaxis", "yaxis")}, barmode="relative"
    )
    fig.update_xaxes(gridcolor=theme.GRID)
    fig.update_yaxes(gridcolor=theme.GRID)
    fig.update_yaxes(title_text="price (EUR/MWh)", row=1, col=1)
    fig.update_yaxes(title_text="power (MW)", row=2, col=1)
    fig.update_yaxes(title_text="stored (MWh)", row=3, col=1)
    return fig
