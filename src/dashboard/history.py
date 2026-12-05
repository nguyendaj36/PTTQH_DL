"""Render observed weather by indicator and time period."""

import pandas as pd
import streamlit as st

from dashboard.charts import (
    LABELS, annual_chart, monthly_chart, province_map, render_chart, seasonal_chart, storm_map, unit,
)
from dashboard.data import load_table, with_month_period
from weather.settings import NATIONAL_ID, STORM_DISTANCE_KM, STORM_WIND_KT
from weather.trends import annual_trend


def select_month(
    label: str, options: pd.PeriodIndex, key: str, *, prefer_latest: bool = False,
) -> pd.Period:
    year_key, month_key = f"{key}-year", f"{key}-month"
    years = options.year.unique().tolist()
    default = options[-1] if prefer_latest else options[0]
    if st.session_state.get(year_key) not in years:
        st.session_state[year_key] = default.year
        st.session_state[month_key] = default.month

    with st.container(width=235):
        st.markdown(f"**{label}**")
        month_column, year_column = st.columns(2, gap="small")
        year = year_column.selectbox("Năm", years, key=year_key, required=True)
        months = options[options.year == year].month.tolist()
        if st.session_state.get(month_key) not in months:
            st.session_state[month_key] = months[-1] if prefer_latest else months[0]
        month = month_column.selectbox(
            "Tháng", months, key=month_key, format_func=lambda value: f"{value:02d}", required=True,
        )
    return pd.Period(year=year, month=month, freq="M")


def select_period(available: pd.PeriodIndex, indicator: str) -> tuple[pd.Period, pd.Period]:
    with st.container(horizontal=True, gap="large"):
        start = select_month("Bắt đầu", available, f"start-{indicator}")
        calendar = pd.period_range(start, available[-1], freq="M")
        missing = calendar.difference(available)
        limit = missing[0] - 1 if len(missing) else available[-1]
        end = select_month("Kết thúc", calendar[calendar <= limit], f"end-{indicator}", prefer_latest=True)
    if len(missing):
        st.info(f"Dữ liệu liên tục đến {limit:%m/%Y}. Thiếu dữ liệu tháng {missing[0]:%m/%Y}. "
                "Có thể chọn tháng bắt đầu sau mốc này để xem giai đoạn tiếp theo.")
    elif end == limit:
        st.info(f"Dữ liệu dừng ở {limit:%m/%Y}. Đây là tháng cuối có số liệu cho lựa chọn này.")
    else:
        st.caption(f"Tháng cuối có thể chọn: {limit:%m/%Y}.")
    return start, end


def show_trend(result: dict, indicator: str) -> None:
    if result["p_value"] is None:
        st.caption("Cần ít nhất 4 năm đủ 12 tháng và có số liệu hợp lệ để tính xu hướng.")
        return
    columns = st.columns(3)
    columns[0].metric("Số năm hợp lệ", result["n_years"])
    columns[1].metric("Độ dốc Sen / năm", f'{result["slope"]:+.3f} {unit(indicator)}')
    columns[2].metric("p-value Mann–Kendall", f'{result["p_value"]:.3g}')
    if result["serial_correlation_flag"]:
        st.caption("Phần dư có dấu hiệu tự tương quan. Diễn giải p-value theo hướng thăm dò.")


