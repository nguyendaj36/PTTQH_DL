# Phân tích thời tiết cực đoan ở Việt Nam

Đồ án phân tích mùa xuất hiện, xu hướng theo năm và phân bố không gian của bão gần bờ, mưa lớn và nắng nóng từ năm 2001 đến ngày dữ liệu mới nhất có chung giữa các nguồn. Mặc định chương trình kiểm tra đến năm hiện tại. Ca Đông Hà đối chiếu mưa tích lũy với vùng ngập được lập bản đồ tháng 10/2020. Dashboard có thêm bản đồ sàng lọc rủi ro kết hợp tần suất với mật độ dân số.

## Chạy dashboard

Sau khi tải mã nguồn từ GitHub, xem [hướng dẫn chạy từ đầu](HUONG_DAN_KHOI_CHAY_DU_AN.txt) để tạo môi trường Python và tạo dữ liệu. Các gói Python được cài theo `requirements.txt`. Các lệnh `weather.download` và `weather.prepare` tạo thư mục `data/` trên máy.

Mở PowerShell trong thư mục dự án. Môi trường của lần chạy được kiểm tra là Python 3.14 trên Windows. Nếu dự án đã có môi trường và thư mục dữ liệu tổng hợp, chạy trực tiếp lệnh sau.

    .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 30000

Mở [dashboard cục bộ](http://127.0.0.1:30000). Dữ liệu để vẽ và bản đồ được đọc từ data/processed/. Dashboard dùng bản đồ nền trắng với các lớp hình học cục bộ nên có thể trình bày khi mạng chậm hoặc mất mạng.

## Cài lại và tái tạo kết quả

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m weather.download
    .\.venv\Scripts\python.exe -m weather.prepare
    .\.venv\Scripts\python.exe -m weather.report

Nếu lệnh python trên Windows đang trỏ đến Microsoft Store, dùng đường dẫn đến Python đã cài cho lệnh tạo môi trường. Lệnh tải cần Internet. Dữ liệu lịch sử cũ được giữ cache; chương trình kiểm tra/cập nhật lại IBTrACS và tải mới hai năm gần nhất của CHIRPS, NASA POWER. Năm hiện tại có thể chỉ có dữ liệu đến một ngày trong năm. Khi tổng hợp, chương trình chọn ngày chung mới nhất giữa ba nguồn và ghi phạm vi thực tế vào data/processed/metadata.json. Nếu nguồn chưa có dữ liệu năm hiện tại, chương trình tự dừng ở mốc mới nhất có thể dùng.

Sau khi tải dữ liệu, chạy lại `weather.prepare`, `weather.figures` và `weather.report` để cập nhật bảng, dashboard, biểu đồ PNG và báo cáo HTML. Giá trị của năm chưa đủ 12 tháng được ghi nhận là lũy kế đến ngày dữ liệu chung; chương trình không dùng năm đó cho kiểm định xu hướng, so sánh hai giai đoạn hoặc bản đồ điểm sàng lọc. Các tháng chưa đầy đủ được để trống.

Có thể giới hạn năm cuối bằng `--last-year 2025` hoặc chọn nguồn tải riêng bằng `--only assets`, `--only rain` hay `--only heat`. Nguồn NOAA IBTrACS được kiểm tra lại khi chạy lệnh tải thông thường; nếu mạng không hoạt động, bản cache được giữ và cảnh báo sẽ hiện trên màn hình. Lệnh xuất báo cáo tạo BAO_CAO_THOI_TIET_CUC_DOAN.html cùng hình nhúng sẵn. Mở bằng trình duyệt để đọc hoặc in.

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
