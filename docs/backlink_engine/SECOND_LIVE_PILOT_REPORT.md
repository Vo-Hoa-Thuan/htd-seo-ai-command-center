# Pilot LIVE 02 — Báo cáo thực thi

## Phê duyệt và cách ly

- Pilot `htd-backlink-readonly-v1-02`. Hash recompute khớp `c041d902db33dae1ea1b1fc10780aef987a1001b074b32877e344eeefb301326`. Hết hạn lúc **08:41:56 ngày 01/12/2026 (UTC+7)**. Ledger ghi phê duyệt lúc **09:37:56 ngày 30/11/2026 (UTC+7)**. Preflight chỉ đọc xác nhận 0 approval, 0 request và 0 visit.
- SQLite được ràng buộc với `C:\Users\Admin\AppData\Local\HTDBacklink\pilots\htd-backlink-readonly-v1-02\data\backlink_local\backlinks.sqlite3`, định danh file `1507185439207393758 / 267119752898562644`. Cả 267 hash đầu vào khớp bằng chứng [recovery](LIVE_PILOT_RECOVERY_REPORT.md). Tiến trình chạy với config cô lập, chặn truy cập .env, secrets và SQLite production.
- Scope gồm đúng ba URL trong bảng. Giới hạn áp dụng là HTTPS GET tuần tự, 2 trang đích, 20 attempt, 2.000.000 byte mỗi response, 10.000.000 byte hạch toán, 300 giây toàn pilot, 3 giây pacing tối thiểu, DNS 3 giây và deadline URL 25 giây.

## HTTP và ngân sách thực tế

| Thứ tự | URL đã gửi | HTTP | Robots | Byte đo / hạch toán | Từ hoàn tất gửi trước đến quyền gửi tiếp |
|---:|---|---:|---|---:|---:|
| 1 | `https://htd.net.vn/robots.txt` | 200 | Đọc thành công | 114 / 114 | N/A |
| 2 | `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/` | 200 | ALLOWED | 371.774 / 371.774 | 3,342524 s |
| 3 | `https://htd.net.vn/danh-muc-san-pham/android-box-o-to/` | 200 | ALLOWED | 386.117 / 386.117 | 3,327276 s |

- `SafeHTTPFetcher.for_pilot` thực hiện 3 DNS và 3 kết nối TCP. TLS xác minh chứng chỉ và hostname `htd.net.vn` khi kết nối tới IP công khai đã xác thực `103.28.36.200:443`. URL cuối trùng URL yêu cầu ở cả hai trang, chuỗi redirect rỗng. Chốt exact allowlist và kiểm tra redirect của fetcher hoạt động trong cấu hình này. Lượt LIVE không có redirect để quan sát.
- Pacing dựa trên mốc monotonic ledger. Hai số trong bảng là cận dưới của khoảng cách gửi thực tế. Hai khoảng từ hoàn tất gửi tới hoàn tất gửi là **3,383754 s** và **3,372483 s**. Không sử dụng timestamp ghi audit thay cho mốc gửi.
- Thời gian thực thi **7,8178 giây**. **3 attempt, 3 dispatch intent, 3 GET xác nhận**, 0 attempt bị chặn và 0 lượt gửi chưa xác nhận. **758.005 byte** đo và hạch toán, 0 byte dự trù còn giữ. Còn **17 attempt** và **9.241.995 byte**. Không retry. Chốt giới hạn hoạt động, số liệu thực tế nằm trong ngân sách.
- Điểm dừng `PilotLedger.stop` đã được gọi khi hoàn tất để thu hồi phê duyệt. Ledger có `PILOT_STOPPED` với `PILOT_APPROVAL_REVOKED`, sau đó `PILOT_FINISH` thành công. Mở lại riêng ở chế độ chỉ đọc xác nhận 0 visit đang hoạt động và mã SHA-256 SQLite `f9df23a93e29a28bb2462bab68436501ff355d0391619bbf84e47433884d2296`.
- Chi phí API thực tế **0**. Không có cuộc gọi AI hoặc API trả phí.

## Quan sát HTML

| Campaign / trang đích | Title | H1 | Canonical | Liên kết nội bộ / đi ra |
|---|---|---|---|---:|
| Camera hành trình ô tô (P1) | Camera Hành Trình Ô Tô Chính Hãng \| Bảng Giá 2026 – HTD | CAMERA HÀNH TRÌNH Ô TÔ | Chính URL yêu cầu, gồm dấu `/` cuối | 67 / 11 |
| Android Box ô tô (P2) | Android Box Ô Tô Chính Hãng HTD \| Bảng Giá 2026 | ANDROID BOX Ô TÔ | Chính URL yêu cầu, gồm dấu `/` cuối | 51 / 6 |

