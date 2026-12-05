"""Render monthly forecasts and their backtests."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard.charts import COLORS, chart_style, render_chart
from dashboard.data import with_month_period
from weather.forecasting.heat import HEAT_MODEL_LABELS
from weather.forecasting.rain import MODEL_LABELS
from weather.forecasting.results import load_c3s_result, load_forecast
from weather.forecasting.storm import STORM_MODEL_LABELS
from weather.settings import HEAT_THRESHOLD, PROCESSED, RAIN_THRESHOLD, STORM_DISTANCE_KM, STORM_WIND_KT


def forecast_days(value: float | None) -> str:
    if value is None:
        return "Chưa có dự báo"
    if value == 0:
        return "0 ngày"
    if value < 0.01:
        return "< 0,01 ngày"
    return f"{value:.2f}".replace(".", ",") + " ngày"


def c3s_pilot_panel(indicator: str, region_id: str, target: pd.Period) -> None:
    with st.expander("Thử nghiệm C3S + Ridge"):
        pilot = load_c3s_result(PROCESSED, indicator)
        if pilot is None:
            st.info("Chưa có kết quả kiểm thử trên dữ liệu C3S cho bộ dữ liệu này.")
            return
        regions = ", ".join(pilot["regions"].values())
        st.caption(f"{pilot['test_start']} đến {pilot['test_end']} · {pilot['test_count']} cặp tỉnh–tháng "
                   f"trong {pilot['matched_months']}/{pilot['planned_months']} tháng · {regions}.")
        st.caption(f"Nhóm mạnh gồm {pilot['strong_count']} cặp có chỉ số thực tế từ "
                   f"{pilot['strong_threshold']} ngày. Sai số có dấu bằng dự báo trừ quan sát.")
        scores = pd.DataFrame(pilot["metrics"])
        scores["model"] = scores.model.map({"baseline": "Mốc trung vị", "ridge": "C3S + Ridge"})
        st.dataframe(scores.rename(columns={"model": "Phương án", "mae": "MAE chung (ngày)",
                                           "strong_mae": "MAE tháng mạnh (ngày)",
                                           "bias": "Sai số có dấu (ngày)"}).round(3), hide_index=True)
        if pilot["improved"]:
            st.caption("C3S + Ridge giảm MAE chung và MAE ở nhóm tháng mạnh trong đợt kiểm thử này.")
        row = next((item for item in pilot["forecasts"]
                    if item["region_id"] == region_id and item["period"] == str(target)), None)
        if row is not None:
            st.write(f"Ước tính thử nghiệm tháng {target.strftime('%m/%Y')} là **{forecast_days(row['ridge'])}**. "
                     f"Mốc trung vị cho cùng kỳ là **{forecast_days(row['baseline'])}**.")


def storm_forecast_panel(data: dict, source: dict) -> None:
    target = pd.Period(data["target"], freq="M")
    selected = data["selected_model"]
    row = data["forecast"]
    probability = row[selected]
    st.subheader(f"Xác suất có bão gần bờ tháng {target.strftime('%m/%Y')} là {probability:.0%}")
    st.write(f"Xét ít nhất một cơn lần đầu đạt sức gió từ {STORM_WIND_KT:g} knot và cách đường bờ nghiên cứu "
             f"tối đa {STORM_DISTANCE_KM:g} km trong tháng.")
    years = data["training_years"]
    st.caption(f"Tháng {target.month} có bão gần bờ trong {row['storm_years']}/{row['eligible_years']} năm "
               f"đã chốt từ {years[0]} đến {years[-1]}. Bảng quan sát có dữ liệu đến {data['latest_observed']}.")
    st.table(pd.DataFrame({
        "Phương án": [f"{label} (được chọn)" if key == selected else label for key, label in STORM_MODEL_LABELS.items()],
        "Xác suất": [f"{row[key]:.1%}".replace(".", ",") for key in STORM_MODEL_LABELS],
    }), hide_index=True, border="horizontal")

    profile = pd.DataFrame(data["seasonal_profile"])
    figure = go.Figure()
    for key, color, dash in [("seasonal", COLORS["storm"], "solid"), ("logistic", "#52666B", "dash")]:
        figure.add_scatter(x=profile.month, y=profile[key], name=STORM_MODEL_LABELS[key], mode="lines+markers",
                           line=dict(color=color, dash=dash), hovertemplate="%{y:.1%}<extra></extra>")
    figure.add_scatter(x=[target.month], y=[probability], name=f"Dự báo tháng {target.month}", mode="markers",
                       marker=dict(symbol="diamond", size=12, color="#0D776F"),
                       hovertemplate="%{y:.1%}<extra></extra>")
    figure.update_layout(xaxis=dict(title="Tháng trong năm", tickmode="linear", tick0=1, dtick=1),
                         yaxis=dict(title="Xác suất có bão", tickformat=".0%", range=[0, 1]),
                         hovermode="x unified", legend=dict(orientation="h", y=-0.24))
    render_chart(chart_style(figure, height=320), "storm-forecast")

    with st.expander("Kết quả kiểm thử theo thời gian"):
        tested_years = ", ".join(map(str, data["tested_years"]))
        st.caption(f"Các năm {tested_years} · {data['test_count']} tháng · {data['event_month_count']} tháng có bão. "
                   "Điểm Brier càng thấp thì xác suất dự báo càng sát kết quả quan sát.")
        st.table(pd.DataFrame([
            {"Phương án": STORM_MODEL_LABELS[item["model"]], "Điểm Brier": f"{item['brier']:.4f}".replace(".", ",")}
            for item in data["metrics"]
        ]), hide_index=True, border="horizontal")
    st.markdown(f"Nguồn [{source['name']}]({source['url']})")


def forecast_page(monthly: pd.DataFrame, metadata: dict) -> None:
    st.header("Dự báo thời tiết cực đoan")
    phenomena = {"rain": "Mưa lớn", "heat": "Nắng nóng", "storm": "Bão gần bờ"}
    indicator = st.radio("Hiện tượng", list(phenomena), format_func=phenomena.get, horizontal=True)
    phenomenon = phenomena[indicator].lower()
    data = load_forecast(PROCESSED, indicator)
    if data is None:
        st.info(f"Bộ dữ liệu hiện tại chưa có dự báo {phenomenon}. "
                f"Chạy `python -m weather.forecast --indicator {indicator}` để cập nhật.")
        return
    source = metadata["sources"][indicator]
    if indicator == "storm":
        storm_forecast_panel(data, source)
        return

    models = HEAT_MODEL_LABELS if indicator == "heat" else MODEL_LABELS
    axis_title = f"Ngày {phenomenon}"
    selected = data["selected_model"]
    forecasts = {row["region_id"]: row for row in data["forecasts"]
                 if row[selected] is not None and row["latest_observed"] is not None}
    samples = monthly.loc[monthly["indicator"].eq(indicator) & monthly["value"].notna()]
    names = samples.loc[samples["region_id"].isin(forecasts)].drop_duplicates("region_id")
    names = names.set_index("region_id")["region"].str.strip().sort_values()
    if names.empty:
        st.info("Chưa có tỉnh nào đủ dữ liệu để hiển thị dự báo.")
        return
    region_id = st.selectbox("Tỉnh", names.index.to_list(), format_func=names.get,
                             key=f"region-forecast-{indicator}", width=235, required=True)
    row = forecasts[region_id]
    observed = with_month_period(samples.loc[samples["region_id"].eq(region_id)])

    target = pd.Period(data["target"], freq="M")
    latest = pd.Period(row["latest_observed"], freq="M")
    result = forecast_days(row[selected])
    st.subheader(f"Dự báo {result} {phenomenon} trong tháng {target.strftime('%m/%Y')}")
    condition = (f"nhiệt độ tối đa từ {HEAT_THRESHOLD:g}°C" if indicator == "heat"
                 else f"lượng mưa từ {RAIN_THRESHOLD:g} mm")
    st.write(f"Đếm số ngày có {condition} ở từng ô lưới rồi lấy trung bình theo diện tích tỉnh.")
    same_month = observed.loc[observed.period.le(latest) & observed.period.dt.month.eq(target.month), "value"]
    if not same_month.empty:
        st.caption(f"{same_month.gt(0).sum()}/{len(same_month)} tháng {target.month} trong lịch sử đã ghi nhận "
                   f"ngày {phenomenon} ở ít nhất một ô lưới.")

    st.table(pd.DataFrame({
        "Phương án": [f"{label} (được chọn)" if key == selected else label for key, label in models.items()],
        "Số ngày dự báo": [forecast_days(row[key]) for key in models],
    }), hide_index=True, border="horizontal")

    shown_through = observed.loc[observed.period.lt(target), "period"].max()
    source_name = "NASA POWER" if indicator == "heat" else "CHIRPS Final"
    st.caption(f"Biểu đồ hiển thị quan sát đến {shown_through.strftime('%m/%Y')}. "
               f"Mốc dữ liệu khả dụng khi dự báo là {latest.strftime('%m/%Y')} theo lịch công bố {source_name}.")
    first_gap, last_gap = shown_through + 1, target - 1
    if first_gap <= last_gap:
        gap = first_gap.strftime("%m/%Y")
        if first_gap != last_gap:
            gap += f"–{last_gap.strftime('%m/%Y')}"
        st.caption(f"Biểu đồ chưa có quan sát cho khoảng {gap}.")

    recent = observed.loc[observed.period.between(shown_through - 5, shown_through)].sort_values("period")
    calendar = pd.period_range(shown_through - 5, shown_through, freq="M")
    figure = go.Figure(go.Scatter(
        x=calendar.to_timestamp(), y=recent.set_index("period").value.reindex(calendar),
        name="Quan sát", mode="lines+markers", line=dict(color=COLORS[indicator]),
    ))
    if selected != "seasonal" and row["seasonal"] is not None:
        figure.add_scatter(x=[target.start_time], y=[row["seasonal"]], name="Trung vị theo mùa",
                           mode="markers", marker=dict(symbol="circle-open", size=13, color="#52666B"))
    figure.add_scatter(x=[target.start_time], y=[row[selected]], name="Dự báo", mode="markers+text",
                       text=[f"Dự báo {result}"], textposition="top left",
                       textfont=dict(color="#0D635C"), hovertemplate="%{text}<extra></extra>",
                       marker=dict(symbol="diamond", size=12, color="#0D776F"))
    peak = max(1.0, row[selected], row["seasonal"] or 0, recent.value.max())
    figure.update_yaxes(range=[-0.06 * peak, 1.18 * peak], tick0=0)
    figure.update_layout(yaxis_title=axis_title, xaxis_tickformat="%m/%Y",
                         legend=dict(orientation="h", y=-0.2), hovermode="x unified")
    render_chart(chart_style(figure, height=300), f"{indicator}-forecast")

    with st.expander("Kết quả kiểm thử theo thời gian"):
        st.caption(f"{data['test_start']} đến {data['test_end']} · {data['test_count']:,} quan sát tỉnh–tháng.")
        if indicator == "heat":
            st.caption(f"MAE tháng nóng mạnh tính trên {data['hot_count']:,} quan sát có chỉ số từ "
                       f"{data['hot_threshold']} ngày trở lên.")
        else:
            st.caption("Mùa mưa gồm 6 tháng có chỉ số mưa lớn trung bình cao nhất trong lịch sử mỗi tỉnh.")
        scores = pd.DataFrame(data["metrics"])
        scores["model"] = scores.model.map(models)
        st.dataframe(scores.rename(columns={"model": "Phương án", "mae": "MAE (ngày)",
                                           "wet_mae": "MAE mùa mưa (ngày)",
                                           "hot_mae": "MAE tháng nóng mạnh (ngày)"}).round(3), hide_index=True)
        if indicator == "rain":
            st.caption(f"Thêm độ dốc Sen giúp giảm MAE trong {data['trend_wins']}/{data['test_years']} năm kiểm thử.")
        province = pd.DataFrame([item for item in data["backtest"] if item["region_id"] == region_id])
        if not province.empty:
            periods = pd.period_range(data["test_start"], data["test_end"], freq="M")
            province.index = pd.PeriodIndex(province.period, freq="M")
            province = province.reindex(periods)
            evaluation = go.Figure()
            evaluation.add_scatter(x=periods.to_timestamp(), y=province.observed, name="Quan sát",
                                   mode="lines", line=dict(color=COLORS[indicator]))
            evaluation.add_scatter(x=periods.to_timestamp(), y=province[selected], name="Dự báo kiểm thử",
                                   mode="lines", line=dict(color="#0D776F", dash="dash"))
            evaluation.update_layout(yaxis_title=axis_title, yaxis_rangemode="tozero",
                                     xaxis_tickformat="%m/%Y", legend=dict(orientation="h", y=-0.2))
            render_chart(chart_style(evaluation, height=280), f"{indicator}-forecast-backtest")
    c3s_pilot_panel(indicator, region_id, target)
    st.markdown(f"Nguồn [{source['name']}]({source['url']})")
