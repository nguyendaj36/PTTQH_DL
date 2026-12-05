"""Backtest and predict monthly hot days."""

import pandas as pd
from scipy.stats import theilslopes

from weather.forecasting.calendar import available_through, backtest_periods, observed_months
from weather.forecasting.results import records


HEAT_MODEL_LABELS = {
    "seasonal": "Trung vị theo mùa (toàn bộ lịch sử)",
    "recent10": "Trung vị theo mùa (10 năm gần nhất)",
    "trend": "Xu hướng Sen theo tỉnh và tháng",
}
HEAT_MEDIAN_YEARS = 10
HOT_MONTH_THRESHOLD = 5


def predict_heat_month(monthly: pd.DataFrame, target: pd.Period) -> pd.DataFrame:
    history = monthly.loc[monthly.period.le(available_through(target))]
    same_month = history.loc[history.month.eq(target.month)]
    groups = same_month.groupby("region_id")
    forecasts = groups.value.median().to_frame("seasonal")
    recent = same_month.loc[same_month.year.ge(target.year - HEAT_MEDIAN_YEARS)]
    forecasts["recent10"] = recent.groupby("region_id").value.median()

    trend = {}
    for region_id, series in groups:
        if len(series) >= 4:
            fit = theilslopes(series.value, series.year, method="joint")
            trend[region_id] = fit.intercept + fit.slope * target.year
    forecasts["trend"] = pd.Series(trend, dtype=float)
    latest = history.groupby("region_id").period.max().astype(str)
    return (forecasts.clip(0, target.days_in_month)
            .assign(period=target, latest_observed=latest).reset_index())


def run_heat_forecast(monthly: pd.DataFrame, metadata: dict, target: pd.Period, test_years: int) -> dict:
    frame = observed_months(monthly, "heat")
    if frame.duplicated(["region_id", "period"]).any():
        raise ValueError("monthly.csv có dòng nắng nóng trùng tỉnh và tháng.")
    periods = backtest_periods(metadata["complete_last_year"], target, test_years)
    simulated = pd.concat([predict_heat_month(frame, month) for month in periods], ignore_index=True)
    observed = frame.loc[frame.period.isin(periods), ["region_id", "period", "value"]]
    backtest = simulated.merge(observed.rename(columns={"value": "observed"}),
                               on=["region_id", "period"], validate="one_to_one")
    backtest = backtest.dropna(subset=list(HEAT_MODEL_LABELS))
    if backtest.period.nunique() != len(periods):
        raise ValueError("Thiếu tháng nắng nóng có đủ dữ liệu đối chiếu trong giai đoạn kiểm thử.")
    current = predict_heat_month(frame, target)
    if not current.recent10.notna().any():
        raise ValueError("Chưa có lịch sử nắng nóng cùng tháng trong 10 năm gần nhất để dự báo.")

    errors = backtest[list(HEAT_MODEL_LABELS)].sub(backtest.observed, axis=0).abs()
    hot_months = backtest.observed.ge(HOT_MONTH_THRESHOLD)
    hot_mae = errors.loc[hot_months].mean()
    metrics = [{"model": name, "mae": float(errors[name].mean()),
                "hot_mae": float(hot_mae[name]) if pd.notna(hot_mae[name]) else None}
               for name in HEAT_MODEL_LABELS]
    return {
        "analysis_end_date": metadata["analysis_end_date"],
        "target": str(target), "selected_model": "recent10",
        "test_start": str(periods[0]), "test_end": str(periods[-1]),
        "test_count": len(backtest), "hot_count": int(hot_months.sum()),
        "hot_threshold": HOT_MONTH_THRESHOLD, "metrics": metrics,
        "forecasts": records(current, ["region_id", "period", "latest_observed", *HEAT_MODEL_LABELS]),
        "backtest": records(backtest, ["region_id", "period", "observed", *HEAT_MODEL_LABELS]),
    }