Cả hai có meta robots `follow, index, max-snippet:-1, max-video-preview:-1, max-image-preview:large` và giá trị `X-Robots-Tag` rỗng. Tổng 135 dòng liên kết sau gộp, đại diện 154 lần xuất hiện anchor. Không chạm giới hạn trích xuất. Ví dụ anchor nội bộ `HTD Vietnam` có `rel=home`; liên kết ra YouTube từ trang Camera có `noopener noreferrer`. Các giá trị rel thu được gồm `home`, `nofollow`, `noopener` và `noreferrer`. Tất cả URL trích xuất chỉ được ghi nhận. Nhãn `OUTBOUND_FROM_HTD` dùng cho liên kết đi ra.

## Dashboard, CSV và khởi động lại

Đã mở trang Backlink Discovery của Streamlit trong Chrome trên loopback. Bộ chọn hiển thị đúng `htd-backlink-readonly-v1-02` và nhãn **LIVE · PASS · PILOT_APPROVAL_REVOKED**. Các tab hiển thị mapping campaign, HTTP, HTML, liên kết, budget và audit. Kiểm tra AppTest trên chính trang ứng dụng đối chiếu tất cả bảng và đối tượng JSON với ledger thực. Chế độ lỗi được quan sát qua Pilot 01 với **LIVE · FAIL**, giữ nguyên dữ liệu lịch sử.

Đã tải cả sáu CSV bằng các nút Dashboard. Sau khi dừng Streamlit PID `11340` và khởi động PID `25580`, một profile trình duyệt mới mở lại cùng pilot và tải lại cả sáu CSV. SHA-256 khớp từng byte giữa hai lần tải và khớp với adapter đọc SQLite.

| CSV | Số dòng dữ liệu | SHA-256 |
|---|---:|---|
| Tóm tắt | 1 | `0661c63416a4246bbdf965c0c571e233879f50136a7d606396a03ba10d526b4b` |
| Ngân sách | 1 | `3064828920ac066d56796cad320efd0a4f457aecbf7a9b27056f1c204e5b4b07` |
| HTTP | 3 | `442dd420b9dc2128e4074ce0dec660f4b39b56f739b26ada0077ab30a7b2a442` |
| Quan sát trang | 2 | `b1db084dae633afcb914945eeb7b459e4311da3a3876242e742c55bec133357f` |
| Audit | 8 | `ee48e25e3bd62f750adf5b9caa66e8d53cbeca1835b1e0e71418d4155c62a48b` |
| Liên kết | 135 | `5160cb7730dfd8a95e7713df9bf2727ae45aa2594f3de8d313be55d67e2fe44f` |

Ảnh Chrome, CSV tải thực tế và `browser-verification.json` được lưu cạnh SQLite pilot trong `operational-evidence/session-1` và `operational-evidence/session-2`. Mỗi phiên có ảnh tổng quan, HTTP/HTML, audit và liên kết. Phiên 1 có thêm ảnh biểu hiện lỗi lịch sử. Dashboard chạy với config riêng và chỉ đọc hai ledger.

## Toàn vẹn lịch sử và quyết định

SQLite Pilot 01 giữ nguyên SHA-256 `b238cf82eeb97b67ecb040b951170dc0893c7be8cd720a83b005c4294a46face` và `mtime_ns=1795961639243459100`, xác minh trước và sau Pilot 02. Bằng chứng lịch sử vẫn là **FAIL**, **2 attempt**, **1 GET**, **114 byte đo** và **2.000.114 byte hạch toán**. [Báo cáo Pilot 01](FIRST_LIVE_PILOT_REPORT.md)

| Gate | Kết quả |
|---|---|
| LOCAL_RELEASE | **GO** |
| SECOND_LIVE_PILOT | **PASS** |
| HOST_PACING_LIVE | **PASS** |
| LIVE_HTTP_FETCHER | **PASS** |
| LIVE_HTML_EXTRACTION | **PASS** |
| LIVE_DATA_PERSISTENCE | **PASS** |
| LIVE_DASHBOARD | **PASS** |
| LIVE_CSV_EXPORT | **PASS** |
| HISTORICAL_EVIDENCE_INTEGRITY | **PASS** |
| BACKLINK_SOURCE_VERIFICATION | **NOT_VERIFIED** |
| AUTOMATED_INTERNET_DISCOVERY | **NOT_VERIFIED** |
| LIVE_PUBLISHING | **NOT_APPROVED** |
| PRODUCTION_WRITE | **NO_GO** |

Pilot 02 nghiệm thu hai trang đích HTD. Xác minh backlink nguồn và discovery toàn Internet cần dữ liệu nguồn và phạm vi riêng. [Quyết định vận hành](LIVE_OPERATIONAL_ACCEPTANCE.md)
