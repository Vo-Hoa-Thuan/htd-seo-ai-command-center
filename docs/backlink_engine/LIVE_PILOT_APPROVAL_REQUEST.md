# Đề nghị duyệt pilot Backlink chỉ đọc

**Trạng thái: chưa duyệt, chưa chạy.** Pilot ID đề xuất `htd-backlink-readonly-v1-01`. Hồ sơ hiện có chứng cứ cho hai URL đích HTD do người dùng cung cấp. Chúng sẽ dùng để quan sát trang đích và kiểm tra quy trình thu thập.

| URL chính xác đề xuất | Nguồn và lý do |
|---|---|
| `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/` | Yêu cầu Phase 01/06 và LIVE Readiness. Trang đích Camera hành trình ô tô, chiến dịch P1. |
| `https://htd.net.vn/danh-muc-san-pham/android-box-o-to/` | Yêu cầu Phase 01/06 và LIVE Readiness. Trang đích Android Box ô tô, chiến dịch P2. |

| Hạng mục bổ sung | Trạng thái |
|---|---|
| Trang nguồn backlink đã biết | Chưa có URL công khai chính xác kèm bằng chứng trong hồ sơ đã rà offline. |
| Trang đối tác ô tô | Chưa có URL cấp trang và căn cứ được phép. |
| Trang cơ hội biên tập | Chưa có URL cấp trang và lý do chọn đã xác minh. |

Tối đa 18 vị trí còn lại có thể bổ sung trước phê duyệt bằng export được phép hoặc URL do đối tác cung cấp. Mỗi mục cần URL nguồn, tài liệu/receipt nguồn, lý do liên quan đến đích HTD và căn cứ được phép đọc. Các domain `.example` trong fixture giữ nhãn tổng hợp. Phạm vi hai URL HTD hiện chưa tạo được bằng chứng backlink từ bên ngoài.

## Đề xuất hạn mức và quyền

- Origin dự kiến duy nhất `https://htd.net.vn`. Hạ tầng robots dẫn xuất đúng `https://htd.net.vn/robots.txt`, được tính vào ngân sách HTTP. Redirect trang chỉ được đi đến URL chính xác đã duyệt. Redirect của robots bị chặn.
- Trần **20 URL, 60 lượt HTTP, 2 visit đồng thời, 2.000.000 byte mỗi phản hồi, 30.000.000 byte tổng, 600 giây toàn pilot**. Đề xuất chạy **tuần tự** với hai URL cùng host. DNS tối đa 3 giây, deadline mỗi lượt xử lý URL tối đa 25 giây, tối thiểu 3 giây giữa các lần gửi cùng host. Cỡ dữ liệu dùng số byte body ở tầng ứng dụng, lấy mức lớn hơn giữa payload truyền và sau giải nén. Lượt lỗi/gián đoạn giữ mức dự trù.
- Chỉ HTTP GET công khai, qua robots, TLS và IP được ghim. Dùng workspace SQLite riêng trên NTFS, người duyệt riêng và Emergency Stop. Ngân sách AI và paid API đều bằng 0. Giữ khóa ghi production, publishing và outreach.

## Thông tin cần chốt

1. Duyệt hai URL trong bảng hoặc đưa bản danh sách thay thế kèm bằng chứng. Chỉ rõ chấp nhận hostname, robots và các redirect đã liệt kê.
2. Xác nhận trần trên hoặc đặt hạn thấp hơn, thời điểm hết hạn UTC và người duyệt. Người vận hành tạo `PilotPlan` và xem `PilotLedger.approval_hash(plan)` trong workspace tách biệt với egress tắt. Hash cuối chưa được cấp vì chưa chốt expiry và workspace. Hash ràng buộc scope và ngân sách với đúng file SQLite.
3. Duyệt riêng hash và lần chạy, rồi ghi nhận bằng reviewer trong workspace đó. Việc xem preview, làm đúng test MOCK hoặc duyệt local không kích hoạt pilot. Các bước phê duyệt và dừng nằm trong [runbook](LIVE_PILOT_RUNBOOK.md).

**LIVE_EXTERNAL_CRAWL: NOT_APPROVED · LIVE_PUBLISHING: NOT_APPROVED · PRODUCTION_WRITE: NO_GO.**
