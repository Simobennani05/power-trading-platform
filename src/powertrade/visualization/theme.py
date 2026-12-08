"""Chart colours and the shared Plotly layout.

Categorical slots follow a fixed, colour-vision-deficiency-checked order and
are assigned by entity, never cycled. Charts with many series fold the rest or
use a table.
"""

from __future__ import annotations

from typing import Any

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL = [
    "#cce3fd",
    "#9dc8f7",
    "#6aabf1",
    "#338ced",
    "#2370cd",
    "#1757ac",
    "#0e3d7e",
]
LOSS = "#ec4647"
DIVERGING = [[0.0, LOSS], [0.5, "#efefef"], [1.0, "#257de0"]]  # loss - zero - gain
TEXT = "#191919"
TEXT_MUTED = "#666666"
GRID = "#e6e6e6"
GOOD = "#0aac23"
CRITICAL = "#dc3c3d"

# Fixed colour per entity so a filter never repaints a survivor.
ENTITY_COLOURS = {
    "actual": TEXT,
    "perfect_foresight": TEXT_MUTED,
    "xgboost": SERIES[0],
    "expert_arx": SERIES[1],
    "seasonal_naive": SERIES[2],
    "naive": SERIES[3],
    "lightgbm": SERIES[4],
    "random_forest": SERIES[5],
    "linear": SERIES[6],
}

ATTRIBUTION = (
    "Data: Bundesnetzagentur | SMARD.de (CC BY 4.0); ID-AEP: Netztransparenz.de "
    "(German TSOs); cross-border: Energy-Charts, Fraunhofer ISE (CC BY 4.0)."
)


def colour_for(name: str, position: int = 0) -> str:
    """Colour of an entity; unknown entities take slots in order of appearance."""
    for key, colour in ENTITY_COLOURS.items():
        if key in name:
            return colour
    return SERIES[position % len(SERIES)]


def colours_for(names: list[str]) -> list[str]:
    """Distinct colours for the series of one chart.

    Each series keeps its entity colour where that is still free; a series whose
    entity colour is taken (for example two modes on the same forecast) gets the
    next free categorical slot, so no two lines in a chart share a colour.
    """
    wanted = [colour_for(name, i) for i, name in enumerate(names)]
    out: list[str] = []
    for wish in wanted:
        colour = wish
        if wish in out:  # entity colour already taken in this chart
            taken = set(out) | set(wanted)
            free = [c for c in SERIES if c not in taken] or [c for c in SERIES if c not in out]
            colour = free[0] if free else wish
        out.append(colour)
    return out


def base_layout(title: str | None = None, height: int = 380) -> dict[str, Any]:
    """Recessive grid and axes, legend on top, hover across series."""
    axis = {
        "gridcolor": GRID,
        "zeroline": False,
        "linecolor": GRID,
        "tickfont": {"color": TEXT_MUTED},
    }
    return {
        "title": {
            "text": title,
            "font": {"size": 15, "color": TEXT},
            "x": 0.01,
            "xanchor": "left",
            "y": 1.0,
            "yref": "container",
            "yanchor": "top",
            "pad": {"t": 12},
        }
        if title
        else None,
        "height": height,
        "margin": {"l": 10, "r": 10, "t": 96 if title else 40, "b": 10},
        "plot_bgcolor": "#ffffff",
        "paper_bgcolor": "#ffffff",
        "font": {"color": TEXT, "size": 12},
        "xaxis": axis,
        "yaxis": axis,
        "legend": {"orientation": "h", "yanchor": "bottom", "y": 1.01, "x": 0},
        "hovermode": "x unified",
    }
