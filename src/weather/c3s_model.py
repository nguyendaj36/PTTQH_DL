"""Compatibility imports for the C3S comparison helpers."""

from weather.forecasting.calibration import (
    C3S_FEATURES as C3S_FEATURES,
    PILOT_PROVINCES as PILOT_PROVINCES,
    STRONG_THRESHOLDS as STRONG_THRESHOLDS,
    baseline_for_month as baseline_for_month,
    predict_ridge as predict_ridge,
    run_c3s_comparison as run_c3s_comparison,
)
from weather.forecasting.results import C3S_RESULT as C3S_RESULT, load_c3s_result as load_c3s_result
