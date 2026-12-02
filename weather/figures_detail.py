"""Detailed views of seasonality, geographic differences, and exposure."""

import pandas as pd

from weather.report import INDICATORS, number
from weather.settings import NATIONAL_ID, PROCESSED, STORM_DISTANCE_KM, STORM_WIND_KT

import geopandas as gpd
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import BoundaryNorm, Normalize
from matplotlib.ticker import MaxNLocator


PERIOD_COLORS = ("#829EA6", "#375E75")
CLIMATE_MAPS = {"rain": "Blues", "heat": "Oranges"}


def labeled_bars(ax, series: pd.Series, color: str, digits: int) -> None:
    bars = ax.barh(series.index, series, color=color, height=0.68)
    ax.bar_label(bars, labels=[number(value, digits) for value in series], padding=4, fontsize=9)
    ax.set_xlim(0, max(1, series.max() * 1.19))
    ax.set_axisbelow(True)
    ax.grid(axis="x", alpha=0.5)


def storm_profile(events: pd.DataFrame, monthly: pd.DataFrame):
    figure, (calendar, conditions) = plt.subplots(
        1, 2, figsize=(12, 6.6), layout="constrained", width_ratios=(1.16, 1)
    )
    count_table = monthly.loc[monthly.indicator.eq("storm")].pivot(
        index="year", columns="month", values="value"
    )
    months = range(1, 13)
    count_table = count_table.reindex(columns=months)
    colors = plt.colormaps["PuBuGn"].resampled(int(count_table.max().max()) + 1)
    scale = BoundaryNorm(range(colors.N + 1), colors.N)
    image = calendar.imshow(count_table, aspect="auto", cmap=colors, norm=scale)
    calendar.set(title="Số cơn theo tháng và năm", xlabel="Tháng", ylabel="Năm",
                 xticks=range(12), xticklabels=months,
                 yticks=range(0, len(count_table), 2), yticklabels=count_table.index[::2])
    colorbar = figure.colorbar(image, ax=calendar, shrink=0.86, pad=0.03)
    colorbar.set_ticks([tick + 0.5 for tick in range(colors.N)], labels=range(colors.N))
    colorbar.set_label("Số cơn")
    for row, values in enumerate(count_table.itertuples(index=False, name=None)):
        for column, count in enumerate(values):
            if pd.notna(count) and count > 0:
                calendar.text(column, row, int(count), ha="center", va="center", fontsize=8,
                              color="white" if count >= colors.N / 2 else "#17333C")

    color = INDICATORS["storm"][2]
    conditions.scatter(events.distance_km, events.wind_kt, color=color, alpha=0.57,
                       s=38, edgecolor="white", linewidth=0.4)
    conditions.axvline(STORM_DISTANCE_KM, color="#755992", linestyle="--", linewidth=1)
    conditions.axhline(STORM_WIND_KT, color="#755992", linestyle="--", linewidth=1)
    conditions.set(title="Điểm đầu tiên đạt tiêu chí lọc", xlabel="Khoảng cách tới bờ (km)",
                   ylabel="Gió duy trì 1 phút (knot)")
    conditions.set_axisbelow(True)
    conditions.grid(alpha=0.55)
    return figure


def storm_coast_plot(coastal: pd.DataFrame, sensitivity: dict):
    figure, (provinces, thresholds) = plt.subplots(
        1, 2, figsize=(12, 6.2), layout="constrained", width_ratios=(1.35, 1)
    )
    counts = coastal.groupby("region")["value"].sum().nlargest(12).sort_values()
    labeled_bars(provinces, counts, INDICATORS["storm"][2], 0)
    provinces.set(title="12 địa phương có số cơn gần bờ cao nhất", xlabel="Số cơn trong toàn kỳ")
    provinces.xaxis.set_major_locator(MaxNLocator(integer=True))

    distances = sorted(sensitivity, key=int)
    values = [sensitivity[distance] for distance in distances]
    bars = thresholds.bar(distances, values, color=["#8DAFB1", "#176D70", "#8DAFB1"], width=0.58)
    thresholds.bar_label(bars, padding=4, fontsize=10)
    thresholds.margins(y=0.15)
    thresholds.set(title="Độ nhạy với khoảng cách lọc", xlabel="Khoảng cách tối đa (km)",
                   ylabel="Số cơn trên toàn quốc")
    thresholds.set_axisbelow(True)
    thresholds.grid(axis="y", alpha=0.55)
    return figure


