"""Render the dashboard summary."""

import pandas as pd
import streamlit as st

from dashboard.charts import LABELS, unit
from dashboard.data import load_table
from weather.settings import NATIONAL_ID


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
