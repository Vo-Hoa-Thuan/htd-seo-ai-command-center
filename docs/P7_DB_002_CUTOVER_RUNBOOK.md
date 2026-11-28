# P7-DB-002 — Controlled cutover preflight runbook

**PREFLIGHT ONLY. Production execution BLOCKED.** Không dừng process, tạo backup production mới, migrate, rollback, sửa env hoặc deploy trong task này. Approval request ở `P7_DB_002_APPROVAL_REQUEST.json` là PENDING, không phải quyền đã cấp.

## Hiện trạng và quyết định migration

DB: `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\htd_seo.db`; user_version=0, không có migration ledger đánh số. Journal mode `delete`, locking mode `normal`, query_only=1 trên connection preflight. 16 bảng thiếu không đổi so với P7-DB-001. Chi tiết hash/schema/dependencies: `logs/p7_db_002_inventory.json`, audit P7-DB-001.

Production có 0 trigger lúc quan sát, nên hiện không có trigger bổ sung gây side effect cho seed. Không suy điều đó còn đúng ở cutover: phải đối chiếu schema/trigger hashes mới. `init_db` thực hiện CREATE TABLE/ALTER cột tương thích, rồi INSERT/UPSERT website và integration seeds. Website `updated_at`, sitemap_url và wp_base_url có thể UPDATE theo settings; integration seed có thể tăng sqlite_sequence dù ON CONFLICT không thêm row. Không có DELETE trực tiếp trong init_db, nhưng đây không phải schema-only hoặc byte no-op. Nếu thiếu record integration/website, full init có thể thêm seed, không chỉ schema.

**Khuyến nghị:** migration chỉ tạo 16 bảng thiếu bằng DDL hiện có trong `core.models`, giữ constraints/indexes/FK, trong một transaction và bỏ toàn bộ seed/ALTER không cần thiết. Prototype chỉ nằm trong test private-copy, không có production executor. Tạo task riêng `P7-DB-003` theo spec bên dưới nếu người dùng muốn hướng này; P7-DB-002 không sửa migration runtime và không bắt đầu task đó. Không dùng test prototype làm lệnh cutover.

Phương án full init_db đã rehearsal ở P7-DB-001 vẫn cần approval riêng cho seed changes; không tự fallback từ schema-only sang full init nếu executor chưa có. Approval template hiện chọn schema-only và executor hash để trống, nên bắt buộc bị từ chối cho tới khi task implement/test và request mới hoàn chỉnh.

## Process, permission và disk

Win32_Process/CIM command-line query và Get-ScheduledTask không truy vấn được trong môi trường này. Get-Process cơ bản có snapshot PID/name nhưng không chứng minh process nào giữ DB. SQLite PRAGMA không liệt kê reader/writer PIDs. Vì vậy **active writers/readers, worker/scheduler identity và effective write permissions của operator là NOT_VERIFIED**. Không dùng PID/name list, lock mode hay data_version để kết luận DB rảnh; không dùng BEGIN IMMEDIATE/write probe trên production.

ACL DB/data/backups đã đọc được hoặc ghi rõ UNKNOWN trong host evidence; không sửa ACL, không tạo file kiểm quyền trong preflight. Operator thực tế phải được xác định và kiểm quyền hiệu lực trong maintenance có phép. Windows Task Scheduler/service có thể tái khởi động worker dù process đã đóng, cần kiểm tra với operator có quyền; không tự disable task/service.

Disk đủ tại snapshot theo ngưỡng dự phòng `8*(DB+WAL)+256MiB`, bao gồm backup/rollback/archive/temp headroom. Đây là ước lượng cho migration additive nhỏ; phải đo lại vào maintenance và trên đúng volume. Backup folder tương lai là đường dẫn duy nhất trong approval request, **chưa được tạo**. Backup P7-DB-001 checksum còn khớp và restore rehearsal PASS, nhưng không phải fresh cutover backup.

## Các bước sau khi được phê duyệt riêng