def seasonal_provinces(annual: pd.DataFrame, monthly: pd.DataFrame, indicator: str):
    provincial = annual.loc[annual.indicator.eq(indicator) & annual.region_id.ne(NATIONAL_ID)]
    leaders = provincial.groupby("region")["value"].mean().dropna().nlargest(12)
    selected = monthly.loc[monthly.indicator.eq(indicator) & monthly.region_id.ne(NATIONAL_ID)]
    seasonal = selected.groupby(["region", "month"])["value"].mean().unstack()
    seasonal = seasonal.reindex(index=leaders.index, columns=range(1, 13))

    figure, (heatmap, totals) = plt.subplots(
        1, 2, figsize=(12, 6.6), layout="constrained", sharey=True, width_ratios=(1.85, 1)
    )
    label, _, color = INDICATORS[indicator]
    image = heatmap.imshow(seasonal, aspect="auto", cmap=CLIMATE_MAPS[indicator], vmin=0)
    heatmap.set(title="Tần suất trung bình theo tháng", xlabel="Tháng",
                xticks=range(12), xticklabels=range(1, 13),
                yticks=range(len(leaders)), yticklabels=leaders.index)
    figure.colorbar(image, ax=heatmap, location="bottom", shrink=0.65, pad=0.08, label="Ngày/tháng")
    bars = totals.barh(range(len(leaders)), leaders, color=color, height=0.69)
    totals.bar_label(bars, labels=[number(value, 1) for value in leaders], padding=4, fontsize=9)
    totals.set(title=f"{label} trung bình năm", xlabel="Ngày/năm")
    totals.set_xlim(0, leaders.max() * 1.2)
    totals.tick_params(axis="y", left=False, labelleft=False)
    totals.set_axisbelow(True)
    totals.grid(axis="x", alpha=0.55)
    return figure


def period_averages(data: pd.DataFrame, key: str, periods: tuple[tuple[int, int], ...]) -> pd.DataFrame:
    means = []
    for start, end in periods:
        rows = data.loc[data.year.between(start, end)]
        grouped = rows.groupby(key)["value"].agg(["mean", "count"])
        means.append(grouped["mean"].where(grouped["count"].eq(end - start + 1))
                     .rename(f"{start}–{end}"))
    return pd.concat(means, axis=1)


def period_summary(national: pd.DataFrame, periods: tuple[tuple[int, int], ...]):
    averages = period_averages(national, "indicator", periods)
    figure, axes = plt.subplots(1, 3, figsize=(12, 4.8), layout="constrained")
    for ax, (indicator, (label, unit, _)) in zip(axes, INDICATORS.items()):
        values = averages.loc[indicator]
        bars = ax.bar(values.index, values, color=PERIOD_COLORS, width=0.62)
        ax.bar_label(bars, labels=[number(value, 2) for value in values], padding=4)
        ax.set(title=label, ylabel=f"{unit.capitalize()}/năm")
        delta = values.iloc[1] - values.iloc[0]
        if pd.notna(delta):
            sign = "+" if delta > 0 else ""
            ax.text(0.5, 0.88, f"Chênh lệch {sign}{number(delta, 2)} {unit}/năm",
                    transform=ax.transAxes, ha="center", color="#375E75")
        ax.margins(y=0.37)
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=0.55)
    return figure


