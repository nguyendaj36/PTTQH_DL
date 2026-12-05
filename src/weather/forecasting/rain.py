"""Backtest and predict monthly heavy-rain days."""

import pandas as pd

from weather.forecasting.calendar import LATEST_LAG, available_through, backtest_periods
from weather.forecasting.results import records
from weather.settings import NATIONAL_ID
from weather.trends import annual_trend


MODEL_LABELS = {
    "seasonal": "Trung vị theo mùa",
    "basic": "Gradient boosting cơ bản",
    "trend": "Gradient boosting có độ dốc Sen",
}
TREND_WINDOW = 10
MIN_TREND_YEARS = 7
RAIN_LAGS = (2, 3, 4, 12)
BASE_FEATURES = ["region_id", "month", "lag_2", "lag_3", "lag_12", "mean_3_months"]


def feature_table(
    monthly: pd.DataFrame, annual: pd.DataFrame, last_full_year: int, target: pd.Period,
) -> pd.DataFrame:
    monthly = monthly.loc[monthly.indicator.eq("rain") & monthly.region_id.ne(NATIONAL_ID)].copy()
    monthly["period"] = pd.PeriodIndex.from_fields(year=monthly.year, month=monthly.month, freq="M")
    values = monthly.set_index(["region_id", "period"])["value"]
    if not values.index.is_unique:
        raise ValueError("monthly.csv có dòng mưa lớn trùng tỉnh và tháng.")
    values = values.loc[values.index.get_level_values("period") <= target].dropna()
    if values.empty:
        raise ValueError("Không có dữ liệu mưa lớn trước tháng dự báo đã chọn.")

    regions = values.index.get_level_values("region_id").unique()
    periods = pd.period_range(values.index.get_level_values("period").min(), target, freq="M")
    calendar = pd.MultiIndex.from_product([regions, periods], names=["region_id", "period"])
    frame = values.reindex(calendar).rename("observed").reset_index()
    frame["month"] = frame.period.dt.month
    by_region = frame.groupby("region_id", sort=False)["observed"]
    for lag in RAIN_LAGS:
        frame[f"lag_{lag}"] = by_region.shift(lag)
    frame["mean_3_months"] = frame[["lag_2", "lag_3", "lag_4"]].mean(axis=1, skipna=False)

    years = frame.period - LATEST_LAG
    frame["trend_end_year"] = (years.dt.year - years.dt.month.ne(12)).clip(upper=last_full_year)
    annual = annual.loc[annual.indicator.eq("rain") & annual.region_id.isin(regions),
                        ["region_id", "year", "value"]].dropna()
    if annual.duplicated(["region_id", "year"]).any():
        raise ValueError("annual.csv có dòng mưa lớn trùng tỉnh và năm.")
    slopes = []
    for year in sorted(frame.trend_end_year.unique()):
        window = annual.loc[annual.year.between(year - TREND_WINDOW + 1, year)]
        for region_id, series in window.groupby("region_id"):
            if len(series) >= MIN_TREND_YEARS:
                slopes.append((region_id, year, annual_trend(series)["slope"]))
    trends = pd.DataFrame(slopes, columns=["region_id", "trend_end_year", "sen_slope"])
    return frame.merge(trends, on=["region_id", "trend_end_year"], how="left", validate="many_to_one")


def predict_month(frame: pd.DataFrame, target: pd.Period) -> pd.DataFrame:
    from sklearn.ensemble import HistGradientBoostingRegressor

    history = frame.loc[frame.period.le(available_through(target)) & frame.observed.notna()]
    if history.period.nunique() < 12:
        raise ValueError(f"Cần ít nhất 12 tháng quan sát khả dụng để dự báo {target}.")
    by_month = history.groupby(["region_id", "month"])["observed"]
    median = by_month.median().rename("seasonal")
    monthly_rank = by_month.mean().groupby(level="region_id").rank(ascending=False, method="first")
    wet = monthly_rank.le(6).rename("wet")
    current = (frame.loc[frame.period.eq(target)]
               .join(median, on=["region_id", "month"]).join(wet, on=["region_id", "month"]))
    current["wet"] = current.wet.eq(True)
    latest = history.groupby("region_id").period.max().astype(str)
    current["latest_observed"] = current.region_id.map(latest)

    features = [*BASE_FEATURES, "sen_slope"]
    categories = {"region_id": pd.CategoricalDtype(history.region_id.unique()),
                  "month": pd.CategoricalDtype(range(1, 13))}
    train_x = history[features].astype(categories)
    predict_x = current[features].astype(categories)
    for key, columns in [("basic", BASE_FEATURES), ("trend", features)]:
        model = HistGradientBoostingRegressor(
            loss="absolute_error", categorical_features="from_dtype", max_leaf_nodes=15,
            max_iter=80, early_stopping=False, random_state=42,
        )
        model.fit(train_x[columns], history.observed)
        current[key] = model.predict(predict_x[columns]).clip(0, target.days_in_month)
    return current


def score_backtest(backtest: pd.DataFrame) -> tuple[list[dict], str, int]:
    errors = backtest[list(MODEL_LABELS)].sub(backtest.observed, axis=0).abs()
    overall = errors.mean()
    wet = errors.loc[backtest.wet].mean()
    by_year = errors.groupby(backtest.period.dt.year).mean()
    metrics = [{"model": name, "mae": float(overall[name]),
                "wet_mae": float(wet[name]) if pd.notna(wet[name]) else None}
               for name in MODEL_LABELS]
    wins = int((by_year.trend < by_year.basic).sum())
    if (overall.trend < min(overall.basic, overall.seasonal)
            and wins > len(by_year) / 2 and wet.trend <= wet.basic):
        selected = "trend"
    else:
        selected = "basic" if overall.basic < overall.seasonal else "seasonal"
    return metrics, selected, wins


def run_forecast(
    monthly: pd.DataFrame, annual: pd.DataFrame, metadata: dict, target: pd.Period, test_years: int,
) -> dict:
    from threadpoolctl import threadpool_limits

    last_full_year = metadata["complete_last_year"]
    frame = feature_table(monthly, annual, last_full_year, target)
    periods = backtest_periods(last_full_year, target, test_years)
    if frame.period.min() > available_through(periods[0]) - 11:
        raise ValueError("Dữ liệu trước giai đoạn kiểm thử chưa đủ 12 tháng.")
    with threadpool_limits(limits=4, user_api="openmp"):
        backtest = pd.concat([predict_month(frame, month) for month in periods], ignore_index=True)
        current = predict_month(frame, target)
    backtest = backtest.dropna(subset=["observed", *MODEL_LABELS])
    if backtest.period.nunique() != len(periods):
        raise ValueError("Thiếu tháng có đủ dữ liệu đối chiếu trong giai đoạn kiểm thử.")
    metrics, selected, trend_wins = score_backtest(backtest)
    return {
        "analysis_end_date": metadata["analysis_end_date"],
        "target": str(target),
        "selected_model": selected,
        "test_start": str(periods[0]), "test_end": str(periods[-1]),
        "test_count": len(backtest), "wet_count": int(backtest.wet.sum()),
        "test_years": test_years, "trend_wins": trend_wins,
        "metrics": metrics,
        "forecasts": records(current, ["region_id", "period", "latest_observed", "sen_slope", *MODEL_LABELS]),
        "backtest": records(backtest, ["region_id", "period", "observed", *MODEL_LABELS]),
    }
