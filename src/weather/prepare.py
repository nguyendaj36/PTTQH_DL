"""Create reproducible dashboard tables and spatial layers from cached inputs."""

import argparse
import calendar
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import geopandas as gpd
import numpy as np
import pandas as pd
import xarray as xr
from shapely.geometry import box

from weather.exposure import flood_population, population_by_province, priority_scores
from weather.grids import area_weights, cell_polygons, province_table, read_daily
from weather.grids import weighted_values, with_national_boundary
from weather.settings import ANALYSIS_BOUNDS, AREA_CRS, FIRST_YEAR, FLOOD_IMAGE_TIME, FLOOD_MONTH, FLOOD_RAIN_FIRST
from weather.settings import FLOOD_RAIN_LAST, FLOOD_YEAR, HEAT_THRESHOLD, LAST_YEAR, NATIONAL_ID
from weather.settings import PROCESSED, RAIN_THRESHOLD, RAW, SOURCES
from weather.storms import storm_tables, study_coast
from weather.trends import annual_trend


def write_geojson(layer, path: Path) -> None:
    path.write_text(layer.to_crs("EPSG:4326").to_json(drop_id=True), encoding="utf-8")


def write_csv(table: pd.DataFrame, path: Path) -> None:
    table.to_csv(path, index=False, encoding="utf-8-sig", float_format="%.7f")


def latest_grid_date(filename: str, variable: str, years: range) -> pd.Timestamp | None:
    available = []
    for year in years:
        path = RAW / filename.format(year=year)
        if not path.exists():
            continue
        with xr.open_dataset(path) as dataset:
            grid = dataset[variable]
            spatial_dims = [dimension for dimension in grid.dims if dimension != "time"]
            valid = grid.notnull().any(dim=spatial_dims).values
            dates = pd.DatetimeIndex(grid.time.values).normalize()
            if valid.any():
                available.append(dates[valid].max())
    return max(available) if available else None


def source_coverage(years: range) -> dict[str, pd.Timestamp | None]:
    storm_path = RAW / "ibtracs-wp.csv"
    storm_date = None
    if storm_path.exists():
        records = pd.read_csv(storm_path, usecols=["ISO_TIME"], skiprows=[1], dtype="string")
        timestamps = pd.to_datetime(records["ISO_TIME"], utc=True, errors="coerce").dropna()
        if not timestamps.empty:
            storm_date = timestamps.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None).dt.normalize().max()
    return {
        "rain": latest_grid_date("chirps-{year}.nc", "rain_mm", years),
        "heat": latest_grid_date("power-tmax-{year}.nc", "tmax", years),
        "storm": storm_date,
    }


