"""Backtest and predict the probability of nearshore storms by month."""

import numpy as np
import pandas as pd

from weather.forecasting.calendar import observed_months
from weather.forecasting.results import records


STORM_MODEL_LABELS = {"seasonal": "Tần suất cùng tháng có làm trơn", "logistic": "Hồi quy logistic theo mùa"}


def seasonal_cycle(months) -> np.ndarray:
    angle = 2 * np.pi * np.asarray(months) / 12
    return np.column_stack([np.sin(angle), np.cos(angle)])


def storm_probability_profile(history: pd.DataFrame) -> pd.DataFrame:
    from sklearn.linear_model import LogisticRegression

    if history.observed.nunique() < 2:
        raise ValueError("Cần lịch sử gồm cả tháng có bão lẫn tháng không có bão để so sánh hai mô hình.")
    profile = history.groupby("month")["observed"].agg(storm_years="sum", eligible_years="size")
    profile["seasonal"] = (profile.storm_years + 1) / (profile.eligible_years + 2)
    logistic = LogisticRegression().fit(seasonal_cycle(history.month), history.observed)
    profile["logistic"] = logistic.predict_proba(seasonal_cycle(profile.index))[:, 1]
    return profile


def run_storm_forecast(monthly: pd.DataFrame, metadata: dict, target: pd.Period, test_years: int) -> dict:
    frame = observed_months(monthly, "storm")
    if frame.period.duplicated().any():
        raise ValueError("monthly.csv có dòng số bão gần bờ trùng tháng.")
    provisional = metadata.get("storm_quality", {}).get("provisional_years", [])
    available = frame.loc[frame.year.lt(target.year) & frame.year.le(metadata["complete_last_year"])
                          & ~frame.year.isin(provisional)]
    complete = available.groupby("year").period.transform("size").eq(12)
    history = available.loc[complete].assign(observed=lambda data: data.value.ge(1).astype(int))
    years = sorted(map(int, history.year.unique()))
    if len(years) <= test_years:
        raise ValueError("Cần thêm năm đủ 12 tháng đã chốt để dự báo và kiểm thử bão gần bờ.")

    tested_years = years[-test_years:]
    parts = []
    for year in tested_years:
        probabilities = storm_probability_profile(history.loc[history.year.lt(year)])
        checked = history.loc[history.year.eq(year)].join(probabilities[list(STORM_MODEL_LABELS)], on="month")
        parts.append(checked)
    backtest = pd.concat(parts).sort_values("period")
    brier = backtest[list(STORM_MODEL_LABELS)].sub(backtest.observed, axis=0).pow(2).mean()
    profile = storm_probability_profile(history).reset_index()
    return {
        "analysis_end_date": metadata["analysis_end_date"],
        "target": str(target), "selected_model": "seasonal",
        "latest_observed": str(frame.loc[frame.period.lt(target), "period"].max()),
        "training_years": years, "tested_years": tested_years,
        "test_count": len(backtest), "event_month_count": int(backtest.observed.sum()),
        "metrics": [{"model": name, "brier": float(brier[name])} for name in STORM_MODEL_LABELS],
        "forecast": profile.loc[profile.month.eq(target.month)].to_dict(orient="records")[0],
        "seasonal_profile": profile.to_dict(orient="records"),
        "backtest": records(backtest, ["period", "observed", *STORM_MODEL_LABELS]),
    }
