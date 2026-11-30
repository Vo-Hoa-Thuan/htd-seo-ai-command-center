# Phase 02 — Backlink Discovery & Gap

Triển khai trên nhánh cục bộ **feature/htd-backlink-engine**, từ baseline **9280cbe**. Trang **Backlink Discovery** nằm trong sidebar Streamlit hiện có. Luồng MVP xử lý danh sách thủ công, fixture, CSV backlink và file GSC Links do người dùng cung cấp.

| File | Vai trò |
|---|---|
| core/backlink_urls.py, services/backlink_evidence.py | Chuẩn hóa URL/hostname, đọc CSV UTF-8, trích href/anchor/rel từ HTML, phân loại cơ hội, xuất CSV có bảo vệ công thức. |
| connectors/backlink_http.py, connectors/backlink_providers.py | Fetcher có kiểm tra DNS và ghim IP kết nối, kiểm tra redirect, robots, giới hạn tải và retry. Có interface Search Provider và Backlink Data Provider. Adapter MVP dùng manual, CSV/GSC, fixture hoặc HTTP mock. Adapter API backlink trả BLOCKED. |
| core/backlink_schema.py, services/backlink_discovery.py | Schema và migration cục bộ, quản lý đối thủ theo keyword, lưu bằng chứng và log fetch, so sánh gap, cache kết quả mock 15 phút và audit theo run. |
| pages/14_Backlink_Discovery.py, ui/backlink_discovery.py, ui/sidebar.py | Trang nhập liệu, chọn provider, xác minh fixture, chạy gap, lọc cơ hội và export. Trang vẫn hoạt động với SQLite riêng khi DB của ứng dụng chưa tồn tại. |
| tests/test_06_gsc_ga4_connectors.py, tests/fixtures/demo_gsc_queries.csv, tests/fixtures/demo_ga4_landing.csv | Thay phụ thuộc vào hai CSV trong thư mục sample_data (bị Git ignore) bằng fixture tổng hợp đúng schema. Giữ assertion của bài join GSC/GA4. |
| tests/test_69_backlink_http.py, tests/test_70_backlink_discovery.py | Kiểm tra mạng bằng mock, parser, gap, giao dịch SQLite, backup/restore và luồng Streamlit. |

Tái sử dụng **DatabaseManager**, bảng **audit_logs**, Streamlit/sidebar/theme, BeautifulSoup và hàm xử lý tiếng Việt. Transport dùng Python stdlib vì crawler hiện có nhắm host HTD, còn verifier cần xác minh và ghim đích thật ở từng redirect. Không thêm dependency, không chép code OSS. Dùng mô hình import → verify → summary đã đối chiếu tại Phase 01.

SQLite tự tạo **mỗi phiên** trong thư mục tạm. Migration riêng chạy trong một giao dịch, đặt schema version 1 và thêm 5 bảng **backlink_domains**, **backlink_competitors**, **backlink_runs**, **backlink_claims**, **backlink_observations**. Run giữ trạng thái provider, snapshot, thời điểm, lỗi và kết quả gap. Claim dùng khóa duy nhất theo run/hostname/URL nguồn/URL đích, giữ các biến thể anchor và rel riêng trong cùng cặp. Quan sát mock được lưu theo URL nguồn và URL đích. Schema của DB chính và đường khởi tạo chính không đổi. Dữ liệu phiên cần export nếu muốn giữ qua phiên mới.

Gap yêu cầu hai import đúng keyword, target, đối thủ, ngày snapshot và cùng nhãn FIXTURE hoặc IMPORTED. Mỗi bên cần ít nhất một cặp URL nguồn–đích rõ ràng. Báo cáo trừ các hostname đã thấy trong mẫu HTD, kể cả hostname mới ở mức ứng viên, và gộp các cơ hội trùng hostname. Độ phủ là **OBSERVED_SAMPLE**, không phải backlink index. Domain dedup dùng hostname chuẩn hóa, giữ riêng hostname con khi chưa có PSL. Dữ liệu GSC thiếu URL đích được giữ dạng ứng viên. Chỉ HTTP mock được gọi từ UI và kết quả mock không xác minh file người dùng nhập.

## Chạy MVP trên Windows

Trong một PowerShell riêng, từ thư mục repo:

~~~powershell
$env:HTD_OFFLINE_TESTING = '1'
$env:SQLITE_PATH = Join-Path $env:TEMP ('htd-backlink-preview-' + [guid]::NewGuid().ToString('N') + '.db')
$env:WP_READ_ONLY_MODE = 'true'
$env:ALLOW_AUTOPUBLISH = 'false'
$env:ALLOW_AUTO_OUTREACH = 'false'
$env:ALLOW_PAID_API = 'false'
$env:ALLOW_EXTERNAL_CRAWL = 'false'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.maxUploadSize 1 --browser.gatherUsageStats false
~~~

1. Mở **Backlink Discovery**, giữ keyword camera mặc định hoặc chọn keyword Android Box. Chọn **Fixture**, bấm **Chạy Discovery**, rồi **Xác minh HTTP mock**.
2. Bấm **Tạo hai dataset fixture để thử gap**. Chọn đối thủ **competitor.example** cùng hai dataset FIXTURE, rồi **Chạy Backlink Gap**. Với fixture có sẵn, **dealer.example** là cơ hội trong mẫu.
3. Với dữ liệu nhập, lưu đối thủ theo keyword rồi chọn **CSV backlink** hoặc **GSC Links export**. CSV chuẩn hỗ trợ các cột **source_url,target_url,anchor,rel,context**. File chỉ có **Latest links** hoặc **Top linking sites** cũng nhập được ở mức ứng viên. Chọn đúng chủ dataset và ngày snapshot. Dùng **Export CSV** để giữ kết quả đã lọc.

Chi phí MVP **0 lượt gọi AI, 0 lượt gọi API backlink trả phí**. Nhánh làm việc chưa có commit Phase 02.
