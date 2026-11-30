# Hướng dẫn HTD Backlink Engine trên Windows

## 1. Mở ứng dụng local lần đầu

Từ gốc repo trên ổ NTFS, dùng Python trong `.venv` đã chuẩn bị với `requirements.txt`. Ví dụ này dùng entry point Windows có sẵn của HTD và port riêng. App chính khởi tạo một DB thử nghiệm. Store Backlink nằm riêng tại `data/backlink_local/backlinks.sqlite3`. Dùng cửa sổ PowerShell riêng cho phiên local này.

```powershell
Test-Path -LiteralPath '.\.venv\Scripts\python.exe'
$env:HTD_OFFLINE_TESTING = '1'
$env:SQLITE_PATH = Join-Path (Get-Location) 'data/htd_backlink_v1_ui_sandbox.db'
$env:DATABASE_URL = 'sqlite:///' + ($env:SQLITE_PATH -replace '\\','/')
$env:WP_READ_ONLY_MODE = 'true'
$env:WP_ALLOW_DIRECT_PUBLISH = 'false'
$env:ALLOW_AUTOPUBLISH = 'false'
$env:ALLOW_AUTO_OUTREACH = 'false'
$env:ALLOW_PAID_API = 'false'
$env:ALLOW_EXTERNAL_CRAWL = 'false'
$env:AUTONOMOUS_MODE = 'false'
$env:ALLOW_HUMAN_APPROVED_WP_DRAFTS = 'false'
$env:HTD_BACKLINK_LOCAL_PERSISTENT = '1'
$env:HTD_BACKLINK_ENABLE_OLLAMA = '0'
$env:HTD_BACKLINK_MOCK_REVIEWER = '1'
foreach ($setting in 'GEMINI_API_KEY','QA_REVIEWER_API_KEY','GROQ_API_KEY','SERPAPI_API_KEY','WP_USERNAME','WP_APP_PASSWORD','GA4_PROPERTY_ID') {
    Remove-Item -LiteralPath "Env:$setting" -ErrorAction SilentlyContinue
}
$env:GOOGLE_OAUTH_CLIENT_SECRETS_FILE = Join-Path $env:TEMP 'htd-backlink-mock-no-client.json'
$env:GOOGLE_OAUTH_TOKEN_FILE = Join-Path $env:TEMP 'htd-backlink-mock-no-token.enc'
$env:GOOGLE_APPLICATION_CREDENTIALS = Join-Path $env:TEMP 'htd-backlink-mock-no-adc.json'
.\.venv\Scripts\python.exe -B -X utf8 scripts/run_app.py --server.address 127.0.0.1 --server.port 8502 --server.headless true --browser.gatherUsageStats false
```

Mở trình duyệt tại `http://127.0.0.1:8502`, rồi chọn **Backlink Discovery** ở sidebar. `LOCAL_PERSISTENT` giữ dữ liệu qua lần mở lại. Đặt `HTD_BACKLINK_LOCAL_PERSISTENT=0` trước khi mở lại nếu muốn phiên fixture tạm. Khi gặp `STORAGE_ISOLATION_BLOCKED`, kiểm tra ổ NTFS, ACL và đường dẫn do chính tài khoản hiện tại quản lý. Giữ nguyên các kiểm tra an toàn. `run_windows.bat` là launcher cấu hình ứng dụng thường dùng, cần `.env` và kiểm tra startup riêng.

## 2. Dữ liệu, nội dung và duyệt

