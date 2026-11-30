# Phase 06 — Kết quả kiểm thử và QA15

**Targeted bản chốt 215/215 PASS**, 12 module. **QA15 độc lập 215/215 PASS**, gồm 4/4 ca Phase 06 trên cùng nguồn. Cả hai lượt trả exit 0 và 0 FAIL / ERROR / SKIPPED / XFAIL. JUnit `logs/phase06_targeted_final_20261129.xml` và `logs/phase06_qa15_independent_20261129.xml`.

**Hồi quy toàn bộ bản chốt 1.356/1.356 PASS** trên 78 module, exit 0 và 0 FAIL / ERROR / SKIPPED / XFAIL sau 871,64 giây. Đối chiếu JUnit giữ đủ 1.352 ca Phase 05. Giữ nguyên hash cả 77 module kiểm thử cũ. Cả 259 đầu vào khớp trước/sau và với working tree.

`logs/regression_phase06_acceptance_20261129/evidence_manifest.json` · SHA-256 tổng `e817283cc8ad2b7537108ecf79de7310de70db50713eb2097b6bd0ac2cabc01d`.

Lượt đầu trong `logs/regression_phase06_final_20261129/` hết ngân sách tổng 1.800 giây. Module security metrics hoàn thành đủ 9 ca với 1.735 giây thời gian tường, khiến bước sau hết thời gian. Lượt đầu bị loại khỏi nghiệm thu. Lượt chạy đạt dùng cùng source, ngân sách tổng 7.200 giây và giữ 120 giây tối đa cho mỗi module.

```powershell
$modules = rg --files tests | Where-Object { $_ -match 'test_(62|63|69|70|71|72|73|74|75|76|77|78)_' }
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 240 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/phase06_targeted_final_20261129.xml @modules
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 30 -- --migration
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 50 -- --static
$runner = 'from scripts import run_tests; run_tests.MAX_TOTAL_SECONDS = 7200; raise SystemExit(run_tests.main())'
.\.venv\Scripts\python.exe -B -c $runner --output-dir logs/regression_phase06_acceptance_20261129
```

Mỗi module chạy trong child với DB, log, credential path và pytest base riêng. Trình kiểm thử xác minh guard trước nạp cấu hình và bỏ auto-load plugin bên thứ ba. Kết quả migration dựa trên SQLite tổng hợp. Kiểm tra static đạt cú pháp 236 file và import core/connector/service/UI.

| Gate | Kết quả và bằng chứng |
|---|---|
| QA01–QA03 | 18 module được phân loại theo bằng chứng local/MOCK. Module 78 chạy xuyên campaign → Discovery/GAP/rank/QA → duyệt → Publisher MOCK đối soát → Monitor → Growth → Scheduler → restart → checkpoint. |
| QA04 | Module 71/72/74 giữ guard SQLite. Native NTFS cho thay file, thư mục cha, hardlink và junction. Kiểm tra fallback fail closed và integrity trên canary. |
| QA05–QA06 | Module 69/72/73/78 xử lý credential URL, CSV, private IP, pin IP, DNS deadline, TLS, redirect, cỡ phản hồi và trước cấu hình. Bộ canary kiểm tra chặn file, DB URI và socket mà không kết nối. |
| QA07–QA09 | Module 76/77/78 kiểm tra token cache, giới hạn, tự dừng 0 USD, OAuth MOCK refresh/mã hóa, approval theo revision/hash/đích/account/action, hết hạn, thu hồi và idempotency Publisher. |
| QA10–QA11 | Module 75/77/78 kiểm tra concurrency, lease, missed tick, restart, Emergency Stop, provenance, không nhân đôi receipt/job và `NOT_AVAILABLE` khi thiếu dữ liệu. |
| QA12 | Module 74/75/76 xác minh backup/restore và di trú Backlink. Module 78 phục hồi snapshot trước lần chạy mới vào store riêng, đọc lại job, history, lịch và budget. Integrity đạt, foreign keys sạch. |
| QA13 | AppTest chạy Backlink Windows. `scripts/run_app.py --help` và module scheduler `--help` với `-X utf8` đạt. Ba khối PowerShell trong hướng dẫn hợp lệ, dùng loopback, DB UI riêng và adapter Backlink. |
| QA14 | Baseline Phase 05 độc lập khớp 258 hash trước thay đổi. Bản chốt khớp 259 hash, đủ 77 module cũ. Preflight kiểm tra 81 đường dẫn ứng viên, file riêng và mẫu credential. |
| QA15 | **PASS độc lập** trên trusted local/fixture/MOCK. Reviewer xác minh bootstrap trước collection, chốt egress/path, E2E, phiên bản của input, SQLite và giới hạn pilot. Chạy migration tổng hợp độc lập đạt. |

Native file symlink trả lỗi quyền Windows 1314. Ca thay thế dùng mock reparse và được ghi nhãn. Cross-account Windows chưa được xác minh. Kiểm tra NTFS junction là filesystem thật. Rollback snapshot đã chạy trên fixture, việc lấy lại binary phát hành cũ chưa kiểm chứng.

Lượt thăm dò Phase 05 thiếu cấu hình offline bị loại. Phase 06 kiểm tra read canary trong tiến trình thử riêng, guard fail closed, cấu hình temp và không có secret thật trong fixture. [Rà soát sự việc](PHASE_06_FINAL_ACCEPTANCE.md)

[Quyết định](PHASE_06_GO_NO_GO.md) · [Manifest](RELEASE_MANIFEST.md)
