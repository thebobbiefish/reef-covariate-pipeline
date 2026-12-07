"""Haversine distances on a sphere of radius 6371 km."""

from __future__ import annotations

import math

import numpy as np

EARTH_KM = 6371.0088


def haversine_km(lat1, lon1, lat2, lon2):
    """Distance in kilometres. The second point may be an array."""
    lat1 = np.radians(lat1)
    lon1 = np.radians(lon1)
    lat2 = np.radians(np.asarray(lat2, dtype=float))
    lon2 = np.radians(np.asarray(lon2, dtype=float))
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2.0) ** 2
    a = np.clip(a, 0.0, 1.0)
    return EARTH_KM * 2.0 * np.arcsin(np.sqrt(a))


def distance_to_box_km(lat: float, lon: float, lat0: float, lat1: float, lon0: float, lon1: float) -> float:
    """Distance from a point to a lat/lon rectangle. Zero when the point is inside."""
    closest_lat = min(max(lat, lat0), lat1)
    closest_lon = min(max(lon, lon0), lon1)
    return float(haversine_km(lat, lon, closest_lat, closest_lon))


def to_0360(lon: float) -> float:
    return lon + 360.0 if lon < 0 else lon


def to_pm180(lon: float) -> float:
    return lon - 360.0 if lon > 180 else lon


def outward_box(lats, lons, pad: float) -> tuple[float, float, float, float]:
    """Pad a set of points and snap the edges outward to 0.01 degree."""
    lat0 = math.floor((min(lats) - pad) * 100.0) / 100.0
    lat1 = math.ceil((max(lats) + pad) * 100.0) / 100.0
    lon0 = math.floor((min(lons) - pad) * 100.0) / 100.0
    lon1 = math.ceil((max(lons) + pad) * 100.0) / 100.0
    return lat0, lat1, lon0, lon1
