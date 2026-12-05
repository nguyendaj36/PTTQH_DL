"""Backtest and export monthly forecasts of heavy rain, heat, and nearshore storms."""

import argparse
import json
from pathlib import Path

import pandas as pd

from weather.forecasting.calendar import next_forecast_month, observed_months as observed_months
from weather.forecasting.heat import HEAT_MODEL_LABELS, predict_heat_month as predict_heat_month, run_heat_forecast
from weather.forecasting.rain import (
    MODEL_LABELS,
    feature_table as feature_table,
    predict_month as predict_month,
    run_forecast,
    score_backtest as score_backtest,
)
from weather.forecasting.results import FORECAST_FILES, load_forecast as load_forecast, write_result
from weather.forecasting.storm import STORM_MODEL_LABELS, run_storm_forecast
from weather.settings import PROCESSED


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=PROCESSED, help="Thư mục dữ liệu đã xử lý")
    parser.add_argument("--indicator", choices=FORECAST_FILES, default="rain",
                        help="Hiện tượng cần dự báo, mặc định là mưa lớn (rain)")
    parser.add_argument("--target", help="Tháng đích YYYY-MM; mặc định là tháng sau quan sát cuối cùng")
    parser.add_argument("--test-years", type=int, choices=(2, 3), default=3)
    args = parser.parse_args()
    directory = args.data_dir
    try:
        metadata_path = directory / "metadata.json"
        revision = metadata_path.stat().st_mtime_ns
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        monthly = pd.read_csv(directory / "monthly.csv", encoding="utf-8-sig")
        target = pd.Period(args.target, freq="M") if args.target else next_forecast_month(monthly, args.indicator)
        if args.indicator == "heat":
            result = run_heat_forecast(monthly, metadata, target, args.test_years)
            labels = HEAT_MODEL_LABELS
        elif args.indicator == "storm":
            result = run_storm_forecast(monthly, metadata, target, args.test_years)
            labels = STORM_MODEL_LABELS
        else:
            annual = pd.read_csv(directory / "annual.csv", encoding="utf-8-sig")
            result = run_forecast(monthly, annual, metadata, target, args.test_years)
            labels = MODEL_LABELS
        result["source_revision"] = revision
        if metadata_path.stat().st_mtime_ns != revision:
            raise ValueError("Dữ liệu vừa được cập nhật. Chạy lại dự báo với bộ dữ liệu mới.")
    except FileNotFoundError as error:
        parser.exit(1, f"Thiếu dữ liệu đầu vào ({error.filename}). Chạy python -m weather.prepare trước.\n")
    except ValueError as error:
        parser.exit(1, f"Không tạo được dự báo. {error}\n")

    output = directory / FORECAST_FILES[args.indicator]
    write_result(output, result)
    print(f"{target} · {labels[result['selected_model']]} · {output}")


if __name__ == "__main__":
    main()