def province_change(annual: pd.DataFrame, periods: tuple[tuple[int, int], ...]):
    figure, axes = plt.subplots(1, 2, figsize=(12, 6.2), layout="constrained")
    for ax, indicator in zip(axes, ("rain", "heat")):
        provincial = annual.loc[annual.indicator.eq(indicator) & annual.region_id.ne(NATIONAL_ID)]
        means = period_averages(provincial, "region", periods).dropna()
        delta = means.iloc[:, 1] - means.iloc[:, 0]
        selected = pd.concat([delta[delta > 0].nlargest(6), delta[delta < 0].nsmallest(6)])
        selected = selected.sort_values(ascending=False)
        colors = ["#A84832" if value > 0 else "#237B88" for value in selected]
        bars = ax.barh(selected.index, selected, color=colors, height=0.66)
        labels = [f"+{number(value, 1)}" if value > 0 else number(value, 1) for value in selected]
        ax.bar_label(bars, labels=labels, padding=4, fontsize=9)
        ax.axvline(0, color="#5C6670", linewidth=0.85)
        ax.set(title=INDICATORS[indicator][0], xlabel="Chênh lệch ngày/năm")
        ax.margins(x=0.22)
        ax.invert_yaxis()
        ax.set_axisbelow(True)
        ax.grid(axis="x", alpha=0.55)
    return figure


def priority_map(scores: pd.DataFrame):
    figure, axes = plt.subplots(1, 3, figsize=(11, 6.5), layout="constrained")
    provinces = gpd.read_file(PROCESSED / "provinces.geojson")
    colormap = "YlOrRd"
    for ax, indicator in zip(axes, INDICATORS):
        selected = scores.loc[scores.indicator.eq(indicator), ["region_id", "score"]]
        layer = provinces.merge(selected, on="region_id", how="left")
        layer.plot(ax=ax, column="score", cmap=colormap, vmin=0, vmax=100,
                   edgecolor="white", linewidth=0.35, missing_kwds={"color": "#DBE3E5"})
        ax.set(title=INDICATORS[indicator][0], xlim=(101, 111), ylim=(7.5, 24))
        ax.set_axis_off()
    colorbar = figure.colorbar(ScalarMappable(norm=Normalize(0, 100), cmap=colormap),
                               ax=axes.tolist(), orientation="horizontal", shrink=0.50,
                               aspect=28, pad=0.015, label="Điểm sàng lọc tương đối")
    colorbar.set_ticks(range(0, 101, 20))
    return figure


def flood_accumulation(daily: pd.DataFrame, case: dict):
    figure, (month, window) = plt.subplots(
        1, 2, figsize=(12, 5.1), layout="constrained", width_ratios=(1.25, 1)
    )
    rain = daily.assign(date=pd.to_datetime(daily["date"])).set_index("date")["rain_mm"].sort_index()
    start = pd.Timestamp(case["rain_first"])
    end = pd.Timestamp(case["rain_last"])
    image_day = pd.Timestamp(case["image_time"].split(" ")[0])
    total = rain.cumsum(skipna=False)
    color = INDICATORS["rain"][2]
    month.step(total.index, total, where="post", linewidth=2, color=color)
    month.axvspan(start, end + pd.Timedelta(days=1), color="#D9EAF2")
    month.axvline(image_day, color="#A84832", linestyle=":", label="Ngày chụp ảnh ngập")
    month.set(title="Mưa lũy kế từ đầu tháng", ylabel="Lượng mưa lũy kế (mm)")
    month.set_xticks(rain.index[::5])
    month.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    month.legend(frameon=False, loc="upper left", fontsize=9)
    month.set_axisbelow(True)
    month.grid(axis="y", alpha=0.55)

    days = rain.loc[start:end]
    labels = days.index.strftime("%d/%m")
    bars = window.bar(labels, days, color=color, width=0.66)
    window.bar_label(bars, labels=[number(value, 1) for value in days], padding=3, fontsize=9)
    rain_total = days.sum(min_count=len(days))
    window.set(title=f"Mưa trước ngày chụp ảnh ngập · {number(rain_total, 1)} mm",
               ylabel="Lượng mưa theo ngày (mm)")
    window.margins(y=0.17)
    window.set_axisbelow(True)
    window.grid(axis="y", alpha=0.55)
    return figure
