# Nghiệm thu Tavily LIVE ngày 30/11/2026

**Pilot FAIL · Có dữ liệu tìm kiếm thật.** Query 1 thành công, query 2 lỗi kết nối trước POST, ba query còn lại chưa thử. Ứng dụng dừng sau lỗi và giữ dữ liệu đã lưu.

- Pilot `htd-tavily-discovery-01`, hash `1a6a40d853776e63cd6a12eedcc4e40a94ad761d27c903d9bdf977ef10569bf3`. Phê duyệt ghi lúc 14:40:54 UTC+7, chạy qua CLI discovery hiện hữu. SQL audit có `PILOT_APPROVED`, `DISCOVERY_START`, `DISCOVERY_RESPONSE SUCCESS`, `DISCOVERY_FINISH FAIL`. [Manifest được duyệt](TAVILY_LIVE_APPROVAL.md)
- Chốt tiến trình ghi 2 lần DNS cho đúng `api.tavily.com`, 2 lần thử kết nối cổng 443 và đúng 1 POST khớp SHA-256 payload. POST thành công qua TLS của ứng dụng. Query 2 thiếu `sent_tick` và HTTP status. Chưa xác định nguyên nhân kết nối cụ thể.
- Toàn lượt **5,8953 s**, **2 attempt trong ledger**, **1 POST dispatch**, **12.789 byte wire/decoded**, **1.012.789 byte tính vào ngân sách**. Attempt 2 giữ dự trù 1.000.000 byte. Tavily báo **1 credit**, ledger dự trù **2 credit**. Chi phí pilot **0 USD theo gói miễn phí đã xác nhận**, không thay đổi PAYG hoặc auto upgrade.

## Theo từng query

| # | Query | Thực tế | HTTP | Thô / lưu | Byte đo | Credit Tavily / dự trù |
|---:|---|---|---:|---:|---:|---:|
| 1 | camera hành trình ô tô đánh giá trải nghiệm | `SUCCESS` | 200 | 20 / 20 | 12.789 | 1 / 1 |
| 2 | camera hành trình ô tô hướng dẫn lắp đặt gara | `DISCOVERY_CONNECTION_FAILED` | — | — / — | — | — / 1 |
| 3 | camera hành trình ô tô gara ô tô lắp đặt | `NOT_ATTEMPTED` | — | — / — | — | — / 0 |
| 4 | camera hành trình ô tô "HTD" trải nghiệm | `NOT_ATTEMPTED` | — | — / — | — | — / 0 |
| 5 | camera hành trình ô tô bài đánh giá chuyên trang ô tô | `NOT_ATTEMPTED` | — | — / — | — | — / 0 |

## Dữ liệu và Dashboard

- **20 URL chuẩn hóa, 17 hostname, 17 miền đăng ký**. Danh sách cơ hội không có URL HTD. Cả 20 dòng có provenance Tavily, đúng chiến dịch Camera, nhãn `LIVE` và trạng thái cơ hội chưa xác minh backlink. Không quan sát trùng URL chính xác trong mẫu. Gom nhóm miền rút còn 17 từ 20 URL.
- Điểm HTD **44–66**. Ứng viên theo điểm và URL có trong `logs/tavily_live_acceptance_20261130/ledger-evidence.json`. Điểm cao nhất 66 gồm một bài review tại Linh Kiện Store, trang danh mục Navicom và một bài Facebook. Stage B ưu tiên bài phù hợp trên các miền khác nhau.
- AppTest đối chiếu đúng 20 dòng, điểm, chiến dịch và trạng thái từng query với SQLite. Hai phiên Chrome trên Streamlit PID **15572** và **9156** tải đủ sáu CSV. Tất cả SHA-256 khớp với exporter đọc ledger và khớp qua restart. Nút chạy khóa trong phiên Dashboard chỉ đọc.
- SQLite mở lại đạt `integrity_check=ok`. Kết quả, provenance, audit, request và dự trù credit còn nguyên. Danh sách CSV theo thứ tự tổng quan/query/ứng viên/domain/lỗi/ngân sách có **1/5/20/17/1/1** dòng dữ liệu.

## Quyết định

| Hạng mục | Kết quả |
|---|---|
| Tavily pilot 5 truy vấn | **FAIL** · 1/5 thành công, 1 lỗi kết nối trước POST, 3 chưa thử |
| Tìm kiếm thật qua Tavily | **PASS cho query 1** · HTTP 200, 20 kết quả thật |
| Dedup, chấm điểm, dữ liệu | **PASS trên mẫu thu được** |
| Dashboard và CSV | **PASS trên dữ liệu đã thu** |
| SQLite persistence | **PASS** |
| Stage B | **READY_FOR_APPROVAL · NOT_EXECUTED** |
| Backlink verified | **0** |
| LIVE publishing / production write | **NOT_APPROVED / NO_GO** |

Đợt này dừng sau lỗi và không retry. Stage B chỉ chuẩn bị năm cặp trang nguồn/đích và robots theo exact allowlist. [Đề xuất Stage B](STAGE_B_VERIFICATION_APPROVAL.md#cập-nhật-tavily-ngày-30112026)
