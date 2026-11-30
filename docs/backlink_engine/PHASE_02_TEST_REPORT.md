# Phase 02 — Kết quả kiểm thử

Kiểm thử trên Windows bằng Python môi trường .venv. Runner offline của HTD chặn kết nối mạng và truy cập .env, secrets và database production. Dữ liệu backlink, GSC/GA4 và SQLite dùng fixture tổng hợp hoặc mock.

| Kiểm tra đã chạy | Kết quả |
|---|---|
| Baseline Phase 01 qua recovery_verify.py, module 04/06/23/25/55/57/62/63 | **194 passed**, 103,71 giây. Bài join GSC/GA4 đọc fixture đúng schema và vẫn kiểm tra số dòng, click, sessions và nhãn DEMO. |
| Phase 02 qua recovery_verify.py, module 69/70 | **45 passed**, 15,43 giây. Gồm security mock, dữ liệu, SQLite, UI và E2E mock. |
| Full regression qua scripts/run_tests.py, 70 module | **1.178 passed, 21 failed, 24 errors, 0 skipped**, 754,49 giây. Runner trả exit 1. Hai module Phase 02 đạt lại 45/45 trong lượt này. |
| Ruff trên các file Python mới, pip check, git diff --check | **PASS**. Git có thông báo chuẩn hóa LF/CRLF của file test cũ. |

~~~powershell
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 180 -- -q -p no:cacheprovider --tb=short tests/test_04_crawler_auditor.py tests/test_06_gsc_ga4_connectors.py tests/test_25_competitor_evidence.py tests/test_23_scheduler_restart.py tests/test_55_distribution.py tests/test_57_schema_only_executor.py tests/test_62_offline_test_runner.py tests/test_63_manual_operations.py
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 100 -- -q -p no:cacheprovider --tb=short tests/test_69_backlink_http.py tests/test_70_backlink_discovery.py
.\.venv\Scripts\python.exe scripts/run_tests.py
.\.venv\Scripts\python.exe -m pip check
~~~

## Bằng chứng Phase 02

- **Mạng.** Verified bằng mock cho cả IPv4/IPv6, localhost/private/link-local/metadata/reserved, DNS thay đổi, IP peer, scope từng redirect và TLS. Transport chỉ gửi GET với header cố định, giới hạn mặc định 4 giây kết nối, 5 giây đọc, 12 giây cho phản hồi sau khi kết nối, 4 redirect, 1 retry và 1 MB trước/sau giải nén. Có rate limit theo hostname, robots cache và Retry-After. Chưa thử DNS/egress trên mạng thật.
- **Dữ liệu.** URL giữ query, case và trailing slash, bỏ fragment và chuẩn hóa hostname IDNA. Tests kiểm tra trích link/anchor/rel, giữ các biến thể của cùng cặp, chống công thức CSV, phân biệt source/domain-only với cặp nguồn–đích, và không trộn IMPORTED/FIXTURE/MOCK.
- **Database.** Test chạy migration lặp trên SQLite fixture, cố ý lỗi DDL để kiểm tra rollback, kiểm tra FK, bảo toàn bản ghi cũ và khôi phục backup gồm cả audit history.
- **Workflow.** AppTest xác nhận Dashboard có link điều hướng. Test trang Backlink Discovery chạy Fixture/HTTP mock, xác nhận gap có dealer.example, nhập GSC qua tệp tải lên mô phỏng và kiểm tra nút Export CSV. Trang Backlink không tạo file tại đường dẫn database của app. Paid API bị chặn trước khi adapter được gọi.

## Full regression

Log và JUnit của lượt chạy đầy đủ nằm tại thư mục cục bộ **logs/regression_20261128_041708_686311/**.

- **37 ca** không chạy qua bước nạp dữ liệu hoặc setup do thiếu các fixture cũ **HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx**, **MASTER_PRODUCT.xlsx** hoặc **sitemap_snapshot.md** trong sample_data.
- **8 ca còn lại** đều tái hiện trên bản sao sạch của commit **9280cbe** bằng git archive và cùng runner offline. **test_36_workflow_progress** nhận “Chưa chạy” thay cho “Hoàn thành”. **test_37_visual_monitor_diagnostics** nhận 7 bước thay cho 6 bước. **test_68_guided_seo** có 6 lỗi setup vì fixture chèn bản ghi thiếu trường bắt buộc **agent_requests.analysis_job_id**.

Không sửa assertion để che lỗi hay cấp thêm quyền đối với mạng, CMS và dữ liệu thật.
