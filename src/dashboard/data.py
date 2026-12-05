"""Read and cache processed observations for the dashboard."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from weather.settings import PROCESSED


@st.cache_data
def read_json(path: Path, modified_at: int) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@st.cache_data
def read_table(path: Path, modified_at: int) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig")


def load_json(filename: str) -> dict:
    path = PROCESSED / filename
    return read_json(path, path.stat().st_mtime_ns)


def load_table(filename: str) -> pd.DataFrame:
    path = PROCESSED / filename
    return read_table(path, path.stat().st_mtime_ns)


def with_month_period(data: pd.DataFrame) -> pd.DataFrame:
    return data.assign(period=pd.PeriodIndex.from_fields(year=data["year"], month=data["month"], freq="M"))
