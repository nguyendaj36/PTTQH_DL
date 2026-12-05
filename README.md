# Phân tích thời tiết cực đoan ở Việt Nam

Đồ án phân tích mùa xuất hiện, xu hướng theo năm và phân bố không gian của bão gần bờ, mưa lớn và nắng nóng từ năm 2001 đến ngày dữ liệu mới nhất có chung giữa các nguồn. Mặc định chương trình kiểm tra đến năm hiện tại. Ca Đông Hà đối chiếu mưa tích lũy với vùng ngập được lập bản đồ tháng 10/2020. Dashboard có thêm bản đồ sàng lọc rủi ro kết hợp tần suất với mật độ dân số.

## Chạy dashboard

Sau khi tải mã nguồn từ GitHub, xem [hướng dẫn chạy từ đầu](HUONG_DAN_KHOI_CHAY_DU_AN.txt) để tạo môi trường Python và tạo dữ liệu. Các gói Python được cài theo `requirements.txt`. Các lệnh `weather.download` và `weather.prepare` tạo thư mục `data/` trên máy.

Mở PowerShell trong thư mục dự án. Môi trường của lần chạy được kiểm tra là Python 3.14 trên Windows. Nếu dùng lại `.venv` từ trước khi chuyển mã vào `src/`, chạy một lần lệnh `.\.venv\Scripts\python.exe -m pip install -e .` để môi trường nhận vị trí mã nguồn mới. Khi đã có môi trường và dữ liệu tổng hợp, chạy lệnh sau.

    .\.venv\Scripts\python.exe -m streamlit run src/app.py --server.address 127.0.0.1 --server.port 30000

