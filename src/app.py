"""Dashboard for the Vietnam extreme weather project."""

import streamlit as st

from dashboard.data import load_json, load_table
from dashboard.forecast import forecast_page
from dashboard.history import indicator_page
from dashboard.overview import overview
from dashboard.risk import priority_page
from weather.settings import PROCESSED


PAGES = {
    "Tổng quan": "overview",
    "Bão gần bờ": "storm",
    "Mưa lớn": "rain",
    "Nắng nóng": "heat",
    "Dự báo": "forecast",
    "Sàng lọc rủi ro": "priority",
}
REQUIRED_PROCESSED_FILES = (
    "metadata.json", "annual.csv", "monthly.csv", "trends.csv", "storm_events.csv",
    "storm_tracks.csv", "priority.csv", "provinces.geojson",
)


def main() -> None:
    st.set_page_config(page_title="Thời tiết cực đoan ở Việt Nam", layout="wide")
    missing = [name for name in REQUIRED_PROCESSED_FILES if not (PROCESSED / name).is_file()]
    if missing:
        st.header("Thời tiết cực đoan ở Việt Nam")
        st.info(
            "Bộ dữ liệu xử lý chưa đầy đủ. Tệp còn thiếu: " + ", ".join(missing)
            + ". Chạy lại `python -m weather.download` và `python -m weather.prepare` để tạo dữ liệu."
        )
        return
    metadata = load_json("metadata.json")
    annual = load_table("annual.csv")
    with st.sidebar:
        selected = st.radio("Phân tích theo chủ đề", list(PAGES))
        st.caption("Môn Phân tích và trực quan hóa dữ liệu")
    page = PAGES[selected]
    if page == "overview":
        overview(annual, metadata)
    elif page == "forecast":
        forecast_page(load_table("monthly.csv"), metadata)
    elif page == "priority":
        priority_page(metadata)
    else:
        indicator_page(page, annual, load_table("monthly.csv"), metadata)


if __name__ == "__main__":
    main()
