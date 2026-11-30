# Phase 02.1 — Kết quả kiểm thử

Môi trường Windows và Python trong **.venv**. Runner offline của HTD chặn mạng và việc mở .env, secrets hoặc database production. Runner cũng tắt persistent store mặc định, để bài test bật riêng trên thư mục tạm.

| Lượt chạy | Kết quả thực tế |
|---|---|
| Đối chứng trên git archive của 9280cbe, chọn đúng 8 ca cũ | **2 failed, 6 errors**. Tái hiện hai lỗi hiển thị monitor và sáu lỗi setup Guided SEO. |
| Nhóm writer, WordPress mock và Streamlit smoke sau khi cấp fixture | **28 passed**, 19,78 giây. |
| Module 69/70/71, HTTP mock, CSV, SQLite và persistence | **53 passed**, 11,94 giây. |
| Lượt kiểm thử chọn lọc cuối module 01/02/03/05/08/09/10/11/12/13/14/20/36/37/39/68/69/70/71 | **152 passed**, 68,64 giây. Bao phủ toàn bộ 45 ca trước đây và kiểm tra bước Guided SEO vẫn xuất hiện khi tồn tại job. |
| Full regression cuối, 71 module | **1.232 PASS · 0 FAIL · 0 ERROR · 0 SKIPPED · 0 XFAIL**. Runner trả exit 0 sau 755,38 giây. 70 module cũ đạt 1.224 ca, module persistence mới đạt 8 ca. Các tập Phase 01 và Phase 02 lần lượt đạt 194/194 và 45/45 trong lượt này. |

~~~powershell
$targets = Get-ChildItem tests -File | Where-Object Name -Match '^test_(01|02|03|05|08|09|10|11|12|13|14|20|36|37|39|68|69|70|71)_'
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 280 -- -q -p no:cacheprovider --tb=short @($targets.FullName)
.\.venv\Scripts\python.exe scripts/run_tests.py --output-dir logs/regression_phase02_1_20261128
.\.venv\Scripts\python.exe -m pip check
~~~

## Bằng chứng nghiệm thu

- **Fixture.** Importer xác nhận đủ 117 chủ đề, 29 model và 182 URL. Hai lần sinh độc lập cho cùng nội dung cell Excel và cùng bytes Markdown. Bài join GSC/GA4 vẫn kiểm tra kết quả định lượng với hai CSV tổng hợp cũ.
- **HTTP.** Module 69 dùng DNS/HTTP mock để kiểm tra IPv4/IPv6 không public, thay đổi DNS, redirect, robots, size gốc/giải nén, timeout và credential. Bài test đường kết nối ghim địa chỉ IP số, kiểm tra peer từ transport mock và xác minh cấu hình TLS theo hostname. Một phép kiểm độc lập với lớp mock trong module 69 dùng **HTTPConnection thật của stdlib**, thay socket bằng mock cho IPv4 và IPv6. Cả hai lần connect nhận đúng địa chỉ số, không gọi resolver lần hai và không gửi Cookie/Authorization. Cổng crawl LIVE mặc định đóng.
- **CSV và file.** Export trung hòa giá trị mở đầu bằng công thức. Parser từ chối CSV sai cú pháp, cột mơ hồ và byte NUL trước khi ghi. Test nhập chuỗi có dấu nháy và dấu phân cách vào scope SQLite xác nhận tham số được lưu đúng. Local store từ chối DB ngoại lai và sidecar hardlink trên fixture.
- **Persistence.** E2E mock nhập GSC/CSV, chuẩn hóa trùng URL, tra đối thủ, tính gap, lưu evidence và xuất lại CSV từ dữ liệu đọc sau restart. Test mở tiến trình Python mới với SQLite cũ, tạo phiên Streamlit mới, rerun trong cùng phiên và giữ tách scope Android Box với camera. Tám lượt import đồng thời hội tụ một run và một audit event.
- **Migration và backup.** SQLite fixture xác nhận DDL lặp, rollback khi lỗi, FK và giữ dữ liệu cũ. Backup một store persistent rồi mở lại ở workspace fixture khác, so sánh claim và audit history. Store từ chối schema version không hỗ trợ.
- **Chi phí.** Payload nhập và HTTP mock xử lý bằng rule. Bộ test không gọi AI hay paid API. Adapter paid không được gọi khi bị chặn.

## Full regression và phát hành

Log dạng văn bản và JUnit cho toàn bộ suite được ghi vào **logs/regression_phase02_1_20261128/**. Đối chiếu AST với HEAD xác nhận giữ đủ **98 assertion** gốc trong các file test sửa. Không thêm skip hoặc xfail. QA15 yêu cầu review độc lập từ người không thực hiện thay đổi. Đối chứng clean baseline, kiểm tra bản tái tạo, JUnit và rà soát diff là bằng chứng kỹ thuật, chưa thay thế buổi review đó.

Metadata của **data/htd_seo.db** khớp trước/sau (**6.119.424 byte**, lần sửa cuối **23/11/2026 17:29:35 UTC+7**). Kiểm tra chỉ dùng metadata file. **pip check** đạt. Rà soát file dự kiến đưa vào commit không tìm thấy mẫu credential và không bao gồm thư mục dữ liệu. Nhánh **feature/htd-backlink-engine** giữ working tree để review. HEAD, main, origin/main vẫn ở commit **9280cbe**.
