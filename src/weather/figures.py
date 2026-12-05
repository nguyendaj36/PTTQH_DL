"""Export report figures as high-resolution PNG files."""

import json

import pandas as pd

from weather.report import INDICATORS, draw_annual_series, flood_plot, number, read_table, spatial_plot
from weather.figures_detail import flood_accumulation, period_summary, priority_map, province_change
from weather.figures_detail import seasonal_provinces, storm_coast_plot, storm_profile
from weather.settings import HEAT_THRESHOLD, NATIONAL_ID, PROCESSED, RAIN_THRESHOLD, ROOT

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter


OUTPUT = ROOT / "outputs" / "figures"
INK = "#17333C"
MUTED = "#52666E"
GRID = "#D6E2E6"
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.titleweight": "bold",
    "axes.titlesize": 14,
    "axes.titlepad": 12,
    "axes.labelcolor": MUTED,
    "axes.edgecolor": GRID,
    "axes.spines.right": False,
    "axes.spines.top": False,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "text.color": INK,
    "grid.color": GRID,
}


def overview_plot(annual: pd.DataFrame, monthly: pd.DataFrame):
    figure, axes = plt.subplots(2, 2, figsize=(12, 8), layout="constrained")
    panels = {
        "storm": ("Số cơn bão theo tháng", "Số cơn trong toàn kỳ", 0),
        "rain": (f"Mưa lớn ≥ {RAIN_THRESHOLD:g} mm/ngày", "Số ngày mưa lớn trung bình", 2),
        "heat": (f"Nắng nóng ≥ {HEAT_THRESHOLD:g}°C", "Số ngày nóng trung bình", 1),
    }
    for ax, (indicator, (title, ylabel, digits)) in zip(axes.flat, panels.items()):
        monthly_values = monthly.loc[monthly.indicator.eq(indicator)].groupby("month").value
        series = monthly_values.sum(min_count=1) if indicator == "storm" else monthly_values.mean()
        color = INDICATORS[indicator][2]
        bars = ax.bar(series.index, series, color=color, alpha=0.78, width=0.72)
        if series.notna().any():
            bars[list(series.index).index(series.idxmax())].set_alpha(1)
        texts = [
            "<0,01" if indicator == "rain" and 0 < value < 0.01 else number(value, digits)
            for value in series
        ]
        ax.bar_label(bars, labels=texts, padding=3, fontsize=9, color=INK)
        ax.set(title=title, xlabel="Tháng", ylabel=ylabel, xticks=range(1, 13))
        ax.margins(y=0.18)
        if indicator == "rain":
            ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: number(value, 1)))
        ax.set_axisbelow(True)
        ax.grid(axis="y", linewidth=0.65)

    yearly = annual.pivot(index="year", columns="indicator", values="value").dropna(subset=["rain", "heat"])
    ax = axes[1, 1]
    ax.scatter(yearly.rain, yearly.heat, s=40, color="#4B7180", alpha=0.73, edgecolor="white")
    highlighted = set() if yearly.empty else {yearly.rain.idxmax(), yearly.heat.idxmax()}
    for year in sorted(highlighted):
        row = yearly.loc[year]
        ax.scatter(row.rain, row.heat, s=53, color="#5C4086", zorder=3)
        ax.annotate(str(year), (row.rain, row.heat), xytext=(-7, 5), textcoords="offset points",
                    ha="right", fontsize=10, color="#5C4086")
    ax.set(title="Mưa lớn và nắng nóng theo từng năm",
           xlabel="Ngày mưa lớn/năm", ylabel="Ngày nóng/năm")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: number(value, 1)))
    ax.margins(0.14)
    ax.set_axisbelow(True)
    ax.grid(linewidth=0.6)
    return figure


