# V1.1 — Quyết định phát hành

| Gate | Kết quả |
|---|---|
| V1_0_LOCAL_RELEASE | **GO**. Checkpoint 96 file có ZIP và SHA-256, giữ đúng phiên bản trước V1.1. |
| V1_0_LIVE_CRAWLER | **Pilot 01 FAIL, Pilot 02 PASS**. Lịch sử còn nguyên. |
| V1_1_MULTI_SOURCE_LOCAL | **GO**. Phạm vi offline/local đạt 1.410/1.410 hồi quy, 17/17 targeted và QA15 độc lập. |
| QA15 độc lập | **PASS local**. Rà soát riêng 123/123 trên 7 module, đúng bản mã chốt. Các phát hiện về phạm vi form, mẫu credential, conflict và phân trang đã kiểm tra lại. |
| BACKLINK_SOURCE_VERIFICATION | **NOT_VERIFIED**. Pilot nguồn `BLOCKED_BY_INPUT`. |
| AUTOMATED_INTERNET_DISCOVERY | **NOT_VERIFIED**. Search/Overpass API không được chạy. |
| LIVE_PUBLISHING | **NOT_APPROVED**. |
| PRODUCTION_WRITE | **NO_GO**. |

## Phạm vi nghiệm thu

Nhập offline, phân lớp cơ hội và bằng chứng, SQLite local, UI/CSV và chuẩn bị nguồn chờ duyệt. Giữ nguyên pilot fetcher, SSRF/DNS/TLS/redirect, approval ledger, emergency stop, scheduler và publisher. Không có thay đổi dependency. Index trống, các ref local giữ nguyên. Metadata production và hai SHA-256 ledger khớp baseline.

Transport LIVE của provider đang khóa; SearXNG, Overpass và Brave được nghiệm thu với file JSON đã có. Pilot nguồn cần URL hoặc export thật và một manifest mới được phê duyệt. Cơ chế che credential dựa trên các mẫu phổ biến. Các nhóm domain dùng hostname chuẩn hóa.

[Triển khai và checkpoint](V1_1_MULTI_SOURCE_IMPLEMENTATION.md) · [Provider matrix](V1_1_PROVIDER_MATRIX.md) · [Kiểm thử](V1_1_TEST_REPORT.md) · [Đề xuất pilot nguồn](V1_1_BACKLINK_PILOT_APPROVAL.md)

## Quyết định bàn giao cuối ngày 30/11/2026

Bản local và manual-assisted đạt GO. Vận hành có kiểm soát là CONDITIONAL_GO. Một truy vấn Tavily đã xác minh LIVE, batch đầy đủ FAIL. Stage B và ba truy vấn Tavily chưa thử có biểu phê duyệt riêng. Ollama đã có suy luận loopback, Blogger LIVE chờ cấu hình và scheduler chỉ có bằng chứng local. Production write NO_GO. GitHub chờ duyệt chính xác danh sách file. [Quyết định](MANAGEMENT_REPORT_20261130.md) · [Phạm vi Tavily](FINAL_OPERATIONAL_RELEASE.md) · [Stage B](STAGE_B_VERIFICATION_APPROVAL.md) · [Phạm vi Git](RELEASE_MANIFEST.md)
