"""Download or import ECMWF SEAS5.1 daily forecasts and run the Ridge pilot."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from math import ceil, floor
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile, is_zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
import xarray as xr

from weather.forecasting.calendar import next_forecast_month
from weather.forecasting.calibration import C3S_FEATURES, PILOT_PROVINCES, run_c3s_comparison
from weather.forecasting.results import C3S_RESULT, load_forecast, write_result
from weather.grids import area_weights, cell_polygons, weighted_values
from weather.settings import HEAT_THRESHOLD, PROCESSED, RAIN_THRESHOLD, RAW


DATASET = "seasonal-original-single-levels"
CDS_URL = "https://cds.climate.copernicus.eu/datasets/seasonal-original-single-levels"
VARIABLES = {
    "rain": ("total_precipitation", ("tp", "total_precipitation"), RAIN_THRESHOLD),
    "heat": ("maximum_2m_temperature_in_the_last_24_hours", ("mx2t24", "mx2t", "tmax"), HEAT_THRESHOLD),
}
FORECAST_START = pd.Period("2022-11", freq="M")
HINDCAST_START = pd.Period("1993-01", freq="M")
HINDCAST_END = pd.Period("2016-12", freq="M")


def daily_leads(target: pd.Period, indicator: str) -> list[int]:
    first = (target.start_time - (target - 1).start_time).days * 24
    start = first if indicator == "rain" else first + 24
    return list(range(start, first + (target.days_in_month + 1) * 24, 24))


def request_batches(periods: pd.PeriodIndex, area: list[int]):
    for indicator, (variable, _, _) in VARIABLES.items():
        for month in range(1, 13):
            requested = [period for period in periods if (period - 1).month == month]
            for is_hindcast, members in [(True, 25), (False, 51)]:
                selected = [period for period in requested if ((period - 1) <= HINDCAST_END) == is_hindcast]
                if not selected:
                    continue
                leads = sorted({lead for period in selected for lead in daily_leads(period, indicator)})
                # CDS limits this daily dataset to 10,000 fields per request.
                size = 10_000 // (len(leads) * members)
                for offset in range(0, len(selected), size):
                    yield {
                        "originating_centre": "ecmwf", "system": "51", "variable": [variable],
                        "year": [str((period - 1).year) for period in selected[offset:offset + size]],
                        "month": [f"{month:02d}"], "day": ["01"], "leadtime_hour": list(map(str, leads)),
                        "area": area, "data_format": "netcdf",
                    }


def download_c3s(periods: pd.PeriodIndex, provinces: gpd.GeoDataFrame, directory: Path) -> list[Path]:
    west, south, east, north = provinces.total_bounds
    area = [ceil(north) + 1, floor(west) - 1, floor(south) - 1, ceil(east) + 1]
    directory.mkdir(parents=True, exist_ok=True)
    client = None
    paths = []
    for request in request_batches(periods, area):
        identifier = sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()[:16]
        path = directory / f"seas51-{identifier}.nc"
        if not path.is_file():
            if client is None:
                config = Path(os.environ.get("CDSAPI_RC", Path.home() / ".cdsapirc"))
                if not config.is_file() and not (os.getenv("CDSAPI_URL") and os.getenv("CDSAPI_KEY")):
                    raise ValueError("Chưa có cấu hình CDS API. Xem https://cds.climate.copernicus.eu/en/how-to-api.")
                import cdsapi

                client = cdsapi.Client()
            print(f"Đang tải C3S {request['variable'][0]} · kỳ khởi tạo tháng {request['month'][0]} "
                  f"({', '.join(request['year'])})", flush=True)
            with TemporaryDirectory(prefix=".c3s-", dir=directory) as temporary:
                staged = Path(temporary) / path.name
                client.retrieve(DATASET, request).download(str(staged))
                staged.replace(path)
        paths.append(path)
    return paths


@contextmanager
def open_c3s_dataset(path: Path):
    if is_zipfile(path):
        with ZipFile(path) as archive, TemporaryDirectory(prefix="c3s-unzip-") as temporary:
            names = [name for name in archive.namelist() if name.lower().endswith(".nc")]
            if len(names) != 1:
                raise ValueError(f"{path.name} cần chứa một tệp NetCDF. Giải nén các tệp để đọc riêng.")
            extracted = Path(temporary) / "forecast.nc"
            with archive.open(names[0]) as source, extracted.open("wb") as destination:
                shutil.copyfileobj(source, destination)
            with xr.open_dataset(extracted, decode_timedelta=True) as dataset:
                yield dataset
    else:
        with xr.open_dataset(path, decode_timedelta=True) as dataset:
            yield dataset


def normalize_grid(grid: xr.DataArray) -> xr.DataArray:
    aliases = {"forecast_reference_time": "init", "time": "init", "forecast_period": "lead", "step": "lead",
               "number": "member", "realization": "member", "latitude": "lat", "longitude": "lon"}
    grid = grid.rename({axis: name for axis, name in aliases.items() if axis in grid.dims})
    axes = ("init", "lead", "member", "lat", "lon")
    if set(grid.dims) != set(axes):
        raise ValueError(f"Không nhận dạng được các chiều dự báo C3S trong {grid.name}: {grid.dims}.")
    if np.issubdtype(grid.lead.dtype, np.timedelta64):
        hours = grid.lead.values / np.timedelta64(1, "h")
    elif grid.lead.attrs.get("units") in ("h", "hours", "hour"):
        hours = grid.lead.values
    else:
        raise ValueError(f"Không nhận dạng được đơn vị thời hạn dự báo trong {grid.name}.")
    return grid.assign_coords(lead=hours).transpose(*axes).sortby("lat").sortby("lon")


def monthly_member_days(grid: xr.DataArray, target: pd.Period, indicator: str) -> np.ndarray:
    init = (target - 1).start_time
    values = grid.sel(init=init, lead=daily_leads(target, indicator)).values.astype(float)
    unit = str(grid.attrs.get("units", "")).strip().lower()
    if indicator == "rain":
        if unit in ("m", "m of water equivalent"):
            values *= 1000
        elif unit not in ("mm", "kg m**-2", "kg m-2"):
            raise ValueError(f"Không nhận dạng được đơn vị mưa C3S: {unit!r}.")
        values = np.diff(values, axis=0)
        if (values < -0.1).any():
            raise ValueError("Mưa tích lũy C3S giảm giữa hai ngày. Kiểm tra tệp và cách giải mã.")
        values = values.clip(min=0)
    elif unit in ("k", "kelvin"):
        values -= 273.15
    elif unit not in ("c", "°c", "degc", "degree_celsius", "degrees_celsius"):
        raise ValueError(f"Không nhận dạng được đơn vị nhiệt độ C3S: {unit!r}.")
    threshold = VARIABLES[indicator][2]
    # Match the processed observations: threshold each cell, then area-average its monthly count.
    hits = (values >= threshold).sum(axis=0).astype(float)
    hits[~np.isfinite(values).all(axis=0)] = np.nan
    return hits.reshape(hits.shape[0], -1)


def c3s_features(paths: list[Path], periods: pd.PeriodIndex, provinces: gpd.GeoDataFrame) -> pd.DataFrame:
    result = []
    grids = {}
    west, south, east, north = provinces.total_bounds
    for path in paths:
        with open_c3s_dataset(path) as dataset:
            for indicator, (variable, aliases, _) in VARIABLES.items():
                name = next((name for name in (*aliases, variable) if name in dataset.data_vars), None)
                if name is None:
                    continue
                grid = normalize_grid(dataset[name])
                lat, lon = grid.lat.values, grid.lon.values
                if len(lat) < 2 or len(lon) < 2:
                    raise ValueError(f"Lưới trong {path.name} chưa đủ để tính trọng số diện tích.")
                dx, dy = (lon[1] - lon[0]) / 2, (lat[1] - lat[0]) / 2
                if not (lon[0] - dx <= west and lon[-1] + dx >= east and lat[0] - dy <= south and lat[-1] + dy >= north):
                    raise ValueError(f"Lưới trong {path.name} không bao phủ các tỉnh thí điểm.")
                key = tuple(lat), tuple(lon)
                if key not in grids:
                    grids[key] = area_weights(cell_polygons(lat, lon), provinces.geometry)
                known_inits = pd.DatetimeIndex(grid.init.values)
                for target in periods:
                    if (target - 1).start_time not in known_inits or not set(daily_leads(target, indicator)).issubset(grid.lead.values):
                        continue
                    hits = monthly_member_days(grid, target, indicator)
                    mean_days, _ = weighted_values(grids[key], hits.T)
                    summaries = pd.DataFrame(mean_days, index=provinces.region_id)
                    enough = summaries.count(axis=1).ge(2)
                    features = pd.DataFrame({"c3s_days": summaries.mean(axis=1).where(enough),
                                             "c3s_spread": summaries.std(axis=1, ddof=0).where(enough)})
                    result.append(features.reset_index().assign(indicator=indicator, period=target))
    if not result:
        raise ValueError("Không tìm thấy tháng C3S đủ ngày, đúng kỳ khởi tạo trước tháng đích.")
    features = pd.concat(result, ignore_index=True)
    if features.duplicated(["indicator", "region_id", "period"]).any():
        raise ValueError("Các tệp C3S có bản dự báo trùng biến, tỉnh và tháng đích.")
    return features.dropna(subset=C3S_FEATURES)


def pilot_periods(first_year: int, last: pd.Period) -> pd.PeriodIndex:
    months = pd.period_range(f"{first_year}-01", last, freq="M")
    init = months - 1
    return months[((init >= HINDCAST_START) & (init <= HINDCAST_END)) | (init >= FORECAST_START)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=PROCESSED, help="Thư mục dữ liệu đã tổng hợp")
    parser.add_argument("--input-dir", type=Path, help="Thư mục tệp C3S NetCDF hoặc ZIP đã tải")
    parser.add_argument("--cache-dir", type=Path, default=RAW / "c3s", help="Thư mục lưu tệp tải từ CDS")
    parser.add_argument("--province", action="append", help="Tên tỉnh theo dữ liệu project, có thể lặp lại tùy chọn")
    parser.add_argument("--first-year", type=int, default=2010, help="Năm lịch sử đầu của thí điểm (mặc định 2010)")
    parser.add_argument("--test-years", type=int, choices=(2, 3), default=3)
    args = parser.parse_args()
    try:
        metadata_path = args.data_dir / "metadata.json"
        revision = metadata_path.stat().st_mtime_ns
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        monthly = pd.read_csv(args.data_dir / "monthly.csv", encoding="utf-8-sig")
        provinces = gpd.read_file(args.data_dir / "provinces.geojson").to_crs("EPSG:4326")
        requested = set(args.province or PILOT_PROVINCES)
        provinces = provinces.loc[provinces.region.isin(requested)]
        if requested.difference(provinces.region):
            missing = ", ".join(sorted(requested.difference(provinces.region)))
            raise ValueError(f"Không tìm thấy tỉnh trong địa giới của project: {missing}.")
        targets = {}
        for indicator in VARIABLES:
            forecast = load_forecast(args.data_dir, indicator)
            targets[indicator] = (pd.Period(forecast["target"], freq="M") if forecast
                                  else next_forecast_month(monthly, indicator))
        periods = pilot_periods(max(args.first_year, metadata["first_year"]), max(targets.values()))
        if len(periods) == 0:
            raise ValueError("Không có kỳ khởi tạo SEAS5.1 khả dụng trong phạm vi đã chọn.")
        if args.input_dir is None:
            paths = download_c3s(periods, provinces, args.cache_dir)
        else:
            paths = sorted(path for path in args.input_dir.iterdir()
                           if path.is_file() and path.suffix.lower() in (".nc", ".zip"))
        features = c3s_features(paths, periods, provinces)
        indicators = {indicator: run_c3s_comparison(monthly, features, metadata, indicator, target, args.test_years)
                      for indicator, target in targets.items()}
        if metadata_path.stat().st_mtime_ns != revision:
            raise ValueError("Dữ liệu vừa được cập nhật. Chạy lại C3S với bộ dữ liệu mới.")
    except (OSError, ValueError, ImportError, RuntimeError) as error:
        parser.exit(1, f"Không chạy được thử nghiệm C3S. {error}\n")

    output = args.data_dir / C3S_RESULT
    result = {"source_revision": revision, "source": {"name": "C3S ECMWF SEAS5.1", "url": CDS_URL},
              "indicators": indicators}
    write_result(output, result)
    print(f"Đã tạo kết quả kiểm thử C3S: {output}", flush=True)


if __name__ == "__main__":
    main()
