# Phase 03 — Kiểm thử

| Lượt chạy | Kết quả |
|---|---|
| Gate QA15 độc lập trước triển khai | **121/121 PASS**. Reviewer chấp thuận **GO_PHASE_03_LOCAL**, xác minh 239 hash baseline và 1.300 testcase trong 74 module. [QA15 độc lập](QA15_INDEPENDENT_REVIEW.md) |
| Targeted ban đầu | **138/138 PASS** cho modules 69–75. |
| Targeted nghiệm thu | **147/147 PASS** trong **46,94 giây**. Gồm 18 ca Phase 03, 121 ca Backlink cũ và 8 ca scheduler. JUnit `logs/phase03_targeted_acceptance_20261128.xml`. |
| Full regression nghiệm thu | **1.318/1.318 PASS trên 75 module**, **0 FAIL / ERROR / SKIPPED / XFAIL**, exit 0 sau **775,39 giây**. |
| Ruff trên file Backlink/scheduler helper thay đổi, pip check | **PASS**. Không thêm dependency. |

```powershell
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 240 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/phase03_targeted_acceptance_20261128.xml tests/test_23_scheduler_restart.py tests/test_69_backlink_http.py tests/test_70_backlink_discovery.py tests/test_71_backlink_persistence.py tests/test_72_backlink_security_hardening.py tests/test_73_backlink_dns_deadline.py tests/test_74_backlink_toctou.py tests/test_75_backlink_intelligence_monitoring.py
.\.venv\Scripts\python.exe scripts/run_tests.py --output-dir logs/regression_phase03_acceptance_20261128
```

## Ca kiểm thử chính

- **Intelligence.** Tái tính điểm 78 và 100 từ lý do thành phần, giảm điểm khi thiếu evidence, chặn spam, loại domain lạc chủ đề, phân biệt seed/profile/GSC/CSV đối thủ và kiểm tra anchor, gợi ý lưu, công thức CSV, liên hệ HTML cùng domain.
- **Monitoring.** Kiểm tra redirect, rel, canonical, robots và technical indexability. Thử hiện diện → thay đổi → mất → phục hồi, HTTP 410 trước khi có baseline, trang lỗi HTTP 200, lỗi 503/retry, redirect có credential và từ chối client LIVE. Hai worker không ghi hai observation cho cùng lịch.
- **An toàn và UI.** Chạy lại canary cách ly DB, TOCTOU, credential và SSRF/DNS offline. SQLite tổng hợp nâng schema v1 → v2 giữ kết quả cũ. Streamlit chạy mock monitoring, hiển thị điểm, provenance và lịch sử, phân biệt hai lịch có cùng nguồn với đích camera và Android Box. Fixture HTTP không gọi mạng thật.

Lượt full ban đầu được dừng để sửa bộ chọn lịch sử nhiều đích. JUnit từ lượt đó nằm ngoài bằng chứng nghiệm thu.

- **Phạm vi và snapshot.** Đối chiếu 75 JUnit với log runner và thư mục test. Giữ đủ 1.300 testcase cũ và thêm 18. Manifest `logs/regression_phase03_acceptance_20261128/evidence_manifest.json` ghi **244/244** hash khớp trước/sau và khớp working tree. SHA-256 tổng **c96664c8502edb23d6113df4b6741e56537a42fd61e28649387f9c208942e5d7**.
- **An toàn.** Runner offline, chi phí AI và paid API **0**, metadata DB chính vẫn **6.119.424 byte**, sửa cuối **23/11/2026 17:29:35 UTC+7**. Index Git trống và refs cục bộ cùng **9280cbe**. Native file symlink và cross-account giữ giới hạn QA15.

[Triển khai](PHASE_03_IMPLEMENTATION.md) · [Go/No-Go](PHASE_03_GO_NO_GO.md)
