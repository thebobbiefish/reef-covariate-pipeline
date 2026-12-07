"""Tide height at an assumed 10:00 local time from NOAA CO-OPS predictions.

Survey tables in this project have a calendar date and no clock time. The
height is the prediction for 10:00 Hawaii Standard Time (UTC-10), and it is
labeled as an assumed time. The daily range uses the predicted highs and lows
on that local date, which does not need a clock time.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from pipeline.cacheio import FetchError, fetch_bytes
from pipeline.geo import haversine_km
from pipeline.sources import (
    ASSUMED_LOCAL_HOUR,
    COOPS_STATION_URL,
    COOPS_URL,
    HAWAII_TZ_HOURS,
    TIDE_STATION_IDS,
)

SLACK_METRES = 0.01


def _local_bounds(survey_date: date, tz_hours: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    start = pd.Timestamp(
        datetime(survey_date.year, survey_date.month, survey_date.day, tzinfo=timezone(timedelta(hours=tz_hours)))
    )
    return start, start + pd.Timedelta(days=1)


def _at_local_hour(survey_date: date, tz_hours: int, hour: int) -> pd.Timestamp:
    local = datetime(
        survey_date.year,
        survey_date.month,
        survey_date.day,
        hour,
        0,
        tzinfo=timezone(timedelta(hours=tz_hours)),
    )
    return pd.Timestamp(local.astimezone(timezone.utc))


def interpolate_between_extremes(hilo: pd.DataFrame, when: pd.Timestamp) -> tuple[float, str]:
    """Linear height between the surrounding predicted high and low."""
    if hilo is None or hilo.empty:
        return float("nan"), ""
    before = hilo[hilo["t"] <= when]
    after = hilo[hilo["t"] > when]
    if before.empty or after.empty:
        return float("nan"), ""
    left = before.iloc[-1]
    right = after.iloc[0]
    span = right["t"] - left["t"]
    if span <= pd.Timedelta(0):
        return float("nan"), ""
    fraction = (when - left["t"]) / span
    height = float(left["v"] + fraction * (right["v"] - left["v"]))
    kind = str(right["type"]) if "type" in hilo.columns else ""
    if kind == "H":
        stage = "rising"
    elif kind == "L":
        stage = "falling"
    else:
        stage = "rising" if right["v"] > left["v"] else "falling"
    return height, stage


def tide_on_date(
    hourly: pd.DataFrame,
    hilo: pd.DataFrame,
    survey_date: date,
    tz_hours: int,
) -> dict:
    """Height and stage at 10:00 local, plus the local-day range."""
    empty = {
        "tide_height_10am_local_m": np.nan,
        "tide_stage_10am_local": "",
        "tide_min_m": np.nan,
        "tide_max_m": np.nan,
        "tide_range_m": np.nan,
        "tide_height_source": "",
    }
    if pd.isna(survey_date):
        return empty
    start, end = _local_bounds(survey_date, tz_hours)
    if hilo is not None and not hilo.empty:
        day = hilo[(hilo["t"] >= start) & (hilo["t"] < end)]
        if not day.empty and day["v"].notna().any():
            empty["tide_min_m"] = float(day["v"].min())
            empty["tide_max_m"] = float(day["v"].max())
            empty["tide_range_m"] = empty["tide_max_m"] - empty["tide_min_m"]

    when = _at_local_hour(survey_date, tz_hours, ASSUMED_LOCAL_HOUR)
    height = float("nan")
    stage = ""
    source = ""
    if hourly is not None and not hourly.empty:
        deltas = (hourly["t"] - when).abs()
        nearest = deltas.idxmin()
        if deltas.loc[nearest] <= pd.Timedelta("90min") and pd.notna(hourly.loc[nearest, "v"]):
            height = float(hourly.loc[nearest, "v"])
            source = "CO-OPS hourly prediction"
            later = hourly[hourly["t"] > when]
            if not later.empty and pd.notna(later.iloc[0]["v"]):
                nxt = float(later.iloc[0]["v"])
                if nxt > height + SLACK_METRES:
                    stage = "rising"
                elif nxt < height - SLACK_METRES:
                    stage = "falling"
                else:
                    stage = "slack"
    if not np.isfinite(height):
        height, stage = interpolate_between_extremes(hilo, when)
        if np.isfinite(height):
            source = "interpolated between predicted high and low"
    empty["tide_height_10am_local_m"] = height
    empty["tide_stage_10am_local"] = stage
    empty["tide_height_source"] = source
    return empty


def _coops_url(station: str, begin: date, end: date, interval: str) -> str:
    query = (
        f"product=predictions&application=ReefCovariateDemo"
        f"&begin_date={begin:%Y%m%d}&end_date={end:%Y%m%d}"
        f"&datum=MLLW&station={station}&time_zone=gmt&units=metric"
        f"&interval={interval}&format=json"
    )
    return COOPS_URL + "?" + query


def parse_predictions(payload: bytes) -> pd.DataFrame:
    raw = json.loads(payload.decode("utf-8"))
    if isinstance(raw, dict) and "error" in raw:
        message = raw["error"]
        if isinstance(message, dict):
            message = message.get("message", message)
        raise RuntimeError(f"CO-OPS error: {message}")
    rows = raw.get("predictions") if isinstance(raw, dict) else None
    if not rows:
        raise RuntimeError("CO-OPS returned no predictions")
    frame = pd.DataFrame(rows)
    frame["t"] = pd.to_datetime(frame["t"], utc=True)
    frame["v"] = pd.to_numeric(frame["v"], errors="coerce")
    if "type" in frame.columns:
        frame["type"] = frame["type"].astype(str)
    return frame.sort_values("t").reset_index(drop=True)


def parse_station(payload: bytes) -> dict:
    raw = json.loads(payload.decode("utf-8"))
    station = raw["stations"][0]
    tz_raw = station.get("timezonecorr", HAWAII_TZ_HOURS)
    try:
        tz_hours = int(tz_raw)
    except (TypeError, ValueError):
        tz_hours = HAWAII_TZ_HOURS
    return {
        "id": str(station["id"]),
        "name": str(station.get("name") or station["id"]),
        "lat": float(station["lat"]),
        "lng": float(station["lng"]),
        "tz_hours": tz_hours,
    }


def _load_json(url: str, path, timeout: int = 90):
    payload, how = fetch_bytes(url, path, timeout=timeout)
    return payload, how


def attach_tides(surveys: pd.DataFrame, cache_dir) -> tuple[pd.DataFrame, str]:
    """Add the nearest CO-OPS station and the 10:00 local prediction."""
    from pathlib import Path

    cache_dir = Path(cache_dir)
    dates = [date.fromisoformat(str(value)[:10]) for value in surveys["survey_date"]]
    begin = min(dates) - timedelta(days=1)
    end = max(dates) + timedelta(days=1)

    stations = []
    fetch_how = "live"
    problems = []
    for station_id in TIDE_STATION_IDS:
        path = cache_dir / f"coops_station_{station_id}.json"
        try:
            payload, how = _load_json(COOPS_STATION_URL.format(station=station_id), path)
            if how == "cache":
                fetch_how = "cache"
            stations.append(parse_station(payload))
        except (FetchError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
            problems.append(f"{station_id}: {exc}")
            print(f"WARNING: tide station metadata for {station_id} was not read. {exc}")

    if not stations:
        detail = "; ".join(problems) or "no station metadata"
        print(f"WARNING: no CO-OPS station metadata. Tide columns are empty. {detail}")
        return _empty_tides(surveys), f"unavailable: {detail}"

    predictions: dict[str, tuple[pd.DataFrame, pd.DataFrame]] = {}

    def load_product(station_id: str, interval: str, label: str) -> pd.DataFrame:
        nonlocal fetch_how
        path = cache_dir / f"coops_{label}_{station_id}_{begin:%Y%m%d}_{end:%Y%m%d}.json"
        try:
            payload, how = _load_json(_coops_url(station_id, begin, end, interval), path)
            if how == "cache":
                fetch_how = "cache"
            return parse_predictions(payload)
        except (FetchError, RuntimeError, json.JSONDecodeError) as exc:
            print(f"WARNING: CO-OPS {label} predictions for {station_id} were not used. {exc}")
            return pd.DataFrame(columns=["t", "v"])

    rows = []
    for record in surveys.itertuples(index=False):
        survey_date = date.fromisoformat(str(record.survey_date)[:10])
        nearest = min(
            stations,
            key=lambda station: float(haversine_km(record.latitude, record.longitude, station["lat"], station["lng"])),
        )
        distance = float(haversine_km(record.latitude, record.longitude, nearest["lat"], nearest["lng"]))
        if nearest["id"] not in predictions:
            predictions[nearest["id"]] = (
                load_product(nearest["id"], "h", "hourly"),
                load_product(nearest["id"], "hilo", "hilo"),
            )
        hourly, hilo = predictions[nearest["id"]]
        tz_hours = nearest["tz_hours"] if nearest["tz_hours"] else HAWAII_TZ_HOURS
        metrics = tide_on_date(hourly, hilo, survey_date, tz_hours)
        rows.append(
            {
                "site_id": record.site_id,
                "tide_station_id": nearest["id"],
                "tide_station_name": nearest["name"],
                "tide_station_km": distance,
                "tz_offset_hours": tz_hours,
                "tide_time_note": "assumed_1000_local_survey_has_date_only",
                "tide_datum": "MLLW",
                **metrics,
            }
        )
    frame = pd.DataFrame(rows)
    if problems and fetch_how == "live":
        fetch_how = "live_partial"
    return frame, fetch_how


def _empty_tides(surveys: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for site_id in surveys["site_id"]:
        rows.append(
            {
                "site_id": site_id,
                "tide_station_id": "",
                "tide_station_name": "",
                "tide_station_km": np.nan,
                "tz_offset_hours": np.nan,
                "tide_time_note": "assumed_1000_local_survey_has_date_only",
                "tide_datum": "MLLW",
                "tide_height_10am_local_m": np.nan,
                "tide_stage_10am_local": "",
                "tide_min_m": np.nan,
                "tide_max_m": np.nan,
                "tide_range_m": np.nan,
                "tide_height_source": "",
            }
        )
    return pd.DataFrame(rows)
