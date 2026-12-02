"""Select tropical cyclones with recorded positions close to the coast."""

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
import calendar

from weather.settings import DISTANCE_CRS, STORM_DISTANCE_KM, STORM_WIND_KT


TROPICAL_STATUSES = {"TD", "TS", "TY", "ST", "TC", "HU", "HR"}
PRIMARY_TRACK_TYPES = {"MAIN", "PROVISIONAL", "US-PROVISIONAL"}
STORM_COLUMNS = [
    "SID", "NAME", "ISO_TIME", "TRACK_TYPE", "USA_LAT", "USA_LON", "USA_WIND", "USA_STATUS", "NATURE",
]


def study_coast(coast_file, provinces: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    coast = gpd.read_file(coast_file, bbox=(100, 7, 111, 25)).to_crs(DISTANCE_CRS)
    outline = provinces.to_crs(DISTANCE_CRS).geometry.union_all()
    # A small tolerance accounts for differences between the two coastline datasets.
    clipped = coast.geometry.intersection(outline.buffer(7000))
    return gpd.GeoDataFrame(geometry=clipped[~clipped.is_empty], crs=DISTANCE_CRS)


def storm_tables(
    csv_file, coast: gpd.GeoDataFrame, years: range, provinces: gpd.GeoDataFrame,
    analysis_end: pd.Timestamp,
) -> tuple:
    records = pd.read_csv(csv_file, usecols=STORM_COLUMNS, skiprows=[1], dtype="string")
    records["track_type"] = records["TRACK_TYPE"].str.strip().str.upper()
    records = records.loc[records["track_type"].isin(PRIMARY_TRACK_TYPES)].copy()
    records["provisional"] = records["track_type"].ne("MAIN")
    records = records.rename(columns={
        "SID": "storm_id", "NAME": "name", "ISO_TIME": "timestamp",
        "USA_LAT": "lat", "USA_LON": "lon", "USA_WIND": "wind_kt", "USA_STATUS": "status",
    })
    for column in ["lat", "lon", "wind_kt"]:
        records[column] = pd.to_numeric(records[column], errors="coerce").astype(float)
    records["timestamp"] = pd.to_datetime(records["timestamp"], utc=True, errors="coerce")
    records["timestamp"] = records["timestamp"].dt.tz_convert("Asia/Ho_Chi_Minh")
    records = records.dropna(subset=["storm_id", "timestamp", "lat", "lon"])
    local_limit = analysis_end.tz_localize("Asia/Ho_Chi_Minh") + pd.Timedelta(days=1)
    records = records[records["timestamp"] < local_limit]
    records = records.sort_values(["storm_id", "timestamp", "provisional"], kind="stable")
    records = records.drop_duplicates(["storm_id", "timestamp"])
    records["year"] = records["timestamp"].dt.year
    records["month"] = records["timestamp"].dt.month
    near_region = (
        records["year"].lt(years.stop)
        & records["lat"].between(4, 28) & records["lon"].between(95, 117)
    )
    status = records["status"].str.strip().replace("", pd.NA)
    nature = records["NATURE"].str.strip()
    names = records["name"].str.strip().str.upper()
    named = names.notna() & ~names.isin(["", "UNNAMED", "NOT_NAMED", "NOT NAMED", "INVEST", "UNKNOWN"])
    # A named real-time system with unreported status is a preliminary candidate.
    # Explicit non-tropical statuses still take precedence.
    provisional_tropical = records["provisional"] & status.isna() & (
        nature.eq("TS") | (records["track_type"].eq("PROVISIONAL") & nature.eq("NR") & named)
    )
    eligible = records[near_region & (status.isin(TROPICAL_STATUSES) | provisional_tropical)].copy()
    points = gpd.GeoSeries(
        gpd.points_from_xy(eligible.lon, eligible.lat), index=eligible.index, crs="EPSG:4326"
    )
    coast_shape = coast.geometry.union_all()
    projected = points.to_crs(DISTANCE_CRS)
    eligible["distance_km"] = shapely.distance(projected.to_numpy(), coast_shape) / 1000
    strong = eligible[eligible["wind_kt"].ge(STORM_WIND_KT)]

    def first_matches(points: pd.DataFrame) -> pd.DataFrame:
        first = points.drop_duplicates("storm_id")
        return first[first["year"].ge(years.start)]

    sensitivity = {
        str(int(distance)): len(first_matches(strong[strong["distance_km"].le(distance)]))
        for distance in (150, STORM_DISTANCE_KM, 250)
    }
    valid_points = strong[strong["distance_km"].le(STORM_DISTANCE_KM)]
    valid_geometries = projected.loc[valid_points.index].to_numpy()
    events = first_matches(valid_points)
    event_columns = [
        "storm_id", "name", "timestamp", "year", "month", "lat", "lon", "wind_kt", "distance_km", "track_type",
    ]
    events = events[event_columns].sort_values("timestamp")
    tracks = records[records["storm_id"].isin(events["storm_id"])]
    tracks = tracks[["storm_id", "timestamp", "lat", "lon", "wind_kt"]]

    calendar = pd.MultiIndex.from_product([years, range(1, 13)], names=["year", "month"])
    monthly = events.groupby(["year", "month"]).size().reindex(calendar, fill_value=0)
    for year, month in calendar:
        month_start = pd.Timestamp(year=year, month=month, day=1)
        if month_start > analysis_end or (
            year == analysis_end.year and month == analysis_end.month
            and analysis_end.day < calendar_month_days(year, month)
        ):
            monthly.loc[(year, month)] = np.nan
    monthly = monthly.rename("value").reset_index()
    annual_counts = events.groupby("year").size().reindex(years, fill_value=0)
    annual = annual_counts.rename("value").reset_index()
    local_annual = []
    shapes = provinces.to_crs(DISTANCE_CRS)
    local_coasts = shapes.geometry.buffer(7000).intersection(coast_shape)
    for index in local_coasts.index[local_coasts.length.ge(1000)]:
        distances = shapely.distance(valid_geometries, local_coasts.loc[index])
        qualified = first_matches(valid_points[distances <= STORM_DISTANCE_KM * 1000])
        counts = qualified.groupby("year").size().reindex(years, fill_value=0)
        local_annual.append(pd.DataFrame({
            "region_id": shapes.loc[index, "region_id"], "region": shapes.loc[index, "region"],
            "indicator": "storm", "year": list(years), "value": counts.to_numpy(),
        }))
    scope_points = eligible[eligible["year"].ge(years.start)]
    provisional_years = records.loc[
        near_region & records["year"].ge(years.start) & records["provisional"], "year",
    ].unique()
    quality = {
        "eligible_points_in_window": len(scope_points),
        "eligible_points_missing_wind": int(np.sum(scope_points["wind_kt"].isna())),
        "unique_storms_by_distance": sensitivity,
        "provisional_years": sorted(map(int, provisional_years)),
    }
    return events, tracks, monthly, annual, pd.concat(local_annual, ignore_index=True), quality


def calendar_month_days(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]
