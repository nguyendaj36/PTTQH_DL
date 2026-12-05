import unittest

import pandas as pd
from threadpoolctl import threadpool_limits

from weather.forecast import HEAT_MODEL_LABELS, MODEL_LABELS, feature_table, next_forecast_month, observed_months
from weather.forecast import predict_heat_month, predict_month, run_forecast, run_heat_forecast, score_backtest
from weather.forecast import run_storm_forecast


def rainfall_history() -> tuple[pd.DataFrame, pd.DataFrame]:
    months = pd.period_range("2012-01", "2026-02", freq="M")
    monthly = pd.DataFrame([
        (region, period.year, period.month, (period.month - 1) / 3 + offset + (period.year - 2012) / 10)
        for region, offset in [("A", 0), ("B", 1)] for period in months
    ], columns=["region_id", "year", "month", "value"]).assign(indicator="rain")
    annual = monthly.groupby(["region_id", "year", "indicator"], as_index=False).value.sum()
    return monthly, annual


class RainForecastTest(unittest.TestCase):
    def setUp(self):
        self.monthly, self.annual = rainfall_history()
        self.target = pd.Period("2026-01", freq="M")

    def test_default_target_follows_last_observed_province_rain_month(self):
        extra = pd.DataFrame([
            ("A", 2026, 3, None, "rain"),
            ("VN", 2026, 4, 0, "rain"),
            ("A", 2026, 5, 2, "heat"),
        ], columns=self.monthly.columns)
        monthly = pd.concat([self.monthly, extra], ignore_index=True)
        self.assertEqual(next_forecast_month(monthly, "rain"), pd.Period("2026-03", freq="M"))
        self.assertEqual(next_forecast_month(monthly, "heat"), pd.Period("2026-06", freq="M"))

    def test_january_uses_only_released_annual_data_and_preserves_gaps(self):
        gap = self.monthly.region_id.eq("A") & self.monthly.year.eq(2025) & self.monthly.month.eq(10)
        monthly = self.monthly.loc[~gap]
        frame = feature_table(monthly, self.annual, 2025, self.target)
        row = frame.loc[frame.region_id.eq("A") & frame.period.eq(self.target)].iloc[0]

        self.assertEqual(row.trend_end_year, 2024)
        self.assertAlmostEqual(row.sen_slope, 1.2)
        self.assertAlmostEqual(row.lag_2, 10 / 3 + 1.3)
        self.assertTrue(pd.isna(row.lag_3))
        self.assertTrue(pd.isna(row.mean_3_months))

    def test_unreleased_updates_leave_forecast_unchanged(self):
        before = feature_table(self.monthly, self.annual, 2025, self.target)
        unpublished = self.monthly.year.ge(2026) | (self.monthly.year.eq(2025) & self.monthly.month.eq(12))
        self.monthly.loc[unpublished, "value"] += 8
        self.annual.loc[self.annual.year.ge(2025), "value"] += 80
        after = feature_table(self.monthly, self.annual, 2025, self.target)
        columns = ["sen_slope", "latest_observed", *MODEL_LABELS]
        with threadpool_limits(limits=4, user_api="openmp"):
            expected = predict_month(before, self.target)[columns]
            actual = predict_month(after, self.target)[columns]
        pd.testing.assert_frame_equal(expected, actual)

    def test_backtest_scores_same_pairs_and_excludes_unreleased_year(self):
        metadata = {"analysis_end_date": "2025-12-31", "complete_last_year": 2025}
        result = run_forecast(self.monthly, self.annual, metadata, self.target, test_years=2)

        self.assertEqual(result["test_start"], "2023-01")
        self.assertEqual(result["test_end"], "2024-12")
        self.assertEqual(result["test_count"], 48)
        self.assertEqual(result["wet_count"], 24)
        self.assertEqual({row["latest_observed"] for row in result["forecasts"]}, {"2025-11"})
        self.assertEqual({row["model"] for row in result["metrics"]}, set(MODEL_LABELS))

    def test_selection_requires_improvement_in_wet_months(self):
        data = pd.DataFrame({"period": pd.PeriodIndex(["2023-01", "2023-07", "2024-01", "2024-07"], freq="M"),
                             "wet": [False, True, False, True], "observed": [0, 0, 0, 0],
                             "seasonal": [3, 3, 3, 3], "basic": [2, 1, 2, 1], "trend": [0, 2, 0, 2]})
        self.assertEqual(score_backtest(data)[1], "basic")
        data.loc[data.wet, "trend"] = 1
        self.assertEqual(score_backtest(data)[1], "trend")

    def test_heat_prediction_uses_same_month_and_recent_ten_years(self):
        monthly = self.monthly.assign(indicator="heat")
        frame = observed_months(monthly, "heat")
        before = predict_heat_month(frame, self.target)
        frame.loc[frame.period.ge(pd.Period("2025-12", freq="M")), "value"] += 10
        pd.testing.assert_frame_equal(predict_heat_month(frame, self.target), before)
        province = before.set_index("region_id").loc["A"]
        self.assertAlmostEqual(province.seasonal, 0.65)
        self.assertAlmostEqual(province.recent10, 0.85)
        self.assertAlmostEqual(province.trend, 1.4)
        self.assertEqual(province.latest_observed, "2025-11")

    def test_heat_backtest_scores_the_same_hot_months(self):
        monthly = self.monthly.assign(indicator="heat")
        metadata = {"analysis_end_date": "2025-12-31", "complete_last_year": 2025}
        result = run_heat_forecast(monthly, metadata, self.target, test_years=2)
        self.assertEqual(result["selected_model"], "recent10")
        self.assertEqual(result["test_count"], 48)
        hot = [row for row in result["backtest"] if row["observed"] >= result["hot_threshold"]]
        self.assertEqual(result["hot_count"], len(hot))
        self.assertEqual({row["model"] for row in result["metrics"]}, set(HEAT_MODEL_LABELS))
        for score in result["metrics"]:
            key = score["model"]
            self.assertAlmostEqual(score["hot_mae"], sum(abs(row["observed"] - row[key]) for row in hot) / len(hot))


