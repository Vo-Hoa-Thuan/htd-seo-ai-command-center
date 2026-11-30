# V1.1 — Quyết định LIVE Discovery và xác minh nguồn

Cập nhật 30/11/2026. Recovery đạt GO cho local. Bảng dưới giữ kết quả lượt chạy SearXNG gốc và bổ sung kết quả đọc lại sau sửa lỗi. [Quyết định hiện tại](OPERATIONAL_RELEASE_STATUS.md)

| Gate | Quyết định |
|---|---|
| V1_1_MULTI_SOURCE_LOCAL | **GO**. 1.422/1.422 hồi quy, 29/29 targeted, 167/167 QA15 độc lập. |
| SEARXNG_CONNECTOR | **IMPLEMENTED**. Loopback riêng, GET JSON, query tiếng Việt, page/engine, cache, history và budget đã thử offline. |
| OVERPASS_CONNECTOR | **IMPLEMENTED**. HTTPS endpoint cố định, bbox Việt Nam, rate cap và phân loại cơ hội doanh nghiệp đã thử offline. |
| DOCKER_ENGINE | **READY**. Docker Engine 29.4.3 và Compose 5.1.4. |
| SEARXNG_RUNTIME | **READY**. Container healthy, chỉ có cổng loopback. |
| SEARXNG_APPLICATION_CONNECTOR | **READY**. Dashboard thật xác nhận HTTP health, config JSON và đúng hai engine. |
| STAGE_A_LIVE_DISCOVERY | **FAIL**. 1 GET, 239 byte, DuckDuckGo CAPTCHA, 0 kết quả. Runner dừng trước query 2. |
| TAVILY_LIVE_DISCOVERY | **FAIL cho pilot 5 truy vấn**. HTTP 200 cho query 1 tạo 20 URL. Kết nối query 2 lỗi trước POST. [Nghiệm thu LIVE](TAVILY_LIVE_DISCOVERY_REPORT.md) |
| AUTOMATED_INTERNET_DISCOVERY | **PASS cho query Tavily đầu tiên**. 20 URL, 17 miền. Phạm vi 5 truy vấn chưa đạt. |
| SEARXNG_UPSTREAM_HEALTH | **FAIL** trong lượt này. DuckDuckGo CAPTCHA, Wikipedia không có đầu ra được báo. |
| LIVE_DISCOVERY_DASHBOARD | **PASS khi đọc lại lịch sử FAIL**. Hai phiên Streamlit/Chrome hiển thị một query CAPTCHA và bốn query NOT_ATTEMPTED. Mẫu LIVE có ứng viên chưa có. |
| LIVE_DISCOVERY_CSV_EXPORT | **PASS trên hồ sơ FAIL**. Sáu CSV tải thực và khớp SHA-256 qua restart. CSV ứng viên và domain rỗng có header. |
| LIVE_DISCOVERY_PERSISTENCE | **PASS** cho lịch sử FAIL, approval, request và byte qua restart. |
| STAGE_B_BACKLINK_VERIFICATION | **READY_FOR_APPROVAL**. Đã chuẩn bị 5 URL từ dữ liệu Tavily. Chưa thực thi xác minh. |
| LIVE_PUBLISHING | **NOT_APPROVED**. |
| PRODUCTION_WRITE | **NO_GO**. |

Stage A đã chạy qua connector và ledger với hash được duyệt. HTTP 200 từ SearXNG có 0 result và DuckDuckGo CAPTCHA. Approval đã thu hồi, 0 visit hoạt động. Có 1 attempt/GET và 239 byte với chi phí API 0. Bốn query còn lại chưa được gửi. [Báo cáo Stage A](STAGE_A_LIVE_DISCOVERY_REPORT.md)

Dashboard Chrome mở lại hai lần cho thấy cùng hồ sơ LIVE FAIL và sáu CSV tải được. Stage B chờ duyệt hash riêng cho năm URL nguồn Tavily. [Cơ hội](STAGE_A_REAL_OPPORTUNITIES.md) · [Stage B](STAGE_B_VERIFICATION_APPROVAL.md)

[Triển khai](V1_1_LIVE_DISCOVERY_IMPLEMENTATION.md) · [Kiểm thử](V1_1_LIVE_DISCOVERY_TEST_REPORT.md) · [Setup](V1_1_PROVIDER_SETUP_VI.md) · [Manifest](V1_1_DISCOVERY_APPROVAL.md)

## Quyết định bàn giao cuối ngày 30/11/2026

Bản local và manual-assisted đạt GO. Vận hành có kiểm soát là CONDITIONAL_GO. Một truy vấn Tavily đã xác minh LIVE, batch đầy đủ FAIL. Stage B và ba truy vấn Tavily chưa thử có biểu phê duyệt riêng. Ollama đã có suy luận loopback, Blogger LIVE chờ cấu hình và scheduler chỉ có bằng chứng local. Production write NO_GO. GitHub chờ duyệt chính xác danh sách file. [Quyết định](MANAGEMENT_REPORT_20261130.md) · [Phạm vi Tavily](FINAL_OPERATIONAL_RELEASE.md) · [Stage B](STAGE_B_VERIFICATION_APPROVAL.md) · [Phạm vi Git](RELEASE_MANIFEST.md)
