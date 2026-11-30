# Phase 04 — Kiểm thử và QA

Targeted nghiệm thu **158/158 PASS trong 54,19 giây**, gồm 139 ca Backlink cũ và 19 ca mới. Các assertion cũ giữ nguyên. Ruff trên module Phase 04 và `pip check` đạt. JUnit `logs/phase04_targeted_acceptance_20261129.xml`.

Full regression nghiệm thu **1.337/1.337 PASS trên 76 module**, **0 FAIL / ERROR / SKIPPED / XFAIL**, exit 0 sau **759,43 giây**. Đối chiếu JUnit giữ đủ **1.318 ca cũ**. Cả **251 hash** khớp trước/sau và với working tree. Manifest `logs/regression_phase04_acceptance_20261129/evidence_manifest.json`, SHA-256 tổng **6fddd102bf74f0bbdc588837de8de558bcfff8a5f0bfa802f4f5daf0a46026cf**.

```powershell
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 240 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/phase04_targeted_acceptance_20261129.xml tests/test_69_backlink_http.py tests/test_70_backlink_discovery.py tests/test_71_backlink_persistence.py tests/test_72_backlink_security_hardening.py tests/test_73_backlink_dns_deadline.py tests/test_74_backlink_toctou.py tests/test_75_backlink_intelligence_monitoring.py tests/test_76_backlink_editorial_publishing.py
.\.venv\Scripts\python.exe scripts/run_tests.py --output-dir logs/regression_phase04_acceptance_20261129
```

| Gate | Bằng chứng targeted |
|---|---|
| QA01–QA04 | Dùng lại Content QA, hash approval và connector Ollama cục bộ. Fixture tiếng Việt cho 5 nền tảng. AI tắt mặc định, mock kiểm tra token cap, cache và thất bại có cooldown. |
| QA05–QA06 | Exact/near duplicate, stuffing, spam, trải nghiệm/thông số thiếu chứng cứ, QA-gated export, escape HTML, fact từ nguồn local VERIFIED. |
| QA07 | Hộp thư công khai theo vai trò, immutability thư gắn partner, duyệt/export ràng buộc email, từ chối sau decline/opt-out, tracking receipt thủ công. Recovery từ chối khi thiếu bằng chứng LOST. |
| QA08–QA09 | Blogger thiếu cấu hình bị chặn, mô phỏng token refresh và BLOB Fernet. WordPress allowlist, draft request shape, preview, htd.net.vn read-only. |
| QA10–QA12 | Role, hash/revision, account, expiry, revocation, edit, emergency stop và tách quyền DRAFT/PUBLISH. Idempotency qua reapproval và A→B→A. Kết quả mơ hồ giữ NEEDS_RECONCILIATION và chỉ tra receipt. |
| QA13–QA14 | Bảng Phase 04 chỉ tạo trong store cô lập, dữ liệu Phase 03 giữ lại. Rerun SSRF/DNS/credential/TOCTOU và Streamlit E2E duyệt → queue → receipt MOCK. |
| QA15 | **PASS** độc lập cho workstation tin cậy, loopback, local/fixture/mock. Reviewer chạy lại **19/19 trong 14,06 giây** và kiểm tra hash/revision, role, opt-out, idempotency, đối soát và bảo vệ production. Native file symlink và cross-account giữ giới hạn Phase 03. |

Lượt đầu phát hiện lỗi placeholder SQL và tham số UI. Hai lỗi đã được sửa trước lượt nghiệm thu. Kiểm thử không gửi email, không dùng account thật, không crawl và không gọi trả phí.

Metadata DB chính vẫn **6.119.424 byte** với lần sửa cuối **23/11/2026 17:29:35 UTC+7**. Index trống trên `feature/htd-backlink-engine`. HEAD, main và origin/main cục bộ vẫn ở **9280cbe**. `git diff --check` đạt.

[Triển khai](PHASE_04_IMPLEMENTATION.md) · [Go/No-Go](PHASE_04_GO_NO_GO.md)
