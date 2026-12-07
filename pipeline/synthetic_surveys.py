"""Build a small synthetic survey table in open water around Hawaii.

Site IDs, dates, and coordinates are made up. They are a 0.05 degree lattice
kept at least 10 km outside coarse island boxes, so the points sit offshore.
They are not survey sites.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from pipeline.geo import distance_to_box_km
from pipeline.sources import DATA_NOTE

# Coarse public extents of the main islands. A point inside a box can be on
# land, so the generator keeps example points at least 10 km outside every box.
ISLAND_BOXES = (
    ("Hawaii", 18.90, 20.28, -156.10, -154.80),
    ("Maui", 20.57, 21.04, -156.71, -155.97),
    ("Kahoolawe", 20.49, 20.61, -156.71, -156.53),
    ("Lanai", 20.72, 20.94, -157.07, -156.81),
    ("Molokai", 21.05, 21.24, -157.33, -156.70),
    ("Oahu", 21.24, 21.72, -158.30, -157.64),
    ("Kauai", 21.86, 22.24, -159.80, -159.29),
    ("Niihau", 21.78, 21.98, -160.25, -160.04),
)

SURVEY_DATES = (
    date(2016, 8, 14),
    date(2016, 8, 15),
    date(2016, 8, 16),
    date(2016, 8, 17),
)

# Near points sit just off one side of an island box. Far points sit ~55 km out.
NEAR_PLAN = (
    ("Oahu", "south", 12.0),
    ("Kauai", "south", 12.0),
    ("Molokai", "east", 12.0),
    ("Maui", "east", 18.0),
)
FAR_ISLANDS = ("Molokai", "Lanai", "Hawaii", "Kauai")


def _box(name: str):
    for box in ISLAND_BOXES:
        if box[0] == name:
            return box
    raise KeyError(name)


def _on_side(point: dict, island: str, side: str) -> bool:
    _name, lat0, lat1, lon0, lon1 = _box(island)
    if side == "south":
        return point["latitude"] < lat0 and lon0 <= point["longitude"] <= lon1
    if side == "east":
        return point["longitude"] > lon1 and lat0 <= point["latitude"] <= lat1
    raise ValueError(side)


def _lattice() -> list[dict]:
    points = []
    for lat_hundredth in range(1870, 2275, 5):
        lat = round(lat_hundredth / 100.0, 2)
        for lon_hundredth in range(-16050, -15445, 5):
            lon = round(lon_hundredth / 100.0, 2)
            distances = []
            for name, lat0, lat1, lon0, lon1 in ISLAND_BOXES:
                distances.append((distance_to_box_km(lat, lon, lat0, lat1, lon0, lon1), name))
            distance_km, island = min(distances, key=lambda item: (item[0], item[1]))
            if distance_km < 10.0 or distance_km > 100.0:
                continue
            points.append(
                {
                    "latitude": lat,
                    "longitude": lon,
                    "nearest_island_box": island,
                    "km_from_island_box": round(distance_km, 1),
                }
            )
    return points


def _pick(points: list[dict], island: str, low: float, high: float, target: float) -> dict:
    pool = [
        point
        for point in points
        if point["nearest_island_box"] == island and low <= point["km_from_island_box"] <= high
    ]
    if not pool:
        raise RuntimeError(f"No synthetic point for {island} between {low} and {high} km offshore.")
    return min(pool, key=lambda point: (abs(point["km_from_island_box"] - target), point["latitude"], point["longitude"]))


def _pick_side(points: list[dict], island: str, side: str, target_km: float) -> dict:
    """Point off the middle of one side of the island box, near target_km offshore."""
    _name, lat0, lat1, lon0, lon1 = _box(island)
    mid_lat = (lat0 + lat1) / 2.0
    mid_lon = (lon0 + lon1) / 2.0
    pool = [
        point
        for point in points
        if point["nearest_island_box"] == island
        and _on_side(point, island, side)
        and 10.0 <= point["km_from_island_box"] <= 25.0
    ]
    if not pool:
        raise RuntimeError(f"No synthetic point {side} of {island} between 10 and 25 km offshore.")

    def sort_key(point: dict):
        if side == "south":
            off_middle = abs(point["longitude"] - mid_lon)
        else:
            off_middle = abs(point["latitude"] - mid_lat)
        return (off_middle, abs(point["km_from_island_box"] - target_km), point["latitude"], point["longitude"])

    return min(pool, key=sort_key)


def build_surveys() -> pd.DataFrame:
    """Eight synthetic rows. Four sit nearer the islands, four sit farther out."""
    points = _lattice()
    chosen = [_pick_side(points, island, side, target) for island, side, target in NEAR_PLAN]
    chosen += [_pick(points, name, 40.0, 100.0, 55.0) for name in FAR_ISLANDS]
    # A point belongs to one island and one distance band, so the eight are distinct.
    keys = {(point["latitude"], point["longitude"]) for point in chosen}
    if len(keys) != len(chosen):
        raise RuntimeError("Synthetic generator picked the same coordinate twice.")

    chosen = sorted(chosen, key=lambda point: (-point["latitude"], point["longitude"]))
    rows = []
    for index, point in enumerate(chosen, start=1):
        rows.append(
            {
                "data_note": DATA_NOTE,
                "site_id": f"SYNTH-{index:02d}",
                "survey_date": SURVEY_DATES[(index - 1) % len(SURVEY_DATES)].isoformat(),
                "latitude": point["latitude"],
                "longitude": point["longitude"],
                "nearest_island_box": point["nearest_island_box"],
                "km_from_island_box": point["km_from_island_box"],
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    table = build_surveys()
    print(table.to_string(index=False))
    print("These coordinates are synthetic. They are not survey sites.")


if __name__ == "__main__":
    main()
