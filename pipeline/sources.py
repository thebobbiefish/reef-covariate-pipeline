"""Public endpoints used by the demo.

Dataset IDs are ones recorded in the covariate notes or confirmed by a
successful request to the service.
"""

from __future__ import annotations

USER_AGENT = "BobbieSuarez-CovariateDemo/1.0 (educational; synthetic sites)"

DATA_NOTE = "FAKE_EXAMPLE_NOT_A_SURVEY_SITE"

# Daily OISST v2.1, 0.25 degree, longitude -180 to 180.
# https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180.html
OISST_DATASET = "ncdcOisst21Agg_LonPM180"
OISST_CSV = (
    "https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180.csv"
)

# MODIS-Aqua chlorophyll-a, 8-day, ~4 km, longitude 0 to 360.
# DOI 10.5067/AQUA/MODIS/L3M/CHL/2018
# https://coastwatch.pfeg.noaa.gov/erddap/griddap/erdMH1chla8day_Lon0360.html
CHL_DATASET = "erdMH1chla8day_Lon0360"
CHL_CSV = (
    "https://coastwatch.pfeg.noaa.gov/erddap/griddap/erdMH1chla8day_Lon0360.csv"
)

# CO-OPS tide predictions. Station IDs are public harmonic stations.
COOPS_URL = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
COOPS_STATION_URL = (
    "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations/{station}.json"
)
TIDE_STATION_IDS = (
    "1617760",  # Hilo
    "1617433",  # Kawaihae
    "1615680",  # Kahului
    "1613198",  # Kaunakakai
    "1612340",  # Honolulu
    "1611400",  # Nawiliwili
)

# NDBC historical standard meteorological files, one gzip per station-year.
NDBC_STATION_TABLE = "https://www.ndbc.noaa.gov/data/stations/station_table.txt"
NDBC_HISTORY = "https://www.ndbc.noaa.gov/data/historical/stdmet/{station}h{year}.txt.gz"
NDBC_BUOYS = ("51001", "51002", "51003", "51004", "51201", "51202")

# 2020 Census PL 94-171 redistricting file for Hawaii. The geographic header
# carries tract population and the internal point.
CENSUS_PL_ZIP = (
    "https://www2.census.gov/programs-surveys/decennial/2020/data/"
    "01-Redistricting_File--PL_94-171/Hawaii/hi2020.pl.zip"
)
HAWAII_2020_POP = 1_455_271

# Assumed clock time. Public survey tables used in this work have a date and
# no dive time. Hawaii Standard Time does not observe daylight saving.
ASSUMED_LOCAL_HOUR = 10
HAWAII_TZ_HOURS = -10

POP_RADIUS_KM = 20.0
NDBC_MAX_KM = 800.0
NDBC_FAR_KM = 200.0
CHL_MAX_RADIUS_CELLS = 11
SST_PAD_DEG = 0.50
CHL_PAD_DEG = 0.55
