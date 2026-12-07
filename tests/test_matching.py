"""Tests for the matching rules. They do not call the network."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.cacheio import FetchError, fetch_bytes
from pipeline.geo import distance_to_box_km, haversine_km
from pipeline.gridmatch import match_nearest_valid_cell
from pipeline.ndbc import means_on_local_day, parse_station_table, parse_stdmet
from pipeline.population import parse_tract_header, people_near
from pipeline.satellites import _nearest_composite
from pipeline.sources import DATA_NOTE
from pipeline.synthetic_surveys import SURVEY_DATES, build_surveys
from pipeline.tides import tide_on_date


class GeoTests(unittest.TestCase):
    def test_one_degree_of_latitude(self):
        distance = float(haversine_km(20.0, -157.0, 21.0, -157.0))
        self.assertAlmostEqual(distance, 111.2, delta=0.3)

    def test_inside_a_box_is_zero(self):
        self.assertEqual(distance_to_box_km(21.4, -157.9, 21.2, 21.7, -158.3, -157.6), 0.0)


class GridTests(unittest.TestCase):
    def setUp(self):
        self.lats = np.array([20.0, 20.25, 20.5])
        self.lons = np.array([-157.0, -156.75, -156.5])
        self.grid = np.array(
            [
                [1.0, 2.0, 3.0],
                [4.0, np.nan, 6.0],
                [7.0, 8.0, 9.0],
            ],
            dtype=float,
        )

    def test_containing_cell_wins_when_it_has_data(self):
        grid = self.grid.copy()
        grid[1, 1] = 5.5
        matched = match_nearest_valid_cell(self.lats, self.lons, grid, 20.25, -156.75)
        self.assertEqual(matched.rule, "containing_cell")
        self.assertEqual(matched.radius_cells, 0)
        self.assertEqual(matched.value, 5.5)

    def test_masked_center_uses_the_first_ring(self):
        matched = match_nearest_valid_cell(self.lats, self.lons, self.grid, 20.25, -156.75)
        self.assertEqual(matched.rule, "nearest_or_3x3")
        self.assertEqual(matched.radius_cells, 1)
        self.assertTrue(np.isfinite(matched.value))
        self.assertGreater(matched.distance_km, 0)

    def test_farther_ring_is_labeled(self):
        lats = np.arange(8) * 0.1
        lons = np.array([0.0])
        grid = np.full((8, 1), np.nan)
        grid[6, 0] = 1.25
        matched = match_nearest_valid_cell(lats, lons, grid, 0.0, 0.0, max_radius=11)
        self.assertEqual(matched.radius_cells, 6)
        self.assertEqual(matched.rule, "expanded_to_11_cells")
        self.assertEqual(matched.value, 1.25)

    def test_all_masked_is_missing(self):
        grid = np.full_like(self.grid, np.nan)
        self.assertIsNone(match_nearest_valid_cell(self.lats, self.lons, grid, 20.25, -156.75, max_radius=2))


class SyntheticTests(unittest.TestCase):
    def test_rows_are_fake_and_offshore(self):
        frame = build_surveys()
        self.assertEqual(len(frame), 8)
        self.assertTrue((frame["data_note"] == DATA_NOTE).all())
        self.assertEqual(frame["site_id"].nunique(), 8)
        self.assertTrue(frame["site_id"].str.startswith("SYNTH-").all())
        self.assertGreaterEqual(frame["km_from_island_box"].min(), 10)
        self.assertLessEqual(frame["km_from_island_box"].max(), 100)
        self.assertGreaterEqual(int((frame["km_from_island_box"] <= 30).sum()), 4)
        self.assertGreaterEqual(int((frame["km_from_island_box"] >= 40).sum()), 4)
        self.assertTrue(set(frame["survey_date"]) <= {item.isoformat() for item in SURVEY_DATES})
        self.assertTrue((frame["latitude"].between(18, 23)).all())
        self.assertTrue((frame["longitude"].between(-161, -154)).all())
        expected = {
            "SYNTH-01": (22.65, -160.10, "Kauai"),
            "SYNTH-02": (21.75, -159.55, "Kauai"),
            "SYNTH-03": (21.65, -156.40, "Molokai"),
            "SYNTH-04": (21.15, -157.95, "Oahu"),
            "SYNTH-05": (21.15, -156.60, "Molokai"),
            "SYNTH-06": (20.80, -155.80, "Maui"),
            "SYNTH-07": (20.30, -157.35, "Lanai"),
            "SYNTH-08": (18.75, -156.60, "Hawaii"),
        }
        for row in frame.itertuples(index=False):
            lat, lon, island = expected[row.site_id]
            self.assertAlmostEqual(row.latitude, lat, places=2)
            self.assertAlmostEqual(row.longitude, lon, places=2)
            self.assertEqual(row.nearest_island_box, island)


class TideTests(unittest.TestCase):
    def test_hourly_prediction_at_10am(self):
        hourly = pd.DataFrame(
            {
                "t": pd.to_datetime(
                    ["2016-08-15 19:00", "2016-08-15 20:00", "2016-08-15 21:00"], utc=True
                ),
                "v": [0.35, 0.40, 0.50],
            }
        )
        hilo = pd.DataFrame(
            {
                "t": pd.to_datetime(["2016-08-15 12:00", "2016-08-15 18:00", "2016-08-16 02:00"], utc=True),
                "v": [0.10, 0.90, 0.20],
                "type": ["L", "H", "L"],
            }
        )
        out = tide_on_date(hourly, hilo, date(2016, 8, 15), -10)
        self.assertAlmostEqual(out["tide_height_10am_local_m"], 0.40)
        self.assertEqual(out["tide_stage_10am_local"], "rising")
        self.assertEqual(out["tide_height_source"], "CO-OPS hourly prediction")
        self.assertAlmostEqual(out["tide_range_m"], 0.80)

    def test_interpolation_when_hourly_is_missing(self):
        hilo = pd.DataFrame(
            {
                "t": pd.to_datetime(["2016-08-15 18:00", "2016-08-16 00:00"], utc=True),
                "v": [0.2, 0.8],
                "type": ["L", "H"],
            }
        )
        out = tide_on_date(pd.DataFrame(columns=["t", "v"]), hilo, date(2016, 8, 15), -10)
        self.assertAlmostEqual(out["tide_height_10am_local_m"], 0.4)
        self.assertEqual(out["tide_stage_10am_local"], "rising")
        self.assertEqual(out["tide_height_source"], "interpolated between predicted high and low")


class NdbcTests(unittest.TestCase):
    SAMPLE = """\
