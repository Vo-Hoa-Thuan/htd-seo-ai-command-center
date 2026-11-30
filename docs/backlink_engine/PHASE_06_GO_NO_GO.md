# Phase 06 — Quyết định phát hành V1.0

| Gate | Quyết định | Căn cứ |
|---|---|---|
| LOCAL_RELEASE | **GO** | Full 1.387/1.387 trên 79 module, targeted 246/246, QA độc lập 162/162, khớp 263 hash. Giữ đủ 1.356 ca Phase 06. |
| CONTROLLED_LIVE_READ_ONLY | **READY_FOR_APPROVAL** | QA độc lập xác minh allowlist chính xác, hạn mức, giới hạn response, chốt gửi và dừng. Phạm vi trình duyệt gồm đúng hai URL HTD, chạy tuần tự. Cần duyệt hash, hạn, scope và lần chạy. |
| LIVE_EXTERNAL_CRAWL | **NOT_APPROVED** | Giữ `ALLOW_EXTERNAL_CRAWL=false`. |
| LIVE_PUBLISHING | **NOT_APPROVED** | Blogger, WordPress và luồng xuất bản chỉ đạt MOCK. OAuth thật và quyền tài khoản chưa được kiểm chứng. |
| PRODUCTION_WRITE | **NO_GO** | Backlink lưu trong SQLite riêng. Không duyệt migration, deploy, CMS thật hoặc ghi production. |

Nghiệm thu local giới hạn workstation tin cậy, NTFS và các chế độ LOCAL, FIXTURE, IMPORTED được phép, MOCK. Phục hồi SQLite và E2E scheduler/approval đã qua canary. Native file symlink, tài khoản Windows riêng, OAuth LIVE, inference Ollama thật và binary rollback cũ vẫn chưa xác minh. Rà soát sự việc không thấy dấu vết lộ credential thật trong bằng chứng còn giữ.

Git index trống trên `feature/htd-backlink-engine`. HEAD, main và origin/main cục bộ cùng `9280cbe`. Metadata SQLite production vẫn **6.119.424 byte**, sửa lần cuối **23/11/2026 17:29:35 UTC+7**. Không có WAL, SHM hoặc journal của DB chính tại lần kiểm tra. Thay đổi đang ở working tree.

Giữ `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `ALLOW_AUTO_OUTREACH=false`, `ALLOW_PAID_API=false`, `ALLOW_EXTERNAL_CRAWL=false`. Git, pilot LIVE, đăng ký scheduler Windows và truy cập thật cần phê duyệt riêng.

[Nghiệm thu 18 module](PHASE_06_FINAL_ACCEPTANCE.md) · [Readiness và QA](LIVE_ACTIVATION_READINESS.md) · [Phạm vi xin duyệt](LIVE_PILOT_APPROVAL_REQUEST.md) · [Runbook](LIVE_PILOT_RUNBOOK.md) · [Manifest](RELEASE_MANIFEST.md)
