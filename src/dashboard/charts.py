"""Build the Plotly charts and maps used across dashboard pages."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.data import load_json, load_table
from weather.settings import HEAT_THRESHOLD, NATIONAL_ID, RAIN_THRESHOLD


LABELS = {
    "storm": "Bão gần bờ",
    "rain": f"Mưa lớn ≥ {RAIN_THRESHOLD:g} mm",
    "heat": f"Nhiệt độ tối đa ≥ {HEAT_THRESHOLD:g}°C",
}
COLORS = {"storm": "#176D70", "rain": "#206CA5", "heat": "#B54A2B"}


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
