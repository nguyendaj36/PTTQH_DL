"""Dashboard for the Vietnam extreme weather project."""

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from weather.settings import HEAT_THRESHOLD, NATIONAL_ID, PROCESSED, RAIN_THRESHOLD
from weather.settings import STORM_DISTANCE_KM, STORM_WIND_KT
from weather.trends import annual_trend


PAGES = {
    "Tổng quan": "overview",
    "Bão gần bờ": "storm",
    "Mưa lớn": "rain",
    "Nắng nóng": "heat",
    "Sàng lọc rủi ro": "priority",
}
REQUIRED_PROCESSED_FILES = (
    "metadata.json", "annual.csv", "monthly.csv", "trends.csv", "storm_events.csv",
    "storm_tracks.csv", "priority.csv", "provinces.geojson",
)
LABELS = {
    "storm": "Bão gần bờ",
    "rain": f"Mưa lớn ≥ {RAIN_THRESHOLD:g} mm",
    "heat": f"Nhiệt độ tối đa ≥ {HEAT_THRESHOLD:g}°C",
}
COLORS = {"storm": "#176D70", "rain": "#206CA5", "heat": "#B54A2B"}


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


def unit(indicator: str) -> str:
    return "cơn" if indicator == "storm" else "ngày"


def chart_style(figure: go.Figure, height: int = 340) -> go.Figure:
    figure.update_layout(
        template="plotly_white", height=height, margin=dict(t=16, b=12, l=18, r=12),
        font=dict(color="#143235"), paper_bgcolor="rgba(0,0,0,0)",
    )
    return figure