| Bước | Operator action / scope | PASS | FAIL / stop |
|---|---|---|---|
| 1. Maintenance window | Xác nhận approval riêng đang có hiệu lực, exact DB/backup paths, operator, executor/spec/runbook hashes và downtime | Tất cả trường khớp, trong window, chưa hết expiry | PENDING, thiếu operator/window/hash, scope mismatch hoặc hết hạn → không bắt đầu |
| 2. Dừng writers | Sau approval: drain Safe Stop, dừng Streamlit, worker, scheduler, CLI/import/backup writers và cơ chế tự restart đã nằm trong scope | Mỗi process/service/task đã được operator xác minh dừng; giữ jobs/approvals/history | Chưa đủ quyền, unknown side effect, task còn tự restart → giữ maintenance, không kill mù |
| 3. Xác minh quiescence | Operator dùng công cụ handle/process/service được quyền, kiểm mọi DB/sidecar user và các máy truy cập khác | Có danh sách writers/readers và xác nhận không còn kết nối ghi; DB changes đứng yên trong interval được duyệt | Không quan sát được hoặc DB còn đổi → NO-GO; expired lease không đủ proof |
| 4. Fresh backup | Chỉ sau approval: tạo folder ACL riêng, Online Backup API qua source mode=ro/read transaction, không overwrite | integrity ok/FK0; schema/count/row-hash khớp; SHA/size/reopen/restore-copy PASS | Lock/IO/quota/disk/ACL/consistency lỗi → dừng, không raw-copy hoặc xóa WAL |
| 5. Migration | Chỉ executor đã implement/test/hash và đúng route được duyệt; recheck schema, missing set và dependencies trong transaction | Tạo đúng 16 bảng còn thiếu, hoặc không-op khi đã hoàn tất cùng migration; commit khi validate đạt | Khác schema/missing set, trigger mới, exception → rollback transaction; không chuyển full init tự động |
| 6. Schema verification | So PRAGMA table_xinfo/index/FK và DDL fingerprint với reference | Đủ 61 required tables, constraints/index đúng, old schema/trigger/view không đổi ngoài scope | Thiếu constraint hoặc thay đổi ngoài scope → không restart |
| 7. Data integrity | integrity_check, FK check, counts và hashes mọi old table, seed metadata theo route | Với schema-only: mọi old field kể cả website timestamp/sqlite_sequence giữ nguyên | Data UPDATE/DELETE/seed drift ngoài scope hoặc integrity/FK lỗi → giữ writers down và đánh giá rollback |
| 8. App smoke | Được phê duyệt rõ startup/UI, vẫn chặn worker; ghi nhận UI gọi init_db có seed side effects riêng | Dashboard/Automation/Growth không exception, không network/job/start ngoài scope; chỉ metadata startup đã duyệt thay đổi | Auto-resume/jobs/writes hoặc seed changes chưa duyệt → dừng smoke/restart |
| 9. Controlled restart | Quyền restart UI/worker tách biệt; giữ worker down nếu chưa có operational approval | Đúng service/operator, heartbeat/lease có proof; không replay unknown external write | DB RUNNING mà không heartbeat, approval/quota chưa rõ hoặc job ngoài scope → không start/resume |
| 10. Monitoring | Theo dõi lỗi/locks/FK/schema/counts/heartbeat/duplicate jobs và receipt trong observation window được duyệt | Evidence log/checksum hợp lệ, không write mất kiểm soát | Drift/lỗi mới/unknown receipt → safe stop theo quyền, không retry mù |
| 11. Go/No-Go | Operator và user đánh giá evidence mới | GO chỉ cho scope vận hành được duyệt; ghi người quyết định/timestamp | Migration GO không thành LIVE/WP/social/cloud approval; missing evidence vẫn NO-GO |

**Quan trọng:** schema-only migration không tự loại seed ở startup. App `init_db` vẫn có thể cập nhật metadata khi smoke/restart. Phải chọn: duyệt rõ metadata startup effects, hoặc task riêng làm startup strict no-op rồi test/hash lại. Template hiện chưa cấp cả hai quyền.

## Backup retention và restore

Đề xuất retention để user duyệt: giữ P7 rehearsal backup, pre-cutover backup và post-verification checkpoint tối thiểu 30 ngày và qua hết observation window; không tự xóa khi hết thời gian. Chỉ operator/SYSTEM/Administrators truy cập; không đưa DB/env/secrets vào ZIP hoặc public storage. Nếu cần off-host encryption thì có approval phương án riêng, không tự upload.

Restore verification dùng Online Backup API vào file riêng, integrity/FK, schema/count/old-value fingerprints và byte checksum khi áp dụng. Schema cookie có thể khác sau SQLite Backup API; không dùng cookie làm app migration version. Không reset sqlite_sequence hoặc DROP bảng để giả rollback.

## Rollback decision

Rollback khi integrity/FK fail, schema/constraints sai, data ngoài scope thay đổi, migration exception không được transaction rollback sạch, hoặc startup drift không được duyệt. Luôn giữ writers/service restarts dừng và bảo toàn evidence.

Trước restore: xác minh có writes hoặc external side effects mới sau backup không. Nếu **có hoặc UNKNOWN**, không phục hồi backup cũ mù: cần backup nhất quán hiện trạng sau approval và kế hoạch reconcile dữ liệu được duyệt. Khi không có writes nghiệp vụ mới, restore vào file mới và xác minh; operator được quyền mới được swap đúng DB path sau khi mọi handle đóng. Giữ file migrated và journal/WAL cohort nhất quán, không xóa sidecars để ép mở.

Chỉ restart khi restored schema tương thích source đã chọn và approval restart rõ. Bản rollback trước migration thiếu 16 bảng: mở UI source mới có thể migrate lại. Không tự mở app để “kiểm tra rollback”; dùng harness phù hợp/phiên bản source đã duyệt, giữ worker down đến quyết định riêng.

## Approval request

Xem `P7_DB_002_APPROVAL_REQUEST.json`. Operator, window và expiry chưa được người dùng chọn nên giữ null; executor chưa tồn tại nên hash null. Request PENDING, confirmed=false. Sau khi hoàn thiện phải tính lại scope hash và duyệt chính request đó. Preflight consent không dùng cho migration, stop/restart, backup hoặc rollback. Validator trong logs chỉ kiểm binding/expiry cho bài test, không xác thực danh tính và không nối vào runtime.
