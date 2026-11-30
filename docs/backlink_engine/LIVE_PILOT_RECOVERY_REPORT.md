# Recovery pilot LIVE — Host pacing

## Nguyên nhân và bản sửa

Lượt đầu dừng ở `PILOT_HOST_PACING`. Fetcher đặt mốc chờ trước DNS/TLS. Ledger tính từ lúc dispatch GET, khiến lượt Camera tới chốt trước hạn dù fetcher đã chờ. Bằng chứng gốc được giữ trong [báo cáo lượt đầu](FIRST_LIVE_PILOT_REPORT.md).

- `core/backlink_pilot.py` dùng SQLite làm mốc pacing duy nhất cho pilot. Sau mỗi lần gửi, ledger lưu mốc kết thúc và xác nhận gửi riêng với intent. Mốc kết thúc giữ khoảng cách tối thiểu 3 giây. Retry-After được lưu cùng bằng chứng request. Khởi động lại dùng các mốc bền vững.
- Chờ đúng phần còn thiếu rồi kiểm tra lại scope, approval, dừng/thu hồi, đồng hồ, deadline và budget. Chốt cuối giữ một reservation đang hoạt động cho mỗi host. Robots, redirect và retry đi cùng đường này. Pacing của các fixture cũ giữ nguyên.
- Giao dịch SQLite kết thúc trước sleep hoặc gửi HTTP. Intent đã cấp được coi là đang xử lý. Khi lỗi sau intent mà chưa lưu được mốc kết thúc, reservation và budget vẫn giữ. Lượt dừng chặn intent mới. Guard TLS, ghim IP, DNS, allowlist, giới hạn body và redirect giữ nguyên.
- `core/backlink_pilot_schema.py` bổ sung bảng bằng chứng request cho store mới. Không bootstrap hay sửa schema của lịch sử khi đọc Dashboard. Trạng thái và bản ghi pilot đầu tiên giữ nguyên.
- `connectors/backlink_http.py` ghi quyết định robots, redirect được phép, lỗi và HTML đã trích xuất vào audit có provenance. [Dashboard và CSV](LIVE_DASHBOARD_INTEGRATION.md)

## Kiểm thử

- Lượt phát triển 69/71/74/79 **85/85**. Module 80 **14/14**, gồm mô phỏng độ trễ DNS/TLS không đối xứng ở native path, chờ phần còn lại, restart và hai worker, retry/redirect, hết hạn hoặc dừng giữa lúc chờ, cạn ngân sách, bất nhất đồng hồ, CSV và phép đọc chỉ đọc.
- AppTest trên file lịch sử xác nhận 2 attempt, 1 GET, 114 byte đo và 2.000.114 byte hạch toán, elapsed 3,5431 giây, HTML `NOT_COLLECTED`. SHA-256 file lịch sử trước/sau đều là `b238cf82eeb97b67ecb040b951170dc0893c7be8cd720a83b005c4294a46face`. Mtime giữ nguyên, không tạo journal/WAL/SHM. Tập kiểm thử chuẩn dùng profile synthetic.
- Targeted bản chốt **260/260 trên 14 module**. QA độc lập **176/176 trên 9 module**, gồm **14/14** ca module 80. Cả hai lượt có 0 FAIL / ERROR / SKIPPED / XFAIL. JUnit `logs/pilot_recovery_targeted_20261130.xml` và `logs/pilot_recovery_independent_20261130.xml`. Reviewer xác nhận pacing, Dashboard và tính toàn vẹn lịch sử trong phạm vi offline. Reviewer cũng mở file lịch sử bằng đường chỉ đọc và xác minh đúng số liệu.
- Hồi quy toàn bộ **1.401/1.401 trên 80 module** trong 980,92 giây, exit 0 và 0 FAIL / ERROR / SKIPPED / XFAIL. JUnit giữ đủ 1.387 ca và hash của 79 module test cũ. Cả **267 hash** khớp trước/sau và với working tree. Manifest `logs/regression_backlink_pilot_recovery_20261130/evidence_manifest.json`, SHA-256 tổng `c861b431812d3fc71e6d9a526f6eb711ff4245529a726f80bb98d6bc0cd2db81`.
- Kiểm tra tĩnh 244 file và `pip check` đạt. Ruff còn cảnh báo phong cách về alias regex, cặp kề trong test và hai context lồng nhau. Lượt recovery không phát sinh HTTP bên ngoài.

