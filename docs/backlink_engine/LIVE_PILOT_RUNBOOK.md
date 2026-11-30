# Runbook pilot LIVE chỉ đọc

**Pilot đầu tiên đã dừng. Pilot recovery 02 chưa được duyệt hoặc kích hoạt.** Dùng [nghiệm thu vận hành](LIVE_OPERATIONAL_ACCEPTANCE.md) để xem quyết định và [manifest recovery](LIVE_PILOT_RECOVERY_REPORT.md) để xem hash/phạm vi chính xác. Giữ `ALLOW_EXTERNAL_CRAWL=false` cho mọi bước xem trước và kiểm thử.

## Phạm vi đề xuất

- Tối đa **20 URL HTTPS công khai** đã duyệt, mỗi URL có nguồn và lý do. So khớp đúng host, path và chuỗi query. Ký tự phần trăm, segment `.`/`..`, fragment, userinfo, IP literal và query trùng bị chặn. Chỉ chấp nhận redirect HTTPS tuyệt đối hoặc đường dẫn từ gốc đã nằm trong scope. Robots chỉ dùng `/robots.txt` theo từng origin đã duyệt. Redirect robots bị chặn.
- Manifest 02 giới hạn **2 URL đích**, **20 attempt** gồm robots, retry, redirect và lượt lỗi, **1 visit**, **2 MB mỗi response**, **10 MB tổng** và **5 phút**. DNS 3 giây, deadline URL 25 giây, hai redirect tối đa, giữ pin IP và TLS. Ledger chờ đủ 3 giây từ lần gửi xong trước đó rồi kiểm tra lại quyền và budget. [Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309)
- Byte đo trong tầng ứng dụng, lấy giá trị lớn hơn giữa body truyền và body giải nén, loại header/TLS và phần đệm socket. Đặt chỗ trước khi gửi, giữ nguyên khoản đặt chỗ khi đo không được. Request được đặt chỗ trước khi stop/pacing chặn vẫn có thể bị tính bảo thủ. Sau process crash, số request, byte đặt chỗ và slot còn giữ. Mọi worker dùng đúng một SQLite. Bản sao khác workspace hoặc file khác identity cần mã duyệt mới.
- Store NTFS tách riêng, phí AI/paid API bằng 0. Ledger lưu pilot ID, hash URL, host, IP đã được xác minh, số byte hạch toán, trạng thái và HTTP status khi đo được. Giữ snapshot để đối soát hoặc phục hồi dữ liệu đọc. Dừng pilot trước phục hồi và xin phê duyệt mới cho lần chạy kế tiếp. Không resume pilot từ snapshot cũ.
- 403/429 khóa pilot. Reviewer dừng khi thấy CAPTCHA, lỗi xác thực, redirect ngoài scope, sai store hoặc egress khác phạm vi. `stop()` chặn cấp intent mới. Intent đã cấp có thể kết thúc trong deadline. Gỡ egress thử nghiệm và lưu audit đã lọc khi kết thúc.
- Phiếu kết quả gồm URL nguồn thực tế, thời điểm và HTTP status, anchor, rel, đích HTD, redirect và bằng chứng hợp lệ. Phân biệt candidate phát hiện được, link thấy trực tiếp và lần kiểm tra không kết luận được. Điểm quality/risk là đánh giá theo mẫu. Indexability là tín hiệu kỹ thuật; Google URL Inspection chỉ áp dụng khi có quyền với property phù hợp. [URL Inspection API](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect)

Kế thừa hạn mức và nguyên tắc từ [đề xuất Phase 03](PHASE_03_LIVE_PILOT_PROPOSAL.md). Các bước có provider thật dưới đây là tiêu chí nghiệm thu sau khi được duyệt riêng.

## Xem trước cấu hình và bàn giao

Tại gốc repo, dùng PowerShell riêng và workspace pilot NTFS đã chuẩn bị ngoài repo. Ví dụ dưới đây xem mã duyệt theo manifest 02. Khi hết hạn, lập manifest mới trước khi xin duyệt. Việc xem trước giữ egress tắt.

