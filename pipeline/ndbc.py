"""Wind speed and significant wave height from NDBC historical buoy files.

The match is the nearest buoy that actually recorded that variable on the
local survey day. Missing NDBC codes (99 and above) are dropped before the
daily mean. A buoy farther than 200 km is still reported, with a note, because
a reanalysis field is the better local value at that distance and this demo
does not download one.
"""

from __future__ import annotations

import gzip
import re
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from pipeline.cacheio import FetchError, fetch_bytes
from pipeline.geo import haversine_km
from pipeline.sources import (
    HAWAII_TZ_HOURS,
    NDBC_BUOYS,
    NDBC_FAR_KM,
    NDBC_HISTORY,
    NDBC_MAX_KM,
    NDBC_STATION_TABLE,
)

_LOCATION = re.compile(r"([0-9.]+)\s*([NS])\s+([0-9.]+)\s*([EW])")


def parse_station_table(text: str, wanted: set[str]) -> pd.DataFrame:
    rows = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) < 7 or parts[0] not in wanted:
            continue
        found = _LOCATION.search(parts[6])
        if not found:
            continue
        lat = float(found.group(1)) * (1.0 if found.group(2) == "N" else -1.0)
        lon = float(found.group(3)) * (1.0 if found.group(4) == "E" else -1.0)
        rows.append(
            {
                "buoy_id": parts[0],
                "buoy_name": parts[4],
                "latitude": lat,
                "longitude": lon,
            }
        )
    return pd.DataFrame(rows)


def parse_stdmet(text: str) -> pd.DataFrame:
    """Historical standard-met text. Wind and wave use 99 / 99.00 as missing."""
    header = None
    rows = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if header is None and "WSPD" in stripped and "WVHT" in stripped:
                header = stripped.lstrip("#").split()
            continue
        if header is None:
            continue
        parts = stripped.split()
        if len(parts) < len(header):
            continue
        rows.append(parts[: len(header)])
    if header is None or not rows:
        raise RuntimeError("NDBC file had no standard-met rows")
    frame = pd.DataFrame(rows, columns=header)
    year = pd.to_numeric(frame["YY"], errors="coerce")
    year = np.where(year < 100, year + 2000, year)
    frame["time"] = pd.to_datetime(
        {
            "year": year,
            "month": pd.to_numeric(frame["MM"], errors="coerce"),
            "day": pd.to_numeric(frame["DD"], errors="coerce"),
            "hour": pd.to_numeric(frame["hh"], errors="coerce"),
            "minute": pd.to_numeric(frame["mm"], errors="coerce"),
        },
        utc=True,
        errors="coerce",
    )
    frame["wind_ms"] = pd.to_numeric(frame["WSPD"], errors="coerce")
    frame["swh_m"] = pd.to_numeric(frame["WVHT"], errors="coerce")
    frame.loc[frame["wind_ms"] >= 99, "wind_ms"] = np.nan
    frame.loc[frame["swh_m"] >= 99, "swh_m"] = np.nan
    return frame.dropna(subset=["time"]).sort_values("time")


