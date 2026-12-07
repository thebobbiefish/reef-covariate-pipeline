"""Sea-surface temperature and chlorophyll from CoastWatch ERDDAP.

SST is the daily OISST field for the survey date. Chlorophyll is the 8-day
MODIS-Aqua composite whose center time is nearest that date. Masked cells use
the nearest valid cell.
"""

from __future__ import annotations

import io
from datetime import date, timedelta

import numpy as np
import pandas as pd

from pipeline.cacheio import FetchError, fetch_bytes
from pipeline.geo import outward_box, to_0360, to_pm180
from pipeline.gridmatch import match_nearest_valid_cell
from pipeline.sources import (
    CHL_CSV,
    CHL_DATASET,
    CHL_MAX_RADIUS_CELLS,
    CHL_PAD_DEG,
    OISST_CSV,
    OISST_DATASET,
    SST_PAD_DEG,
)


def read_erddap_csv(payload: bytes) -> pd.DataFrame:
    text = payload.decode("utf-8", "replace")
    if "error" in text[:180].lower() and "time" not in text[:40].lower():
        raise RuntimeError(text[:300].replace("\n", " "))
    frame = pd.read_csv(io.BytesIO(payload), skiprows=[1])
    return frame


def grid_from_frame(frame: pd.DataFrame, value_col: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One 2-D grid. Longitudes are returned on the -180 to 180 circle."""
    working = frame.copy()
    working[value_col] = pd.to_numeric(working[value_col], errors="coerce")
    working["latitude"] = pd.to_numeric(working["latitude"], errors="coerce")
    working["longitude"] = pd.to_numeric(working["longitude"], errors="coerce").map(to_pm180)
    working = working.dropna(subset=["latitude", "longitude"])
    lats = np.array(sorted(working["latitude"].round(5).unique()))
    lons = np.array(sorted(working["longitude"].round(5).unique()))
    lat_index = {value: index for index, value in enumerate(lats)}
    lon_index = {value: index for index, value in enumerate(lons)}
    grid = np.full((len(lats), len(lons)), np.nan)
    for record in working.itertuples(index=False):
        lat = round(float(record.latitude), 5)
        lon = round(float(record.longitude), 5)
        value = getattr(record, value_col)
        grid[lat_index[lat], lon_index[lon]] = value if pd.notna(value) else np.nan
    return lats, lons, grid


def _match_table(sites: pd.DataFrame, lats, lons, grid, prefix: str, max_radius: int) -> list[dict]:
    rows = []
    for record in sites.itertuples(index=False):
        matched = match_nearest_valid_cell(
            lats, lons, grid, float(record.latitude), float(record.longitude), max_radius=max_radius
        )
        if matched is None:
            rows.append(
                {
                    "site_id": record.site_id,
                    f"{prefix}_value": np.nan,
                    f"{prefix}_grid_lat": np.nan,
                    f"{prefix}_grid_lon": np.nan,
                    f"{prefix}_cell_km": np.nan,
                    f"{prefix}_cell_radius": np.nan,
                    f"{prefix}_cell_rule": "missing",
                }
            )
            continue
        rows.append(
            {
                "site_id": record.site_id,
                f"{prefix}_value": matched.value,
                f"{prefix}_grid_lat": matched.grid_lat,
                f"{prefix}_grid_lon": matched.grid_lon,
                f"{prefix}_cell_km": matched.distance_km,
                f"{prefix}_cell_radius": matched.radius_cells,
                f"{prefix}_cell_rule": matched.rule,
            }
        )
    return rows


def _oisst_url(t0: date, t1: date, lat0: float, lat1: float, lon0: float, lon1: float) -> str:
    return (
        f"{OISST_CSV}?sst[({t0:%Y-%m-%d}T12:00:00Z):1:({t1:%Y-%m-%d}T12:00:00Z)]"
        f"[(0.0)][({lat0:.2f}):1:({lat1:.2f})][({lon0:.2f}):1:({lon1:.2f})]"
    )


def attach_sst(surveys: pd.DataFrame, cache_dir) -> tuple[pd.DataFrame, str]:
    from pathlib import Path

    cache_dir = Path(cache_dir)
    dates = sorted({date.fromisoformat(str(value)[:10]) for value in surveys["survey_date"]})
    lat0, lat1, lon0, lon1 = outward_box(surveys["latitude"], surveys["longitude"], SST_PAD_DEG)
    url = _oisst_url(dates[0], dates[-1], lat0, lat1, lon0, lon1)
    path = cache_dir / f"oisst_{dates[0]:%Y%m%d}_{dates[-1]:%Y%m%d}_{lat0:.2f}_{lat1:.2f}_{lon0:.2f}_{lon1:.2f}.csv"
    print(f"OISST {OISST_DATASET} {dates[0]} to {dates[-1]}")
    try:
        payload, how = fetch_bytes(url, path, timeout=180)
        frame = read_erddap_csv(payload)
    except (FetchError, RuntimeError, pd.errors.ParserError, ValueError) as exc:
        print(f"WARNING: SST was not downloaded. SST columns are empty. {exc}")
        return _blank_sst(surveys), f"unavailable: {exc}"

    frame["day"] = pd.to_datetime(frame["time"], utc=True, errors="coerce").dt.date
    pieces = []
    for survey_date, group in surveys.groupby(surveys["survey_date"].map(lambda value: date.fromisoformat(str(value)[:10]))):
        day = frame[frame["day"] == survey_date]
        if day.empty:
            print(f"WARNING: OISST has no cells for {survey_date}.")
            pieces.extend(_match_table(group, np.array([]), np.array([]), np.empty((0, 0)), "sst", 2))
            continue
        lats, lons, grid = grid_from_frame(day, "sst")
        pieces.extend(_match_table(group, lats, lons, grid, "sst", max_radius=6))
    out = pd.DataFrame(pieces).rename(
        columns={
            "sst_value": "sst_c",
        }
    )
    out["sst_dataset"] = OISST_DATASET
    out["sst_fetch"] = how
    return out, how


def _blank_sst(surveys: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for site_id in surveys["site_id"]:
        rows.append(
            {
                "site_id": site_id,
                "sst_c": np.nan,
                "sst_grid_lat": np.nan,
                "sst_grid_lon": np.nan,
                "sst_cell_km": np.nan,
                "sst_cell_radius": np.nan,
                "sst_cell_rule": "missing",
                "sst_dataset": OISST_DATASET,
            }
        )
    return pd.DataFrame(rows)


def _nearest_composite(survey_date: date, centers: list[date]) -> date:
    def sort_key(center: date):
        return (abs((center - survey_date).days), center)

    return min(centers, key=sort_key)


def _chl_time_url(t0: date, t1: date) -> str:
    return f"{CHL_CSV}?time[({t0:%Y-%m-%d}T00:00:00Z):1:({t1:%Y-%m-%d}T00:00:00Z)]"


def _chl_grid_url(when: date, lat0: float, lat1: float, lon0: float, lon1: float) -> str:
    stamp = f"{when:%Y-%m-%d}T00:00:00Z"
    return (
        f"{CHL_CSV}?chlorophyll[({stamp}):1:({stamp})]"
        f"[({lat0:.2f}):1:({lat1:.2f})][({lon0:.2f}):1:({lon1:.2f})]"
    )


def attach_chlorophyll(surveys: pd.DataFrame, cache_dir) -> tuple[pd.DataFrame, str]:
    from pathlib import Path

    cache_dir = Path(cache_dir)
    dates = sorted({date.fromisoformat(str(value)[:10]) for value in surveys["survey_date"]})
    window_start = dates[0] - timedelta(days=10)
    window_end = dates[-1] + timedelta(days=10)
    time_path = cache_dir / f"chl_times_{window_start:%Y%m%d}_{window_end:%Y%m%d}.csv"
    print(f"Chlorophyll time axis {CHL_DATASET}")
    try:
        payload, time_how = fetch_bytes(_chl_time_url(window_start, window_end), time_path, timeout=120)
        times = read_erddap_csv(payload)
        centers = pd.to_datetime(times["time"], utc=True).dt.date.tolist()
    except (FetchError, RuntimeError, pd.errors.ParserError, KeyError, ValueError) as exc:
        print(f"WARNING: chlorophyll composite times were not read. Chlorophyll columns are empty. {exc}")
        return _blank_chl(surveys), f"unavailable: {exc}"
    if not centers:
        print("WARNING: chlorophyll time axis was empty.")
        return _blank_chl(surveys), "unavailable: empty time axis"

    chosen = {survey_date: _nearest_composite(survey_date, centers) for survey_date in dates}
    lat0, lat1, lon0, lon1 = outward_box(surveys["latitude"], surveys["longitude"], CHL_PAD_DEG)
    lon0_360, lon1_360 = to_0360(lon0), to_0360(lon1)
    if lon0_360 > lon1_360:
        lon0_360, lon1_360 = lon1_360, lon0_360

    grids = {}
    how = time_how
    for center in sorted(set(chosen.values())):
        path = (
            cache_dir
            / f"chl_{center:%Y%m%d}_{lat0:.2f}_{lat1:.2f}_{lon0_360:.2f}_{lon1_360:.2f}.csv"
        )
        print(f"Chlorophyll composite centered {center}")
        try:
            payload, grid_how = fetch_bytes(
                _chl_grid_url(center, lat0, lat1, lon0_360, lon1_360), path, timeout=180
            )
            if grid_how == "cache":
                how = "cache"
            grids[center] = grid_from_frame(read_erddap_csv(payload), "chlorophyll")
        except (FetchError, RuntimeError, pd.errors.ParserError, ValueError) as exc:
            print(f"WARNING: chlorophyll grid for {center} was not used. {exc}")
            grids[center] = None
            how = "cache" if how == "cache" else "live_partial"

    pieces = []
    for survey_date, group in surveys.groupby(surveys["survey_date"].map(lambda value: date.fromisoformat(str(value)[:10]))):
        center = chosen[survey_date]
        grid = grids.get(center)
        if grid is None:
            matched = _match_table(group, np.array([]), np.array([]), np.empty((0, 0)), "chl", 1)
        else:
            lats, lons, values = grid
            matched = _match_table(group, lats, lons, values, "chl", CHL_MAX_RADIUS_CELLS)
        for row in matched:
            row["chl_composite_center"] = center.isoformat()
        pieces.extend(matched)
    out = pd.DataFrame(pieces).rename(columns={"chl_value": "chl_a_mg_m3"})
    out["chl_dataset"] = CHL_DATASET
    out["chl_fetch"] = how
    return out, how


def _blank_chl(surveys: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for site_id in surveys["site_id"]:
        rows.append(
            {
                "site_id": site_id,
                "chl_a_mg_m3": np.nan,
                "chl_grid_lat": np.nan,
                "chl_grid_lon": np.nan,
                "chl_cell_km": np.nan,
                "chl_cell_radius": np.nan,
                "chl_cell_rule": "missing",
                "chl_composite_center": "",
                "chl_dataset": CHL_DATASET,
            }
        )
    return pd.DataFrame(rows)

