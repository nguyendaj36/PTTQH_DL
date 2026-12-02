"""Aggregate grid cells by their overlap with a geographic area."""

import calendar

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
import shapely
import xarray as xr

from weather.settings import AREA_CRS, MIN_AREA_COVERAGE, NATIONAL_ID


def read_daily(path, variable: str, start: str, end: str) -> xr.DataArray:
    with xr.open_dataset(path) as dataset:
        grid = dataset[variable]
        aliases = {"latitude": "lat", "longitude": "lon", "valid_time": "time"}
        grid = grid.rename({key: value for key, value in aliases.items() if key in grid.dims})
        grid = grid.transpose("time", "lat", "lon").sortby("lat").sortby("lon")
        dates = pd.DatetimeIndex(grid.time.values).normalize()
        if dates.has_duplicates:
            raise ValueError(f"Duplicate dates in {path}")
        expected_dates = pd.date_range(start, end, freq="D")
        grid = grid.assign_coords(time=dates).reindex(time=expected_dates)
        return grid.load()


def cell_polygons(latitudes: np.ndarray, longitudes: np.ndarray) -> gpd.GeoSeries:
    step_lat = float(np.median(np.diff(latitudes)))
    step_lon = float(np.median(np.diff(longitudes)))
    if not (
        step_lat > 0 and step_lon > 0
        and np.allclose(np.diff(latitudes), step_lat, atol=0.001)
        and np.allclose(np.diff(longitudes), step_lon, atol=0.001)
    ):
        raise ValueError("Analysis expects a regular grid with ascending coordinates.")
    lon, lat = np.meshgrid(longitudes, latitudes)
    cells = shapely.box(
        lon.ravel() - step_lon / 2, lat.ravel() - step_lat / 2,
        lon.ravel() + step_lon / 2, lat.ravel() + step_lat / 2,
    )
    return gpd.GeoSeries(cells, crs="EPSG:4326")


def area_weights(cells: gpd.GeoSeries, regions: gpd.GeoSeries) -> csr_matrix:
    cell_shapes = cells.to_crs(AREA_CRS).to_numpy()
    region_shapes = regions.to_crs(AREA_CRS).to_numpy()
    region_index, cell_index = shapely.STRtree(cell_shapes).query(
        region_shapes, predicate="intersects"
    )
    areas = shapely.area(
        shapely.intersection(region_shapes[region_index], cell_shapes[cell_index])
    )
    weights = csr_matrix((areas, (region_index, cell_index)), shape=(len(regions), len(cells)))
    weights.eliminate_zeros()
    return weights


def weighted_values(weights: csr_matrix, values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    valid = np.isfinite(values)
    observed_area = weights @ valid.astype(float)
    weighted_sum = weights @ np.where(valid, values, 0.0)
    full_area = np.asarray(weights.sum(axis=1)).ravel()
    coverage = np.divide(
        observed_area, full_area, out=np.zeros_like(observed_area), where=full_area > 0
    )
    means = np.divide(
        weighted_sum, observed_area, out=np.full_like(weighted_sum, np.nan),
        where=(observed_area > 0) & (coverage >= MIN_AREA_COVERAGE),
    )
    return means, coverage


def province_table(
    grid: xr.DataArray, weights: csr_matrix, labels: pd.DataFrame, threshold: float, year: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    values = grid.values.reshape(grid.sizes["time"], -1)
    date_months = pd.DatetimeIndex(grid.time.values).month.to_numpy()
    rows = []
    annual_hits = (values >= threshold).sum(axis=0).astype(float)
    annual_hits[~np.isfinite(values).all(axis=0)] = np.nan
    annual_means, annual_coverage = weighted_values(weights, annual_hits)

    monthly_rows = []
    last_date = pd.Timestamp(grid.time.values[-1]).normalize()
    for month in range(1, 13):
        period = values[date_months == month]
        incomplete_current_month = (
            year == last_date.year and month == last_date.month
            and last_date.day < calendar.monthrange(year, month)[1]
        )
        if period.shape[0] == 0 or incomplete_current_month:
            means = np.full(len(labels), np.nan)
            coverage = np.zeros(len(labels), dtype=float)
        else:
            hits = (period >= threshold).sum(axis=0).astype(float)
            hits[~np.isfinite(period).all(axis=0)] = np.nan
            means, coverage = weighted_values(weights, hits)
        monthly_rows.append(labels.assign(year=year, month=month, value=means, coverage=coverage))

    annual = labels.assign(year=year, value=annual_means, coverage=annual_coverage)
    return pd.concat(monthly_rows, ignore_index=True), annual


def with_national_boundary(provinces: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    national = gpd.GeoDataFrame(
        {"region_id": [NATIONAL_ID], "region": ["Toàn quốc"]},
        geometry=[provinces.geometry.union_all()], crs=provinces.crs,
    )
    return pd.concat([national, provinces[["region_id", "region", "geometry"]]], ignore_index=True)