def map_style(figure: go.Figure, center: dict, zoom: float, height: int = 540) -> go.Figure:
    figure.update_layout(
        map=dict(style="white-bg", center=center, zoom=zoom),
        margin=dict(l=0, r=0, t=3, b=3), height=height,
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return figure


def render_chart(figure: go.Figure, key: str) -> None:
    st.plotly_chart(figure, width="stretch", key=key, config={"displaylogo": False})


def with_month_period(data: pd.DataFrame) -> pd.DataFrame:
    return data.assign(period=pd.PeriodIndex.from_fields(year=data["year"], month=data["month"], freq="M"))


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


def annual_chart(yearly: pd.DataFrame, indicator: str, trend: dict) -> go.Figure:
    figure = go.Figure(go.Scatter(
        x=yearly["year"], y=yearly["annual_value"], mode="lines+markers", name="Năm đầy đủ",
        line=dict(color=COLORS[indicator], width=3), connectgaps=False,
    ))
    partial = yearly.loc[yearly["annual_value"].isna()]
    if not partial.empty:
        figure.add_scatter(
            x=partial["year"], y=partial["total"], mode="markers", name="Tổng các tháng đã chọn",
            marker=dict(color=COLORS[indicator], symbol="diamond-open", size=10),
            customdata=partial["months"],
            hovertemplate="%{x:d}<br>%{y:.2f} " + unit(indicator) + " trong %{customdata} tháng<extra></extra>",
        )
    if trend["slope"] is not None:
        years = [trend["first_year"], trend["last_year"]]
        fitted = [trend["intercept"] + trend["slope"] * year for year in years]
        figure.add_scatter(
            x=years, y=fitted, mode="lines", name="Độ dốc Sen",
            line=dict(color="#526C71", dash="dot"),
        )
    figure.update_xaxes(title="Năm", tickformat="d")
    figure.update_yaxes(title=unit(indicator).capitalize(), rangemode="tozero")
    figure.update_layout(legend=dict(orientation="h", y=1.12))
    return chart_style(figure)


def monthly_chart(monthly: pd.DataFrame, indicator: str) -> go.Figure:
    figure = px.line(
        monthly, x=monthly["period"].dt.to_timestamp(), y="value", markers=True,
        color_discrete_sequence=[COLORS[indicator]],
    )
    figure.update_traces(hovertemplate="%{x|%m/%Y}<br>%{y:.2f} " + unit(indicator) + "<extra></extra>")
    figure.update_xaxes(title="Tháng/năm", tickformat="%m/%Y", dtick="M1")
    figure.update_yaxes(title=unit(indicator).capitalize(), rangemode="tozero")
    return chart_style(figure)


def seasonal_chart(monthly: pd.DataFrame, indicator: str) -> go.Figure:
    monthly_mean = monthly.groupby("month", as_index=False)["value"].mean()
    figure = px.bar(monthly_mean, x="month", y="value", color_discrete_sequence=[COLORS[indicator]])
    figure.update_xaxes(title="Tháng", tickmode="linear", dtick=1)
    figure.update_yaxes(title=f"Trung bình ({unit(indicator)})")
    return chart_style(figure)


def province_outline(areas: dict) -> go.Choroplethmap:
    return go.Choroplethmap(
        geojson=areas, locations=[f["properties"]["region_id"] for f in areas["features"]],
        featureidkey="properties.region_id", z=[0] * len(areas["features"]),
        colorscale=[[0, "#E1EBE9"], [1, "#E1EBE9"]],
        showscale=False, marker_line_color="#FFFFFF", marker_line_width=0.7, hoverinfo="skip",
    )


def province_map(monthly: pd.DataFrame, month_count: int, indicator: str, display: str) -> go.Figure:
    provinces = monthly.loc[monthly["region_id"].ne(NATIONAL_ID)]
    values = provinces.groupby(["region_id", "region"], as_index=False).agg(
        value=("value", "mean"), observed_months=("value", "count"),
    )
    values = values.loc[values["observed_months"].eq(month_count)]
    areas = load_json("provinces.geojson")
    figure = go.Figure(province_outline(areas))
    if values.empty:
        return map_style(figure, {"lon": 107.1, "lat": 16.1}, 4.1)
    groups = display == "Nhóm tần suất tương đối"
    data = values["value"]
    colorbar = dict(title="Ngày / tháng", thickness=12)
    palette = "Blues" if indicator == "rain" else "Oranges"
    extra = {}
    if groups:
        rank = (data.rank(method="average") - 0.5) / len(data)
        data = (rank * 3).astype(int) + 1
        colorbar = dict(
            title="Tần suất", tickvals=[1, 2, 3], ticktext=["Thấp", "Vừa", "Cao"], thickness=12,
        )
        palette = [[0, "#CEE5DF"], [0.33, "#CEE5DF"], [0.33, "#66ACA5"],
                   [0.66, "#66ACA5"], [0.66, "#115956"], [1, "#115956"]]
        extra = dict(zmin=0.5, zmax=3.5)
    figure.add_trace(go.Choroplethmap(
        geojson=areas, locations=values["region_id"], featureidkey="properties.region_id",
        z=data, colorscale=palette, colorbar=colorbar, text=values["region"],
        customdata=values["value"], hovertemplate="%{text}<br>%{customdata:.2f} ngày/tháng<extra></extra>",
        marker_line_color="#FFFFFF", marker_line_width=0.5, **extra,
    ))
    return map_style(figure, {"lon": 107.1, "lat": 16.1}, 4.1)


def storm_map(events: pd.DataFrame) -> go.Figure:
    figure = go.Figure(province_outline(load_json("provinces.geojson")))
    tracks = load_table("storm_tracks.csv")
    tracks = tracks[tracks["storm_id"].isin(events["storm_id"])]
    latitudes, longitudes = [], []
    for _, track in tracks.groupby("storm_id"):
        latitudes.extend([*track["lat"], None])
        longitudes.extend([*track["lon"], None])
    figure.add_trace(go.Scattermap(
        lat=latitudes, lon=longitudes, mode="lines", line=dict(color="#218B8788", width=1.4),
        hoverinfo="skip", name="Quỹ đạo",
    ))
    track_type = events.get("track_type", pd.Series("MAIN", index=events.index))
    figure.add_trace(go.Scattermap(
        lat=events["lat"], lon=events["lon"], mode="markers",
        marker=dict(color="#9A412C", size=7), name="Điểm đạt điều kiện đầu tiên",
        text=events["name"].fillna("Không đặt tên"), customdata=events[["year", "wind_kt", "distance_km"]],
        hovertext=track_type.map({"MAIN": "Quỹ đạo chính", "PROVISIONAL": "Sơ bộ", "US-PROVISIONAL": "Sơ bộ"}),
        hovertemplate="%{text} · %{customdata[0]}<br>%{customdata[1]} knot · %{customdata[2]:.0f} km"
                      "<br>%{hovertext}<extra></extra>",
    ))
    figure.update_layout(legend=dict(orientation="h", y=0.04, bgcolor="#FFFFFFDD"))
    return map_style(figure, {"lon": 109.2, "lat": 16.2}, 4)


def overview(annual: pd.DataFrame, metadata: dict) -> None:
    st.header("Thời tiết cực đoan ở Việt Nam")
    st.caption("Bão gần bờ, mưa lớn và nắng nóng trong dữ liệu lịch sử")
    first, last = metadata["first_year"], metadata["last_year"]
    st.write(f"Giai đoạn {first}–{last} · {metadata['province_count']} đơn vị theo bộ địa giới cố định "
             f"năm {metadata['boundary_year']}")
    st.caption("Ngày dữ liệu chung mới nhất: " + metadata.get("analysis_end_date", f"{last}-12-31"))
    if metadata.get("partial_year"):
        st.warning(
            f"Năm {last} mới là số liệu lũy kế đến ngày {metadata['analysis_end_date']}. "
            f"Xu hướng, so sánh giai đoạn và điểm sàng lọc chỉ dùng các năm đầy đủ đến "
            f"{metadata['complete_last_year']}."
        )
    coverage = metadata.get("source_coverage", {})
    if coverage:
        st.caption("Ngày mới nhất từng nguồn: " + " · ".join(
            f"{metadata['sources'][key]['name']}: {date}" for key, date in coverage.items()
        ))
    national = annual[annual["region_id"].eq(NATIONAL_ID)]
    provisional_years = metadata.get("storm_quality", {}).get("provisional_years", [])
    columns = st.columns(3)
    for column, indicator in zip(columns, ["storm", "rain", "heat"]):
        values = national[national["indicator"].eq(indicator)]
        values = values.loc[values["year"].le(metadata.get("complete_last_year", last))]
        if indicator == "storm":
            values = values.loc[~values["year"].isin(provisional_years)]
        mean = values["value"].mean()
        column.metric(LABELS[indicator], f"{mean:.1f} {unit(indicator)} / năm" if pd.notna(mean) else "Thiếu dữ liệu")
        if pd.notna(mean):
            column.caption(f"Trung bình các năm hợp lệ từ {int(values['year'].min())} đến {int(values['year'].max())}")
    st.subheader("Xu hướng toàn kỳ")
    table = load_table("trends.csv").copy()
    table["indicator"] = table["indicator"].map(LABELS)
    kinds = ["indicator", "n_years", "slope", "p_value"]
    st.table(table[kinds].round({"slope": 4, "p_value": 4}).rename(columns={
        "indicator": "Chỉ số", "n_years": "Số năm", "slope": "Độ dốc Sen", "p_value": "p-value",
    }), hide_index=True, border="horizontal")
    st.caption("Độ dốc có đơn vị cơn hoặc ngày trên năm, tùy chỉ số. "
               "Vào từng mục để xem biểu đồ, điều kiện lọc và nguồn.")
    with st.expander("Dữ liệu và phương pháp"):
        for key, source in metadata["sources"].items():
            if key == "flood":
                continue
            st.markdown(f"[{source['name']}]({source['url']})")
            if source.get("access"):
                st.caption(f"Bản truy cập dữ liệu: {source['access']}")
            if source.get("catalog"):
                st.caption(f"Danh mục dữ liệu: {source['catalog']}")
        st.write("Bản đồ tổng hợp theo diện tích ô lưới giao với từng vùng. "
                 "Nhóm tần suất mô tả các hiện tượng ghi nhận trong dữ liệu lịch sử.")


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


def priority_page(metadata: dict) -> None:
    st.header("Sàng lọc rủi ro theo tỉnh")
    indicator = st.selectbox("Hiện tượng", list(LABELS), format_func=LABELS.get, width=235, required=True)
    st.caption("Tần suất các năm đủ dữ liệu "
               "và mật độ dân số WorldPop 2020. "
               "Điểm dùng để so sánh tương đối giữa các tỉnh trong dữ liệu.")
    if indicator == "storm" and metadata.get("storm_quality", {}).get("provisional_years"):
        st.caption("Tần suất bão dùng các năm đủ 12 tháng có dữ liệu đã chốt.")
    scores = load_table("priority.csv")
    selected = scores[scores["indicator"].eq(indicator)]
    areas = load_json("provinces.geojson")
    figure = go.Figure(province_outline(areas))
    figure.add_trace(go.Choroplethmap(
        geojson=areas, featureidkey="properties.region_id", locations=selected["region_id"],
        z=selected["score"], zmin=0, zmax=100, colorscale="YlOrRd",
        marker_line_color="white", marker_line_width=0.6, colorbar=dict(title="Điểm", thickness=12),
        text=selected["region"], customdata=selected[["frequency", "population_density_2020"]],
        hovertemplate="%{text}<br>Điểm %{z:.1f}/100<br>Tần suất %{customdata[0]:.1f}/năm"
                      "<br>Mật độ %{customdata[1]:.0f} người/km²<extra></extra>",
    ))
    left, right = st.columns([3, 2])
    with left:
        render_chart(map_style(figure, {"lon": 107.1, "lat": 16.1}, 4.1), "priority-map")
    with right:
        st.subheader("Điểm theo tỉnh")
        columns = {"region": "Tỉnh", "score": "Điểm / 100", "priority": "Mức",
                   "n_years": "Số năm hợp lệ"}
        st.table(selected[list(columns)].round({"score": 1}).rename(columns=columns),
                 hide_index=True, height=490, border="horizontal")
    st.write("Điểm kết hợp thứ hạng phân vị của tần suất lịch sử và mật độ dân số với trọng số bằng nhau. "
             "Phần bão áp dụng cho các tỉnh có đoạn bờ trong phạm vi phân tích. "
             "Đánh giá rủi ro đầy đủ còn cần mức độ dễ bị tổn thương và khả năng ứng phó.")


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
    elif page == "priority":
        priority_page(metadata)
    else:
        indicator_page(page, annual, load_table("monthly.csv"), metadata)


if __name__ == "__main__":
    main()