def trend_plot(annual: pd.DataFrame, trends: pd.DataFrame):
    figure, axes = plt.subplots(2, 2, figsize=(12, 8), layout="constrained")
    for ax, indicator in zip(axes.flat, INDICATORS):
        yearly = annual.loc[annual.indicator.eq(indicator)].sort_values("year")
        draw_annual_series(ax, yearly, trends.loc[indicator], indicator)
        ax.set_xlabel("Năm")
        if not yearly.empty:
            ax.set_xticks(sorted(set(yearly.year.iloc[::4]) | {yearly.year.iloc[-1]}))
        if indicator == "rain":
            ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: number(value, 1)))
        ax.legend(loc="best", frameon=False, fontsize=9)
        ax.set_axisbelow(True)

    ax = axes[1, 1]
    available = trends["p_value"].reindex(INDICATORS).dropna()
    labels = [INDICATORS[indicator][0] for indicator in available.index]
    colors = [INDICATORS[indicator][2] for indicator in available.index]
    bars = ax.barh(labels, available, color=colors, alpha=0.82, height=0.53)
    ax.bar_label(bars, labels=[number(value, 4) for value in available], padding=4, color=INK)
    ax.axvline(0.05, color="#5C4086", linestyle="--", linewidth=1.4, label="Mức ý nghĩa 0,05")
    ax.set(title="Giá trị p của kiểm định Mann–Kendall", xlabel="Giá trị p")
    ax.set_xlim(0, max(0.12, float(available.max()) * 1.27) if len(available) else 0.12)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: number(value, 2)))
    ax.invert_yaxis()
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_axisbelow(True)
    ax.grid(axis="x", linewidth=0.65)
    return figure


def save(figure, filename: str, title: str, caption: str) -> None:
    figure.suptitle(title, fontsize=19, fontweight="bold", color=INK)
    figure.supxlabel(caption, fontsize=9, color=MUTED)
    path = OUTPUT / filename
    try:
        figure.savefig(path, dpi=300, facecolor="white")
    finally:
        plt.close(figure)
    print(f"Exported {path}")


