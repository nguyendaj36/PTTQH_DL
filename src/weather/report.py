"""Build the standalone, printable Vietnamese report from dashboard data."""

import base64
from html import escape
from io import BytesIO
import json

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import pandas as pd

from weather.forecasting.heat import HEAT_MODEL_LABELS
from weather.forecasting.rain import MODEL_LABELS
from weather.forecasting.results import load_c3s_result, load_forecast
from weather.forecasting.storm import STORM_MODEL_LABELS
from weather.settings import HEAT_THRESHOLD, NATIONAL_ID, PROCESSED, RAIN_THRESHOLD, ROOT
from weather.settings import STORM_DISTANCE_KM, STORM_WIND_KT


INDICATORS = {
    "storm": ("Bão gần bờ", "cơn", "#176D70"),
    "rain": ("Ngày mưa lớn", "ngày", "#206CA5"),
    "heat": ("Ngày nắng nóng", "ngày", "#B54A2B"),
}


def read_table(name: str) -> pd.DataFrame:
    return pd.read_csv(PROCESSED / name, encoding="utf-8-sig")


def number(value, decimals=2) -> str:
    if pd.isna(value):
        return "—"
    rounded = round(value, decimals)
    return f"{abs(rounded) if rounded == 0 else rounded:.{decimals}f}".replace(".", ",")