```powershell
$pilotWorkspace = Join-Path $env:LOCALAPPDATA 'HTDBacklink\pilots\htd-backlink-readonly-v1-02'
$expiresEpoch = 1796089316
$env:HTD_BACKLINK_PILOT_ISOLATED = '1'
$env:SQLITE_PATH = Join-Path $pilotWorkspace 'app-isolation.sqlite3'
$env:DATABASE_URL = 'sqlite:///' + ($env:SQLITE_PATH -replace '\\','/')
$env:WP_READ_ONLY_MODE = 'true'
$env:ALLOW_AUTOPUBLISH = 'false'
$env:ALLOW_AUTO_OUTREACH = 'false'
$env:ALLOW_PAID_API = 'false'
$env:ALLOW_EXTERNAL_CRAWL = 'false'
@'
from pathlib import Path
import sys
from core.backlink_pilot import PilotLedger
from core.backlink_pilot_scope import PilotLimits, PilotPlan
ledger = PilotLedger(Path(sys.argv[1]))
plan = PilotPlan("htd-backlink-readonly-v1-02", (
    "https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/",
    "https://htd.net.vn/danh-muc-san-pham/android-box-o-to/",
), int(sys.argv[2]), "LIVE", PilotLimits(requests=20, concurrency=1, response_bytes=2_000_000,
                                        total_bytes=10_000_000, duration=300))
print(plan.serialized())
print(ledger.approval_hash(plan))
'@ | .\.venv\Scripts\python.exe -B -X utf8 - $pilotWorkspace $expiresEpoch
```

1. Gửi nội dung kế hoạch và hash cho người có quyền duyệt. So khớp chính xác value từ workspace khi ghi `ledger.approve(plan, actor=reviewer, expected_hash=approved_hash, confirmed=True)`. `reviewer` là `Operator` của Approval Gate với vai trò `REVIEWER` trong workstation đã được phân quyền. Hash là fingerprint toàn vẹn của kế hoạch và workspace, quyền duyệt đến từ xác nhận riêng của người có thẩm quyền.
2. Sau khi được duyệt phạm vi **và** lần chạy, người vận hành kiểm tra lại policy, audit, egress và `ledger.status(plan)`. Trong phiên pilot được duyệt riêng, opt-in là `ALLOW_EXTERNAL_CRAWL=true`. Đường gửi duy nhất của module là `SafeHTTPFetcher.for_pilot(ledger, plan).fetch(url)` trên từng URL đã duyệt. Dùng một client tuần tự để giữ cache robots và pacing. Scheduler, UI thường và transport thiếu permit giữ bị chặn.
3. Khi duyệt viên dừng hoặc thu hồi, gọi `ledger.stop(plan, actor=reviewer, confirmed=True)`, thêm `revoke=True` để đánh dấu thu hồi. Có thể làm từ tiến trình riêng cùng workspace. Để kết thúc, tắt lại `ALLOW_EXTERNAL_CRAWL` và xác nhận số request/bytes, slot, hash và trạng thái dừng từ `ledger.status(plan)`. Việc đối soát dùng store đó và tài liệu đã lọc.
4. Mở **Backlink Discovery → Sổ pilot Backlink** và chọn ID. Đối chiếu audit, attempts, intent, GET xác nhận, byte đo và hạch toán. Xem khi SQLite ngừng ghi và không còn sidecar. Xuất CSV từ [adapter chỉ đọc](LIVE_DASHBOARD_INTEGRATION.md).

## Preflight tích hợp