Mở [dashboard cục bộ](http://127.0.0.1:30000). Dữ liệu để vẽ và bản đồ được đọc từ data/processed/. Dashboard dùng bản đồ nền trắng với các lớp hình học cục bộ nên có thể trình bày khi mạng chậm hoặc mất mạng.

## Cấu trúc mã nguồn

- `src/app.py` khởi chạy Streamlit và điều hướng. `src/dashboard/` chứa các trang tổng quan, lịch sử, dự báo và sàng lọc rủi ro, cùng bộ đọc dữ liệu và các hàm vẽ biểu đồ dùng chung.
- `src/weather/` chứa các lệnh tải, xử lý và báo cáo. `forecast.py` nhận lệnh dự báo, còn `forecasting/` chứa logic cho từng hiện tượng, lịch kiểm thử và phần đọc, ghi kết quả.
- `src/weather/c3s.py` tải và xử lý dữ liệu C3S. `forecasting/calibration.py` kiểm thử hiệu chỉnh Ridge.
- `tests/`, `data/` và `outputs/` nằm ở thư mục gốc. `pyproject.toml` cấu hình cài đặt từ `src/` và đọc danh sách thư viện từ `requirements.txt`.

## Cài lại và tái tạo kết quả

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e .
    .\.venv\Scripts\python.exe -m weather.download
    .\.venv\Scripts\python.exe -m weather.prepare
    .\.venv\Scripts\python.exe -m weather.forecast
    .\.venv\Scripts\python.exe -m weather.forecast --indicator heat
    .\.venv\Scripts\python.exe -m weather.forecast --indicator storm
    .\.venv\Scripts\python.exe -m weather.report

Nếu lệnh python trên Windows đang trỏ đến Microsoft Store, dùng đường dẫn đến Python đã cài cho lệnh tạo môi trường. Lệnh tải cần Internet. Dữ liệu lịch sử cũ được giữ cache; chương trình kiểm tra/cập nhật lại IBTrACS và tải mới hai năm gần nhất của CHIRPS, NASA POWER. Năm hiện tại có thể chỉ có dữ liệu đến một ngày trong năm. Khi tổng hợp, chương trình chọn ngày chung mới nhất giữa ba nguồn và ghi phạm vi thực tế vào data/processed/metadata.json. Nếu nguồn chưa có dữ liệu năm hiện tại, chương trình tự dừng ở mốc mới nhất có thể dùng.

Sau khi tải dữ liệu, chạy lại `weather.prepare`, các lệnh `weather.forecast` ở trên, `weather.figures` và `weather.report` để cập nhật bảng, dashboard, dự báo, biểu đồ PNG và báo cáo HTML. Giá trị của năm chưa đủ 12 tháng được ghi nhận là lũy kế đến ngày dữ liệu chung; chương trình không dùng năm đó cho kiểm định xu hướng, so sánh hai giai đoạn hoặc bản đồ điểm sàng lọc. Các tháng chưa đầy đủ được để trống.

Có thể giới hạn năm cuối bằng `--last-year 2025` hoặc chọn nguồn tải riêng bằng `--only assets`, `--only rain` hay `--only heat`. Nguồn NOAA IBTrACS được kiểm tra lại khi chạy lệnh tải thông thường; nếu mạng không hoạt động, bản cache được giữ và cảnh báo sẽ hiện trên màn hình. Lệnh xuất báo cáo tạo BAO_CAO_THOI_TIET_CUC_DOAN.html cùng hình nhúng sẵn. Mở bằng trình duyệt để đọc hoặc in.

## Dự báo mưa lớn theo tỉnh

Chạy `python -m weather.forecast` sau `weather.prepare`. Lệnh đọc `monthly.csv`, `annual.csv` và `metadata.json`, rồi lưu kết quả vào `data/processed/rain_forecast.json`. Mặc định dự báo tháng liền sau tháng cuối có quan sát mưa lớn theo tỉnh và kiểm thử trên ba năm đầy đủ gần nhất đủ điều kiện. Có thể chọn tháng đích bằng `--target YYYY-MM` và dùng `--test-years 2` để kiểm thử hai năm. Chạy lại lệnh dự báo khi bộ dữ liệu được chuẩn bị lại.

Chỉ số dự báo là số ngày mưa từ 50 mm trở lên tại mỗi ô lưới, lấy trung bình theo diện tích của tỉnh. Quy trình chỉ dùng dữ liệu đến hai tháng trước tháng đích để mô phỏng lịch công bố [CHIRPS Final](https://www.chc.ucsb.edu/data/chirps3). Biến xu hướng là độ dốc Sen tính trên 10 năm đã đủ dữ liệu theo mốc phát hành, yêu cầu ít nhất 7 năm có quan sát hợp lệ.

Kiểm thử lần lượt từng tháng trên cùng các cặp tỉnh–tháng cho ba phương án gồm trung vị theo mùa, gradient boosting cơ bản và gradient boosting có độ dốc Sen. Chọn mô hình có xu hướng khi MAE chung thấp hơn cả hai phương án còn lại, MAE thấp hơn mô hình cơ bản trong đa số năm kiểm thử và MAE mùa mưa ít nhất ngang bằng mô hình cơ bản. Nếu điều kiện đó chưa đạt, chọn phương án có MAE chung thấp hơn giữa mô hình cơ bản và trung vị theo mùa. Mùa mưa trong phần kiểm thử gồm 6 tháng có chỉ số mưa lớn trung bình cao nhất trong lịch sử khả dụng của mỗi tỉnh.

Mở **Dự báo** trên thanh bên và chọn một tỉnh để xem dự báo, tháng quan sát gần nhất trên biểu đồ, mốc dữ liệu có sẵn khi phát hành dự báo và kết quả kiểm thử. Báo cáo HTML có bảng sai số của cả ba phương án sau khi chạy `weather.report`.

## Dự báo nắng nóng theo tỉnh

Chạy `python -m weather.forecast --indicator heat` để đọc chỉ số `heat` trong `monthly.csv` và tạo `data/processed/heat_forecast.json`. Tháng đích mặc định là tháng liền sau tháng nắng nóng cuối cùng có quan sát hợp lệ. Các tùy chọn `--target` và `--test-years` điều khiển tháng đích và thời gian kiểm thử như ở dự báo mưa lớn.

Mô hình chính lấy trung vị chỉ số cùng tỉnh, cùng tháng trong 10 năm trước đó. Hai phương án so sánh là trung vị trên toàn bộ lịch sử khả dụng và hồi quy Theil–Sen theo tỉnh và tháng. Tại mỗi mốc giả lập trước tháng đích, chỉ dùng các tháng đầy đủ có thể đã công bố. Dữ liệu khí tượng của [NASA POWER](https://power.larc.nasa.gov/docs/faqs/data/) thường được công bố sau 2–3 ngày.

Chọn **Dự báo → Nắng nóng** trên dashboard. Biểu đồ kiểm thử đối chiếu dự báo chính với thực tế, cùng bảng MAE chung và MAE trên các tỉnh–tháng có ít nhất 5 ngày nắng nóng trung bình theo diện tích.

## Dự báo bão gần bờ

Chạy `python -m weather.forecast --indicator storm` để tạo `data/processed/storm_forecast.json`. Kết quả là xác suất có ít nhất một cơn lần đầu đạt tiêu chí bão gần bờ trong tháng trên toàn vùng bờ biển nghiên cứu. Tháng đích mặc định là tháng sau quan sát đủ dữ liệu mới nhất trong `monthly.csv`.

Mô hình chính tính xác suất bằng `(k + 1) / (n + 2)`, với `k` năm có bão trong cùng tháng trên `n` năm đủ 12 tháng đã chốt. Hồi quy logistic dùng sin và cos của tháng làm mô hình so sánh. Kiểm thử mặc định dùng ba năm đủ điều kiện gần nhất, với lịch sử của các năm trước đó và điểm Brier cho cả hai mô hình. Chương trình lọc các năm có bản ghi sơ bộ theo `metadata.json`.

Chọn **Dự báo → Bão gần bờ** để xem xác suất tháng đích, số năm làm căn cứ, biểu đồ theo tháng và kết quả kiểm thử. Báo cáo HTML trình bày cùng các kết quả này.

## Thử nghiệm C3S + Ridge

Thí điểm mặc định gồm Quảng Trị, Nghệ An và Bà Rịa–Vũng Tàu. Sau khi chuẩn bị dữ liệu project, cấu hình [CDS API](https://cds.climate.copernicus.eu/en/how-to-api) trên máy và chấp nhận điều khoản của [bộ dữ liệu dự báo ngày C3S](https://cds.climate.copernicus.eu/datasets/seasonal-original-single-levels?tab=download) trong tài khoản CDS.

    .\.venv\Scripts\python.exe -m weather.c3s
    .\.venv\Scripts\python.exe -m weather.report

Nếu đã tải tệp NetCDF ECMWF SEAS5.1, dùng `python -m weather.c3s --input-dir data/raw/c3s` để đọc dữ liệu trên máy. Có thể chỉ định tỉnh bằng cách lặp `--province "Tên tỉnh"`. Các tùy chọn `--first-year` và `--test-years` mặc định lần lượt là 2010 và 3. Chương trình bỏ khoảng kỳ khởi tạo 2017–10/2022 khi lấy dữ liệu của hệ thống 51, theo phạm vi phát hành của ECMWF. [Phạm vi dữ liệu C3S](https://confluence.ecmwf.int/pages/viewpage.action?pageId=639227342)

Mỗi tháng đích dùng bản khởi tạo từ tháng trước. Chương trình lấy chênh lệch mưa tích lũy giữa hai mốc 24 giờ và đổi nhiệt độ tối đa sang °C. Sau khi đếm ngày đạt ngưỡng tại mỗi ô, chương trình tính trung bình theo diện tích tỉnh cho từng thành viên dự báo. Ridge dùng mức trung vị, trung bình và độ phân tán giữa các thành viên C3S để ước tính phần hiệu chỉnh. Kiểm thử cuốn chiếu theo tháng, sử dụng nhãn đã có trước mốc phát hành và so sánh trên các cặp tỉnh–tháng chung.

Kết quả lưu vào `data/processed/c3s_ridge.json` và xuất hiện trong **Dự báo → Thử nghiệm C3S + Ridge** khi khớp bộ dữ liệu đang hiển thị. Bảng ghi MAE chung, MAE tháng mạnh và sai số có dấu. MAE tháng mạnh dùng ngưỡng quan sát từ 1 ngày mưa lớn hoặc 5 ngày nắng nóng trung bình theo diện tích.

## Xuất hình để chèn vào báo cáo

    .\.venv\Scripts\python.exe -m weather.figures

Lệnh đọc dữ liệu đã tổng hợp và xuất 12 ảnh PNG 300 DPI vào outputs/figures/. Có thể chèn các tệp PNG trực tiếp vào Word hoặc slide.

| Hình | Nội dung |
| --- | --- |
| 01–04 | Khám phá dữ liệu, xu hướng Mann–Kendall và Sen, bản đồ toàn quốc, vùng ngập Đông Hà. |
| 05–06 | Bão theo tháng và năm, gió và khoảng cách ở điểm đầu tiên đạt tiêu chí, tần suất theo đoạn bờ và độ nhạy của ngưỡng khoảng cách. |
| 07–08 | Mùa mưa lớn và mùa nắng nóng tại 12 tỉnh dẫn đầu từng chỉ số. |
| 09–10 | So sánh 2001–2012 với giai đoạn từ 2013 đến năm đầy đủ mới nhất ở cấp toàn quốc và cấp tỉnh. |
| 11–12 | Bản đồ điểm sàng lọc rủi ro và mưa lũy kế trong ca Đông Hà. |

## Dữ liệu và quy ước

| Dữ liệu | Cách dùng |
| --- | --- |
| CHIRPS v3.0 Final RNL | Mưa ngày 0,05°. Tải Zarr v3 từ bản phân phối Hugging Face do CGIAR Climate Data Hub liên kết; dữ liệu gốc do Climate Hazards Center cung cấp. Đếm ngày đạt ít nhất 50 mm. |
| NASA POWER Daily T2M_MAX | Nhiệt độ tối đa ở 2 m, theo giờ Mặt Trời địa phương. Đếm ngày đạt ít nhất 35°C. |
| NOAA IBTrACS v4r01 WP | Xét quỹ đạo chính và quỹ đạo sơ bộ, với USA_WIND ≥ 34 knot và cách đường bờ nghiên cứu ≤ 200 km. Đếm một mã SID một lần và gán kỳ theo thời điểm đầu tiên đạt điều kiện. |
| geoBoundaries v6 và Natural Earth | Dùng bộ địa giới cố định năm 2008, cắt theo vùng 101–111°Đ và 7,5–24°B cho phần đất liền, ven biển. |
| Copernicus EMSR472 AOI02 | Dùng vùng ngập và phạm vi ảnh Sentinel-1A sau sự kiện tại Đông Hà. Mưa đối chiếu lấy từ 06 đến 12/10/2020. |
| WorldPop Việt Nam 2020 | Dùng lưới dân số khoảng 1 km để tính mật độ theo tỉnh và ước tính phơi nhiễm trong ca Đông Hà. |

Số ngày mưa lớn và nóng được tính trước tại từng ô, rồi lấy trung bình theo diện tích giao với vùng. Mỗi ô cần đủ ngày trong kỳ. Vùng cần ít nhất 80% diện tích lưới giao với vùng có dữ liệu hợp lệ. Kỳ thiếu được để trống trong CSV. Nếu năm cuối chưa hoàn chỉnh, số năm đó là lũy kế đến ngày chung mới nhất và chỉ để tham khảo; xu hướng dùng Mann–Kendall và độ dốc Sen trên các năm đầy đủ, với cảnh báo tự tương quan trên phần dư.

Với quỹ đạo bão sơ bộ thiếu USA_STATUS, chương trình dùng NATURE = TS để xác định trạng thái nhiệt đới. Quỹ đạo PROVISIONAL có tên và NATURE = NR được tính sơ bộ nếu đạt đủ hai ngưỡng. Kiểm định xu hướng và điểm sàng lọc bão dùng các năm đủ 12 tháng có dữ liệu đã chốt. [Tài liệu NOAA IBTrACS](https://www.ncei.noaa.gov/products/international-best-track-archive)

Điểm sàng lọc kết hợp thứ hạng tần suất lịch sử và mật độ dân số 2020 với trọng số bằng nhau. Đây là chỉ số ưu tiên so sánh trong phạm vi nghiên cứu. Dữ liệu dễ bị tổn thương, thiệt hại và năng lực ứng phó cần được bổ sung để đánh giá rủi ro đầy đủ.

## Kiểm tra kết quả

1. Mở **Tổng quan** và so với các bảng annual.csv, trends.csv trong data/processed/.
2. Trong **Mưa lớn** hoặc **Nắng nóng**, chọn tỉnh. Ở mỗi mốc **Bắt đầu** và **Kết thúc**, chọn riêng **Năm** và **Tháng**. Ví dụ, chọn từ 01/2026 đến 10/2026 với bộ dữ liệu hiện tại. Các ô ở mốc kết thúc chỉ cho chọn trong phạm vi có dữ liệu liên tục kể từ mốc bắt đầu.
3. Trong **Bão gần bờ**, đổi tháng và năm ở hai mốc, rồi đối chiếu điểm đầu tiên đủ điều kiện trên bản đồ với bảng storm_events.csv.
4. Đổi hiện tượng ở **Sàng lọc rủi ro** để xem bản đồ và bảng điểm theo tỉnh.

Tệp KE_HOACH_HOAN_THIEN_DE_TAI.txt có hướng dẫn triển khai và câu hỏi luyện nghiệm thu. Báo cáo HTML ghi kết quả tính được và trích dẫn nguồn của lần phân tích.
