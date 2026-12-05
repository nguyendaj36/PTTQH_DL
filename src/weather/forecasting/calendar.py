"""Select observed months and backtest periods without using future observations."""

import pandas as pd

from weather.settings import NATIONAL_ID


LATEST_LAG = 2


def available_through(target: pd.Period) -> pd.Period:
    # The preceding month is not fully published before the target month starts.
    return target - LATEST_LAG


def latest_complete_year(month: pd.Period) -> int:
    return month.year if month.month == 12 else month.year - 1


def observed_months(monthly: pd.DataFrame, indicator: str) -> pd.DataFrame:
    national = monthly.region_id.eq(NATIONAL_ID)
    scope = national if indicator == "storm" else ~national
    data = monthly.loc[monthly.indicator.eq(indicator) & scope & monthly.value.notna()]
    return data.assign(period=pd.PeriodIndex.from_fields(year=data.year, month=data.month, freq="M"))


def next_forecast_month(monthly: pd.DataFrame, indicator: str) -> pd.Period:
    data = observed_months(monthly, indicator)
    if data.empty:
        raise ValueError("Không có tháng quan sát cho hiện tượng đã chọn trong monthly.csv.")
    return data.period.max() + 1


def backtest_periods(last_full_year: int, target: pd.Period, test_years: int) -> pd.PeriodIndex:
    end_year = min(last_full_year, latest_complete_year(available_through(target)))
    start_year = end_year - test_years + 1
    return pd.period_range(f"{start_year}-01", f"{end_year}-12", freq="M")
