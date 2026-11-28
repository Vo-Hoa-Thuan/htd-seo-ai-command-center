# P7-DB-004 — Independent safety review of unchanged copy executor

Ngày 13/11/2026, Asia/Bangkok. **REVIEW_FAILED — CUTOVER NO-GO.** Đây là lượt đọc/phân tích mới và adversarial test mới; không sử dụng reviewer LLM bên ngoài hoặc giả định có người/model thứ hai. Source executor/test57 được giữ nguyên đúng revision P7-DB-003 trong toàn bộ lượt full regression.

**Full regression:** 994/994 PASS, 57 modules, 658.68 seconds, 0 failures/errors/skips/timeouts; one complete run. Security verdict remains REVIEW_FAILED..

## Findings

| ID | Mức độ | Vị trí | Kết quả review |
|---|---|---|---|
| F1 | HIGH | core/schema_only_migration.py:81–88 | prepare_copy đóng file exclusive trước khi SQLite mở lại target theo path. Một interleaving thay target bằng hardlink tới file khác có thể khiến Backup API ghi file khác trước khi identity được đăng ký. Guard nlink/identity sau đó từ chối plan, nhưng write đã xảy ra. |
| F2 | HIGH | core/schema_only_migration.py:121–132 | apply kiểm identity rồi mới sqlite3.connect theo path. Target bị đổi giữa hai bước sang alias của clone có cùng bytes/schema/data có thể vượt mọi plan hash check và nhận DDL. Constructor đã biết fake production path vẫn không ngăn alias race. |
| F3 | LOW | core/schema_only_migration.py:125 | dry_run trả plan đã lưu mà không kiểm lại file/schema/data hiện tại. Drift bị chặn ở apply, nhưng dry-run không phải fresh validation; label/cách dùng có thể gây hiểu nhầm. |
| L1 | PRODUCTION CAPABILITY GAP | _approval và MigrationPlan | Copy gate không triển khai authenticated/authorized operator, maintenance window, fresh-backup age/cohort, active-writer hoặc Task Scheduler proof. Nó kiểm scope/confirmed/actor/plan/path/expiry. Đây là limitation của copy-only contract, không được nâng thành production acceptance. Thêm decision=PENDING và các field UNKNOWN không thay đổi copy grant đã confirmed. |

### Reproduction scope và tác động

Hai race được tái hiện bằng thay file ở biên giữa stat/check và OS SQLite open. Test dùng monkeypatch để điều khiển đúng lịch interleaving và hardlink trong **pytest temp**, với file sentinel/clone gắn vai trò FAKE_production. Không thay implementation để làm guard yếu hơn; chỉ mô phỏng tác nhân filesystem thay target trong khoảng đã tồn tại. Không dùng đường dẫn DB production thật làm target của exploit và không cấp approval production.

- F1: sentinel private bị thay nội dung bởi SQLite Backup; plan sau đó bị chặn nhưng không hoàn tác overwrite đã xảy ra.
- F2: fake clone byte-identical với owned copy nhận đủ 16 bảng dù đường dẫn fake clone thuộc protected set. Receipt vẫn trả APPLIED_PRIVATE_COPY. Đây là sai lệch giữa path role và file thực sự được ghi.
- Điều kiện khai thác: có tác nhân đủ quyền sửa/link target trong private directory đúng thời điểm. Không khẳng định người ngoài không có quyền filesystem có thể khai thác, hoặc đây là sandbox chống malicious Python cùng process. Tuy nhiên guard trước-open không chứng minh invariant copy-only dưới file replacement/concurrent operation.

Evidence: `logs/p7_db_004_finding_prepare_race.json`, `logs/p7_db_004_finding_apply_race.json`, harness `logs/p7_db_004_review_tests.py`. Những test reproduction PASS nghĩa là **lỗ hổng đã tái hiện**, không phải security PASS. Không có dữ liệu/production thật bị sửa.

## Safety checklist

