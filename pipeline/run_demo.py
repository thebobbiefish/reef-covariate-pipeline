"""Run the synthetic-site covariate demo.

Writes data/synthetic_surveys.csv, output/matched_covariates_demo.csv,
output/covariate_diagnostic.png, and output/run_status.txt.
Live public downloads are cached under data/cache. If a download fails, the
cached sample is used and a warning is printed.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from pipeline.ndbc import attach_wind_waves
from pipeline.plot_diagnostic import plot_diagnostic
from pipeline.population import attach_population
from pipeline.satellites import attach_chlorophyll, attach_sst
from pipeline.sources import DATA_NOTE
from pipeline.synthetic_surveys import build_surveys
from pipeline.tides import attach_tides

ROOT = Path(__file__).resolve().parents[1]

COLUMNS = [
    "data_note",
    "site_id",
    "survey_date",
    "latitude",
    "longitude",
    "nearest_island_box",
    "km_from_island_box",
    "sst_c",
    "sst_grid_lat",
    "sst_grid_lon",
    "sst_cell_km",
    "sst_cell_radius",
    "sst_cell_rule",
    "sst_dataset",
    "sst_fetch",
    "chl_a_mg_m3",
    "chl_grid_lat",
    "chl_grid_lon",
    "chl_cell_km",
    "chl_cell_radius",
    "chl_cell_rule",
    "chl_composite_center",
    "chl_dataset",
    "chl_fetch",
    "tide_station_id",
    "tide_station_name",
    "tide_station_km",
    "tz_offset_hours",
    "tide_height_10am_local_m",
    "tide_stage_10am_local",
    "tide_min_m",
    "tide_max_m",
    "tide_range_m",
    "tide_height_source",
    "tide_time_note",
    "tide_datum",
    "tide_fetch",
    "wind_ms",
    "wind_buoy_id",
    "wind_buoy_km",
    "wind_note",
    "swh_m",
    "swh_buoy_id",
    "swh_buoy_km",
    "swh_note",
    "ndbc_fetch",
    "pop_20km",
    "pop_20km_n_tracts",
    "pop_nearest_tract_km",
    "pop_method",
    "pop_fetch",
]

ROUND_1 = (
    "km_from_island_box",
    "sst_cell_km",
    "chl_cell_km",
    "tide_station_km",
    "wind_buoy_km",
    "swh_buoy_km",
    "pop_nearest_tract_km",
)
ROUND_2 = ("sst_c", "wind_ms", "swh_m")
ROUND_3 = ("tide_height_10am_local_m", "tide_min_m", "tide_max_m", "tide_range_m", "sst_grid_lat", "sst_grid_lon", "chl_grid_lat", "chl_grid_lon")
ROUND_5 = ("chl_a_mg_m3",)
INT_COLUMNS = ("sst_cell_radius", "chl_cell_radius", "tz_offset_hours", "pop_20km", "pop_20km_n_tracts")


def _finish(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    if not (out["data_note"] == DATA_NOTE).all():
        raise RuntimeError("Refusing to write a table that is not marked as synthetic.")
    for column in ROUND_1:
        out[column] = pd.to_numeric(out[column], errors="coerce").round(1)
    for column in ROUND_2:
        out[column] = pd.to_numeric(out[column], errors="coerce").round(2)
    for column in ROUND_3:
        out[column] = pd.to_numeric(out[column], errors="coerce").round(3)
    for column in ROUND_5:
        out[column] = pd.to_numeric(out[column], errors="coerce").round(5)
    for column in INT_COLUMNS:
        out[column] = pd.to_numeric(out[column], errors="coerce").round(0).astype("Int64")
    out["survey_date"] = out["survey_date"].astype(str).str.slice(0, 10)
    out["latitude"] = pd.to_numeric(out["latitude"]).round(2)
    out["longitude"] = pd.to_numeric(out["longitude"]).round(2)
    missing = [column for column in COLUMNS if column not in out.columns]
    if missing:
        raise RuntimeError(f"Matched table is missing columns: {missing}")
    return out[COLUMNS].sort_values("site_id").reset_index(drop=True)


def _status_line(name: str, how: str, frame: pd.DataFrame, column: str) -> str:
    values = pd.to_numeric(frame[column], errors="coerce") if column in frame.columns else pd.Series(dtype=float)
    filled = int(values.notna().sum()) if len(values) else 0
    return f"{name}: fetch={how}; values={filled} of {len(frame)}"


def main() -> None:
    cache_dir = ROOT / "data" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    output_dir = ROOT / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    surveys = build_surveys()
    survey_path = ROOT / "data" / "synthetic_surveys.csv"
    surveys.to_csv(survey_path, index=False, lineterminator="\r\n")
    print(f"Wrote {len(surveys)} synthetic surveys to {survey_path.name}.")
    print("These site IDs and coordinates are made up. They are not survey sites.")

    sst, sst_how = attach_sst(surveys, cache_dir)
    chl, chl_how = attach_chlorophyll(surveys, cache_dir)
    tide, tide_how = attach_tides(surveys, cache_dir)
    waves, wave_how = attach_wind_waves(surveys, cache_dir)
    pop, pop_how = attach_population(surveys, cache_dir)

    merged = surveys.merge(sst, on="site_id", validate="one_to_one")
    merged = merged.merge(chl, on="site_id", validate="one_to_one")
    merged = merged.merge(tide, on="site_id", validate="one_to_one")
    merged = merged.merge(waves, on="site_id", validate="one_to_one")
    merged = merged.merge(pop, on="site_id", validate="one_to_one")
    merged["sst_fetch"] = sst_how
    merged["chl_fetch"] = chl_how
    merged["tide_fetch"] = tide_how
    merged["ndbc_fetch"] = wave_how
    merged["pop_fetch"] = pop_how

    finished = _finish(merged)
    table_path = output_dir / "matched_covariates_demo.csv"
    finished.to_csv(table_path, index=False, lineterminator="\r\n")
    figure_path = output_dir / "covariate_diagnostic.png"
    plot_diagnostic(finished, figure_path)

    lines = [
        "Synthetic covariate demo",
        "Site IDs, dates, and coordinates are made up.",
        f"rows: {len(finished)}",
        _status_line("sst", sst_how, finished, "sst_c"),
        _status_line("chlorophyll", chl_how, finished, "chl_a_mg_m3"),
        _status_line("tide_height_10am", tide_how, finished, "tide_height_10am_local_m"),
        _status_line("wind", wave_how, finished, "wind_ms"),
        _status_line("significant_wave_height", wave_how, finished, "swh_m"),
        _status_line("pop_20km", pop_how, finished, "pop_20km"),
    ]
    status_path = output_dir / "run_status.txt"
    status_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"Wrote {table_path}")
    print(f"Wrote {figure_path}")
    shown = finished[
        [
            "site_id",
            "survey_date",
            "sst_c",
            "sst_cell_rule",
            "chl_a_mg_m3",
            "chl_cell_rule",
            "tide_station_id",
            "tide_height_10am_local_m",
            "tide_stage_10am_local",
            "wind_ms",
            "swh_m",
            "pop_20km",
        ]
    ]
    print(shown.to_string(index=False))
    if (finished["sst_c"].isna().all()) or (finished["tide_height_10am_local_m"].isna().all()):
        raise SystemExit("SST or tide is missing for every synthetic site. See the warnings above.")


if __name__ == "__main__":
    main()
