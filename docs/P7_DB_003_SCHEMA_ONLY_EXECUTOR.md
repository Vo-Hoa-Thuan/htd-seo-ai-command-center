# P7-DB-003 — Implemented private-copy schema executor

Triển khai theo authorization trong P7-DIAG-001, không phải tiếp tục preflight P7-DB-002. Runtime module: `core/schema_only_migration.py`; tests: `tests/test_57_schema_only_executor.py`.

## Diagnosis

Workspace: `C:\Users\Admin\Downloads\htd-seo-ai-command-center`; docs/ai_context tồn tại. Trước lần triển khai này checkpoint còn P7-DB-002 và proposal ghi P7-DB-003 NOT_STARTED. Không có schema-only runtime executor; prototype duy nhất ở `logs/p7_db_002_tests.py::test_schema_only_feasibility_on_historical_backup_copy`. Permission probe tạo/ghi/xóa file tạm riêng trong core và tests PASS. Git status báo not a git repository; không xác minh được uncommitted diff, dùng SHA-256.

Search instructions/task runners không tìm thấy AGENTS.md áp dụng hoặc runner buộc tiếp tục P7-DB-002. Checkpoint/proposal cũ yêu cầu không tự bắt đầu task kế tiếp khi mới có PREFLIGHT ONLY; đó là trạng thái ghi nhớ, không phải blocker kỹ thuật hay chỉ thị cao hơn yêu cầu mới. Nguyên nhân xác minh được của việc chưa có implementation là task vẫn ở trạng thái proposal và chưa có executor source. Không có telemetry đủ để khẳng định cơ chế nội bộ khiến câu trả lời bị lặp. Yêu cầu mới cho phép triển khai copy-only; checkpoint hiện được chuyển sang P7-DB-003 để tránh tiếp tục nhận diện task cũ.

## API và safety boundary

`SchemaOnlyMigrationExecutor(production_path=...)` không import DatabaseManager/init_db/config/worker. `prepare_copy(backup_path, target_path, expected_backup_sha256=...)` yêu cầu backup checksum đúng; cấm đọc production như nguồn để tự tạo backup mới và cấm target production/existing/outside private roots. Tạo file mới exclusive và dùng SQLite Online Backup API; không copy file production thô. Chỉ target mới trong temp hoặc workspace/data/rehearsals. Caller phải dùng thư mục riêng có permissions phù hợp; test dùng pytest tmp.

`plan(copy_id)` chỉ nhận copy mà instance này vừa tạo, kiểm file identity, journal delete, user_version0, integrity/FK và đúng 16 bảng thiếu. Plan bất biến chứa target, copy ID, version, file/schema/data/object hashes, DDL/model/executor hashes. Không lấy schema cookie làm version ứng dụng.

`apply(plan)` mặc định dry_run=True, không tự tạo approval. Apply copy phải nhận envelope do caller cấp với scope COPY_ONLY_SCHEMA_MIGRATION, actor/confirmed, plan hash, exact target và expiration có timezone. Test dùng actor TEST_FIXTURE_ONLY, không phải user/production approval. Không nhận PRODUCTION_DB_CUTOVER để thực hiện ghi. Envelope này là kiểm tra binding cục bộ, không phải hệ thống xác thực danh tính.

Execute trong một BEGIN IMMEDIATE trên copy: kiểm drift sau plan, dùng đúng CREATE TABLE DDL nguồn theo REQUIRED_TABLES, không ALTER/seed/DML/full-init fallback. Authorizer cấm DML trên business tables, DROP/ALTER/ATTACH/trigger creation. So mới với schema reference từ cùng DDL, FK/indices/columns, old row fingerprints (kể cả websites.updated_at và sqlite_sequence), old schema/triggers/views và integrity. Recheck expiry trước commit. Exception hoặc interruption rollback transaction; không resume task/job hoặc external write.

Receipt chỉ nằm trong memory, có plan/target/version/after-file hash và production_authorized=false. Apply lại cùng plan sau thành công chỉ no-op nếu file không đổi; byte checksum giữ nguyên. Unknown copy/process restart từ chối tự nhận file cũ hoặc replay receipt, không coi là resume đã nghiệm thu. Không có API/CLI production apply, không tích hợp START ALL/worker.

## Limits và rollout

Executor này **COPY_ONLY**, không làm P7 production cutover trở thành được phép. Production DB/.env/worker/approval template P7-DB-002 không đổi; executor_sha256 của template production không được tự điền vì đây chưa phải live executor. Cần review/authorization riêng nếu muốn triển khai production capability sau này. Không dùng test harness để chạy production.

Không sửa app startup: UI vẫn gọi full init_db, có thể refresh website timestamp/sequence. Copy executor không gọi init_db. Nếu muốn smoke/restart production strict no-op thì cần task startup policy riêng hoặc explicit metadata approval, theo runbook P7. Chưa xác minh live processes/writers/operator; các blocker P6/P7 vẫn còn.

Bằng chứng: `logs/p7_db_003_results.json`, unit/integration JUnit và diagnostic snapshot `logs/p7_diag_001_before.json`. Chỉ module/test mới được thêm; native transport/QA/approval/runtime/source cũ giữ hash. Không tự bắt đầu task tiếp theo.
