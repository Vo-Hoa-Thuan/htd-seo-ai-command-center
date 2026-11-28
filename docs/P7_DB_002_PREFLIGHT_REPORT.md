# P7-DB-002 — Controlled Production Cutover Preflight

Ngày 13/11/2026 (Asia/Bangkok). **BLOCKED cho cutover; hồ sơ preflight hoàn tất.** Không migration, stop process, backup production mới, rollback, env change, deploy hoặc LIVE. Runtime source giữ nguyên.

## Verification

- DB thực tế: `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\htd_seo.db`. Source mở SQLite URI mode=ro + query_only. user_version=0, schema cookie=53, journal mode=delete, locking mode=normal. user_version=0 không phải app phase; chưa có numbered migration ledger.
- Required tables=61; thiếu đúng 16, không drift so với P7-DB-001. Dependency/constraint map đã có trong audit P7 và vẫn khớp source/hash. Danh sách bên dưới.
- DB/data/backups ACL đọc được; không thay ACL hoặc write-probe. Effective write permissions của authorized operator chưa xác minh vì operator chưa chỉ định.
- Disk free **47,009,812,480 bytes**, dự phòng yêu cầu **393,641,984 bytes**, PASS tại snapshot. Tính lại khi maintenance trên đúng volume, không cấp phát file để thử.
- CIM/command-line process query: NOT_VERIFIED; Task Scheduler: NOT_VERIFIED. Get-Process basic snapshot PASS, 3 processes liên quan theo tên, nhưng không thể gán DB handles/role. Không in command lines hoặc credential. Active writer/reader inventory/quiescence **NOT_VERIFIED**, không đồng nghĩa không có writers. Không start/stop/disable service/task.
- DB/env/WAL hashes sau preflight không đổi; source/checkpoint và 5 memory files P7-DB-001 được xác minh. Không có backup production mới hoặc proposed backup folder được tạo.

## 16 bảng thiếu

- `growth_baselines`
- `growth_experiments`
- `growth_comparisons`
- `distribution_channels`
- `distribution_campaigns`
- `distribution_items`
- `distribution_receipts`
- `distribution_attribution_snapshots`
- `ai_search_observations`
- `ai_search_proposals`
- `keyword_intelligence_runs`
- `keyword_editorial_roadmaps`
- `category_snapshots`
- `category_proposals`
- `category_approvals`
- `category_deployments`

## Side effects và hướng migration

`init_db` hiện không schema-only: ngoài CREATE/ALTER, nó UPSERT website, cập nhật `updated_at`, sitemap/wp base từ settings và seed integration settings; conflict seed có thể tăng sqlite_sequence. Không có DELETE trực tiếp trong init_db. Production hiện có **0 trigger**; cần kiểm lại ngay trước cutover, không giả định snapshot vĩnh viễn.

Ưu tiên schema-only từ đúng DDL_STATEMENTS cho missing set đã hash. Prototype trên bản sao **backup P7 đã có**, trong temp test, PASS đủ 61 bảng, giữ nguyên mọi old table/field/timestamp/sequence/index/FK/trigger, lần hai không đổi bytes. Đây là feasibility test, **không phải production executor đã được phát triển/phê duyệt**. Spec hash: `e13b9f0350537075031b5c1cd38ce2e709729385d4d37506738b5b18f1d3a171`; đây không phải hash executable.

[Task schema-only đề xuất](P7_DB_003_SCHEMA_ONLY_TASK_PROPOSAL.md) là NOT_STARTED. Nếu chọn full init route phải tạo request riêng chấp nhận seed effects, không tự fallback. Dù migration schema-only, app startup vẫn gọi init_db: cần duyệt startup metadata effects hoặc task fix/test riêng trước smoke/restart.

## Backup / rollback readiness

Backup P7-DB-001 vẫn checksum PASS, integrity/restore rehearsal được hash xác minh từ checkpoint; không tạo backup mới trong P7-DB-002. Backup destination dự kiến: `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\backups\p7_db_002_approved_cutover_62f74c69b078\production_pre_cutover.db`, chưa tồn tại. Retention đề xuất 30 ngày + qua observation window, không tự xóa. Fresh backup chỉ sau approval và dừng writers: Online Backup API, integrity/FK, count/schema/value hashes, checksum/size/reopen và restore vào file riêng.

Rollback chỉ khi writers dừng, có backup verified và biết writes mới sau backup. Có hoặc UNKNOWN writes mới → không restore cũ mù; giữ hiện trạng và xin phương án reconcile được duyệt. Không DROP bảng/reset sequence/xóa WAL. Phải chọn source tương thích trước restart vì UI mới có thể tự migrate lại DB đã rollback.

## Tests và runbook

**24/24 tests PASS**, 0 fail/error/skip/timeout: preflight validation, ordered missing detection, AST seed side-effect detection, schema-only/idempotency on historical private copy, readonly write-denial on private DB, rollback backup readiness, approval scope/path/operator/permission/hash/window/expiry mismatch và actual pending-template rejection. Không test write-denial trên production bằng cách thử ghi. Full regression P6 962 PASS và P7 423 targeted giữ lịch sử; không chạy lại vì không sửa application contract.

[Runbook 11 bước với PASS/FAIL](P7_DB_002_CUTOVER_RUNBOOK.md) bao gồm maintenance → stop writers → quiescence → fresh backup → migration → schema/data verification → smoke → controlled restart → monitoring → decision.

## Blockers / approval request

1. Active readers/writers/process identities/Task Scheduler chưa xác minh đủ; cần operator có quyền kiểm handle/process và xác nhận freeze trong maintenance.
2. Authorized operator và quyền write hiệu lực chưa biết; không có write-probe trong preflight.
3. Executor schema-only chưa implement/test/hash; chỉ có prototype/spec. P7-DB-003 cần authorization riêng, chưa bắt đầu.
4. Maintenance window, operator, expiration còn null. Chưa có consent stop/backup/migration/smoke/restart/rollback. Request PENDING; không dùng prompt preflight làm approval.
5. Seed effects khi app startup vẫn cần quyết định riêng; LIVE/API/external-write readiness P6 chưa được giải quyết bởi schema work.

[Approval request template](P7_DB_002_APPROVAL_REQUEST.json) có exact DB/backup destination, spec/source hashes, proposed downtime 900 seconds (estimate cần user/operator xác nhận), rollback plan/hash, scope binding và các quyền chưa cấp. Sau khi điền fields/route cần tính hash mới và review trước approval; không duyệt template còn trống. Local validator chỉ kiểm cấu trúc/hash/expiry trong test, không xác thực người duyệt hoặc nối runtime/executor.

**DỪNG sau preflight. Cutover NOT_AUTHORIZED / NOT_STARTED.**
