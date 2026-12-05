"""Compare a C3S-based Ridge correction with the existing seasonal forecasts."""

import pandas as pd

from weather.forecasting.calendar import available_through, backtest_periods, observed_months
from weather.forecasting.heat import HEAT_MEDIAN_YEARS
from weather.forecasting.results import records


C3S_FEATURES = ["c3s_days", "c3s_spread"]
STRONG_THRESHOLDS = {"rain": 1, "heat": 5}
PILOT_PROVINCES = ("Quảng Trị", "Nghệ An", "Bà Rịa–Vũng Tàu")


def baseline_for_month(observed: pd.DataFrame, target: pd.Period, indicator: str) -> pd.Series:
    same_month = observed.loc[observed.period.le(available_through(target)) & observed.month.eq(target.month)]
    if indicator == "heat":
        same_month = same_month.loc[same_month.year.ge(target.year - HEAT_MEDIAN_YEARS)]
    return same_month.groupby("region_id").value.median().rename("baseline")


def predict_ridge(frame: pd.DataFrame, target: pd.Period) -> pd.DataFrame:
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    columns = ["baseline", *C3S_FEATURES]
    history = frame.loc[frame.period.le(available_through(target)) & frame.observed.notna()]
    current = frame.loc[frame.period.eq(target), ["region_id", "period", "observed", *columns]].copy()
    current["ridge"] = float("nan")
    if history.empty or current.empty:
        return current

    known = current.region_id.isin(history.region_id)
    if known.any():
        model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
        model.fit(history[columns], history.observed - history.baseline)
        estimate = current.loc[known, "baseline"] + model.predict(current.loc[known, columns])
        current.loc[known, "ridge"] = estimate.clip(0, target.days_in_month)
    return current


def run_c3s_comparison(
    monthly: pd.DataFrame, features: pd.DataFrame, metadata: dict, indicator: str,
    target: pd.Period, test_years: int,
) -> dict:
    observed = observed_months(monthly, indicator)
    features = features.loc[features.indicator.eq(indicator) & features.period.le(target)].copy()
    if features.empty:
        raise ValueError(f"Chưa có dữ liệu C3S cho {indicator}.")
    baseline = pd.concat([
        baseline_for_month(observed, month, indicator).reset_index().assign(period=month)
        for month in sorted(features.period.unique())
    ], ignore_index=True)
    labels = observed[["region_id", "period", "value"]].rename(columns={"value": "observed"})
    frame = features.merge(baseline, on=["region_id", "period"], validate="one_to_one")
    frame = frame.merge(labels, on=["region_id", "period"], how="left", validate="one_to_one")
    frame = frame.dropna(subset=["baseline", *C3S_FEATURES])

    periods = backtest_periods(metadata["complete_last_year"], target, test_years)
    checked = pd.concat([predict_ridge(frame, period) for period in periods], ignore_index=True)
    checked = checked.dropna(subset=["observed", "ridge"])
    if checked.empty:
        raise ValueError(f"Chưa có cặp C3S {indicator} đối chiếu được từ {periods[0]} đến {periods[-1]}.")

    threshold = STRONG_THRESHOLDS[indicator]
    strong = checked.observed.ge(threshold)
    errors = checked[["baseline", "ridge"]].sub(checked.observed, axis=0)
    overall_mae = errors.abs().mean()
    strong_mae = errors.loc[strong].abs().mean()
    metrics = [{"model": name, "mae": float(overall_mae[name]),
                "strong_mae": float(strong_mae[name]) if strong.any() else None,
                "bias": float(errors[name].mean())} for name in errors]
    region_names = observed.drop_duplicates("region_id").set_index("region_id").region
    compared_regions = sorted(checked.region_id.unique())
    current = predict_ridge(frame, target).dropna(subset=["ridge"])
    current = current.loc[current.region_id.isin(compared_regions)]
    return {
        "target": str(target), "test_start": str(periods[0]), "test_end": str(periods[-1]),
        "test_count": len(checked), "matched_months": checked.period.nunique(), "planned_months": len(periods),
        "strong_count": int(strong.sum()), "strong_threshold": threshold,
        "regions": {region: region_names[region] for region in compared_regions},
        "metrics": metrics,
        "improved": bool(overall_mae.ridge < overall_mae.baseline and strong_mae.ridge < strong_mae.baseline),
        "forecasts": records(current, ["region_id", "period", "baseline", "ridge"]),
        "backtest": records(checked, ["region_id", "period", "observed", "baseline", "ridge"]),
    }
