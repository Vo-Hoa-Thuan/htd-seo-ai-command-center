# Phase 02.3 — Kết quả kiểm thử TOCTOU

| Lượt chạy | Kết quả |
|---|---|
| Trước sửa, `test_qa15_05_rename_is_denied_before_sqlite_opens` | **1 FAIL**. Windows thật đổi tên file sau final validation và trước lần mở SQLite thật. JUnit **logs/qa23_before_20261128.xml**. |
| Sau sửa, module mới 74 | **12/12 PASS** trong **5,02 giây**. JUnit **logs/qa23_storage_20261128.xml**. |
| Targeted ban đầu, modules 69–74 | **120/120 PASS** trong **35,24 giây**. JUnit **logs/qa23_targeted_final_20261128.xml**. |
| Reviewer riêng, module 74 qua runner offline | **12/12 PASS** trong **4,83 giây**. Lượt đối chiếu JUnit đạt **12/12** trong **5,07 giây**, xác nhận phạm vi REAL/MOCK/NOT_VERIFIED. |
| Full regression đầu, 74 module | **1.298 PASS / 1 FAIL**. Test import đồng thời cũ nhận nhầm journal đang xóa là alias. Probe TOCTOU đạt. Lưu nguyên bằng chứng tại **logs/regression_phase02_3_20261128/**. |
| Targeted cuối, modules 69–74 | **121/121 PASS** trong **36,76 giây**. Gồm 108 testcase cũ và 13 mới. JUnit **logs/qa23_targeted_final_concurrency_20261128.xml**. |
| Stress và reviewer sau ổn định | **0 lỗi** trên **64 workspace**, mỗi workspace có 8 lượt import dùng 4 worker. Reviewer riêng đạt **14/14** trong **6,52 giây**, gồm detached journal và test import đồng thời gốc. |
| Full regression cuối, 28/11/2026 | **1.300/1.300 PASS trên 74 module**, **0 FAIL / ERROR / SKIPPED / XFAIL**. Exit **0** sau **756,23 giây**. Module 71 và ca import đồng thời từng lỗi đều đạt. |
| Ruff, pip check | **PASS**. Không thêm dependency. |

```powershell
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 190 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/qa23_targeted_final_concurrency_20261128.xml tests/test_69_backlink_http.py tests/test_70_backlink_discovery.py tests/test_71_backlink_persistence.py tests/test_72_backlink_security_hardening.py tests/test_73_backlink_dns_deadline.py tests/test_74_backlink_toctou.py
.\.venv\Scripts\python.exe scripts/run_tests.py --output-dir logs/regression_phase02_3_final_20261128
```

## Bằng chứng

- **REAL · Windows NTFS.** Probe đồng bộ tại ranh giới mở SQLite từ chối đổi tên/thay thế file và thư mục cha. Cả bootstrap file chưa tồn tại lẫn mở lại file hiện có đều đạt. Hardlink, junction, WAL/SHM, rollback journal và ACL của thư mục cũ được kiểm tra trên filesystem thật.
- **REAL · Canary và vòng đời.** SHA-256, volume/file ID, schema, row count và `integrity_check` giữ nguyên khi alias bị chặn. Canary không có sidecar mới. Journal được tạo trong vùng quản lý và biến mất sau rollback, WAL/SHM hoạt động trong vùng dành riêng. Đã kiểm tra concurrency, restart, snapshot backup/restore, rollback và giải phóng handle khi tiến trình con bị chấm dứt.
- **MOCK / NOT_VERIFIED.** File symlink native bị Windows trả mã 1314. Chỉ mô phỏng metadata link để thử nhánh từ chối. Mô phỏng không có guard hệ điều hành để xác nhận lỗi `STORAGE_ISOLATION_BLOCKED`, SQLite không mở và UI không tự chuyển sang fixture. DNS/HTTP dùng mock offline.
- **Source và phạm vi.** Đối chiếu manifest Phase 02.2 cho thấy bốn input hiện hữu thay đổi và hai input mới. Toàn bộ 73 module test cũ giữ nguyên byte, 1.287 testcase cũ xuất hiện trong JUnit sau khi chuẩn hóa ID ca gzip theo dữ liệu giải nén. Module 74 thêm 13 testcase. Runner offline, không phát sinh AI API, paid API hay external crawl.
- **Manifest đã xác minh.** `logs/regression_phase02_3_final_20261128/evidence_manifest.json` ghi HEAD **9280cbe**, Python **3.13.12**, SQLite **3.50.4** và SHA-256 tổng **388ddba16d86ebdd512db3bc1974eaa8507299600bbade38e1fed49eb0b9e0b0**. Hash của **239 file đầu vào** ngoài tài liệu khớp trước/sau và khớp working tree hiện hành.
- **Production và Git.** Chỉ đối chiếu metadata DB chính, **6.119.424 byte**, sửa cuối **23/11/2026 17:29:35 UTC+7**. `HEAD`, `main` và `origin/main` cục bộ giữ **9280cbe**. Index trống.

[Thiết kế khắc phục](PHASE_02_3_TOCTOU_REMEDIATION.md) · [Quyết định](PHASE_02_GO_NO_GO.md)