```powershell
$modules = rg --files tests | Where-Object { $_ -match 'test_(62|63|69|70|71|72|73|74|75|76|77|78|79|80)_' }
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 240 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/pilot_recovery_targeted_20261130.xml @modules
$runner = 'from scripts import run_tests; run_tests.MAX_TOTAL_SECONDS = 7200; raise SystemExit(run_tests.main())'
.\.venv\Scripts\python.exe -B -c $runner --output-dir logs/regression_backlink_pilot_recovery_20261130
```

## Manifest mới trình duyệt

| Trường | Giá trị |
|---|---|
| Pilot ID | `htd-backlink-readonly-v1-02` |
| Hash approval gắn SQLite | `c041d902db33dae1ea1b1fc10780aef987a1001b074b32877e344eeefb301326` |
| Hết hạn | **01/12/2026 08:41:56 UTC+7** · `2026-12-01T01:41:56+00:00` · Unix `1796089316` |
| Workspace NTFS | `C:\Users\Admin\AppData\Local\HTDBacklink\pilots\htd-backlink-readonly-v1-02` |
| SQLite | `C:\Users\Admin\AppData\Local\HTDBacklink\pilots\htd-backlink-readonly-v1-02\data\backlink_local\backlinks.sqlite3` |
| Identity file | Device `1507185439207393758` · inode `267119752898562644` |
| Trạng thái | `PILOT_APPROVAL_REQUIRED`. SQLite có 0 approval, 0 visit, 0 request, 0 audit. |

Thứ tự dự kiến `robots.txt` của origin HTD, Camera (P1), Android Box (P2). Hai URL đích và robots nằm chính xác trong JSON bên dưới. HTTPS GET tuần tự, tối đa 20 attempt hạch toán, 2.000.000 byte body mỗi phản hồi và 10.000.000 tổng. Thời lượng 300 giây kể từ lần xử lý đầu, DNS 3 giây, deadline URL 25 giây, pacing 3 giây. Redirect robots bị chặn. Redirect trang chỉ tới URL đã liệt kê. Chi phí AI/paid API 0. Giữ khóa publishing, outreach và ghi production.

```json
{
  "version": 1,
  "id": "htd-backlink-readonly-v1-02",
  "urls": [
    "https://htd.net.vn/danh-muc-san-pham/android-box-o-to/",
    "https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/"
  ],
  "expires": 1796089316,
  "mode": "LIVE",
  "limits": {
    "requests": 20,
    "concurrency": 1,
    "response_bytes": 2000000,
    "total_bytes": 10000000,
    "duration": 300
  },
  "robots": [
    "https://htd.net.vn/robots.txt"
  ],
  "dns_seconds": 3,
  "request_seconds": 25,
  "host_interval": 3,
  "redirects": 2
}
```

Hash riêng của kế hoạch `1d3868bc47bcfe5effabb5d790a48c36e8943e3d5decb7148570701957603251`. Mở lại ở tiến trình khác bằng SQLite chỉ đọc đã xác minh identity, hash, robots và ledger trống. AppTest chọn được cả lịch sử và store 02 đang chờ phê duyệt. Phê duyệt cần ghi rõ ID, hash gắn SQLite và quyền thực thi theo [runbook](LIVE_PILOT_RUNBOOK.md). Nếu file, identity, scope, limit hoặc expiry đổi thì lập manifest/hash mới. Pilot 02 này để thử lại hai **trang đích**. Đề xuất xác minh URL nguồn cần dữ liệu và phê duyệt khác.

[Quyết định](LIVE_OPERATIONAL_ACCEPTANCE.md)