1. Trong **Chiến dịch Backlink**, tạo hai chiến dịch mẫu hoặc thêm phạm vi từ khóa và URL đích, đối thủ, nguồn, kênh và ngân sách. Camera là P1, Android Box là P2. Chọn `FIXTURE` để bắt đầu với dữ liệu mẫu.
2. Trong Discovery, nhập CSV/GSC Links được phép sử dụng. CSV có cặp `source_url,target_url` cung cấp quan sát đúng đích. CSV chỉ có nguồn giữ trạng thái chưa xác minh. Đăng ký đối thủ và chọn mẫu HTD/đối thủ cùng ngày và provenance trước khi chạy Gap.
3. Chọn **CHẠY CHIẾN DỊCH**, xem điểm chất lượng, rủi ro, cơ hội và trạng thái từng bước. Trong **Content Studio**, chọn kênh, keyword/URL và loại bài, tạo fixture hoặc nhập bản nháp tay. Đọc QA, bằng chứng và disclosure trước khi xuất.
4. Trong trang chiến dịch, người có quyền reviewer MOCK trên loopback chọn bản nháp và **PHÊ DUYỆT** sau khi xác nhận preview. Trong Publisher, đưa thao tác DRAFT đã duyệt vào queue và chạy MOCK. Chọn và duyệt riêng PUBLISH cho đúng post ID khi cần mô phỏng hoàn chỉnh. Với `NEEDS_RECONCILIATION`, tra receipt bằng đối soát, rồi chọn **TIẾP TỤC**. Với OtoSaigon/Tinhte, dùng xuất văn bản đã qua QA để biên tập thủ công. Outreach lưu nháp và trạng thái hợp tác.
5. Blogger MOCK dùng account `blogger-demo` và blog `10001`. Bật cấu hình OAuth giả lập trong Studio. WordPress MOCK dùng `wp-demo` và `https://publisher.example`. Sau khi được duyệt LIVE, chuẩn bị consent OAuth cho đúng blog hoặc Application Password riêng cho đích WordPress staging theo [runbook tích hợp](LIVE_PILOT_RUNBOOK.md). Nhà xuất bản của Phase 06 hiện chỉ có transport MOCK.
6. Trong Monitoring, đăng ký URL nguồn/đích phù hợp và chạy lượt kiểm tra MOCK. Trên chiến dịch, xem **Báo cáo tăng trưởng**, nhập snapshot GSC/GA4 có quyền, kiểm tra nhãn nguồn và xuất CSV. Link LIVE và trạng thái index Google cần bằng chứng riêng.

## 3. Lịch local và dừng khẩn cấp

Trong **Lịch tự động**, cấu hình giờ Việt Nam và bật từng mục, sau đó **Xử lý lịch hiện đến hạn** để chạy thử. Các lịch mặc định tắt. Dùng cùng môi trường, cùng working directory và store với UI để khởi chạy worker local thủ công.

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.run_backlink_scheduler
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.run_backlink_scheduler --watch --interval 45
```

Chọn một trong hai lệnh. Lệnh đầu chạy một lượt, lệnh thứ hai lặp đến khi nhấn Ctrl+C. Khi cần dừng, reviewer bấm **EMERGENCY STOP** trong **Cấu hình và an toàn**. Scheduler và cả Publisher MOCK bị khóa. Sau khi xử lý, mở lại scheduler và dùng **TIẾP TỤC** cho chiến dịch chờ. Publisher cần xác nhận mở khóa riêng. Gỡ reviewer bằng cách đặt `HTD_BACKLINK_MOCK_REVIEWER=0` trước phiên kế tiếp.

## 4. Backup và phục hồi

Tạm dừng campaign và dừng worker trước khi bảo trì. Dùng SQLite backup qua adapter với thư mục đích mới ngoài repo, trên ổ NTFS. Đặt quyền chỉ cho tài khoản được duyệt trên thư mục gốc lưu backup. Khi chạy lại đoạn lệnh để phục hồi, đặt `$nguon` thành workspace snapshot đã kiểm tra và `$dich` thành workspace restore mới. Mỗi workspace có một đường dẫn con `data/backlink_local/backlinks.sqlite3`.

```powershell
$nguon = (Get-Location).Path
$dich = Join-Path $env:LOCALAPPDATA ("HTD-Backlink-Recovery/" + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ'))
if (Test-Path -LiteralPath $dich) { throw 'Hãy chọn thư mục đích mới.' }
New-Item -ItemType Directory -Path $dich | Out-Null
@'
import sys
from pathlib import Path
from core.backlink_storage import LocalBacklinkDatabase
source = LocalBacklinkDatabase(Path(sys.argv[1]))
restored = LocalBacklinkDatabase(Path(sys.argv[2]))
assert source.db_path != restored.db_path
with source.connect(write=False) as reader, restored.connect() as writer:
    reader.backup(writer)
assert restored.fetch_one("PRAGMA integrity_check")["integrity_check"] == "ok"
assert not restored.fetch_all("PRAGMA foreign_key_check")
print("BACKUP_OK")
'@ | .\.venv\Scripts\python.exe -B - $nguon $dich
```

Xác minh schema, chiến dịch, lịch, job và history trong store phục hồi. Giữ nguyên store đang dùng và snapshot gốc đến khi duyệt cutover riêng. Bản dự phòng có thể chứa dữ liệu nhạy cảm. Lưu ngoài Git và chỉ chia sẻ với tài khoản được phép. [Bằng chứng phục hồi Phase 06](PHASE_06_TEST_REPORT.md)