def image(figure, description: str) -> str:
    stream = BytesIO()
    figure.savefig(stream, format="png", dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(figure)
    data = base64.b64encode(stream.getvalue()).decode("ascii")
    return f'<img src="data:image/png;base64,{data}" alt="{escape(description)}">'


def draw_annual_series(ax, yearly: pd.DataFrame, trend: pd.Series, indicator: str) -> None:
    label, unit, color = INDICATORS[indicator]
    ax.plot(yearly.year, yearly.value, marker="o", markersize=3, color=color, label="Giá trị theo năm")
    if pd.notna(trend.slope):
        trend_years = yearly.loc[yearly.year.between(trend.first_year, trend.last_year), "year"]
        ax.plot(trend_years, trend.intercept + trend.slope * trend_years, linestyle=":",
                color="#555", label="Độ dốc Sen")
    ax.set_title(f"{label} theo năm")
    ax.set_ylabel(unit.capitalize())
    ax.xaxis.get_major_locator().set_params(integer=True)
    ax.grid(axis="y", alpha=0.2)


def temporal_figure(annual: pd.DataFrame, monthly: pd.DataFrame, trends: pd.DataFrame) -> str:
    figure, axes = plt.subplots(3, 2, figsize=(10, 7), layout="constrained")
    for row, (indicator, (label, unit, color)) in enumerate(INDICATORS.items()):
        yearly = annual.loc[annual.indicator.eq(indicator)]
        seasonal = monthly.loc[monthly.indicator.eq(indicator)].groupby("month").value.mean()
        draw_annual_series(axes[row, 0], yearly, trends.loc[indicator], indicator)
        ax = axes[row, 1]
        ax.bar(seasonal.index, seasonal.values, color=color, width=0.76)
        ax.set_title(f"{label} trung bình theo tháng")
        ax.set_ylabel(unit.capitalize())
        ax.set_xticks(range(1, 13))
        ax.grid(axis="y", alpha=0.2)
    return image(figure, "Ba chuỗi theo năm và biểu đồ trung bình theo mười hai tháng")


def spatial_plot(annual: pd.DataFrame):
    figure, axes = plt.subplots(1, 3, figsize=(10, 5.5), layout="constrained")
    provinces = gpd.read_file(PROCESSED / "provinces.geojson")
    tracks = read_table("storm_tracks.csv")
    ax = axes[0]
    provinces.plot(ax=ax, color="#DEE9E7", edgecolor="white", linewidth=0.35)
    for _, track in tracks.groupby("storm_id"):
        ax.plot(track.lon, track.lat, color="#16817D", linewidth=0.65, alpha=0.25)
    ax.set(xlim=(101, 116), ylim=(7.5, 24), title="Đường đi bão gần bờ")
    for ax, indicator, cmap in zip(axes[1:], ["rain", "heat"], ["Blues", "Oranges"]):
        means = annual.loc[annual.indicator.eq(indicator)].groupby("region_id")["value"].mean()
        layer = provinces.join(means, on="region_id")
        layer.plot(ax=ax, column="value", cmap=cmap, legend=True, edgecolor="white", linewidth=0.35,
                   missing_kwds={"color": "#DEE9E7"}, legend_kwds={"shrink": 0.60, "label": "Ngày/năm"})
        ax.set(xlim=(101, 111), ylim=(7.5, 24), title=INDICATORS[indicator][0])
    for ax in axes:
        ax.set_anchor("N")
        ax.set_axis_off()
    return figure


def flood_plot(case: dict):
    figure, axes = plt.subplots(1, 2, figsize=(10, 3.9), layout="constrained")
    rain = gpd.read_file(PROCESSED / "flood_rain_cells.geojson")
    flooded = gpd.read_file(PROCESSED / "flood_observed.geojson")
    survey = gpd.read_file(PROCESSED / "flood_survey.geojson")
    survey.plot(ax=axes[0], color="#F1F4F3", edgecolor="#607575", linewidth=0.6)
    rain.plot(ax=axes[0], column="rain_mm", cmap="Blues", legend=True, edgecolor="white",
              linewidth=0.22, legend_kwds={"shrink": 0.66, "label": "Mưa (mm)"})
    flooded.plot(ax=axes[0], color="#DD6827")
    axes[0].legend(handles=[Patch(color="#DD6827", label="Vùng ngập")], loc="lower left", fontsize=8)
    axes[0].set_title("Mưa tích lũy và vùng ngập")
    axes[0].set_axis_off()
    daily = read_table("flood_rain_daily.csv")
    dates = pd.to_datetime(daily.date)
    axes[1].bar(dates, daily.rain_mm, color="#206CA5")
    axes[1].axvspan(pd.Timestamp(case["rain_first"]) - pd.Timedelta(hours=12),
                    pd.Timestamp(case["rain_last"]) + pd.Timedelta(hours=12), color="#BFE0F1", alpha=0.4)
    axes[1].axvline(pd.Timestamp(case["image_time"].split(" ")[0]), color="#B54A2B", linestyle=":")
    axes[1].xaxis.set_major_locator(mdates.DayLocator(interval=5))
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    axes[1].set(title="Mưa trung bình theo ngày", ylabel="Lượng mưa (mm)")
    axes[1].grid(axis="y", alpha=0.2)
    return figure


def table(headers: list, rows: list) -> str:
    header = "".join(f"<th>{escape(str(value))}</th>" for value in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>"


def forecast_report(indicator: str) -> str:
    data = load_forecast(PROCESSED, indicator)
    if data is None:
        return ("<p>Chưa có kết quả kiểm thử trên bộ dữ liệu này. Chạy "
                f"<code>python -m weather.forecast --indicator {indicator}</code> để tạo kết quả.</p>")
    if indicator == "storm":
        row = data["forecast"]
        probability = number(100 * row[data["selected_model"]], 1)
        scores = table(["Phương án", "Điểm Brier"], [[STORM_MODEL_LABELS[item["model"]], number(item["brier"], 4)]
                                                     for item in data["metrics"]])
        years = data["training_years"]
        tested = ", ".join(map(str, data["tested_years"]))
        return f"""
<p>Xác suất có ít nhất một cơn bão lần đầu đạt tiêu chí gần bờ trong tháng {escape(data['target'])} là
<strong>{probability}%</strong>. Trong {row['eligible_years']} năm đủ 12 tháng đã chốt từ {years[0]} đến {years[-1]},
có {row['storm_years']} năm ghi nhận bão vào cùng tháng. Mô hình chính làm trơn tần suất bằng cách cộng một lần
xuất hiện vào tử số và hai năm vào mẫu số. Mô hình so sánh dùng hồi quy logistic với sin và cos của tháng.</p>
<p>Kiểm thử hồi cứu trên {data['test_count']} tháng thuộc các năm {tested}, với {data['event_month_count']} tháng có bão.
Tại mỗi năm kiểm thử, mô hình dùng các năm đủ dữ liệu và đã chốt trước đó. Điểm Brier đo bình phương sai số giữa
xác suất dự báo và kết quả quan sát, với giá trị thấp hơn biểu thị sai số nhỏ hơn.</p>
{scores}
"""
    is_heat = indicator == "heat"
    models = HEAT_MODEL_LABELS if is_heat else MODEL_LABELS
    metric = "hot_mae" if is_heat else "wet_mae"
    metric_label = "MAE tháng nóng mạnh (ngày)" if is_heat else "MAE mùa mưa (ngày)"
    rows = [[models[row["model"]], number(row["mae"], 3), number(row[metric], 3)]
            for row in data["metrics"]]
    scores = table(["Phương án", "MAE (ngày)", metric_label], rows)
    target = escape(data["target"])
    start, end = escape(data["test_start"]), escape(data["test_end"])
    selected = models[data["selected_model"]]
    if is_heat:
        return f"""
<p>Dự báo tháng {target} cho số ngày có nhiệt độ tối đa từ {HEAT_THRESHOLD:g}°C tại mỗi ô lưới, lấy trung bình
theo diện tích từng tỉnh. Dự báo chính dùng <strong>{selected}</strong>. Mốc phát hành được mô phỏng trước khi tháng
đích bắt đầu, với các tháng NASA POWER hoàn chỉnh đến hai tháng trước tháng đích. Phương án xu hướng dùng đường
Theil–Sen cho từng tỉnh và tháng trong năm, dựa trên các năm có dữ liệu khả dụng.</p>
<p>Kiểm thử từ {start} đến {end} trên {data['test_count']} cặp tỉnh–tháng. MAE của tháng nóng mạnh tính trên
{data['hot_count']} cặp có chỉ số quan sát từ {data['hot_threshold']} ngày trở lên.</p>
{scores}
"""
    return f"""
<p>Dự báo chỉ số ngày mưa lớn trung bình theo diện tích từng tỉnh cho tháng {target}.
Kiểm thử hồi cứu lần lượt từng tháng từ {start} đến {end}, với {data['test_count']} cặp tỉnh–tháng.
Khi mô phỏng phát hành trước tháng đích, dữ liệu CHIRPS Final được dùng đến hai tháng trước tháng đích.
Độ dốc Sen lấy từ 10 năm đầy đủ gần nhất, yêu cầu tối thiểu 7 năm hợp lệ.</p>
{scores}
<p>MAE là sai số tuyệt đối trung bình. Mùa mưa gồm 6 tháng có chỉ số mưa lớn trung bình cao nhất
theo lịch sử khả dụng của từng tỉnh tại thời điểm dự báo. Độ dốc Sen giảm MAE so với mô hình cơ bản
trong {data['trend_wins']}/{data['test_years']} năm kiểm thử. Phương án được chọn cho dashboard là
<strong>{selected}</strong>, dựa trên các kết quả kiểm thử ở trên.</p>
"""


def c3s_pilot_report() -> str:
    sections = []
    for indicator, title in [("rain", "Mưa lớn"), ("heat", "Nắng nóng")]:
        pilot = load_c3s_result(PROCESSED, indicator)
        if pilot is None:
            continue
        regions = ", ".join(pilot["regions"].values())
        rows = [["Mốc trung vị" if row["model"] == "baseline" else "C3S + Ridge",
                 number(row["mae"], 3), number(row["strong_mae"], 3), number(row["bias"], 3)]
                for row in pilot["metrics"]]
        scores = table(["Phương án", "MAE chung (ngày)", "MAE tháng mạnh (ngày)", "Sai số có dấu (ngày)"], rows)
        sections.append(f"""<p><strong>{title}.</strong> {escape(regions)}. Kiểm thử từ {pilot['test_start']} đến
{pilot['test_end']} trên {pilot['test_count']} cặp tỉnh–tháng trong {pilot['matched_months']}/{pilot['planned_months']} tháng,
gồm {pilot['strong_count']} cặp có chỉ số quan sát
từ {pilot['strong_threshold']} ngày trở lên. Sai số có dấu bằng dự báo trừ quan sát.</p>{scores}""")
    if not sections:
        return ""
    return "<h3>Thử nghiệm C3S + Ridge</h3>" + "".join(sections)


def main() -> None:
    metadata = json.loads((PROCESSED / "metadata.json").read_text(encoding="utf-8"))
    full_annual = read_table("annual.csv")
    annual = full_annual[full_annual.region_id.eq(NATIONAL_ID)]
    monthly = read_table("monthly.csv")
    monthly = monthly[monthly.region_id.eq(NATIONAL_ID)]
    trends = read_table("trends.csv").set_index("indicator")
    first, last = metadata["first_year"], metadata["last_year"]
    provisional_years = metadata["storm_quality"].get("provisional_years", [])
    storm_note = ""
    if provisional_years:
        years = ", ".join(map(str, provisional_years))
        storm_note = (
            f"<p>Quỹ đạo bão các năm {years} có dữ liệu sơ bộ và có thể thay đổi. "
            "Các năm này chỉ dùng để mô tả số cơn quan sát được. "
            "Xu hướng, trung bình hằng năm và điểm sàng lọc bão dùng dữ liệu đã chốt.</p>"
        )
    complete_last = metadata.get("complete_last_year", last)
    analysis_end = metadata.get("analysis_end_date", f"{last}-12-31")
    complete_annual = annual.loc[annual.year.le(complete_last)]
    complete_monthly = monthly.loc[monthly.year.le(complete_last)]
    complete_monthly = complete_monthly.loc[
        ~(complete_monthly.indicator.eq("storm") & complete_monthly.year.isin(provisional_years))
    ]
    split_year = min(2012, complete_last)
    period_labels = f"{first}–{split_year} và {split_year + 1}–{complete_last}"
    rows, findings = [], []
    for indicator, (name, unit, _) in INDICATORS.items():
        sample = annual[annual.indicator.eq(indicator)]
        complete_sample = sample.loc[sample.year.le(complete_last)]
        month_sample = complete_monthly.loc[complete_monthly.indicator.eq(indicator)]
        if indicator == "storm":
            complete_sample = complete_sample.loc[~complete_sample.year.isin(provisional_years)]
        month_means = month_sample.groupby("month").value.mean().dropna()
        peak = f"Tháng {int(month_means.idxmax())}" if not month_means.empty else "—"
        trend = trends.loc[indicator]
        rows.append([name, int(trend.n_years), f"{number(complete_sample.value.mean())} {unit}", peak,
                     f"{number(trend.slope, 3)} {unit}/năm", number(trend.p_value, 4),
                     f"{number(trend.slope_low, 3)} đến {number(trend.slope_high, 3)}"])
        before = complete_sample.loc[complete_sample.year.le(split_year)]
        after = complete_sample.loc[complete_sample.year.gt(split_year)]
        details = ""
        if before.value.notna().any() and after.value.notna().any():
            details = (f"Trung bình {number(before.value.mean())} {unit}/năm ({before.year.min()}–{before.year.max()}) "
                       f"và {number(after.value.mean())} {unit}/năm ({after.year.min()}–{after.year.max()}). ")
        if pd.notna(trend.p_value):
            if trend.serial_correlation_flag:
                details += "Phần dư có dấu hiệu tự tương quan, nên p-value được xem như chỉ báo thăm dò. "
            elif trend.p_value >= 0.05:
                details += "Chuỗi chưa cho đủ bằng chứng về xu hướng ở mức ý nghĩa 0,05. "
            else:
                direction = "tăng" if trend.slope > 0 else "giảm"
                details += f"Kiểm định cho bằng chứng về xu hướng {direction} ở mức ý nghĩa 0,05. "
        findings.append(
            f"<li><strong>{name}.</strong> {details}Tháng trung bình cao nhất là {peak.lower()}.</li>"
        )
    source_links = "".join(
        f'<li>{escape(source["name"])}. <a href="{escape(source["url"])}">Tài liệu nguồn</a></li>'
        for source in metadata["sources"].values()
    )
    case = metadata["flood_case"]
    total = int(annual.loc[annual.indicator.eq("storm"), "value"].sum())
    sensitivity = metadata["storm_quality"]["unique_storms_by_distance"]
    missing_wind = metadata["storm_quality"]["eligible_points_missing_wind"]
    priorities = read_table("priority.csv")
    priority_rows = []
    for indicator, (name, unit, _) in INDICATORS.items():
        for row in priorities[priorities.indicator.eq(indicator)].head(3).itertuples():
            priority_rows.append([
                name, row.region, f"{number(row.frequency)} {unit}/năm",
                number(row.population_density_2020, 0), number(row.score, 1), row.priority,
            ])
    report_path = ROOT / "BAO_CAO_THOI_TIET_CUC_DOAN.html"
    report_path.write_text(f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Báo cáo phân tích thời tiết cực đoan ở Việt Nam</title>
<style>
body{{font: 16px/1.55 "Segoe UI", Arial, sans-serif;color:#183238;margin:0;background:#eff4f2}}
main{{max-width:1020px;margin:0 auto;padding:3rem min(5vw,60px);background:#fff}}
h1{{font-size:clamp(2rem,5vw,3.1rem);line-height:1.10;margin:.35em 0;color:#102b30}}
h2{{font-size:1.5rem;color:#106660;margin-top:2rem}} .meta{{color:#47615f}} figure{{margin:1.25em 0}}
img{{display:block;width:100%;height:auto}} figcaption{{color:#47615f;font-size:.92em}}
table{{border-collapse:collapse;width:100%;font-size:.9em}} th,td{{padding:.5em;border:1px solid #d4e0dc;text-align:left}}
th{{background:#e6f3ef}} a{{color:#086a62}}
section,figure{{break-inside:avoid}} @media print{{body,main{{background:#fff}}main{{padding:0}}}}
</style></head><body><main>
<header><p class="meta">Môn Phân tích và trực quan hóa dữ liệu · {first}–{last} · Dữ liệu đến {analysis_end}</p>
<h1>Phân tích thời tiết cực đoan ở Việt Nam</h1>
<p>Nghiên cứu khảo sát mùa xuất hiện, xu hướng theo năm và phân bố theo không gian của bão gần bờ,
mưa lớn và nắng nóng. Trường hợp Đông Hà, Quảng Trị minh họa đối chiếu mưa tích lũy với vùng ngập quan sát.</p></header>

<h2>1. Dữ liệu và phạm vi</h2>
<p>Mưa ngày dùng CHIRPS v3.0 Final RNL, lưới 0,05°, do UC Santa Barbara phát triển; dữ liệu được đọc
từ bản phân phối Zarr trên Hugging Face mà danh mục CGIAR Climate Data Hub liên kết. Nhiệt độ tối đa ngày ở độ cao 2 m dùng NASA POWER T2M_MAX,
dữ liệu MERRA-2 theo giờ Mặt Trời địa phương, lưới khoảng 0,5° × 0,625°.
Quỹ đạo, cường độ và trạng thái bão lấy từ IBTrACS v4r01 của NOAA, khu vực Tây Bắc Thái Bình Dương.</p>
<p>Dùng {metadata["province_count"]} đơn vị trong geoBoundaries v6 VNM ADM1 với địa giới năm
{metadata["boundary_year"]}, cắt theo vùng 101–111°Đ và 7,5–24°B để tập trung vào đất liền và vùng ven bờ.
Đường bờ Natural Earth được cắt quanh phần lãnh thổ nghiên cứu.</p>
<p>Ngày quan sát mới nhất theo nguồn: {"; ".join(f"{metadata['sources'][key]['name']}: {value}" for key, value in metadata.get("source_coverage", {}).items())}.
{"Năm cuối là dữ liệu lũy kế chưa đủ 12 tháng; xu hướng, điểm sàng lọc và so sánh giai đoạn chỉ dùng năm đầy đủ đến " + str(complete_last) + "." if metadata.get("partial_year") else "Toàn bộ giai đoạn hiển thị gồm các năm đầy đủ."}</p>

<h2>2. Phương pháp</h2>
<p>Tại mỗi ô lưới, đếm ngày có mưa ≥ {RAIN_THRESHOLD:g} mm hoặc nhiệt độ tối đa ≥ {HEAT_THRESHOLD:g}°C.
Tổng hợp về tỉnh và toàn quốc bằng trọng số diện tích giao cắt. Một ô chỉ đóng góp khi có đủ ngày trong kỳ,
và vùng chỉ có giá trị khi ít nhất 80% diện tích lưới giao với vùng có dữ liệu hợp lệ.
Các chỉ số ngày là giá trị trung bình theo diện tích và có thể có phần thập phân. Tháng chưa đủ dữ liệu được để trống.
Giá trị năm cuối nếu chưa hoàn chỉnh được ghi nhận là lũy kế đến ngày nêu trên và không dùng để kiểm định xu hướng.</p>
<p>Bão gần bờ được tính một lần cho mỗi mã IBTrACS có điểm tâm thuộc giai đoạn nhiệt đới,
cách đường bờ tối đa {STORM_DISTANCE_KM:g} km và có gió duy trì 1 phút USA_WIND đạt ít nhất {STORM_WIND_KT:g} knot.
Tháng và năm được gán theo lần đầu đạt đủ điều kiện, theo giờ Việt Nam. Với bản ghi sơ bộ thiếu USA_STATUS,
dùng NATURE = TS để xác định trạng thái nhiệt đới. Quỹ đạo PROVISIONAL có tên và NATURE = NR
được tính sơ bộ nếu đạt ngưỡng gió và khoảng cách.</p>
{storm_note}
<p>Kiểm định Mann–Kendall hai phía, có hiệu chỉnh giá trị trùng, đánh giá bằng chứng xu hướng đơn điệu.
Độ dốc Sen lượng hóa mức thay đổi và kèm khoảng tin cậy 95%. Dấu hiệu tự tương quan được sàng lọc
trên phần dư sau khi bỏ xu hướng Sen. Kết quả là phân tích thăm dò trên các chuỗi lịch sử.</p>

<h2>3. Kết quả theo tháng và năm</h2>
{table(["Chỉ số", "Số năm", "TB hằng năm", "Tháng cao nhất", "Độ dốc Sen", "p-value", "Khoảng 95% của độ dốc"], rows)}
<p>Bộ lọc ghi nhận <strong>{total} cơn bão</strong> trong giai đoạn {first}–{last}.
Khi thử phạm vi 150, 200 và 250 km, số cơn lần lượt là {sensitivity["150"]}, {sensitivity["200"]} và {sensitivity["250"]}.
Có {missing_wind} điểm thiếu cường độ trong nhóm ứng viên đã qua bộ lọc vị trí và trạng thái nhiệt đới.</p>
<p>So sánh hai kỳ {period_labels} đối với những chỉ số có dữ liệu đầy đủ ở cả hai kỳ.</p>
<ul>{''.join(findings)}</ul>
<figure>{temporal_figure(annual, complete_monthly, trends)}<figcaption>Hình 1. Biến động hằng năm và tính mùa.
Nét chấm trên chuỗi năm biểu thị đường xu hướng Sen trên các năm đầy đủ. {"Điểm năm cuối là lũy kế đến " + analysis_end + "." if metadata.get("partial_year") else ""}</figcaption></figure>

<h2>4. Phân bố theo không gian</h2>
<figure>{image(spatial_plot(full_annual.loc[full_annual.year.le(complete_last)]), "Bản đồ quỹ đạo bão, ngày mưa lớn và ngày nắng nóng theo tỉnh")}
<figcaption>Hình 2. Quỹ đạo bão và tần suất ngày mưa lớn, ngày nóng
trung bình của các năm hợp lệ. Vùng xám trên hai bản đồ tần suất biểu thị thiếu dữ liệu.</figcaption></figure>
<p>Dashboard cho chọn tỉnh, giai đoạn và cách tô màu theo số ngày trung bình hoặc nhóm tần suất tương đối.
Trong nhóm tần suất, “thấp”, “vừa” và “cao” mô tả thứ hạng tương đối giữa các tỉnh có dữ liệu trong giai đoạn đã chọn.</p>
<p>Để sàng lọc rủi ro, mỗi tỉnh nhận một điểm từ 0 đến 100 bằng trung bình thứ hạng phân vị của tần suất
và mật độ dân số WorldPop 2020. Tần suất bằng 0 nhận điểm 0. Tần suất bão theo tỉnh dùng số mã cơn đi gần
đoạn bờ của tỉnh, áp dụng cùng ngưỡng cường độ và khoảng cách. Một cơn có thể đi gần nhiều tỉnh, nên các số
theo tỉnh không cộng trực tiếp thành tổng toàn quốc. Bảng dưới trình bày ba điểm cao nhất cho từng hiện tượng.</p>
{table(["Hiện tượng", "Tỉnh theo địa giới nghiên cứu", "Tần suất", "Người/km²", "Điểm/100", "Mức"], priority_rows)}

<h2>5. Mưa lũ Đông Hà tháng 10/2020</h2>
<p>Copernicus EMSR472 AOI02 lập bản đồ vùng ngập từ ảnh Sentinel-1A chụp lúc {case["image_time"]}.
Diện tích hợp nhất các vùng ngập được lập bản đồ, trong phạm vi khảo sát và ảnh sau sự kiện,
xấp xỉ <strong>{number(case["flood_area_km2"])} km²</strong>.
Mưa tích lũy trung bình trên phần đất trong vùng khảo sát từ {case["rain_first"]} đến {case["rain_last"]}
là <strong>{number(case["rain_total_mm"])} mm</strong>, tính trên các ngày hoàn chỉnh trước ngày chụp.</p>
<p>Chồng vùng ngập với WorldPop 2020 cho ước tính <strong>{number(case["population_in_flood_2020"], 0)} người</strong>
sống trong phần diện tích ngập được lập bản đồ. Phép tính phân bổ dân số mỗi ô 1 km theo tỷ lệ diện tích giao với vùng ngập.
Số này mô tả phơi nhiễm không gian và phụ thuộc vào giả định dân số phân bố đều trong từng ô.</p>
<figure>{image(flood_plot(case), "Bản đồ mưa và vùng ngập cùng biểu đồ lượng mưa ngày ở Đông Hà")}
<figcaption>Hình 3. Phạm vi ngập theo Copernicus và mưa theo CHIRPS.
Vạch chấm trên biểu đồ đánh dấu ngày thu nhận ảnh. <a href="{metadata["sources"]["flood"]["map"]}">Bản đồ gốc</a>.</figcaption></figure>

<h2>6. Dự báo thời tiết cực đoan</h2>
<h3>Mưa lớn</h3>
{forecast_report("rain")}
<h3>Nắng nóng</h3>
{forecast_report("heat")}
<h3>Bão gần bờ</h3>
{forecast_report("storm")}
{c3s_pilot_report()}

<h2>7. Giới hạn và kết luận</h2>
<p>Độ phân giải lưới giới hạn khả năng suy ra nhiệt độ hoặc mưa tại từng điểm. Phân bổ ngày của CHIRPS RNL
sử dụng ERA5 để chia tổng mưa 5 ngày. Các nguồn cũng giữ quy ước ngày riêng. Mốc khoảng cách bão đo
sự xuất hiện gần bờ, còn thời điểm đổ bộ cần xác định giao điểm của quỹ đạo với đường bờ.</p>
<p>Các biểu đồ giúp xác định thời điểm có tần suất cao theo từng hiện tượng, trong khi độ dốc và p-value
cho biết mức thay đổi ước tính và bằng chứng xu hướng. Điểm ưu tiên kết hợp tần suất với một lát cắt dân số năm 2020.
Đánh giá rủi ro đầy đủ còn cần thông tin về tài sản, mức độ dễ bị tổn thương và khả năng ứng phó.
Ca Đông Hà chỉ đại diện cho phạm vi và thời điểm khảo sát của sản phẩm ngập.</p>

<h2>Tài liệu tham khảo</h2><ul>{source_links}
<li>US Geological Survey. <a href="https://pubs.usgs.gov/tm/04/a03/tm4a3.pdf">Statistical Methods in Water Resources</a>.</li>
<li>UNDRR. <a href="https://www.undrr.org/terminology/disaster-risk">Định nghĩa rủi ro thiên tai</a>.</li>
</ul></main></body></html>""", encoding="utf-8")
    print(f"Report written: {report_path}")


if __name__ == "__main__":
    main()
