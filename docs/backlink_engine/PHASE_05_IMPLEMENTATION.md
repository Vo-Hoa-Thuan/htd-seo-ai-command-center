# Phase 05 — Chiến dịch, lịch và báo cáo tăng trưởng

Phase 05 mở rộng trang **Backlink Discovery** hiện có. Hai chiến dịch mẫu lần lượt ưu tiên Camera hành trình ô tô (P1) và Android Box ô tô (P2). Mỗi chiến dịch lưu phạm vi từ khóa/URL đích, đối tượng, đối thủ, nguồn, kênh, kế hoạch biên tập, ngân sách, lịch, kết quả và lịch sử. Cơ hội được gộp theo cặp URL nguồn/đích trong từng chiến dịch. Content Studio hiện có tiếp tục hỗ trợ việc chọn loại nội dung và kênh thủ công. Đề xuất tự động Phase 05 dùng template biên tập cho kênh đầu tiên của chiến dịch.

| Thành phần | Triển khai |
|---|---|
| One-click | Discovery → Gap → Quality scoring → Spam filter → Ranking → Proposal → QA → Human approval → Publisher → Monitoring → Report. Từng bước có trạng thái, checkpoint, audit event và mã lỗi. UI hỗ trợ chạy từng bước, tạm dừng, tiếp tục, hủy tác vụ và thử lại lỗi trong giới hạn. |
| Approval và Publisher | Dùng lại QA, fingerprint, revision, account/đích và quyền reviewer của Phase 04. UI chiến dịch duyệt **DRAFT MOCK** sau khi xem nội dung. Trong Publisher, người dùng thực hiện MOCK DRAFT rồi duyệt riêng MOCK PUBLISH theo post ID. Pipeline chờ receipt `PUBLISHED` của revision hiện tại. Receipt mơ hồ chờ đối soát trong Publisher. |
| Scheduler | Lịch hằng ngày cho Discovery và Verification. Lịch tuần cho đối thủ, chuỗi đề xuất qua QA tới duyệt, và báo cáo tăng trưởng. Cảnh báo mất liên kết, nhắc duyệt và thông báo lỗi hiển thị trong ứng dụng. Lịch bắt đầu ở trạng thái tắt. Tính theo `Asia/Ho_Chi_Minh`, gộp lịch quá hạn và chống lặp theo chiến dịch/ngày/bước. |
| Phục hồi | SQLite cô lập, một tác vụ đang chạy trên mỗi store. Claim dùng `BEGIN IMMEDIATE`, owner, heartbeat và lease 35 giây, hạn bước 90 giây, tối đa 3 lần thử với backoff. Giao dịch ghi xác minh owner và trạng thái dừng ngay trước khi ghi. Emergency Stop ràng buộc cả Campaign và Publisher MOCK. |
| Analytics | Thống kê backlink quan sát, referring domains, anchor/đích/rel, chất lượng/rủi ro, duyệt, outreach và kết quả Publisher. Các trạng thái verified/new/lost/recovered/changed lấy từ kiểm tra MOCK và có nhãn nguồn. Lượt xuất CSV dùng bộ lọc công thức hiện có. |
| GSC/GA4 | Snapshot JSON theo URL đích và nguồn `IMPORTED`, `FIXTURE` hoặc `MOCK`. GSC dùng bản tổng hợp theo ngày, trang và truy vấn, với `complete: true`. GA4 dùng parser `runReport` hiện có và nhóm Organic Search/Referral. So sánh kỳ cùng độ dài, cùng phạm vi/nhãn/nguồn, và kỳ đủ ngày 7/28/90. `NOT_AVAILABLE` đánh dấu dữ liệu thiếu. Kết quả so sánh mô tả biến động theo kỳ. |
| Chi phí | Fixture, CSV đã nhập, luật chấm điểm và template cục bộ. Bỏ qua tạo nháp khi nội dung phù hợp đã có. Budget ước tính theo tác vụ/ngày/tháng và tháng từng chiến dịch. Giới hạn chung 8.000/12.000/120.000 token tương ứng. Sổ dự trù và bản nháp cùng giao dịch. Chi phí API của workflow là 0 USD. |

## Chạy cục bộ

Trên workstation tin cậy, bật store Backlink riêng và mở Streamlit trên loopback. `app.py` bootstrap DB ứng dụng, nên phiên kiểm thử dưới đây trỏ DB đó vào file thử nghiệm riêng. Biến reviewer là tùy chọn để duyệt MOCK và điều khiển Emergency Stop.

```powershell
$env:HTD_OFFLINE_TESTING = '1'
$env:SQLITE_PATH = Join-Path (Get-Location) 'data/htd_phase05_ui_sandbox.db'
$env:WP_READ_ONLY_MODE = 'true'
$env:ALLOW_AUTOPUBLISH = 'false'
$env:ALLOW_AUTO_OUTREACH = 'false'
$env:ALLOW_PAID_API = 'false'
$env:ALLOW_EXTERNAL_CRAWL = 'false'
$env:HTD_BACKLINK_LOCAL_PERSISTENT = '1'
$env:HTD_BACKLINK_MOCK_REVIEWER = '1'
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

1. Vào **Backlink Discovery → Chiến dịch Backlink**, tạo chiến dịch mẫu hoặc chiến dịch riêng. Với nguồn `LOCAL_CSV`, nhập dữ liệu trước trong Discovery. Gap cần bộ HTD và đối thủ cùng ngày, cùng nhãn nguồn và có cặp URL nguồn/đích.
2. Chọn **CHẠY CHIẾN DỊCH**. Xem checkpoint và xử lý mã đang chờ. Sau thao tác Publisher MOCK hoặc bổ sung cấu hình, dùng **TIẾP TỤC** để chạy tiếp.
3. Lưu lịch và dùng **Xử lý lịch hiện đến hạn** trong UI. Để worker cùng store chạy một lượt, gọi `.\.venv\Scripts\python.exe -m scripts.run_backlink_scheduler` từ gốc repo với môi trường trên. Dùng `--watch --interval 45` để tự chạy vòng lặp local. Worker khởi chạy thủ công.
4. Dùng **Báo cáo tăng trưởng** để nhập snapshot, xác nhận đủ kỳ và quyền sử dụng với `IMPORTED`, so sánh hai khoảng thời gian hoặc **XUẤT BÁO CÁO**. Với GA4, xác nhận kỳ xuất dữ liệu đúng vì báo cáo có thể khuyết dòng vào ngày không có phiên.

## File thay đổi

- Hàng đợi và pipeline mới trong `services/backlink_campaign_queue.py`, `services/backlink_campaign.py`, `scripts/run_backlink_scheduler.py`.
- Schema bổ sung trong `core/backlink_campaign_schema.py`, tích hợp qua `core/backlink_schema.py`, `core/backlink_storage.py`. Bảng campaign chỉ được bootstrap trong Backlink SQLite cô lập hoặc fixture.
- Dùng lại `services/backlink_discovery.py`, `services/backlink_editorial.py`, `services/backlink_monitoring.py`, `services/backlink_publication.py` và `connectors/backlink_providers.py`. API sẵn có giữ mặc định đối với caller cũ.
- Báo cáo, trang và kiểm thử trong `services/backlink_growth.py`, `ui/backlink_campaign.py`, `pages/14_Backlink_Discovery.py`, `tests/test_77_backlink_campaign_automation.py`.

[Kiểm thử](PHASE_05_TEST_REPORT.md) · [Quyết định nghiệm thu](PHASE_05_GO_NO_GO.md)