def indicator_page(indicator: str, annual: pd.DataFrame, monthly: pd.DataFrame, metadata: dict) -> None:
    st.header(LABELS[indicator])
    monthly = with_month_period(monthly.loc[monthly["indicator"].eq(indicator)])
    source = metadata["sources"][indicator]
    region_id = NATIONAL_ID
    if indicator != "storm" and not monthly.empty:
        names = monthly.drop_duplicates("region_id").set_index("region_id")["region"].str.strip().to_dict()
        region_id = st.selectbox(
            "Địa phương trong biểu đồ", list(names), format_func=names.get,
            key=f"region-{indicator}", width=195, required=True,
        )
    observed = monthly.loc[monthly["region_id"].eq(region_id) & monthly["value"].notna()]
    available = pd.PeriodIndex(observed["period"].unique()).sort_values()
    if available.empty:
        st.info("Chưa có tháng nào đủ dữ liệu cho lựa chọn này.")
        st.markdown(f"Nguồn [{source['name']}]({source['url']})")
        return

    start, end = select_period(available, indicator)
    provisional_years = metadata.get("storm_quality", {}).get("provisional_years", []) if indicator == "storm" else []
    provisional_in_range = [year for year in provisional_years if start.year <= year <= end.year]
    if provisional_in_range:
        years = ", ".join(map(str, provisional_in_range))
        st.warning(f"Số liệu bão năm {years} có quỹ đạo sơ bộ từ NOAA IBTrACS và có thể được điều chỉnh. "
                   "Kiểm định xu hướng dùng các năm đủ 12 tháng có dữ liệu bão đã chốt.")
    selected_monthly = observed.loc[observed["period"].between(start, end)].sort_values("period")
    yearly = selected_monthly.groupby("year", as_index=False).agg(
        total=("value", "sum"), months=("month", "size"),
    )
    complete_last = metadata.get("complete_last_year", metadata["last_year"])
    full_years = yearly.loc[
        yearly["months"].eq(12) & yearly["year"].le(complete_last) & ~yearly["year"].isin(provisional_years),
        "year",
    ]
    annual = annual.loc[
        annual["indicator"].eq(indicator) & annual["region_id"].eq(region_id) & annual["year"].isin(full_years),
        ["year", "value"],
    ]
    yearly = yearly.merge(annual.rename(columns={"value": "annual_value"}), on="year", how="left")
    trend = annual_trend(annual)
    show_trend(trend, indicator)

    left, right = st.columns(2)
    with left:
        st.subheader("Biến động theo năm")
        render_chart(annual_chart(yearly, indicator, trend), f"annual-{indicator}")
        if yearly["annual_value"].isna().any():
            st.caption("Điểm hình thoi là tổng các tháng đã chọn trong năm.")
    with right:
        if len(selected_monthly) <= 12:
            st.subheader("Diễn biến theo tháng")
            render_chart(monthly_chart(selected_monthly, indicator), f"month-{indicator}")
        else:
            st.subheader("Tần suất trung bình theo tháng")
            render_chart(seasonal_chart(selected_monthly, indicator), f"month-{indicator}")

    if indicator == "storm":
        st.subheader("Đường đi của các cơn đủ điều kiện")
        st.caption(f"Mỗi mã cơn được đếm một lần nếu có điểm tâm cách đường bờ ≤ {STORM_DISTANCE_KM:g} km "
                   f"và gió duy trì ≥ {STORM_WIND_KT:g} knot. Điểm trên bản đồ là lần đầu đạt cả hai ngưỡng.")
        events = with_month_period(load_table("storm_events.csv"))
        events = events.loc[events["period"].between(start, end)]
        if events.empty:
            st.info("Không ghi nhận cơn bão đạt tiêu chí trong các tháng đã chọn.")
        else:
            st.caption(f"Số cơn đạt tiêu chí trong giai đoạn đã chọn: {len(events)}.")
        render_chart(storm_map(events), "storm-map")
    else:
        st.subheader("Phân bố theo tỉnh")
        display = st.radio("Cách tô màu", ["Số ngày trung bình/tháng", "Nhóm tần suất tương đối"], horizontal=True)
        map_months = monthly.loc[monthly["period"].between(start, end)]
        render_chart(province_map(map_months, len(selected_monthly), indicator, display), f"map-{indicator}")
        st.caption("Bản đồ dùng số ngày trung bình mỗi tháng trong giai đoạn đã chọn. "
                   "Màu xám biểu thị tỉnh thiếu số liệu trong ít nhất một tháng của giai đoạn.")
    st.markdown(f"Nguồn [{source['name']}]({source['url']})")