def main() -> None:
    metadata = json.loads((PROCESSED / "metadata.json").read_text(encoding="utf-8"))
    period = f'{metadata["first_year"]}–{metadata["last_year"]}'
    all_annual = read_table("annual.csv")
    complete_last_year = metadata.get("complete_last_year", metadata["last_year"])
    complete_period = f'{metadata["first_year"]}–{complete_last_year}'
    complete_annual = all_annual.loc[all_annual.year.le(complete_last_year)]
    annual = all_annual.loc[all_annual.region_id.eq(NATIONAL_ID)]
    full_national_annual = annual.loc[annual.year.le(complete_last_year)]
    all_monthly = read_table("monthly.csv")
    monthly = all_monthly.loc[all_monthly.region_id.eq(NATIONAL_ID)]
    complete_monthly = all_monthly.loc[all_monthly.year.le(complete_last_year)]
    complete_national_monthly = complete_monthly.loc[complete_monthly.region_id.eq(NATIONAL_ID)]
    trends = read_table("trends.csv").set_index("indicator")
    provisional_years = metadata["storm_quality"].get("provisional_years", [])
    storm_note = f" Bão {', '.join(map(str, provisional_years))} có quỹ đạo sơ bộ." if provisional_years else ""
    first_year = metadata["first_year"]
    split_year = min(2012, complete_last_year)
    periods = ((first_year, split_year), (split_year + 1, complete_last_year))
    period_labels = f"{periods[0][0]}–{periods[0][1]} và {periods[1][0]}–{periods[1][1]}"
    analysis_end = metadata.get("analysis_end_date", f"{metadata['last_year']}-12-31")
    coverage_caption = (
        f"Dữ liệu quan sát đến {analysis_end}. Năm cuối chưa đủ 12 tháng; "
        f"xu hướng và so sánh giai đoạn dùng các năm đầy đủ đến {complete_last_year}."
        if metadata.get("partial_year") else f"Dữ liệu quan sát đến {analysis_end}."
    )
    climate_sources = "Nguồn dữ liệu · IBTrACS v4r01, CHIRPS v3 Final RNL và NASA POWER T2M_MAX"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with plt.rc_context(STYLE):
        save(overview_plot(full_national_annual, complete_national_monthly), "01_tong_quan_eda.png",
             f"Khám phá dữ liệu thời tiết cực đoan ở Việt Nam · {complete_period}",
             f"{climate_sources}\nMưa và nhiệt độ được tổng hợp theo diện tích. Mỗi chấm biểu thị một năm.{storm_note}")
        save(trend_plot(annual, trends), "02_xu_huong_hang_nam.png",
             f"Biến động và xu hướng hằng năm · {period}",
             f"{climate_sources}  |  {coverage_caption}\nNét chấm biểu thị xu hướng Sen trên năm đủ dữ liệu."
             f"{storm_note}")
        save(spatial_plot(complete_annual), "03_phan_bo_khong_gian.png",
             f"Phân bố thời tiết cực đoan · {complete_period}",
             f"{climate_sources}  |  Địa giới cố định geoBoundaries v6, năm 2008.{storm_note}")
        save(flood_plot(metadata["flood_case"]), "04_mua_lu_dong_ha_2020.png",
             "Mưa lũ tại Đông Hà · Tháng 10/2020",
             "Nguồn · CHIRPS v3, Copernicus EMSR472 AOI02  |  Vùng tô nhạt · 06–12/10  |  Ảnh ngập · 13/10.")
        save(storm_profile(read_table("storm_events.csv"), monthly), "05_ho_so_bao.png",
             f"Hồ sơ các cơn bão đi gần bờ · {period}",
             f"Nguồn · IBTrACS v4r01  |  Dữ liệu đến {analysis_end}.{storm_note}\n"
             "Mỗi chấm là lần đầu đạt cả hai ngưỡng.")
        coastal = read_table("coastal_storms.csv")
        save(storm_coast_plot(coastal,
                             metadata["storm_quality"]["unique_storms_by_distance"]),
             "06_bao_theo_doan_bo.png", f"Bão theo đoạn bờ và ngưỡng khoảng cách · {period}",
             f"Nguồn · IBTrACS v4r01, geoBoundaries v6, Natural Earth. Dữ liệu đến {analysis_end}.{storm_note}\n"
             "Đoạn bờ được gán cho địa phương bằng vùng đệm 7 km. Một cơn có thể được tính cho nhiều địa phương.")
        for indicator, filename in [
            ("rain", "07_mua_lon_theo_tinh_va_thang.png"),
            ("heat", "08_nang_nong_theo_tinh_va_thang.png"),
        ]:
            label = INDICATORS[indicator][0]
            save(seasonal_provinces(complete_annual, complete_monthly, indicator), filename,
                 f"{label} theo địa phương và tháng · {complete_period}",
                 f"Nguồn · {metadata['sources'][indicator]['name']}, geoBoundaries v6.\n"
                 "Chọn 12 địa phương có số ngày trung bình năm cao nhất theo địa giới nghiên cứu năm 2008.")
        save(period_summary(full_national_annual, periods), "09_so_sanh_hai_giai_doan.png",
             f"So sánh hai giai đoạn · {period_labels}",
             f"{climate_sources}\nChênh lệch là trung bình kỳ sau trừ kỳ đầu.{storm_note}")
        save(province_change(complete_annual, periods), "10_thay_doi_theo_tinh.png",
             "Chênh lệch tần suất theo địa phương giữa hai giai đoạn",
             f"Nguồn · CHIRPS v3, NASA POWER, geoBoundaries v6.\nSo sánh {period_labels}. "
             "Mỗi chỉ số hiển thị tối đa 6 địa phương tăng và 6 địa phương giảm nhiều nhất.")
        save(priority_map(read_table("priority.csv")), "11_ban_do_sang_loc_rui_ro.png",
             f"Điểm sàng lọc rủi ro theo tỉnh · {complete_period}",
             "Điểm kết hợp thứ hạng tần suất và mật độ dân số WorldPop 2020. Màu xám là vùng ngoài phạm vi tính điểm.\n"
             "Tần suất bão dùng các năm đầy đủ đã có dữ liệu chốt.")
        save(flood_accumulation(read_table("flood_rain_daily.csv"), metadata["flood_case"]),
             "12_mua_luy_ke_dong_ha.png", "Mưa lũy kế tại Đông Hà · Tháng 10/2020",
             "Nguồn · CHIRPS v3, Copernicus EMSR472 AOI02  |  Lượng mưa trung bình theo diện tích vùng khảo sát.")


if __name__ == "__main__":
    main()