class StormForecastTest(unittest.TestCase):
    def setUp(self):
        months = pd.period_range("2015-01", "2026-11", freq="M")
        self.monthly = pd.DataFrame([
            ("VN", month.year, month.month, int(month.month == 8 or (month.month == 11 and month.year % 2 == 0)))
            for month in months
        ], columns=["region_id", "year", "month", "value"]).assign(indicator="storm")
        self.monthly.loc[self.monthly.year.isin([2022, 2026]) & self.monthly.month.eq(11), "value"] = float("nan")
        self.metadata = {"analysis_end_date": "2026-10-31", "complete_last_year": 2025,
                         "storm_quality": {"provisional_years": [2024, 2026]}}
        self.target = pd.Period("2026-11", freq="M")

    def test_storm_target_uses_latest_national_month_and_skips_missing_month(self):
        extra = pd.DataFrame([{"region_id": "A", "year": 2026, "month": 12, "value": 1, "indicator": "storm"}])
        self.assertEqual(next_forecast_month(pd.concat([self.monthly, extra]), "storm"), self.target)

    def test_storm_backtest_excludes_provisional_and_incomplete_years(self):
        result = run_storm_forecast(self.monthly, self.metadata, self.target, test_years=2)
        self.assertEqual(result["tested_years"], [2023, 2025])
        self.assertEqual(result["test_count"], 24)
        self.assertEqual(result["forecast"]["eligible_years"], 9)
        self.assertEqual(result["forecast"]["storm_years"], 3)
        self.assertAlmostEqual(result["forecast"]["seasonal"], 4 / 11)
        self.assertAlmostEqual(result["backtest"][0]["seasonal"], 1 / 9)
        for metric in result["metrics"]:
            squared = [(row[metric["model"]] - row["observed"]) ** 2 for row in result["backtest"]]
            self.assertAlmostEqual(metric["brier"], sum(squared) / len(squared))
        excluded = self.monthly.year.isin([2022, 2024, 2026]) & self.monthly.value.notna()
        self.monthly.loc[excluded, "value"] += 3
        self.assertEqual(run_storm_forecast(self.monthly, self.metadata, self.target, test_years=2), result)


if __name__ == "__main__":
    unittest.main()
