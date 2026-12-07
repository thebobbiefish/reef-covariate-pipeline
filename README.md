# Matching ocean and human covariates to reef surveys

I am a quantitative ecologist. For my master's thesis at the University of Hawaiʻi at Hilo I worked with NOAA Coral Reef Ecosystem Program diver surveys of reef fishes. A survey tells me whether we counted a fish. It does not, by itself, tell me whether the water that morning was rough, cold, green, or next to a city. I want those conditions as their own columns before I fit a model.

Occupancy is the chance a species is present at a site. Detection is the chance we record it when it is present. Swell, wind, and tide sit with detection: they change what a diver can see on that visit. Temperature, chlorophyll, and nearby human population sit with occupancy: they are closer to habitat and to how much fishing a place gets. If I leave them out, a rough day can look like an empty reef, and a town next door can look like a habitat effect.

This repository is a small public demo of that join. The survey rows are synthetic. `pipeline/synthetic_surveys.py` makes up the site IDs, the dates, and the coordinates. The points are a 0.05 degree lattice in open water around the main Hawaiian Islands, held at least 10 km outside a coarse box around each island. Four of them sit just off the south or east side of a box. Four sit about 55 km farther out. Every row is marked `FAKE_EXAMPLE_NOT_A_SURVEY_SITE`. I did not put real survey coordinates or real site codes in this repository.

The ocean values attached to those fake points are real public data.

## Data sources

Sea surface temperature is NOAA's daily Optimum Interpolation SST, version 2.1, on a 0.25 degree grid (AVHRR-only, longitude from -180 to 180). The product page is [Optimum Interpolation SST](https://www.ncei.noaa.gov/products/optimum-interpolation-sst). I read dataset `ncdcOisst21Agg_LonPM180` from the CoastWatch ERDDAP:

https://coastwatch.pfeg.noaa.gov/erddap/griddap/ncdcOisst21Agg_LonPM180.html

