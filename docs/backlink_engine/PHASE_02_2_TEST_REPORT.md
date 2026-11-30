# Phase 02.2 — Kết quả kiểm thử

Windows, Python trong .venv, SQLite canary và runner offline của HTD. DNS và HTTP dùng mock. Không mở nội dung database production và không gọi AI hoặc paid API.

| Lượt chạy | Kết quả |
|---|---|
| Hai test QA15-01/02 khi chưa sửa | **2 failed**. Adapter tạo DB tại đường dẫn trùng cấu hình, CSV xuất query canary. |
| Targeted cuối, module 69–73 | **108 passed** trong 29,03 giây. Hai test blocker đạt. Tổng gồm 53 ca của module Backlink cũ và 55 ca mới. |
| Full regression, 28/11/2026 | **1.287 PASS** trên **73 module**, **0 FAIL / ERROR / SKIPPED / XFAIL**. Runner exit **0**, thời gian **746,27 giây**. |
| Ruff trên file Python thuộc Phase 02.2, pip check | **PASS**. Không có dependency mới. |

~~~powershell
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 190 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/qa22_targeted_final_20261128.xml tests/test_69_backlink_http.py tests/test_70_backlink_discovery.py tests/test_71_backlink_persistence.py tests/test_72_backlink_security_hardening.py tests/test_73_backlink_dns_deadline.py
.\.venv\Scripts\python.exe scripts/run_tests.py --output-dir logs/regression_phase02_2_20261128
~~~

## Bằng chứng

- **DB isolation.** Exact/relative/case alias, override SQLITE_PATH và DATABASE_URL, hardlink, junction và cấu hình không xác định đều bị từ chối. Thử file chính chưa có, canary đã tạo, migration fixture, thay đổi override sau khởi tạo, khóa đổi tên trong kết nối Windows và thông báo UI sạch. Canary blocked giữ nguyên bytes, kiểm tra integrity OK, schema/dữ liệu không đổi và không có sidecar mới. Concurrent bootstrap/dedup, restart và backup/restore của Phase 02.1 vẫn đạt. Tạo file symlink native bị Windows trả mã 1314. Test chạy nhánh kiểm tra metadata link và không đánh dấu đã kiểm tra native.
- **Credential.** CSV/GSC, URL có userinfo, query ký, duplicate, percent encoding, fragment và malformed đều đi qua guard. Canary không xuất hiện trong SQLite mới, CSV, log, cache/kết quả persistence hay thông báo lỗi đã kiểm tra. Kết quả UI của fixture chứa URL cũ chỉ hiển thị dữ liệu đã lọc và thông báo. Canaries trong raw file legacy được giữ để chứng minh không tự sửa file cũ.
- **DNS.** Mock chứng minh timeout, kết quả resolver muộn không dẫn tới request, giành slot đồng thời và cấp lại sau khi worker kết thúc. DNS sai kiểu bị từ chối. Deadline tổng tính cả robots, lần chuyển hướng và resolve; IP ghim, kiểm tra peer và TLS vẫn đạt. Redirect có credential bị chặn trước resolve lần tiếp theo. Chế độ mặc định không thực hiện DNS hay kết nối.

## Xác minh full regression

- **Phạm vi.** 73 JUnit khớp 73 dòng PASS trong **logs/regression_phase02_2_20261128/recovery_regression.log**. Giữ đủ **1.232 testcase** của 71 module Phase 02.1 và thêm **55 testcase** ở 2 module mới. Một ID case gzip cũ thay đổi do timestamp trong header. Đối chiếu bytes giải nén, tham số và giới hạn xác nhận cùng testcase. AST của file test đã sửa từ các phase trước giữ đủ 74 lệnh `assert` gốc so với HEAD. Phase 02.2 chỉ thêm hai module test.
- **Snapshot.** **evidence_manifest.json** cùng thư mục ghi HEAD **9280cbe**, Python **3.13.12**, SQLite **3.50.4** và phiên bản các gói dùng trong regression. Hash tổng **36839c194e5c94f35b23df49535a9d012f7f5d94b3b289ba93f00b13485f7468** khớp trước/sau và từng hash của **237 file đầu vào** khớp working tree sau khi chạy.
- **An toàn.** Metadata DB chính khớp trước/sau, **6.119.424 byte**, sửa lần cuối **23/11/2026 17:29:35 UTC+7**. Kiểm tra chỉ đọc metadata. Tất cả probe chạy trên fixture/mock. Full runner có một cảnh báo mới từ `record_property` với JUnit xunit2 ở test symlink. Targeted chạy xunit1 và JUnit ghi rõ thiếu quyền tạo symlink native.

[Remediation và rủi ro còn lại](PHASE_02_2_SECURITY_REMEDIATION.md) · [Quyết định](PHASE_02_GO_NO_GO.md)
