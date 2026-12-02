"""Download source data to the local cache using public endpoints."""

import argparse
import calendar
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import formatdate
from pathlib import Path
from threading import Lock
import time

import numpy as np
import pandas as pd
import requests
import xarray as xr

from weather.settings import ANALYSIS_BOUNDS, CHIRPS_DATASET_URL, FIRST_YEAR, FLOOD_BASE, FLOOD_PRODUCT, FLOOD_YEAR
from weather.settings import LAST_YEAR, RAW


BOUNDARY_URL = (
    "https://www.geoboundaries.org/data/snapshots/"
    "2cdaa227b8d2ccbd251360262bc9c4ba6a9a4ffba08184a3cd9a5ee12155ca71/"
    "gbOpen/VNM/ADM1/geoBoundaries-VNM-ADM1.geojson"
)
STORM_URL = (
    "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/"
    "v04r01/access/csv/ibtracs.WP.list.v04r01.csv"
)
COAST_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "v5.1.2/geojson/ne_10m_coastline.geojson"
)
RAIN_DATASET = CHIRPS_DATASET_URL
HEAT_DATASET = "https://power.larc.nasa.gov/api/temporal/daily/regional"
POPULATION_URL = (
    "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/2020/VNM/"
    "vnm_ppp_2020_1km_Aggregated.tif"
)
NETCDF_LOCK = Lock()


def fetch_file(
    url: str, target: Path, params: dict | None = None,
    refresh: bool = False, conditional: bool = False,
) -> None:
    if target.exists() and not refresh:
        return
    headers = {}
    if target.exists() and conditional:
        headers["If-Modified-Since"] = formatdate(target.stat().st_mtime, usegmt=True)
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(3):
        try:
            with requests.get(url, params=params, headers=headers, stream=True, timeout=(20, 90)) as response:
                if response.status_code == 304:
                    print(f"Up to date {target.name}", flush=True)
                    return
                response.raise_for_status()
                with partial.open("wb") as output:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        output.write(chunk)
            if partial.stat().st_size == 0:
                raise ValueError(f"Empty download: {url}")
            partial.replace(target)
            print(f"Downloaded {target.name}", flush=True)
            return
        except (OSError, requests.RequestException, ValueError) as error:
            partial.unlink(missing_ok=True)
            if attempt == 2:
                if target.exists() and refresh:
                    print(f"WARNING: cannot refresh {target.name}; keeping cached copy ({error})", flush=True)
                    return
                raise
            time.sleep(2 ** attempt)


def fetch_assets(refresh_storms: bool = True) -> None:
    assets = {
        "provinces.geojson": BOUNDARY_URL,
        "coastline.geojson": COAST_URL,
        "ibtracs-wp.csv": STORM_URL,
        "dong-ha.zip": f"{FLOOD_BASE}{FLOOD_PRODUCT}_vector.zip",
        "dong-ha-map.pdf": f"{FLOOD_BASE}{FLOOD_PRODUCT}.pdf",
        "worldpop-2020.tif": POPULATION_URL,
    }
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(
                fetch_file, url, RAW / filename,
                refresh=refresh_storms and filename == "ibtracs-wp.csv",
                conditional=refresh_storms and filename == "ibtracs-wp.csv",
            )
            for filename, url in assets.items()
        ]
        for future in as_completed(futures):
            future.result()


def fetch_rain(years: Iterable[int]) -> None:
    from zarr.storage import FsspecStore

    current_year = datetime.now(timezone.utc).year
    missing = [year for year in years
               if year >= current_year - 1 or not (RAW / f"chirps-{year}.nc").exists()]
    if not missing:
        return
    north, west, south, east = ANALYSIS_BOUNDS
    store = FsspecStore.from_url(RAIN_DATASET, read_only=True)
    with xr.open_zarr(store, chunks=None, consolidated=True) as dataset:
        latitudes = dataset.lat.values
        latitude_window = slice(south, north) if latitudes[0] < latitudes[-1] else slice(north, south)
        rainfall = dataset["precip"].sel(lat=latitude_window, lon=slice(west, east))
        for year in missing:
            print(f"Reading CHIRPS {year}", flush=True)
            last_day = min(datetime.now(timezone.utc).date(), datetime(year, 12, 31).date())
            daily = rainfall.sel(time=slice(f"{year}-01-01", last_day.isoformat())).load()
            if daily.sizes["time"] == 0:
                print(f"No CHIRPS data available for {year}; skipping", flush=True)
                continue
            spatial_dims = [dimension for dimension in daily.dims if dimension != "time"]
            valid_dates = daily.notnull().any(dim=spatial_dims).values
            valid_indices = np.flatnonzero(valid_dates)
            if not len(valid_indices):
                print(f"No valid CHIRPS observations for {year}; skipping", flush=True)
                continue
            daily = daily.isel(time=slice(0, valid_indices[-1] + 1))
            if year < current_year - 1 and daily.sizes["time"] != 365 + calendar.isleap(year):
                raise ValueError(f"Incomplete CHIRPS year: {year}")
            daily = daily.rename("rain_mm")
            daily.attrs = {
                "units": "mm", "source": RAIN_DATASET, "long_name": "Daily rainfall",
                "coverage_end": pd.Timestamp(daily.time.values[-1]).date().isoformat(),
            }
            partial = RAW / f"chirps-{year}.nc.part"
            daily.to_netcdf(partial, encoding={"rain_mm": {"dtype": "float32", "zlib": True, "complevel": 2}})
            partial.replace(RAW / f"chirps-{year}.nc")
            print(f"Saved CHIRPS {year}", flush=True)


