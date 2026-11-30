# Nghiệm thu vận hành — Backlink Engine Pro

| Gate | Quyết định |
|---|---|
| LOCAL_RELEASE | **GO**. Baseline recovery 1.401/1.401 trên 80 module, targeted 260/260, QA độc lập 176/176 và 267 hash khớp. |
| FIRST_LIVE_PILOT | **FAIL**. Dừng ở `PILOT_HOST_PACING` trước GET trang Camera. |
| SECOND_LIVE_PILOT | **PASS**. Robots và 2 trang HTD HTTP 200, theo đúng manifest đã duyệt. |
| HOST_PACING_LIVE | **PASS**. Hai cận dưới theo ledger là 3,342524 s và 3,327276 s, đều đạt tối thiểu 3 s. |
| LIVE_HTTP_FETCHER | **PASS**. Ba GET theo exact allowlist, DNS hợp lệ, TLS xác minh hostname, hai quyết định robots ALLOWED và không có redirect. |
| LIVE_HTML_EXTRACTION | **PASS**. Có title, H1, canonical, meta robots và 135 dòng liên kết từ hai trang đích. |
| LIVE_DATA_PERSISTENCE | **PASS**. Mở lại ledger chỉ đọc giữ nguyên audit, HTTP, HTML, link và budget. |
| LIVE_DASHBOARD | **PASS**. Nhãn LIVE, đúng pilot ID, kết quả và mapping campaign trên Streamlit. Hai phiên Chrome khớp sau khi restart app. |
| LIVE_CSV_EXPORT | **PASS**. Sáu lượt tải CSV mỗi phiên, hash khớp adapter và khớp giữa hai phiên. |
| HISTORICAL_EVIDENCE_INTEGRITY | **PASS**. Pilot 01 còn nguyên SHA-256, mtime và kết quả 2 attempt, 1 GET, 114 byte đo, 2.000.114 byte hạch toán. |
| BACKLINK_SOURCE_VERIFICATION | **NOT_VERIFIED**. |
| AUTOMATED_INTERNET_DISCOVERY | **NOT_VERIFIED**. |
| LIVE_PUBLISHING | **NOT_APPROVED**. |
| PRODUCTION_WRITE | **NO_GO**. |

## Bằng chứng vận hành

Pilot 02 hoàn thành trong **7,8178 giây**, **3 attempt / 3 GET**, **758.005 byte** đo và hạch toán. Approval đã được thu hồi sau khi hoàn tất, không còn visit đang hoạt động. Chi phí API **0**. Git index trống, HEAD, main và origin/main cục bộ đều ở `9280cbe`. File SQLite production giữ nguyên kích thước và mtime, không có WAL/SHM/journal. [Báo cáo và bằng chứng Pilot 02](SECOND_LIVE_PILOT_REPORT.md) · [Lịch sử Pilot 01](FIRST_LIVE_PILOT_REPORT.md) · [Kiểm thử và manifest recovery](LIVE_PILOT_RECOVERY_REPORT.md)

## Đề xuất xác minh nguồn backlink riêng

| Nguồn | Dữ liệu cần người dùng cung cấp |
|---|---|
| GSC Links CSV | File xuất được phép từ đúng property, phạm vi ngày nếu có, URL nguồn và URL đích khi có. Gắn nhãn `IMPORTED`. URL trong CSV là quan sát lịch sử theo mẫu. |
| Bài OtoSaigon và Tinhte đã đăng | URL chính xác của từng bài do người dùng cung cấp, kèm đích HTD dự kiến. Chưa có URL để trình duyệt. |
| Đối tác có backlink | URL nguồn chính xác, đích HTD, nguồn xác nhận từ đối tác hoặc receipt được phép dùng. Chưa có URL để trình duyệt. |

Giữ CSV và URL nguồn theo từng nhãn, gộp theo cặp nguồn/đích. Chuẩn bị manifest nguồn với origin, robots, hạn mức và expiry sau khi nhận dữ liệu. Việc xác minh nguồn chưa thực hiện. Pilot 02 chỉ gồm robots.txt và hai trang đích HTD.
