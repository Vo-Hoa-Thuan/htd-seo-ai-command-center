# Hướng dẫn vận hành HTD Backlink Engine Pro V1.1

## Khởi động local

Dùng repo Windows, môi trường `.venv` hiện có và mở ứng dụng ở loopback. Store Backlink ghi riêng tại `data/backlink_local/backlinks.sqlite3`. Phiên thao tác này dùng DB sandbox ứng dụng và tắt cấu hình tự động từ `.env`.

```powershell
$env:HTD_OFFLINE_TESTING = '1'
$env:SQLITE_PATH = Join-Path (Get-Location) 'data/htd_backlink_v1_ui_sandbox.db'
$env:DATABASE_URL = 'sqlite:///' + ($env:SQLITE_PATH -replace '\\','/')
$env:HTD_BACKLINK_LOCAL_PERSISTENT = '1'
$env:WP_READ_ONLY_MODE = 'true'
$env:WP_ALLOW_DIRECT_PUBLISH = 'false'
$env:ALLOW_EXTERNAL_CRAWL = 'false'
$env:ALLOW_AUTOPUBLISH = 'false'
$env:ALLOW_AUTO_OUTREACH = 'false'
$env:ALLOW_PAID_API = 'false'
$env:HTD_BACKLINK_DISCOVERY_ENABLED = '0'
$env:HTD_BACKLINK_ENABLE_OLLAMA = '0'
.\.venv\Scripts\python.exe -B -X utf8 scripts/run_app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true --browser.gatherUsageStats false
```

Giữ các giá trị OAuth sandbox theo [hướng dẫn local gốc](USER_GUIDE_VI.md#1-mở-ứng-dụng-local-lần-đầu). Mở `http://127.0.0.1:8502` và chọn **Backlink Discovery**. Xem sổ pilot Tavily với CLI `dashboard --tavily` của `scripts.backlink_discovery_pilot`. Chế độ đọc giữ `HTD_BACKLINK_DISCOVERY_ENABLED=0`.

## Quy trình hằng ngày

1. **Chọn chiến dịch** Camera hành trình ô tô hoặc Android Box, kiểm tra từ khóa và URL đích. Chọn nguồn **Danh sách thủ công**, GSC Links CSV, Bing Backlinks CSV hoặc nguồn LIVE đã được duyệt. Đưa CSV Bing và CSV URL nguồn vào **Nguồn và nhập dữ liệu**.
2. **Tìm nguồn và lọc trùng.** Chạy Discovery local hoặc mở manifest LIVE đã có. Xem điểm nội bộ và provenance. Đánh dấu **Gộp URL từ các lượt của chiến dịch** để làm worklist. Hàng `NOT_ATTEMPTED` giữ nguyên đến khi có manifest mới. Phiên `FAIL` không làm mất URL đã lưu.
3. **Chọn nguồn cần xác minh** từ ứng viên HTTPS và xem phạm vi. Bản xem trước cần được chốt thành manifest có hash gắn SQLite rồi phê duyệt. Mở đúng Stage B, kiểm tra URL, robots, thời hạn, quota và nút chạy. Các quan sát đã có xem ở **Monitoring** hoặc tải CSV.
4. **Tạo nội dung.** Vào **Backlink Content Studio**, chọn kênh và loại nội dung. `LOCAL` cho phép nhập tay. Muốn dùng model đã cài, đặt `HTD_BACKLINK_ENABLE_OLLAMA=1`, `OLLAMA_BASE_URL=http://127.0.0.1:11434` và `OLLAMA_MODEL_NAME=qwen3:4b-instruct` trước khi mở lại. Chọn độ dài và mã sản phẩm nếu Backlink store được cung cấp dữ kiện đã kiểm chứng. Đọc QA và nêu nguồn. Mẫu hoặc văn bản nhập tay duy trì khi Ollama chưa sẵn sàng.
5. **Phê duyệt và xuất bản nháp.** Kiểm tra nội dung và đích. Xuất TXT/JSON để vận hành đăng thủ công đúng quyền. Publisher tự động hiện ở MOCK. Ghi biên nhận thủ công với quyền reviewer loopback bằng `HTD_BACKLINK_MANUAL_REVIEWER=1`. Chứng từ người duyệt vẫn cần xác minh backlink riêng.
6. **Theo dõi.** Mở trang Monitoring để xem URL nguồn/đích, HTTP, anchor và rel, ngày kiểm tra, lỗi và lịch. `NEW`/ `LOST` của LIVE chỉ xuất phát từ quan sát LIVE theo cặp nguồn/đích. Tín hiệu kỹ thuật của trang mô tả mẫu HTML. Lịch HTTP bên ngoài cần quyền và budget riêng.

## Chạy lịch local và dừng khẩn cấp

Ở môi trường local trên, chọn giờ trong **Lịch tự động** và bật đúng nhiệm vụ. Một tick hoặc vòng chờ chạy dưới đây. Các lệnh dùng cùng SQLite với Dashboard.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.run_backlink_scheduler
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.run_backlink_scheduler --watch --interval 45
```

Chọn **EMERGENCY STOP** trong **Cấu hình và an toàn** với quyền reviewer local trên loopback. Dừng worker đầu cuối bằng Ctrl+C. Quyền reviewer cho scheduler/MOCK dùng `HTD_BACKLINK_MOCK_REVIEWER=1` trong phiên local. Với pilot được cấp quyền riêng, dùng CLI sau, thay đúng ID và hash. Sau đó kiểm tra status và ledger.

```powershell
.\.venv\Scripts\python.exe -B -m scripts.backlink_discovery_pilot stop <pilot-id> --reviewer <reviewer-id> --hash <approved-hash>
```

## Backup và khôi phục

Tạm dừng campaign, scheduler và thao tác Publisher. Dùng SQLite backup API qua `LocalBacklinkDatabase` vào thư mục NTFS mới ngoài repo. Phục hồi vào staging local mới, kiểm tra `PRAGMA integrity_check`, `foreign_key_check`, campaign, lịch và receipt trước khi cutover. Manifest pilot gắn định danh tệp nên cần xác minh và duyệt lại sau khi đổi SQLite. [Lệnh backup/khôi phục](USER_GUIDE_VI.md#4-backup-và-phục-hồi)

[Manifest Tavily](FINAL_OPERATIONAL_RELEASE.md) · [Manifest Stage B](STAGE_B_VERIFICATION_APPROVAL.md) · [Quyết định phát hành](MANAGEMENT_REPORT_20261130.md)