def fetch_heat_year(year: int) -> None:
    target = RAW / f"power-tmax-{year}.nc"
    current_year = datetime.now(timezone.utc).year
    is_recent = year >= current_year - 1
    if target.exists() and not is_recent:
        return
    north, west, south, east = ANALYSIS_BOUNDS
    middle = 16.0
    tiles = [(south, middle), (middle, north)]
    datasets = []
    for number, (lat_min, lat_max) in enumerate(tiles):
        params = {
            "parameters": "T2M_MAX", "community": "AG",
            "longitude-min": west, "longitude-max": east,
            "latitude-min": lat_min, "latitude-max": lat_max,
            "start": f"{year}0101",
            "end": min(datetime.now(timezone.utc).date(), datetime(year, 12, 31).date()).strftime("%Y%m%d"),
            "format": "NETCDF", "time-standard": "LST",
        }
        tile = RAW / f"power-temperature-{year}-{number}.nc"
        fetch_file(HEAT_DATASET, tile, params, refresh=is_recent)
        with NETCDF_LOCK, xr.open_dataset(tile, engine="netcdf4") as dataset:
            datasets.append(dataset["T2M_MAX"].load())
    latitude = next(name for name in datasets[0].dims if name.lower().startswith("lat"))
    combined = xr.concat(datasets, dim=latitude).sortby(latitude)
    combined = combined.isel({latitude: np.unique(combined[latitude].values, return_index=True)[1]})
    renames = {name: name.lower() for name in combined.dims if name != name.lower()}
    daily = combined.rename(renames).rename("tmax")
    daily = daily.where(np.isfinite(daily) & (daily > -900) & (daily < 900))
    spatial_dims = [dimension for dimension in daily.dims if dimension != "time"]
    valid_days = daily.notnull().any(dim=spatial_dims).values
    valid_indices = np.flatnonzero(valid_days)
    if not len(valid_indices):
        print(f"No NASA POWER data available for {year}; skipping", flush=True)
        return
    daily = daily.isel(time=slice(0, valid_indices[-1] + 1))
    if not is_recent and daily.sizes["time"] != 365 + calendar.isleap(year):
        raise ValueError(f"Incomplete NASA POWER subset: {year}")
    daily.attrs["coverage_end"] = pd.Timestamp(daily.time.values[-1]).date().isoformat()
    partial = target.with_suffix(".nc.part")
    daily.to_netcdf(partial, engine="scipy")
    partial.replace(target)
    print(f"Saved NASA POWER {year}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-year", type=int, default=FIRST_YEAR)
    parser.add_argument("--last-year", type=int, default=LAST_YEAR,
                        help=f"Final year to request (default: current year {LAST_YEAR}); current-year data may be partial")
    parser.add_argument("--only", choices=["assets", "rain", "heat"])
    args = parser.parse_args()
    if not FIRST_YEAR <= args.first_year <= args.last_year <= LAST_YEAR:
        parser.error(f"Use a range within {FIRST_YEAR}–{LAST_YEAR}.")
    RAW.mkdir(parents=True, exist_ok=True)
    years = range(args.first_year, args.last_year + 1)
    if args.only in (None, "assets"):
        fetch_assets()
    if args.only in (None, "rain"):
        fetch_rain(sorted({*years, FLOOD_YEAR}))
    if args.only in (None, "heat"):
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(fetch_heat_year, years))


if __name__ == "__main__":
    main()
