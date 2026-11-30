# HTD Backlink Engine Pro V1.0 — LIVE Activation Readiness

Hai chốt còn thiếu từ Phase 06 đã được triển khai. Pilot kiểm tra đúng URL ở biên phát request và lưu ngân sách dùng chung trong SQLite cô lập. Hồ sơ xin duyệt hiện đề xuất hai trang đích HTD. Chưa có phê duyệt hay kết quả crawl LIVE.

## Kiểm soát và bằng chứng

| Chốt | Triển khai |
|---|---|
| Phạm vi và approval | `core/backlink_pilot_scope.py` chuẩn hóa host/cổng HTTPS rồi so khớp path, query và thứ tự tham số. Từ chối credential, fragment, IP literal, nhãn host mơ hồ, path phần trăm/dot-segment và query trùng. Hash ràng buộc pilot ID, mode, expiry, URL, robots và các giới hạn. Ledger ràng buộc thêm workspace, nonce và identity file SQLite. ID đã dùng không thể duyệt đè. |
| Redirect, DNS và transport | `connectors/backlink_http.py` kiểm tra scope trước DNS ở từng chặng. Chỉ cho robots đúng origin dẫn xuất. Redirect trang phải trỏ đến URL trong danh sách. GET thực dùng permit đã đặt chỗ, địa chỉ IP đã xác minh, Host/TLS nguyên tên và chốt lần cuối khi gửi. Flag `allow_external_crawl=True` một mình không mở đường gửi. |
| Ngân sách | `core/backlink_pilot.py` đặt chỗ bằng `BEGIN IMMEDIATE` trước lượt vận chuyển, kể cả robots, retry, redirect và lỗi kết nối. Đếm theo các bản ghi bền vững, hai visit tối đa, deadline từ lần xử lý đầu và dừng khi đồng hồ lùi. Hash bound store chặn dùng lại approval trên bản sao. Lượt tiến trình chết giữ số request, byte đặt chỗ và visit. |
| Payload | Mỗi lần đọc bị chặn ở byte đã đặt chỗ, gồm body sau giải nén. Thành công ghi giá trị lớn hơn giữa wire body và decoded body. Lỗi giữ mức đặt chỗ. Giới hạn tầng payload không tính header, TLS và phần đệm socket. |
| Dừng | Emergency Stop/thu hồi khóa pilot ngay trong SQLite. Chốt tại lần gửi GET tuần tự với thao tác dừng. Lượt đã gửi có deadline câu trả lời. 403/429 khóa pilot và dừng retry. Pilot fail closed khi store, mode, clock, approval hoặc các điều kiện an toàn không hợp lệ. |
| Cách ly | Chỉ dùng `LocalBacklinkDatabase` ngoài workspace app. Chế độ pilot tách `.env` và DB ứng dụng mặc định. MOCK tùy biến chỉ chạy dưới guard socket offline đã xác minh. UI/worker Backlink cũ tiếp tục fixture. Pilot không dùng AI, trả phí, publisher hoặc write production. |

## Kiểm thử

- Baseline Phase 06 khớp 259 hash và 1.356 ca. Lượt phát triển 69/72/73/75/79 đạt **137/137**. Targeted bản chốt **246/246** trên 13 module. Reviewer độc lập **162/162** trên 8 module, gồm **31/31** ca pilot, với 263 hash khớp trước/sau. JUnit `logs/live_pilot_targeted_20261129.xml` và `logs/live_activation_independent_20261129.xml`.
- Module 79 kiểm tra URL/redirect/query, DNS/IP, bộ đếm đồng thời, retry, hard exit tiến trình, workspace copy, response cap, gzip, deadline, approval hết hạn/thu hồi/sửa, dừng và bootstrap. Nhánh gửi HTTPS được kiểm tra bằng socket/HTTPSConnection giả khi Python vẫn có guard offline. Junction NTFS có bằng chứng native. File symlink native và cross-account vẫn **NOT_VERIFIED**.
- Preview hai URL trong workspace tạm đã kiểm tra hash ổn định, 0 approval, 0 DNS và 0 HTTP. Khối PowerShell runbook đạt phân tích cú pháp. Kiểm tra tĩnh 240 file và `pip check` đạt. Ruff còn một cảnh báo gộp `with` trong test 79.
- Hồi quy toàn bộ bản chốt **1.387/1.387 PASS trên 79 module** sau 1.046,33 giây. Exit 0, 0 FAIL / ERROR / SKIPPED / XFAIL. Đối chiếu đủ 1.356 ca Phase 06 và giữ nguyên 78 module kiểm thử cũ. **263 hash** khớp trước/sau và với working tree. Manifest `logs/regression_backlink_live_readiness_20261129/evidence_manifest.json`, SHA-256 tổng `badc7603d70e1396c76ee907002001a4fa63e02829b05e78bdaa834fd4448c46`.

