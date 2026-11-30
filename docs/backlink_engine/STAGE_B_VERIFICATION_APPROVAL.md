# Stage B — Phê duyệt xác minh trang nguồn

**Lịch sử SearXNG Stage A.** Lượt này thu được 0 URL nguồn có thể rà soát và chưa lập manifest xác minh. Phạm vi mới từ Tavily nằm ở phần cuối.

Khi có URL nguồn thật, rà soát tối đa 10 cặp qua workflow hiện hữu. Mỗi mục ghi rõ mục đích:

- **Xác minh backlink đã quan sát** dùng URL bài và đích HTD từ GSC/Bing hoặc nguồn người dùng xác nhận. Có thể ghi `VERIFIED_BACKLINK` sau khi chính URL nguồn đã duyệt trả HTML có href khớp đích HTD. Giữ anchor, rel, hash HTML và thời điểm.
- **Xác minh cơ hội hợp tác** dùng URL thật của nội dung hoặc doanh nghiệp ô tô có liên quan. Giữ trạng thái cơ hội khi có bằng chứng liên quan; nếu HTML đồng thời có href khớp đích, ghi riêng bằng chứng backlink.

Sau khi chốt cặp, `prepare-source` lập allowlist HTTPS chính xác và liệt kê từng `robots.txt` theo origin. Manifest Stage B có scope, 30 attempt tối đa kể cả robots/redirect, 1.000.000 byte/response, 10.000.000 byte tổng, 300 giây, tuần tự, expiry và hash gắn SQLite. Cần phê duyệt riêng đúng hash trước khi chạy. Không thêm URL trích xuất vào allowlist tự động.

[Báo cáo Stage A](STAGE_A_LIVE_DISCOVERY_REPORT.md) · [Workflow nhập URL và GSC/Bing](V1_1_PROVIDER_SETUP_VI.md)

## Cập nhật Tavily ngày 30/11/2026

**READY_FOR_APPROVAL · NOT_EXECUTED.** Năm URL lấy từ ledger LIVE `htd-tavily-discovery-01`, chọn mỗi miền một bài có ngữ cảnh ô tô. Điểm là điểm HTD trên mẫu Tavily. Chưa xác minh HTTP của các URL nguồn hoặc href tới HTD.

| URL nguồn chính xác | URL robots.txt | Điểm HTD |
|---|---|---:|
| [auto365.vn](https://auto365.vn/kinh-nghiem-mua-camera-hanh-trinh) | `https://auto365.vn/robots.txt` | 44 |
| [chungauto.vn](https://chungauto.vn/5-loi-ich-cua-camera-hanh-trinh-934.html) | `https://chungauto.vn/robots.txt` | 53 |
| [linhkienstore.vn](https://linhkienstore.vn/cnews/review-camera-hanh-trinh-o-to-nho-gon-vietmap-d20/571.html) | `https://linhkienstore.vn/robots.txt` | 66 |
| [tinhte.vn](https://tinhte.vn/thread/kinh-nghiem-chon-camera-hanh-trinh-cho-xe-o-to-2026.4104134) | `https://tinhte.vn/robots.txt` | 44 |
| [www.otosaigon.com](https://www.otosaigon.com/threads/camera-hanh-trinh-nao-tot-nhat-hien-nay-cach-lua-chon-camera-hanh-trinh-co-chat-luong-tot.8703498) | `https://www.otosaigon.com/robots.txt` | 44 |

Đích so khớp của cả năm cặp là [danh mục Camera hành trình HTD](https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/). Chỉ đọc năm trang nguồn và robots cùng origin. Tối đa 30 attempt, tuần tự, 1.000.000 byte/phản hồi, 10.000.000 byte tổng và 300 giây theo workflow xác minh hiện có. Host pacing tối thiểu 3 giây, DNS 3 giây và deadline 25 giây/request. Mọi redirect phải nằm trong allowlist đã ràng buộc. Dùng lệnh dừng pilot trong [runbook](USER_OPERATION_GUIDE_VI.md#chạy-lịch-local-và-dừng-khẩn-cấp) để thu hồi đúng grant.

- Pilot ID `verify-tavily-camera-01-c5cb5caa702bdcf102738949`
- Approval hash `85bc27f313c96cba5cac57964e095dc599009210472ef648018d4db85dbcc4e0`
- Hết hạn **01/12/2026 12:00:00 UTC+7**
- SQLite `C:\Users\Admin\AppData\Local\HTDBacklink\discovery\data\backlink_local\backlinks.sqlite3`, NTFS device `1507185439207393758` và inode `187743809466236696`
- JSON local `C:\Users\Admin\AppData\Local\HTDBacklink\discovery\verify-tavily-camera-01-c5cb5caa702bdcf102738949.json`

Hash gắn với SQLite đã kiểm tra chỉ đọc. Ledger SearXNG lịch sử giữ nguyên SHA-256. Stage B có 0 phê duyệt và 0 request. SHA-256 JSON `49f96a12c03682ca54935d27b1bdfa71e0a0757103c3a1c5b33f4183ce95e051`. Cần duyệt riêng đúng ID và hash trước khi kết nối. [Báo cáo Tavily LIVE](TAVILY_LIVE_DISCOVERY_REPORT.md)
