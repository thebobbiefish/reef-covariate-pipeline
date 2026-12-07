"""Nearest grid cell that actually has a value.

Satellite cells on land, or under cloud, come back masked. The cell that
contains the site is used when it has data. Otherwise the search walks out
in square rings (Chebyshev radius 1, 2, 3, ...) and keeps the closest valid
cell in the first ring that has one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from pipeline.geo import haversine_km


@dataclass
class CellMatch:
    value: float
    grid_lat: float
    grid_lon: float
    distance_km: float
    radius_cells: int
    rule: str


def _step(values: np.ndarray) -> float:
    diffs = np.diff(np.sort(values.astype(float)))
    diffs = diffs[diffs > 0]
    if len(diffs) == 0:
        return float("nan")
    return float(np.median(diffs))


def _rule(radius: int, containing: bool) -> str:
    if radius == 0 and containing:
        return "containing_cell"
    if radius <= 3:
        return "nearest_or_3x3"
    if radius <= 11:
        return "expanded_to_11_cells"
    return "far_cell_use_with_caution"


def match_nearest_valid_cell(
    lats: np.ndarray,
    lons: np.ndarray,
    grid: np.ndarray,
    site_lat: float,
    site_lon: float,
    max_radius: int = 11,
) -> CellMatch | None:
    """Match one site to a 2-D grid of cell-center values.

    ``grid`` is shaped ``(n_lat, n_lon)`` and uses NaN for masked cells.
    """
    lats = np.asarray(lats, dtype=float)
    lons = np.asarray(lons, dtype=float)
    grid = np.asarray(grid, dtype=float)
    if lats.size == 0 or lons.size == 0:
        return None

    i0 = int(np.argmin(np.abs(lats - site_lat)))
    j0 = int(np.argmin(np.abs(lons - site_lon)))
    step_lat = _step(lats)
    step_lon = _step(lons)
    containing = True
    if np.isfinite(step_lat) and np.isfinite(step_lon):
        containing = (
            abs(lats[i0] - site_lat) <= step_lat / 2.0 + 1e-6
            and abs(lons[j0] - site_lon) <= step_lon / 2.0 + 1e-6
        )

    nlat, nlon = grid.shape
    for radius in range(0, max_radius + 1):
        hits: list[tuple[int, int, float]] = []
        for di in range(-radius, radius + 1):
            for dj in range(-radius, radius + 1):
                if max(abs(di), abs(dj)) != radius:
                    continue
                i = i0 + di
                j = j0 + dj
                if not (0 <= i < nlat and 0 <= j < nlon):
                    continue
                value = grid[i, j]
                if np.isfinite(value):
                    hits.append((i, j, float(value)))
        if not hits:
            continue
        best = min(
            hits,
            key=lambda hit: float(haversine_km(site_lat, site_lon, lats[hit[0]], lons[hit[1]])),
        )
        i, j, value = best
        distance = float(haversine_km(site_lat, site_lon, lats[i], lons[j]))
        return CellMatch(
            value=value,
            grid_lat=float(lats[i]),
            grid_lon=float(lons[j]),
            distance_km=distance,
            radius_cells=radius,
            rule=_rule(radius, containing),
        )
    return None