def local_day_bounds(survey_date: date, tz_hours: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    start = pd.Timestamp(
        datetime(
            survey_date.year,
            survey_date.month,
            survey_date.day,
            tzinfo=timezone(timedelta(hours=tz_hours)),
        )
    )
    return start.tz_convert("UTC"), (start + pd.Timedelta(days=1)).tz_convert("UTC")


def means_on_local_day(obs: pd.DataFrame, survey_date: date, tz_hours: int) -> dict:
    start, end = local_day_bounds(survey_date, tz_hours)
    day = obs[(obs["time"] >= start) & (obs["time"] < end)]
    wind = day["wind_ms"].dropna()
    wave = day["swh_m"].dropna()
    return {
        "wind_ms": float(wind.mean()) if len(wind) else float("nan"),
        "swh_m": float(wave.mean()) if len(wave) else float("nan"),
        "n_wind": int(len(wind)),
        "n_swh": int(len(wave)),
    }


def _gunzip_text(payload: bytes) -> str:
    if payload[:2] == b"\x1f\x8b":
        payload = gzip.decompress(payload)
    return payload.decode("latin1", "replace")


def _load_locations(cache_dir) -> tuple[pd.DataFrame, str]:
    csv_path = cache_dir / "ndbc_buoy_locations.csv"
    raw_path = cache_dir / "station_table.txt"
    try:
        payload, how = fetch_bytes(NDBC_STATION_TABLE, raw_path, timeout=90)
        locations = parse_station_table(payload.decode("latin1", "replace"), set(NDBC_BUOYS))
        if locations.empty:
            raise RuntimeError("none of the demo buoys were listed in the NDBC station table")
        locations.to_csv(csv_path, index=False, lineterminator="\r\n")
        return locations, how
    except (FetchError, RuntimeError, OSError, UnicodeError) as exc:
        print(f"WARNING: NDBC station table was not read ({exc}). Using cached buoy locations if present.")
        if csv_path.exists() and csv_path.stat().st_size > 20:
            print(f"Using cached sample: {csv_path}")
            return pd.read_csv(csv_path, dtype={"buoy_id": str}), "cache"
        raise FetchError(f"No NDBC buoy locations are available. {exc}") from exc


def _empty_waves(surveys: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for site_id in surveys["site_id"]:
        rows.append(
            {
                "site_id": site_id,
                "wind_ms": np.nan,
                "wind_buoy_id": "",
                "wind_buoy_km": np.nan,
                "wind_note": "",
                "swh_m": np.nan,
                "swh_buoy_id": "",
                "swh_buoy_km": np.nan,
                "swh_note": "",
            }
        )
    return pd.DataFrame(rows)


def attach_wind_waves(surveys: pd.DataFrame, cache_dir) -> tuple[pd.DataFrame, str]:
    from pathlib import Path

    cache_dir = Path(cache_dir)
    dates = sorted({date.fromisoformat(str(value)[:10]) for value in surveys["survey_date"]})
    years = sorted({item.year for item in dates})
    daily_path = cache_dir / "ndbc_daily_means.csv"

    try:
        locations, loc_how = _load_locations(cache_dir)
    except FetchError as exc:
        print(f"WARNING: wind and wave columns are empty. {exc}")
        return _empty_waves(surveys), f"unavailable: {exc}"

    how = loc_how
    daily_rows = []
    any_live_file = False
    for buoy in locations.itertuples(index=False):
        for year in years:
            path = cache_dir / f"{buoy.buoy_id}h{year}.txt.gz"
            url = NDBC_HISTORY.format(station=buoy.buoy_id, year=year)
            print(f"NDBC {buoy.buoy_id} {year}")
            try:
                payload, file_how = fetch_bytes(url, path, timeout=120)
                if file_how == "cache":
                    how = "cache"
                else:
                    any_live_file = True
                obs = parse_stdmet(_gunzip_text(payload))
            except (FetchError, RuntimeError, OSError, gzip.BadGzipFile, ValueError) as exc:
                print(f"WARNING: NDBC {buoy.buoy_id} {year} was not used. {exc}")
                how = "cache" if how == "cache" else "live_partial"
                continue
            for survey_date in dates:
                stats = means_on_local_day(obs, survey_date, HAWAII_TZ_HOURS)
                daily_rows.append({"buoy_id": buoy.buoy_id, "survey_date": survey_date.isoformat(), **stats})

    if daily_rows:
        daily = pd.DataFrame(daily_rows)
        daily.to_csv(daily_path, index=False, lineterminator="\r\n")
        if how == "live_partial" and not any_live_file:
            how = "cache"
    elif daily_path.exists():
        print(f"WARNING: buoy files were not read. Using cached sample: {daily_path}")
        daily = pd.read_csv(daily_path, dtype={"buoy_id": str})
        how = "cache"
    else:
        print("WARNING: no NDBC daily means are available. Wind and wave columns are empty.")
        return _empty_waves(surveys), "unavailable: no buoy file and no cached daily means"

    locations = locations.copy()
    locations["buoy_id"] = locations["buoy_id"].astype(str)
    daily["buoy_id"] = daily["buoy_id"].astype(str)
    daily["survey_date"] = daily["survey_date"].astype(str).str.slice(0, 10)

    rows = []
    for record in surveys.itertuples(index=False):
        survey_date = str(record.survey_date)[:10]
        day = daily[daily["survey_date"] == survey_date].merge(locations, on="buoy_id", how="inner")
        row = {"site_id": record.site_id}
        for value_col, id_col, km_col, note_col in (
            ("wind_ms", "wind_buoy_id", "wind_buoy_km", "wind_note"),
            ("swh_m", "swh_buoy_id", "swh_buoy_km", "swh_note"),
        ):
            best = None
            for candidate in day.itertuples(index=False):
                value = getattr(candidate, value_col)
                if not np.isfinite(value):
                    continue
                distance = float(
                    haversine_km(record.latitude, record.longitude, candidate.latitude, candidate.longitude)
                )
                if distance > NDBC_MAX_KM:
                    continue
                if best is None or distance < best[0]:
                    best = (distance, candidate.buoy_id, float(value))
            if best is None:
                row[value_col] = np.nan
                row[id_col] = ""
                row[km_col] = np.nan
                row[note_col] = "no_buoy_within_800km"
            else:
                distance, buoy_id, value = best
                row[value_col] = value
                row[id_col] = buoy_id
                row[km_col] = distance
                row[note_col] = "beyond_200km_in_situ_only" if distance > NDBC_FAR_KM else "buoy_within_200km"
        rows.append(row)
    return pd.DataFrame(rows), how