Chlorophyll-a is the NASA Ocean Biology Processing Group MODIS-Aqua 8-day composite at about 4 km (DOI [10.5067/AQUA/MODIS/L3M/CHL/2018](https://doi.org/10.5067/AQUA/MODIS/L3M/CHL/2018)). I read dataset `erdMH1chla8day_Lon0360` from the same ERDDAP. Longitude in that dataset runs from 0 to 360, so a west longitude is shifted by 360 before the request. The variable name there is `chlorophyll`.

https://coastwatch.pfeg.noaa.gov/erddap/griddap/erdMH1chla8day_Lon0360.html

The same NASA composite is also on PIFSC OceanWatch as `aqua_chla_8d_2018_0` (variable `chlor_a`):

https://oceanwatch.pifsc.noaa.gov/erddap/griddap/aqua_chla_8d_2018_0.html

This demo uses the CoastWatch copy.

Tide height and tide range are predictions from [NOAA CO-OPS](https://tidesandcurrents.noaa.gov/). The API is [CO-OPS Data API](https://api.tidesandcurrents.noaa.gov/api/prod/). Datum is MLLW and the units are metres. The demo uses six public harmonic stations and assigns each point to the nearest one:

| Station | Place |
|---|---|
| 1617760 | Hilo |
| 1617433 | Kawaihae |
| 1615680 | Kahului |
| 1613198 | Kaunakakai |
| 1612340 | Honolulu |
| 1611400 | Nawiliwili |

Station names and positions come from the CO-OPS metadata service, not from a hand-typed coordinate.

Wind speed and significant wave height come from [NDBC](https://www.ndbc.noaa.gov/) historical standard meteorological files ([how those files are published](https://www.ndbc.noaa.gov/historical_data.shtml)). The demo uses stations 51001, 51002, 51003, 51004, 51201, and 51202, which have 2016 files. Positions come from the [NDBC station table](https://www.ndbc.noaa.gov/data/stations/station_table.txt). The file for a station and year is `https://www.ndbc.noaa.gov/data/historical/stdmet/{id}h{year}.txt.gz`.

Human population is the 2020 Census PL 94-171 redistricting file for Hawaii. The geographic header of that file has each tract's population and its internal point. The published state total, 1,455,271 people, is used as a check that the columns were read in the right place. The file is here:

https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/Hawaii/hi2020.pl.zip

The Census data API asks for a key, so the demo reads this public file instead. A Census overview of the redistricting summary file is [on census.gov](https://www.census.gov/programs-surveys/decennial-census/about/rdo/summary-files.html).

For a join that covers islands outside Hawaii, the gridded products I would use are WorldPop's UN-adjusted 1 km counts (https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/2015/) and, where that grid has no window, GHSL GHS-POP (https://human-settlement.emergency.copernicus.eu/download.php?ds=pop). Those rasters are large. This demo stays with the Hawaii census file. Williams and coauthors used human population as a stand-in for fishing pressure on Pacific reef fishes ([PLOS ONE, 2015](https://doi.org/10.1371/journal.pone.0120516)). The 20 km sum here is a local-access version of that idea. A 200 km sum is a different question (people far from the site). This demo does the 20 km sum only.

The public survey tables I have used have a date and no dive clock time. That is how the CREP fish surveys are described in Heenan and coauthors ([Scientific Data, 2017](https://www.nature.com/articles/sdata2017176)). The 10:00 tide in this demo is an assumed morning time, and the column says so.

## Matching rules

Time window. Each synthetic row has a calendar date. Sea surface temperature is that day's OISST field (the grid time is 12:00 UTC). Chlorophyll is the 8-day composite whose center time is nearest the survey date. If two centers are equally near, I take the earlier one. Tide height is the prediction at 10:00 Hawaii Standard Time (UTC-10). Hawaii does not use daylight saving, so the offset stays -10. The daily tide range is the highest predicted high or low minus the lowest one on that local date. It does not need a clock time. Wind and wave height are the mean of the buoy's valid observations during that same local day. NDBC historical times are UTC. The missing codes 99 and 99.00 are dropped before the mean.

Spatial cell. For SST and chlorophyll I request a box around the points, with a little padding so a neighbor cell is inside the download. The cell that contains the point is used when it has a finite value. A land mask or a cloud mask makes that cell empty. The search then walks outward in square rings (a 3 by 3 neighborhood, then 5 by 5, and so on) and keeps the closest cell with data in the first ring that has one. The distance is a haversine on a sphere of radius 6371 km. The rule recorded on the row is:

- `containing_cell` when the cell that holds the point had data
- `nearest_or_3x3` when the valid cell is within 3 grid steps
- `expanded_to_11_cells` when the search went out to 11 steps
- `missing` when nothing in that neighborhood had data

Tide station. Each point is assigned the nearest of the six harmonic stations above. The table stores the station id, the name from CO-OPS, and the distance. Height prefers the hourly prediction when one falls within 90 minutes of 10:00 local. If the hourly product is empty, the height is a straight line between the predicted high and low on either side of 10:00. Stage is `rising` or `falling` when the next hour (or the next extreme, in the interpolated case) moves by more than 1 cm. A smaller move is `slack`.

Wind and waves. Wind speed and significant wave height are chosen separately, because a buoy can have waves and still have a missing wind code. I take the nearest buoy, within 800 km, that has a finite daily mean for that variable. Inside 200 km the note is `buoy_within_200km`. Past 200 km the buoy is a weak local measure. In a full join I would switch to a reanalysis (ERA5 wind and wave height at the same 10:00 local time) once the buoy is that far. This demo does not download ERA5. It keeps the buoy value and writes `beyond_200km_in_situ_only` so the distance stays visible.

Population. I sum the 2020 population of every Hawaii census tract whose internal point lies within 20 km of the synthetic point. A tract just inside the circle contributes all of its people. A tract just outside contributes none. This is not an area-weighted slice of the tract polygon, and it is a 2020 count rather than a population map for the survey year. `pop_20km_n_tracts` and `pop_nearest_tract_km` are there so a zero is readable: zero people means the nearest tract center is farther than 20 km. On this lattice, the points just south of Oʻahu and Kauaʻi, and just east of Molokaʻi, reach one or more tract centers. The points about 55 km offshore do not.

## If a download fails

Each request is saved under `data/cache`. If the live request fails, the script prints a warning that names the failure and says it is using the cached sample. Set `COVARIATE_OFFLINE=1` to skip the network and read that cache on purpose. The cache from the run that built `output/` is already in the repository, so the demo still produces the table when the network is down. The large NDBC gzip files and the Census zip are downloaded when you run the script and are not stored in git. The parsed buoy table, the tract table, and the small ERDDAP and CO-OPS responses are.

## How to run

Python 3.10 or newer.

```
python -m pip install -r requirements.txt
python -m pipeline.run_demo
```

That writes:

- `data/synthetic_surveys.csv` — the made-up survey rows
- `output/matched_covariates_demo.csv` — the same rows with covariates
- `output/covariate_diagnostic.png` — SST on a map, chlorophyll, and tide height next to wave height
- `output/run_status.txt` — whether each source was live or cache

The figure uses viridis for temperature and blue (`#0072B2`) and orange (`#E69F00`) for the other series.

Checks that do not touch the network:

```
python -m unittest discover -s tests -v
```

Offline rerun, from the repository root:

```
COVARIATE_OFFLINE=1 python -m pipeline.run_demo
```

On Windows that is `set COVARIATE_OFFLINE=1` and then the same Python command.

An R script shows where the columns would sit in an occupancy model. It uses base R only. It builds the design matrices and does not fit anything.

```
Rscript R/occupancy_from_covariates.R
```

Detection takes tide height, wind, and significant wave height. Occupancy takes SST, chlorophyll, and `log1p` of people within 20 km. Depth, habitat, and benthic cover would come from the dive, not from this join. With one visit, tide and waves are still detection covariates. They describe the conditions of that visit.

## Layout

- `pipeline/synthetic_surveys.py` builds the fake survey table.
- `pipeline/gridmatch.py` is the nearest-valid-cell rule.
- `pipeline/satellites.py` reads OISST and chlorophyll.
- `pipeline/tides.py` reads CO-OPS predictions.
- `pipeline/ndbc.py` reads buoy wind and wave height.
- `pipeline/population.py` reads the Hawaii census tracts.
- `pipeline/cacheio.py` downloads a file or falls back to the cached sample.
- `pipeline/run_demo.py` runs the whole demo.
- `pipeline/plot_diagnostic.py` draws the figure.
- `R/occupancy_from_covariates.R` lines the output up with an occupancy formula.
- `tests/test_matching.py` checks the rules on small made-up grids.
- `data/cache/` holds the public responses used when the network is down.
- `output/` holds the matched table and the figure.

Line endings for `*.py`, `*.R`, `*.md`, `*.txt`, and `*.csv` are CRLF, so the files open cleanly in Notepad++ on Windows. See `.gitattributes`.

## License

MIT. Copyright 2026 Bobbie J Suarez. See `LICENSE`.