#YY  MM DD hh mm WDIR WSPD GST  WVHT   DPD   APD MWD   PRES  ATMP  WTMP  DEWP  VIS  TIDE
#yr  mo dy hr mn degT m/s  m/s     m   sec   sec degT   hPa  degC  degC  degC   mi    ft
2016 08 15 18 50  84  6.5  7.4  2.24 16.00  7.33 354 1015.1  25.4  26.0 999.0 99.0 99.00
2016 08 15 19 50  86 99.0 99.0 99.00 99.00 99.00 999 1014.6  25.5  26.0 999.0 99.0 99.00
2016 08 15 20 50  80  5.0  6.0  2.00 12.00  7.00  10 1014.0  25.0  26.0 999.0 99.0 99.00
"""

    def test_missing_codes_are_dropped_from_the_local_day_mean(self):
        obs = parse_stdmet(self.SAMPLE)
        stats = means_on_local_day(obs, date(2016, 8, 15), -10)
        self.assertAlmostEqual(stats["wind_ms"], 5.75)
        self.assertAlmostEqual(stats["swh_m"], 2.12)
        self.assertEqual(stats["n_wind"], 2)
        self.assertEqual(stats["n_swh"], 2)

    def test_station_table_location(self):
        line = "51002|N|buoy|||SOUTHWEST HAWAII||17.070 N 157.755 W (17 N 157 W)|H|"
        # The parser expects LOCATION in field 7 (index 6). Rebuild a realistic row.
        line = "51002|N|buoy|hull|SOUTHWEST HAWAII|payload|17.070 N 157.755 W (ignored)|H|"
        frame = parse_station_table(line, {"51002"})
        self.assertEqual(frame.iloc[0]["buoy_id"], "51002")
        self.assertAlmostEqual(frame.iloc[0]["latitude"], 17.070)
        self.assertAlmostEqual(frame.iloc[0]["longitude"], -157.755)


class PopulationTests(unittest.TestCase):
    def test_people_inside_20_km(self):
        tracts = pd.DataFrame(
            {
                "geoid": ["a", "b", "c"],
                "pop": [10, 25, 7],
                "latitude": [21.0, 21.05, 22.0],
                "longitude": [-157.0, -157.0, -157.0],
            }
        )
        total, count, nearest = people_near(tracts, 21.0, -157.0, 20)
        self.assertEqual(total, 35)
        self.assertEqual(count, 2)
        self.assertEqual(nearest, 0.0)

    def test_tract_header_fields(self):
        parts = [""] * 97
        parts[2] = "140"
        parts[9] = "15001020100"
        parts[90] = "5433"
        parts[92] = "+19.8228341"
        parts[93] = "-155.1849688"
        other = [""] * 97
        other[2] = "750"
        other[9] = "block"
        other[90] = "9"
        other[92] = "+21"
        other[93] = "-157"
        frame = parse_tract_header("|".join(parts) + "\n" + "|".join(other) + "\n")
        self.assertEqual(len(frame), 1)
        self.assertEqual(int(frame.iloc[0]["pop"]), 5433)
        self.assertAlmostEqual(frame.iloc[0]["latitude"], 19.8228341)
        self.assertAlmostEqual(frame.iloc[0]["longitude"], -155.1849688)


class CompositeTests(unittest.TestCase):
    def test_nearest_8_day_center_breaks_ties_toward_the_earlier_center(self):
        centers = [date(2016, 8, 8), date(2016, 8, 16), date(2016, 8, 24)]
        self.assertEqual(_nearest_composite(date(2016, 8, 14), centers), date(2016, 8, 16))
        self.assertEqual(_nearest_composite(date(2016, 8, 12), centers), date(2016, 8, 8))


class CacheTests(unittest.TestCase):
    def test_failed_download_uses_the_cached_sample(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.bin"
            path.write_bytes(b"cached-sample-of-sufficient-size")

            def boom(url):
                raise TimeoutError("network down")

            payload, how = fetch_bytes("http://example.invalid/data", path, loader=boom)
            self.assertEqual(how, "cache")
            self.assertTrue(payload.startswith(b"cached-sample"))

    def test_failed_download_without_a_cache_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missing.bin"

            def boom(url):
                raise TimeoutError("network down")

            with self.assertRaises(FetchError):
                fetch_bytes("http://example.invalid/data", path, loader=boom)

    def test_offline_mode_does_not_call_the_network(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.bin"
            path.write_bytes(b"cached-sample-of-sufficient-size")
            os.environ["COVARIATE_OFFLINE"] = "1"
            try:
                payload, how = fetch_bytes(
                    "http://example.invalid/data",
                    path,
                    loader=lambda url: (_ for _ in ()).throw(AssertionError("network was called")),
                )
            finally:
                os.environ.pop("COVARIATE_OFFLINE", None)
            self.assertEqual(how, "cache")
            self.assertTrue(payload.startswith(b"cached-sample"))


if __name__ == "__main__":
    unittest.main()
