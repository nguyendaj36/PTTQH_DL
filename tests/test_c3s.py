import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box
import xarray as xr

from weather.c3s import daily_leads, main, monthly_member_days, normalize_grid, pilot_periods, request_batches
from weather.c3s_model import C3S_RESULT, baseline_for_month, predict_ridge
from weather.forecast import observed_months


def forecast_dataset(targets: list[pd.Period]) -> xr.Dataset:
    hours = sorted({lead for period in targets for lead in daily_leads(period, "rain")})
    shape = len(targets), len(hours), 2, 2, 2
    rain = np.zeros(shape)
    rain[:, :, 0] = np.asarray(hours)[None, :, None, None] * 0.0025
    rain[:, :, 1] = np.asarray(hours)[None, :, None, None] * 0.001
    heat = np.full(shape, 300.0)
    heat[:, :, 0] = 310.0
    dims = ("forecast_reference_time", "forecast_period", "number", "latitude", "longitude")
    coords = dict(zip(dims, [[(period - 1).start_time for period in targets], pd.to_timedelta(hours, unit="h"),
                             [0, 1], [1.5, 0.5], [0.5, 1.5]]))
    return xr.Dataset({"tp": (dims, rain, {"units": "m"}), "mx2t24": (dims, heat, {"units": "K"})}, coords=coords)


class C3SPilotTest(unittest.TestCase):
    def test_daily_leads_difference_cumulative_rain_and_align_leap_february(self):
        target = pd.Period("2024-02", freq="M")
        ds = forecast_dataset([target])
        self.assertEqual(daily_leads(target, "rain")[0], 31 * 24)
        self.assertEqual(daily_leads(target, "heat")[0], 32 * 24)
        expected = np.array([[29, 29, 29, 29], [0, 0, 0, 0]])
        np.testing.assert_array_equal(monthly_member_days(normalize_grid(ds.tp), target, "rain"), expected)
        np.testing.assert_array_equal(monthly_member_days(normalize_grid(ds.mx2t24), target, "heat"), expected)

    def test_download_requests_use_previous_initialization_and_archive_limits(self):
        periods = pilot_periods(2001, pd.Period("2026-11", freq="M"))
        self.assertIn(pd.Period("2017-01", freq="M"), periods)
        self.assertNotIn(pd.Period("2022-11", freq="M"), periods)
        self.assertIn(pd.Period("2022-12", freq="M"), periods)
        for request in request_batches(periods, [24, 100, 7, 111]):
            years = [int(year) for year in request["year"]]
            self.assertEqual(max(years) <= 2016, min(years) <= 2016)
            members = 25 if max(years) <= 2016 else 51
            self.assertLessEqual(len(years) * len(request["leadtime_hour"]) * members, 10_000)

    def test_ridge_and_baseline_use_only_observations_available_at_issue(self):
        historical = pd.DataFrame({"region_id": "A", "indicator": "heat", "year": range(2000, 2026),
                                   "month": 1, "value": range(26)})
        target = pd.Period("2026-01", freq="M")
        self.assertEqual(baseline_for_month(observed_months(historical, "heat"), target, "heat").loc["A"], 20.5)
        frame = pd.DataFrame({"region_id": "A", "period": pd.period_range("2025-08", target, freq="M"),
                              "observed": [1, 2, 3, 4, 5, 6], "baseline": 2.0,
                              "c3s_days": [1, 2, 3, 4, 5, 6], "c3s_spread": 1.0})
        earlier = predict_ridge(frame, target).ridge.iloc[0]
        frame.loc[frame.period.ge(target - 1), "observed"] = 99
        self.assertEqual(predict_ridge(frame, target).ridge.iloc[0], earlier)

    def test_netcdf_pilot_creates_matched_backtests_for_rain_and_heat(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            inputs = directory / "inputs"
            inputs.mkdir()
            targets = [pd.Period("2015-01", freq="M"), *pd.period_range("2023-01", "2025-12", freq="M"),
                       pd.Period("2026-11", freq="M")]
            forecast_dataset(targets).to_netcdf(inputs / "test-c3s.nc")
            observed = pd.period_range("2010-01", "2026-10", freq="M")
            rows = [("A", "Tỉnh thử nghiệm", month.year, month.month, indicator, 2 + index % 9)
                    for indicator in ("rain", "heat") for index, month in enumerate(observed)]
            pd.DataFrame(rows, columns=["region_id", "region", "year", "month", "indicator", "value"]).to_csv(
                directory / "monthly.csv", index=False
            )
            provinces = gpd.GeoDataFrame({"region_id": ["A"], "region": ["Tỉnh thử nghiệm"]},
                                         geometry=[box(0, 0, 1, 1)], crs="EPSG:4326")
            (directory / "provinces.geojson").write_text(provinces.to_json(), encoding="utf-8")
            metadata = {"first_year": 2010, "complete_last_year": 2025}
            (directory / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            args = ["weather.c3s", "--data-dir", str(directory), "--input-dir", str(inputs), "--province", "Tỉnh thử nghiệm"]
            with patch("sys.argv", args):
                main()
            output = json.loads((directory / C3S_RESULT).read_text(encoding="utf-8"))
            self.assertEqual(set(output["indicators"]), {"rain", "heat"})
            for result in output["indicators"].values():
                self.assertEqual(result["test_count"], 36)
                self.assertEqual(result["matched_months"], result["planned_months"])
                self.assertEqual(len(result["forecasts"]), 1)
                self.assertEqual(result["forecasts"][0]["period"], "2026-11")
                for metric in result["metrics"]:
                    key = metric["model"]
                    errors = [abs(item[key] - item["observed"]) for item in result["backtest"]]
                    self.assertAlmostEqual(metric["mae"], sum(errors) / len(errors))


if __name__ == "__main__":
    unittest.main()