def climate_tables(
    regions: gpd.GeoDataFrame, years: range, filename: str, variable: str,
    threshold: float, analysis_end: pd.Timestamp,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    monthly_tables = []
    annual_tables = []
    labels = regions[["region_id", "region"]]
    grid_weights = None
    previous_lat = previous_lon = None
    for year in years:
        end = min(pd.Timestamp(year=year, month=12, day=31), analysis_end)
        grid = read_daily(RAW / filename.format(year=year), variable,
                          f"{year}-01-01", end.strftime("%Y-%m-%d"))
        lat, lon = grid.lat.values, grid.lon.values
        if not np.array_equal(lat, previous_lat) or not np.array_equal(lon, previous_lon):
            grid_weights = area_weights(cell_polygons(lat, lon), regions.geometry)
            previous_lat, previous_lon = lat, lon
        monthly, annual = province_table(grid, grid_weights, labels, threshold, year)
        monthly_tables.append(monthly)
        annual_tables.append(annual)
    return pd.concat(monthly_tables, ignore_index=True), pd.concat(annual_tables, ignore_index=True)


def read_case_layer(archive: ZipFile, tag: str) -> gpd.GeoDataFrame:
    name = next(name for name in archive.namelist() if f"_{tag}_" in name and name.endswith(".json"))
    return gpd.read_file(BytesIO(archive.read(name))).to_crs("EPSG:4326")


def prepare_case(output: Path, country) -> dict:
    with ZipFile(RAW / "dong-ha.zip") as archive:
        aoi = read_case_layer(archive, "areaOfInterestA")
        observed = read_case_layer(archive, "observedEventA")
        footprint = read_case_layer(archive, "imageFootprintA")
    post_event = footprint.loc[pd.to_numeric(footprint["or_src_id"], errors="coerce").eq(2)]
    if post_event.empty:
        raise ValueError("The flood archive does not have the expected post-event image footprint.")
    surveyed = aoi.geometry.union_all().intersection(post_event.geometry.union_all())
    flooded = observed.loc[observed["notation"].eq("Flooded area")].copy()
    flooded.geometry = flooded.geometry.make_valid().intersection(surveyed)
    flooded = flooded[~flooded.geometry.is_empty]
    flood_area_km2 = flooded.to_crs(AREA_CRS).geometry.union_all().area / 1e6
    write_geojson(flooded[["geometry"]], output / "flood_observed.geojson")
    survey_layer = gpd.GeoSeries([surveyed], crs="EPSG:4326")
    write_geojson(gpd.GeoDataFrame(geometry=survey_layer), output / "flood_survey.geojson")

    start = f"{FLOOD_YEAR}-{FLOOD_MONTH:02d}-01"
    end = f"{FLOOD_YEAR}-{FLOOD_MONTH:02d}-{calendar.monthrange(FLOOD_YEAR, FLOOD_MONTH)[1]}"
    path = RAW / f"chirps-{FLOOD_YEAR}.nc"
    rain = read_daily(path, "rain_mm", start, end)
    cells = cell_polygons(rain.lat.values, rain.lon.values)
    survey_land = gpd.GeoSeries([surveyed.intersection(country)], crs="EPSG:4326")
    weights = area_weights(cells, survey_land)
    case_values = rain.values.reshape(rain.sizes["time"], -1)
    summary = [weighted_values(weights, values) for values in case_values]
    daily = pd.DataFrame({
        "date": pd.DatetimeIndex(rain.time.values).strftime("%Y-%m-%d"),
        "rain_mm": [values[0] for values, _ in summary],
        "coverage": [coverage[0] for _, coverage in summary],
    })
    write_csv(daily, output / "flood_rain_daily.csv")

    window = rain.sel(time=slice(FLOOD_RAIN_FIRST, FLOOD_RAIN_LAST))
    totals = window.sum(dim="time", skipna=False).values.ravel()
    indices = np.flatnonzero(np.isfinite(totals) & (weights.toarray()[0] > 0))
    rain_layer = gpd.GeoDataFrame(
        {"cell_id": indices.astype(str), "rain_mm": totals[indices]},
        geometry=cells.iloc[indices].intersection(survey_land.iloc[0]).reset_index(drop=True),
        crs="EPSG:4326",
    )
    write_geojson(rain_layer, output / "flood_rain_cells.geojson")
    rain_mean, rain_coverage = weighted_values(weights, totals)
    return {
        "image_time": FLOOD_IMAGE_TIME,
        "rain_first": FLOOD_RAIN_FIRST,
        "rain_last": FLOOD_RAIN_LAST,
        "flood_area_km2": round(float(flood_area_km2), 3),
        "rain_total_mm": float(rain_mean[0]) if np.isfinite(rain_mean[0]) else None,
        "rain_total_coverage": float(rain_coverage[0]),
        "population_in_flood_2020": round(flood_population(RAW / "worldpop-2020.tif", flooded.geometry)),
        "survey_center": {"lon": float(surveyed.centroid.x), "lat": float(surveyed.centroid.y)},
    }


def prepare(years: range, output: Path) -> None:
    coverage = source_coverage(years)
    unavailable = [source for source, value in coverage.items() if value is None]
    if unavailable:
        raise FileNotFoundError(
            "Missing usable source coverage for: " + ", ".join(unavailable)
            + ". Run `python -m weather.download` with Internet access first."
        )
    requested_end = pd.Timestamp(year=years.stop - 1, month=12, day=31)
    analysis_end = min(min(coverage.values()), requested_end)
    if analysis_end < pd.Timestamp(year=years.start, month=1, day=1):
        raise ValueError("No overlapping source data in the requested year range.")
    years = range(years.start, analysis_end.year + 1)
    complete_last_year = analysis_end.year if analysis_end.month == 12 and analysis_end.day == 31 else analysis_end.year - 1

    provinces = gpd.read_file(RAW / "provinces.geojson").rename(
        columns={"shapeID": "region_id", "shapeName": "region"}
    )
    provinces = provinces[["region_id", "region", "geometry"]].to_crs("EPSG:4326")
    north, west, south, east = ANALYSIS_BOUNDS
    provinces.geometry = provinces.geometry.make_valid().intersection(box(west, south, east, north))
    provinces = provinces[~provinces.geometry.is_empty].reset_index(drop=True)
    regions = with_national_boundary(provinces)

    print("Aggregating precipitation by area", flush=True)
    rain_month, rain_year = climate_tables(
        regions, years, "chirps-{year}.nc", "rain_mm", RAIN_THRESHOLD, analysis_end
    )
    print("Aggregating maximum temperature by area", flush=True)
    heat_month, heat_year = climate_tables(
        regions, years, "power-tmax-{year}.nc", "tmax", HEAT_THRESHOLD, analysis_end
    )
    print("Selecting storm tracks", flush=True)
    coast = study_coast(RAW / "coastline.geojson", provinces)
    events, tracks, storm_month, storm_year, coastal_annual, storm_quality = storm_tables(
        RAW / "ibtracs-wp.csv", coast, years, provinces, analysis_end
    )
    annual = pd.concat([
        rain_year.assign(indicator="rain"), heat_year.assign(indicator="heat"),
        storm_year.assign(indicator="storm", region_id=NATIONAL_ID, region="Toàn quốc"),
    ], ignore_index=True)
    monthly = pd.concat([
        rain_month.assign(indicator="rain"), heat_month.assign(indicator="heat"),
        storm_month.assign(indicator="storm", region_id=NATIONAL_ID, region="Toàn quốc"),
    ], ignore_index=True)
    national = annual[annual["region_id"].eq(NATIONAL_ID)]
    complete_annual = pd.concat([annual, coastal_annual], ignore_index=True)
    provisional_storm = complete_annual.indicator.eq("storm") & complete_annual.year.isin(
        storm_quality["provisional_years"]
    )
    complete_annual = complete_annual.loc[complete_annual.year.le(complete_last_year) & ~provisional_storm]
    trend_data = complete_annual.loc[complete_annual.region_id.eq(NATIONAL_ID)]
    trends = pd.DataFrame([
        {"indicator": indicator, **annual_trend(trend_data.loc[trend_data.indicator.eq(indicator)])}
        for indicator in sorted(national.indicator.unique())
    ])
    write_csv(annual, output / "annual.csv")
    write_csv(monthly, output / "monthly.csv")
    write_csv(trends, output / "trends.csv")
    write_csv(events, output / "storm_events.csv")
    write_csv(tracks, output / "storm_tracks.csv")
    population = population_by_province(RAW / "worldpop-2020.tif", provinces)
    write_csv(population, output / "population.csv")
    write_csv(coastal_annual, output / "coastal_storms.csv")
    write_csv(priority_scores(complete_annual, population), output / "priority.csv")
    write_geojson(coast, output / "study_coast.geojson")
    provinces.geometry = provinces.geometry.simplify(0.004, preserve_topology=True)
    write_geojson(provinces, output / "provinces.geojson")

    print("Preparing the Dong Ha flood case", flush=True)
    case = prepare_case(output, regions.geometry.iloc[0])
    metadata = {
        "first_year": years.start, "last_year": years.stop - 1,
        "analysis_end_date": analysis_end.date().isoformat(),
        "complete_last_year": complete_last_year,
        "partial_year": complete_last_year < analysis_end.year,
        "source_coverage": {key: value.date().isoformat() for key, value in coverage.items()},
        "province_count": len(provinces), "boundary_year": 2008,
        "analysis_bounds": {"north": north, "west": west, "south": south, "east": east},
        "sources": SOURCES, "storm_quality": storm_quality, "flood_case": case,
    }
    (output / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-year", type=int, default=FIRST_YEAR)
    parser.add_argument("--last-year", type=int, default=LAST_YEAR)
    parser.add_argument("--output", type=Path, default=PROCESSED)
    args = parser.parse_args()
    if not FIRST_YEAR <= args.first_year <= args.last_year <= LAST_YEAR:
        parser.error(f"Use a range within {FIRST_YEAR}–{LAST_YEAR}.")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".processed-", dir=output.parent) as temporary:
        staged = Path(temporary)
        prepare(range(args.first_year, args.last_year + 1), staged)
        output.mkdir(parents=True, exist_ok=True)
        for item in sorted(staged.iterdir(), key=lambda path: path.name == "metadata.json"):
            item.replace(output / item.name)
    print(f"Dashboard data ready: {output}")


if __name__ == "__main__":
    main()