| Hạng mục | Kết quả |
|---|---|
| Default dry-run | PASS default writes=False; F3 stale-preview limitation |
| Explicit target / known production paths | PASS đường bình thường: deny trước SQLite connect; FAIL với identity race F1/F2 |
| Approval PENDING / expired / hash / wrong path | Existing copy envelope thiếu confirmed hoặc sai scope/hash/path/expiry bị chặn; production PENDING template giữ nguyên. decision/status không thuộc copy contract nên không được coi đã validate production approval. |
| Maintenance window / authorized operator | NOT_IMPLEMENTED trong copy gate, không giả PASS từ actor string |
| Fresh backup | PASS checksum of supplied historical backup; NOT_IMPLEMENTED freshness/maintenance cohort proof |
| Active writers / Task Scheduler | NOT_VERIFIED / NOT_IMPLEMENTED, không gọi hệ thống để ép dừng |
| Transaction rollback | PASS interruption steps1/5/16, expiry trước commit; bảo vệ transaction copy, không giải quyết F1 backup overwrite xảy ra trước gate |
| Schema/data/DDL/source drift | PASS apply rechecks; F3 dry-run chưa recheck |
| Idempotency / receipt | PASS same-process replay đúng version và unchanged file; restart fail closed, không adopt existing files |
| Failure recovery | PASS rollback và deny replay unknown copies; không có durable receipt/recovery executor production |
| Executor tự cấp quyền | Không có hàm phát approval hoặc production apply. Caller copy envelope không phải authenticated authorization service; không dùng cho production. |

## Production approval matrix

Harness đã chạy tám trường hợp: PENDING, EXPIRED, WRONG_DB_PATH, WRONG_MIGRATION_HASH, NO_FRESH_BACKUP, WRITERS_UNKNOWN, TASK_SCHEDULER_UNKNOWN, NO_MAINTENANCE_WINDOW. Với **exact protected production target**, mọi trường hợp đều bị từ chối trước connect (connect được mock để tuyệt đối không mở DB thật).

Đó là bằng chứng **unconditional known-path denial**, không phải bằng chứng executor hiểu từng prerequisite. F1/F2 chỉ ra không thể chứng minh tuyệt đối “không có đường ghi production ngoài ý muốn” khi path-to-file identity có thể đổi. Vì vậy tất cả production migration/cutover vẫn NO-GO kể cả full regression PASS; không tự điền executor hash vào approval template P7-DB-002.

## Data integrity trên copy bình thường

Direct comparison của tất cả old tables, bao gồm metadata/website timestamps/sqlite_sequence, PASS. Thêm đúng 16 bảng, đủ 61 required tables; bảng mới rỗng; indices/FK/columns khớp reference; integrity ok, foreign_key_check không lỗi. Lần apply thứ hai cùng plan/receipt không đổi bytes. Native unit test57 được chạy lại trong full regression, và review fixture độc lập đối chiếu old fingerprints. Không dùng kết quả này để bỏ qua file-identity findings.

## Test evidence và giới hạn

- Full suite mới chạy đúng một lượt, finite 120s/module và 1080s tổng, không module stitching. Log/JUnit/checksum: `logs/p7_db_004_results.json`, `logs/p7_db_004_full.log`.
- 13 fresh review fixtures hoàn tất: tám known-path denial conditions, copy integrity/idempotency, hai race reproductions, stale dry-run và copy-vs-production gate scope. Test purpose/observed result được tách khỏi verdict.
- Không sửa `.env`, DB/WAL production, executor source, website, worker/scheduler hoặc production approval. Không tạo backup production mới; source đọc từ historical verified backup để tạo private copies.

## Kết luận và next task

**REVIEW_FAILED**, không chỉ thiếu cấu hình. Cần task sửa identity/OS-open race và negative tests kỳ vọng chặn trước bất kỳ write nào; [đề xuất fix](P7_DB_005_IDENTITY_FIX_PROPOSAL.md) chưa được bắt đầu. Không sửa source trong lượt review nhằm giữ chính xác revision được full-test và reproduction.

Remaining blockers: F1/F2; F3 preview clarity; production window/operator/fresh backup/writer/scheduler/authenticated gate chưa có; app startup seed effects và P6/P7 operational blockers vẫn còn. Cutover NOT_AUTHORIZED / NOT_STARTED. Không auto-run task tiếp theo.
