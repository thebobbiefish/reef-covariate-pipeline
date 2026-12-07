"""People near a site from the 2020 Census redistricting file for Hawaii.

Each tract contributes its whole population when the official internal point
falls inside 20 km. That is a point rule, not an area-weighted buffer. The
file layout is checked against the published Hawaii 2020 total before use.
"""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pandas as pd

from pipeline.cacheio import fetch_bytes
from pipeline.geo import haversine_km
from pipeline.sources import CENSUS_PL_ZIP, HAWAII_2020_POP, POP_RADIUS_KM

POP_METHOD = "census2020_pl94_tract_internal_point_within_20km"


def parse_tract_header(text: str) -> pd.DataFrame:
    """Census tracts (summary level 140) from the PL 94-171 geographic header."""
    rows = []
    for line in text.splitlines():
        parts = line.split("|")
        if len(parts) < 94 or parts[2] != "140":
            continue
        pop_text = parts[90].strip()
        lat_text = parts[92].strip().lstrip("+")
        lon_text = parts[93].strip()
        if not lat_text or not lon_text:
            continue
        rows.append(
            {
                "geoid": parts[9],
                "pop": int(pop_text) if pop_text else 0,
                "latitude": float(lat_text),
                "longitude": float(lon_text),
            }
        )
    return pd.DataFrame(rows)


def require_hawaii_total(tracts: pd.DataFrame) -> None:
    total = int(tracts["pop"].sum())
    if total != HAWAII_2020_POP:
        raise RuntimeError(
            f"Tract populations sum to {total}, not the published Hawaii 2020 total "
            f"of {HAWAII_2020_POP}. The redistricting file layout may have changed, "
            "so the population column was not used."
        )


def people_near(tracts: pd.DataFrame, lat: float, lon: float, radius_km: float = POP_RADIUS_KM):
    distance = np.asarray(
        haversine_km(lat, lon, tracts["latitude"].to_numpy(), tracts["longitude"].to_numpy()),
        dtype=float,
    )
    near = distance <= radius_km
    total = float(tracts.loc[near, "pop"].sum()) if near.any() else 0.0
    nearest = float(distance.min()) if len(distance) else float("nan")
    return total, int(near.sum()), nearest


def _empty(surveys: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "site_id": surveys["site_id"].tolist(),
            "pop_20km": np.nan,
            "pop_20km_n_tracts": np.nan,
            "pop_nearest_tract_km": np.nan,
            "pop_method": POP_METHOD,
        }
    )


def attach_population(surveys: pd.DataFrame, cache_dir) -> tuple[pd.DataFrame, str]:
    from pathlib import Path

    cache_dir = Path(cache_dir)
    csv_path = cache_dir / "hi2020_tract_internal_points.csv"
    zip_path = cache_dir / "hi2020.pl.zip"
    tracts = None
    how = "live"
    print("Census 2020 PL 94-171 Hawaii tract population")
    try:
        payload, how = fetch_bytes(CENSUS_PL_ZIP, zip_path, timeout=180)
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            name = next(item for item in archive.namelist() if item.endswith("geo2020.pl"))
            text = archive.read(name).decode("latin1")
        tracts = parse_tract_header(text)
        if tracts.empty:
            raise RuntimeError("the geographic header had no census tracts")
        require_hawaii_total(tracts)
        tracts.to_csv(csv_path, index=False, lineterminator="\r\n")
        zip_path.unlink(missing_ok=True)
    except Exception as exc:
        print(
            f"WARNING: the Census redistricting file was not read ({exc}). "
            "Using cached tract table if present."
        )
        if csv_path.exists() and csv_path.stat().st_size > 20:
            print(f"Using cached sample: {csv_path}")
            tracts = pd.read_csv(csv_path, dtype={"geoid": str})
            how = "cache"
        else:
            print("WARNING: no cached census tract table. Population columns are empty.")
            return _empty(surveys), f"unavailable: {exc}"

    rows = []
    for record in surveys.itertuples(index=False):
        total, count, nearest = people_near(tracts, float(record.latitude), float(record.longitude), POP_RADIUS_KM)
        rows.append(
            {
                "site_id": record.site_id,
                "pop_20km": total,
                "pop_20km_n_tracts": count,
                "pop_nearest_tract_km": nearest,
                "pop_method": POP_METHOD,
            }
        )
    return pd.DataFrame(rows), how
