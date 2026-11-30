# V1.1 — Triển khai LIVE Discovery

Stage A xử lý request provider sau approval, giữ evidence ứng viên và lịch sử trong SQLite cô lập. Stage B dùng approval riêng để xác minh chính xác cặp trang nguồn/đích. Trạng thái hiện tại còn chờ provider và dữ liệu nguồn.

| Thành phần | Phạm vi |
|---|---|
| `core/backlink_discovery_scope.py` | Ràng buộc provider, endpoint, HTTP GET, query tiếng Việt, engine/page, bbox, campaign, giới hạn request/byte/thời gian và chi phí vào hash. Pilot mặc định 5 query, 20 kết quả chấp nhận mỗi query, tối đa 100 dòng thô. |
| `connectors/backlink_live_provider.py` | SearXNG chỉ nối TCP tới literal 127.0.0.1 và cổng trong manifest. Overpass/Brave chỉ HTTPS endpoint cố định, DNS tối đa 3 giây, ghim IP công khai và TLS hostname. Không proxy, redirect hay retry. Kiểm tra header/mime, body wire và giải nén, deadline 25 giây. |
| `services/backlink_live_discovery.py` | Dùng approval ledger, SQLite và importer hiện hữu. Khóa một batch Stage A hoạt động mỗi store, pace 3 giây cho search, 15 giây cho Overpass và giữ cooldown Retry-After. Cache kết quả đã chuẩn hóa 900 giây, tách provenance MOCK/LIVE. Lưu điểm nội bộ, lọc spam, gộp URL, đếm host và giữ query/page nguồn. |
| `scripts/backlink_discovery_pilot.py` | Tạo, kiểm tra, ghi approval, chạy, dừng và xem trạng thái. Đọc manifest với pin NTFS, từ chối reparse/hardlink, đối chiếu hash và identity của SQLite. Tách cấp quyền giữa hai stage. |
| `ui/backlink_live_discovery.py` | Thêm vào Backlink Discovery hiện tại. Có health không gọi mạng, xem query/manifest, nút chạy chịu chốt runtime/approval, lịch sử, ngân sách hạch toán, số domain, provenance và CSV theo trang. |

Ledger tái sử dụng khóa `discovery.invalid` làm định danh request đã băm. Endpoint thật do connector xác thực trước khi kết nối. Không gửi HTTP hoặc DNS tới khóa định danh. Crawler nguồn SSRF, robots, redirect, publisher, scheduler và hai ledger lịch sử giữ nguyên.

Stage A ghi `DISCOVERED` hoặc `BUSINESS_OPPORTUNITY`, không truy cập URL trả về. Stage B chỉ ghi `VERIFIED_BACKLINK` khi fetcher đã duyệt nhận HTTP 200 từ đúng URL nguồn trong cặp, HTML dùng được và có href khớp đúng URL HTD. Redirect không nâng trạng thái của URL yêu cầu. Evidence có anchor, rel và hash HTML, chỉ lưu dữ liệu đã chọn. Credential redaction nhận diện các mẫu phổ biến. Dashboard xử lý text như dữ liệu.

Rule expansion dùng campaign P1/P2, review, lắp đặt, garage/đại lý, phụ kiện, cộng đồng, nhắc thương hiệu, đối thủ, chuyên trang, đối tác và mẫu xe. Không cần AI. Giá trị query, model và tag không cấp quyền gọi provider.

Profile `EXPANDED` cho hồ sơ duyệt sau hỗ trợ tối đa 10 query, 2 trang, 40 dòng chấp nhận/query, 400 dòng thô, 300 ứng viên, 200 host. Mỗi batch chạy tuần tự, một scope và ngân sách riêng. Quota hạ tầng SearXNG và engine để cấu hình riêng; quota ledger đếm request trực tiếp của ứng dụng.

[Setup provider](V1_1_PROVIDER_SETUP_VI.md) · [Manifest](V1_1_DISCOVERY_APPROVAL.md) · [Kết quả nghiệm thu](V1_1_LIVE_DISCOVERY_GO_NO_GO.md)
