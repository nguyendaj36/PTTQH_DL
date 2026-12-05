"""Read and write forecast results for a specific revision of processed data."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd


FORECAST_FILES = {"rain": "rain_forecast.json", "heat": "heat_forecast.json", "storm": "storm_forecast.json"}
C3S_RESULT = "c3s_ridge.json"


def records(data: pd.DataFrame, columns: list[str]) -> list[dict]:
    return json.loads(data[columns].assign(period=data.period.astype(str)).to_json(orient="records"))


def _load_current_result(directory: Path, filename: str) -> dict | None:
    path = directory / filename
    if path.is_file():
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("source_revision") == (directory / "metadata.json").stat().st_mtime_ns:
            return result
    return None


def load_forecast(directory: Path, indicator: str) -> dict | None:
    return _load_current_result(directory, FORECAST_FILES[indicator])


def load_c3s_result(directory: Path, indicator: str) -> dict | None:
    result = _load_current_result(directory, C3S_RESULT)
    return None if result is None else result["indicators"].get(indicator)


def write_result(output: Path, result: dict) -> None:
    with TemporaryDirectory(prefix=".forecast-", dir=output.parent) as temporary:
        staged = Path(temporary) / output.name
        staged.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        staged.replace(output)