```powershell
$modules = rg --files tests | Where-Object { $_ -match 'test_(62|63|69|70|71|72|73|74|75|76|77|78|79)_' }
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 240 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/live_pilot_targeted_20261129.xml @modules
$runner = 'from scripts import run_tests; run_tests.MAX_TOTAL_SECONDS = 7200; raise SystemExit(run_tests.main())'
.\.venv\Scripts\python.exe -B -c $runner --output-dir logs/regression_backlink_live_readiness_20261129
```

[Phạm vi xin duyệt](LIVE_PILOT_APPROVAL_REQUEST.md)

## Preflight tích hợp theo source cục bộ

| Tích hợp | Trạng thái và kiểm tra |
|---|---|
| External crawling | **NOT_VERIFIED LIVE**. Dùng `PilotLedger`, `PilotPlan` và `SafeHTTPFetcher.for_pilot` theo runbook. Kiểm tra hash và status với egress tắt trước. DNS, robots và TLS thật chỉ kiểm chứng sau phê duyệt. |
| Search provider | **BLOCKED_BY_CONFIGURATION**. `connectors/backlink_providers.py` có protocol, CSV nhập tay, fixture và adapter blocked. Chưa có instance hay cấu hình LIVE được duyệt. Search chỉ cung cấp candidate. |
| Blogger | **BLOCKED_BY_CONFIGURATION** cho LIVE. `blogger-demo`, blog `10001` và MOCK OAuth hiện có. LIVE cần project, consent, blog, scope và transport riêng được duyệt. |
| WordPress | **BLOCKED_BY_CONFIGURATION** cho LIVE. `wp-demo`/`publisher.example` chỉ mock. `WP_READ_ONLY_MODE=true`. Mọi account thật, site staging và credential riêng cần duyệt. |
| Ollama | **NOT_VERIFIED**. `connectors/ollama_llm.py` ràng buộc loopback. Backlink chỉ bật qua `HTD_BACKLINK_ENABLE_OLLAMA=1` khi có model/local endpoint được duyệt. Pilot giữ tắt. |
| GSC/GA4 | **NOT_VERIFIED LIVE**. `GSC_SITE_URL`, `GA4_PROPERTY_ID` và quyền đọc OAuth theo connector hiện có. Phase 06 kiểm tra fixture/snapshot. Cấu hình tài khoản thật phải qua phê duyệt riêng. |
| Windows Task Scheduler | **BLOCKED_BY_CONFIGURATION** cho tác vụ registered. `python -m scripts.run_backlink_scheduler` là worker local có sẵn. Pilot không gắn lịch Windows. |

Chi tiết quyền, setup, quota và rollback từng tích hợp trong [runbook](LIVE_PILOT_RUNBOOK.md). Rà soát lần này dùng source/fixture hiện có, giữ các link tài liệu chính thức từ Phase 06.

## Tương thích nguồn trong tương lai

| Nguồn hoặc kênh | Vai trò và phần có thể dùng lại |
|---|---|
| Bing Webmaster Tools | Dữ liệu property và backlink được phép. Dùng `BacklinkDataProvider`, provenance `IMPORTED` cho snapshot và approval quyền đọc riêng. |
| Common Crawl | Kho bản chụp/tra URL. Dùng chuẩn hóa URL, ingest mẫu và `BacklinkDataProvider` khi có evidence inbound tự trích. |
| SearXNG | Search candidate. Dùng `SearchProvider`, instance đã duyệt và format JSON. |
| OpenStreetMap | Tìm doanh nghiệp/địa điểm ô tô. Dùng `SearchProvider` và map provenance. Kiểm tra điều kiện sử dụng và attribution trước nhập liệu. |
| Brave Search | Search candidate theo hợp đồng API/quota. Dùng `SearchProvider`, budget và cache. |
| Facebook Page API | Kênh phân phối/referral. `connectors/distribution.py` có metadata MOCK. Dùng audit, consent và hàng đợi duyệt khi có quyền Page. |
| YouTube Data API | Video/referral và dữ liệu kênh. Dùng metadata YouTube MOCK và `services/distribution.py` cho quy trình duyệt. |
| Zalo OA API | Kênh phân phối và referral tại Việt Nam. Có metadata MOCK. Quyền OA và chế độ nhận thông tin phải được duyệt. |
| Google Business Profile | Dữ liệu listing do HTD quản lý và referral. Dùng chuẩn hóa domain, dữ liệu đã được phép và Approval Gate nếu mở ghi riêng. |
| LinkedIn | Kênh phân phối/referral. Dùng hàng đợi và approval chung. Adapter Backlink cho kênh này chưa có trong phạm vi V1.0. |
| TikTok | Kênh phân phối/referral. Có metadata MOCK. Chỉ tái dùng approval và định tuyến khi quyền hợp lệ. |
| Otofun | Nội dung biên tập thủ công. Dùng QA, preview và xuất văn bản như workflow Editorial; cấu hình adapter riêng nếu được duyệt sau này. |

Các tùy chọn này nằm ngoài ứng viên V1.0. [Manifest phát hành](RELEASE_MANIFEST.md) · [Quyết định](PHASE_06_GO_NO_GO.md)