| Tích hợp và trạng thái | Cấu hình, quyền và chi phí | Kiểm tra dự kiến, bằng chứng hiện tại và rollback |
|---|---|---|
| **A. External crawl — NOT_VERIFIED LIVE** | Quyền đọc công khai, hash workspace, allowlist chính xác, egress giới hạn, robots, pin IP/TLS và hạn mức trên. 0 phí API. [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309) | MOCK kiểm tra đến biên gửi và giới hạn toàn pilot. Sau duyệt, đối chiếu URL, status, robots, redirect, đích và nhãn bằng chứng thực tế. Rollback bằng dừng/thu hồi, tắt egress và giữ store đối soát. |
| **B. Search và backlink providers — BLOCKED LIVE** | Dùng CSV được phép trước. SearXNG cần instance được duyệt, JSON bật, quyền theo điều khoản engine và limiter. Common Crawl tra bản chụp theo URL; phân tích inbound cần xử lý dữ liệu riêng, có thể tốn hạ tầng. API thương mại cần duyệt chi phí và quota theo gói. [SearXNG Search API](https://docs.searxng.org/dev/search_api.html) · [Common Crawl URL Index](https://www.commoncrawl.org/url-index) | Nhập fixture đã xác minh. Sau duyệt, chạy một request giới hạn qua provider tương ứng, kiểm tra nhãn, số dòng và lỗi quota. Search chỉ tạo candidate; backlink API cần bằng chứng cặp nguồn/đích. Tắt provider, thu hồi key và dừng worker liên quan để rollback. |
| **C. Blogger OAuth — VERIFIED_MOCK** | Project bật Blogger API v3, desktop OAuth với consent và tài khoản thử nghiệm có quyền trên đúng blog, scope `blogger`. Review quota dự án trong Google Cloud. Lưu token mã hóa ngoài repo; secret chỉ trong store được duyệt. [Blogger v3](https://developers.google.com/blogger/docs/3.0/reference) · [Desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) | MOCK xác nhận scope, refresh, receipt và DRAFT/PUBLISH riêng. Nếu được duyệt LIVE, xác thực account/blog thử nghiệm dùng quyền hẹp, kiểm tra consent và chỉ tra blog trước. Kỳ vọng đúng blog ID, log đã lọc. Thu hồi consent, xóa token theo quy trình và hủy job chờ để rollback. |
| **D. WordPress REST — VERIFIED_MOCK** | Site HTTPS staging do chủ sở hữu duyệt, account chỉ đủ quyền thao tác đã duyệt, Application Password riêng, allowlist host, `WP_READ_ONLY_MODE=true`. Giới hạn request theo host. [Auth](https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/) · [Posts](https://developer.wordpress.org/rest-api/reference/posts/) | MOCK xác nhận đích, hash/revision, receipt và xử lý mơ hồ. Sau duyệt, kiểm tra đọc site staging, xác minh quyền tài khoản mục tiêu. Bất kỳ thử DRAFT thật nào cần duyệt riêng. Rollback bằng thu hồi Application Password và giữ khóa ghi. |
| **E. Ollama — NOT_VERIFIED cho inference thật** | Dedicated connector `connectors/ollama_llm.py` chỉ dùng endpoint loopback được chấp thuận và model local đã cài. Tùy chọn Backlink `HTD_BACKLINK_ENABLE_OLLAMA=1` cần duyệt. Không gửi dữ liệu ngoài hoặc dùng cloud model. Chi phí local là tài nguyên máy; giới hạn 8.000 token ước tính/tác vụ, 12.000/ngày, 120.000/tháng trong Backlink. [Ollama API](https://docs.ollama.com/api/introduction) | MOCK cache/budget/failure retry đã đạt. Sau duyệt, dùng prompt tổng hợp nhỏ và xác minh model, provenance, timeout và token. Gỡ opt-in, trở về fixture. Giữ nguyên guard SSRF của crawler. |
| **F. GSC/GA4 — VERIFIED_MOCK và IMPORTED** | OAuth scope `webmasters.readonly` và `analytics.readonly`, API tương ứng và tài khoản có quyền đọc property. Khóa provenance, ngày theo property, kiểm soát quota theo site/project và token theo property. [GSC limits](https://developers.google.com/webmaster-tools/limits) · [GA4 quotas](https://developers.google.com/analytics/devguides/reporting/data/v1/quotas) | Fixture và snapshot đã xác minh CTR, weighted position, organic/referral và cửa sổ 7/28/90. Sau duyệt, query một cửa sổ tổng hợp nhỏ ở property được phép và đối chiếu export. Thu hồi OAuth, tiếp tục dùng snapshot khi rollback. |
| **G. Windows Task Scheduler — BLOCKED để đăng ký** | Scheduler local chạy thủ công đã đạt. Sau phê duyệt riêng mới dùng tài khoản Windows được cấp quyền phù hợp trên NTFS, working directory repo, command module hiện hữu và cài đặt tránh chạy trùng. Giới hạn của scheduler app tiếp tục áp dụng. [schtasks](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/schtasks) | Test giả lập thời gian/lease trước. Sau duyệt, tạo tác vụ thử ở trạng thái tắt, rà cấu hình và chạy đúng một lần offline. Kỳ vọng một lần xử lý, cùng job ID cho lượt trùng. Vô hiệu hóa rồi gỡ tác vụ thử để rollback. |
| **H. SQLite Backlink — VERIFIED_LOCAL trên NTFS** | Backlink store riêng, ACL tài khoản đã duyệt, dung lượng đủ cho DB và snapshot, kiểm tra identity/path trước ghi. Native file symlink và cross-account còn giới hạn. Chi phí lưu trữ cục bộ. [SQLite Backup API](https://www.sqlite.org/backup.html) | Test backup từ kết nối read-only, restore vào workspace riêng, kiểm tra schema, integrity, foreign key, lịch và checkpoint. Đổi lại workspace/snapshot đã xác minh để rollback, giữ các bản backup riêng tư ngoài Git. |

**LIVE_EXTERNAL_CRAWL: NOT_APPROVED · LIVE_PUBLISHING: NOT_APPROVED · PRODUCTION_WRITE: NO_GO.**
