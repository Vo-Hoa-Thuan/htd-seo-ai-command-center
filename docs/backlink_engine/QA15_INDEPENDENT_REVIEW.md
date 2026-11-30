# QA15 — Cổng nghiệm thu độc lập sau Phase 02.3

**QA15: PASS trong phạm vi local đã nghiệm thu · Quyết định độc lập: GO_PHASE_03_LOCAL.** Reviewer riêng xác nhận trên working tree Phase 02.3, trước khi triển khai Phase 03.

| Finding | Kết quả độc lập |
|---|---|
| QA15-01 · Cách ly SQLite | **VERIFIED_FIXED**. Alias tĩnh, hardlink DB và ba sidecar, junction và guard fail-closed đạt. Canary thay cho DB chính giữ nguyên bytes, identity, row và integrity, không có sidecar mới. |
| QA15-02 · Credential URL | **VERIFIED_FIXED** trong targeted suite. CSV/GSC, URL và redirect giả lập, DB mới, UI/export và cache/dữ liệu cũ qua các ca kiểm tra đã ghi. |
| QA15-03 · DNS/SSRF | **VERIFIED_FIXED** offline. Deadline, giới hạn worker, rebinding, IP ghim, redirect và TLS qua mock. Crawl mặc định bị chặn. |
| QA15-04 · Manifest | **NOT_FIXED** trong runner. Manifest do wrapper tạo đủ cho snapshot nghiệm thu. Reviewer đối chiếu 239 hash và SHA-256 tổng. |
| QA15-05 · TOCTOU trên Windows | **VERIFIED_FIXED** cho rename/replace thông thường trên ổ NTFS cục bộ. Scanner dùng handle đọc dữ liệu không chia sẻ xóa qua SQLite open/close. Probe thật qua bootstrap, file đã có, thư mục cha, rollback, tiến trình thoát, WAL/SHM và journal đang xóa. |

## Bằng chứng và giới hạn

- Reviewer chạy modules **69–74**, **121/121 PASS trong 33,73 giây**, JUnit `logs/qa15_phase03_independent_20261128.xml`. Canary độc lập chạy **256 lượt import trên 32 workspace**. Mỗi workspace giữ một claim và một audit. Rollback journal kế thừa DACL riêng và được dọn sau rollback.
- Full regression Phase 02.3 có **1.300 PASS trong 74 JUnit**, **0 FAIL / ERROR / SKIPPED / XFAIL**. 1.287 testcase cũ được giữ đủ. 239 hash khớp manifest **388ddba16d86ebdd512db3bc1974eaa8507299600bbade38e1fed49eb0b9e0b0**.
- **Native file symlink MOCK ONLY**, Windows 1314. **Cross-account NOT VERIFIED**. Quyền ghi cùng SID, truy cập đặc quyền và handle ghi có trước thuộc giới hạn của threat model. NTFS, các ca filesystem, concurrent import và canary nêu trên chạy thật. DNS/HTTP dùng mock.
- **feature/htd-backlink-engine**, index trống, refs cục bộ cùng **9280cbe** lúc gate. Reviewer chỉ đọc metadata DB chính (**6.119.424 byte**, sửa cuối **23/11/2026 17:29:35 UTC+7**).

**LIVE_EXTERNAL_CRAWL: NOT_APPROVED · PRODUCTION_WRITE: NO_GO.**

[Thiết kế và threat model Phase 02.3](PHASE_02_3_TOCTOU_REMEDIATION.md) · [Bằng chứng Phase 02.3](PHASE_02_3_TEST_REPORT.md) · [Quyết định Phase 02](PHASE_02_GO_NO_GO.md)
