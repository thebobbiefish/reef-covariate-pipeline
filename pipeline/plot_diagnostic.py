"""One diagnostic figure. Viridis for temperature, blue and orange for the rest."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
import numpy as np
import pandas as pd

from pipeline.sources import DATA_NOTE
from pipeline.synthetic_surveys import ISLAND_BOXES

BLUE = "#0072B2"
ORANGE = "#E69F00"
FALLBACK_RULES = {"nearest_or_3x3", "expanded_to_11_cells", "far_cell_use_with_caution"}


def plot_diagnostic(frame: pd.DataFrame, path: Path) -> None:
    if frame.empty or not (frame["data_note"] == DATA_NOTE).all():
        raise RuntimeError("Refusing to plot a table that is not marked as synthetic.")

    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.grid": True,
            "grid.color": "#d9d9d9",
            "grid.linewidth": 0.5,
        }
    )
    fig = plt.figure(figsize=(10.8, 8.0))
    grid = fig.add_gridspec(2, 2, height_ratios=[1.35, 1.0], hspace=0.38, wspace=0.28)
    ax_map = fig.add_subplot(grid[0, :])
    ax_chl = fig.add_subplot(grid[1, 0])
    ax_sea = fig.add_subplot(grid[1, 1])

    for name, lat0, lat1, lon0, lon1 in ISLAND_BOXES:
        ax_map.add_patch(
            Rectangle(
                (lon0, lat0),
                lon1 - lon0,
                lat1 - lat0,
                facecolor="#e4e4e4",
                edgecolor="#8d8d8d",
                linewidth=0.6,
                zorder=1,
            )
        )
        ax_map.text(
            (lon0 + lon1) / 2.0,
            (lat0 + lat1) / 2.0,
            name,
            ha="center",
            va="center",
            fontsize=7,
            color="#4d4d4d",
            zorder=2,
        )

    sst = frame["sst_c"].to_numpy(dtype=float)
    finite = np.isfinite(sst)
    edges = [
        ORANGE if ({row.sst_cell_rule, row.chl_cell_rule} & FALLBACK_RULES) else "#222222"
        for row in frame.itertuples(index=False)
    ]
    if finite.any():
        artist = ax_map.scatter(
            frame.loc[finite, "longitude"],
            frame.loc[finite, "latitude"],
            c=sst[finite],
            cmap="viridis",
            s=58,
            zorder=3,
            edgecolors=[edges[i] for i, flag in enumerate(finite) if flag],
            linewidths=1.1,
        )
        colorbar = fig.colorbar(artist, ax=ax_map, shrink=0.78, pad=0.02)
        colorbar.set_label("Sea surface temperature (°C)")
    if (~finite).any():
        ax_map.scatter(
            frame.loc[~finite, "longitude"],
            frame.loc[~finite, "latitude"],
            c="#bbbbbb",
            s=58,
            zorder=3,
            edgecolors=[edges[i] for i, flag in enumerate(finite) if not flag],
            linewidths=1.1,
        )
    for record, edge in zip(frame.itertuples(index=False), edges):
        # Keep the northernmost label inside the map, under the title.
        xytext = (6, -9) if record.latitude > 22.3 else (6, 4)
        ax_map.annotate(
            record.site_id.replace("SYNTH-", ""),
            (record.longitude, record.latitude),
            textcoords="offset points",
            xytext=xytext,
            fontsize=8,
            color="#222222",
            zorder=4,
        )

    lon_min = min(box[3] for box in ISLAND_BOXES) - 0.35
    lon_max = max(box[4] for box in ISLAND_BOXES) + 0.35
    lat_min = min(box[1] for box in ISLAND_BOXES) - 0.35
    lat_max = max(float(frame["latitude"].max()), max(box[2] for box in ISLAND_BOXES)) + 0.55
    ax_map.set_xlim(lon_min, lon_max)
    ax_map.set_ylim(lat_min, lat_max)
    mid_lat = float(np.nanmean(frame["latitude"]))
    ax_map.set_aspect(1.0 / np.cos(np.radians(mid_lat)))
    ax_map.set_xlabel("Longitude")
    ax_map.set_ylabel("Latitude")
    ax_map.set_title("Synthetic open-water points, colored by SST")
    ax_map.legend(
        handles=[
            Patch(facecolor="#e4e4e4", edgecolor="#8d8d8d", label="Coarse island extent"),
            Line2D([0], [0], marker="o", color="none", markerfacecolor="#888888",
                   markeredgecolor="#222222", markersize=7, label="Containing cell had data"),
            Line2D([0], [0], marker="o", color="none", markerfacecolor="#888888",
                   markeredgecolor=ORANGE, markersize=7, label="Nearest valid cell (mask)"),
        ],
        loc="lower left",
        frameon=False,
        fontsize=8,
    )
    ax_map.grid(False)

    positions = np.arange(len(frame))
    labels = frame["site_id"].tolist()
    chl_values = frame["chl_a_mg_m3"].to_numpy(dtype=float)
    chl_colors = [BLUE if np.isfinite(value) else "#cccccc" for value in chl_values]
    bars = ax_chl.bar(positions, np.nan_to_num(chl_values, nan=0.0), color=chl_colors, width=0.72, edgecolor=BLUE)
    for bar, record in zip(bars, frame.itertuples(index=False)):
        if record.chl_cell_rule in FALLBACK_RULES:
            bar.set_edgecolor(ORANGE)
            bar.set_linewidth(1.6)
    ax_chl.set_xticks(positions)
    ax_chl.set_xticklabels(labels, rotation=40, ha="right")
    ax_chl.set_ylabel("Chlorophyll-a (mg/m^3)")
    ax_chl.set_title("Chlorophyll, nearest 8-day composite")

    ax_sea.plot(
        positions,
        frame["tide_height_10am_local_m"],
        "o",
        color=BLUE,
        markersize=7,
        label="Tide at 10:00 local (m, MLLW)",
    )
    ax_sea.plot(
        positions,
        frame["swh_m"],
        "s",
        color=ORANGE,
        markersize=6,
        label="Significant wave height (m)",
    )
    ax_sea.set_xticks(positions)
    ax_sea.set_xticklabels(labels, rotation=40, ha="right")
    ax_sea.set_ylabel("Metres")
    ax_sea.set_title("Tide height and wave height")
    ax_sea.legend(frameon=False, fontsize=8)

    fig.suptitle("Synthetic sites matched to public ocean data", fontsize=13)
    fig.text(
        0.01,
        0.008,
        "Gray boxes are coarse island extents, not a coastline. Site IDs and coordinates are made up. Palette is viridis, blue, and orange.",
        fontsize=8,
        color="#333333",
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=140, bbox_inches="tight", facecolor="white")
    plt.close(fig)
