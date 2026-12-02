"""Mann–Kendall and Theil–Sen calculations for annual series."""

import numpy as np
import pandas as pd
from scipy.stats import norm, theilslopes


def annual_trend(series: pd.DataFrame) -> dict:
    valid = series[["year", "value"]].dropna().sort_values("year")
    years = valid["year"].to_numpy(dtype=float)
    values = valid["value"].to_numpy(dtype=float)
    count = len(values)
    result = {
        "n_years": count,
        "first_year": int(years[0]) if count else None,
        "last_year": int(years[-1]) if count else None,
        "slope": None,
        "intercept": None,
        "slope_low": None,
        "slope_high": None,
        "p_value": None,
        "lag1_r": None,
        "serial_correlation_flag": False,
    }
    if count < 4:
        return result
    if len(np.unique(years)) != count:
        raise ValueError("Mann–Kendall expects one value per year.")

    i, j = np.triu_indices(count, k=1)
    score = np.sign(values[j] - values[i]).sum()
    _, ties = np.unique(values, return_counts=True)
    variance = (
        count * (count - 1) * (2 * count + 5)
        - np.sum(ties * (ties - 1) * (2 * ties + 5))
    ) / 18
    z = (score - np.sign(score)) / np.sqrt(variance) if variance else 0
    result["p_value"] = float(2 * norm.sf(abs(z)))

    fit = theilslopes(values, years)
    result.update(slope=float(fit.slope), intercept=float(fit.intercept),
                  slope_low=float(fit.low_slope), slope_high=float(fit.high_slope))

    residuals = values - fit.intercept - fit.slope * years
    adjacent = np.diff(years) == 1
    before, after = residuals[:-1][adjacent], residuals[1:][adjacent]
    if len(before) >= 8 and min(before.std(), after.std()) > 1e-10:
        correlation = float(np.corrcoef(before, after)[0, 1])
        result["lag1_r"] = correlation
        result["serial_correlation_flag"] = abs(correlation) > 1.96 / np.sqrt(len(before))
    return result
