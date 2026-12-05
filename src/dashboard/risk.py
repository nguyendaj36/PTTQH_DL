"""Render the risk-screening table and map."""

import plotly.graph_objects as go
import streamlit as st

from dashboard.charts import LABELS, map_style, province_outline, render_chart
from dashboard.data import load_json, load_table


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
