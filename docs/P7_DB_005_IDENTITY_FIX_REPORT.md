# P7-DB-005 — Identity race remediation, LOCAL/COPY ONLY

Ngày 13/11/2026, Asia/Bangkok. **PARTIALLY_FIXED** là kết luận tổng thể: F1/F2 đã đóng trong guarantee file identity được giữ, nhưng không chứng minh được cách ly mọi namespace/hardlink alias. **Production NO-GO / BLOCKED**, không cấp approval hoặc tự cutover.

## Root causes và before/after

- F1 cũ: đóng exclusive-created target rồi mở lại SQLite destination theo path, sau write mới đăng ký identity. Target đổi sang hardlink của fake-production thì Backup API overwrite fake file trước gate.
- F2 cũ: stat target trước rồi mới mở SQLite theo path. Clone fake-production byte-identical vượt hash/schema/data checks và nhận 16 DDL khi target bị đổi ở khoảng đó.
- Hai regression test mới đã chạy **trên implementation cũ thật**, cả hai FAIL do fake-production checksum đổi. Source/test trước sửa được giữ byte-exact ở `logs/p7_db_005_before_source/`; evidence `logs/p7_db_005_before_races.xml/.log`.
- Cùng hai regression sau sửa PASS. Thêm native concurrent rename/write denial, junction/reparse, hardlinks, interrupted handle write/quarantine, stale dry-run, operator/window/backup/writer/scheduler/rollback gate tests. Final scoped run: **70/70 PASS**, integration **166/166 PASS**, không skip. Full cuối: **1032/1032 PASS, 58 modules, 710.27 seconds; 0 failures/errors/skips/timeouts; complete final-source run**. Initial interim 9 failures do validator chưa tính memory `temp` DB được giữ riêng; sửa validator chỉ chấp nhận main/temp với filename rỗng và temp_store=MEMORY, không bỏ kiểm file attachment.

## Identity-safe design

`core/sqlite_file_identity.py` dùng Win32 CreateFileW/GetFileInformationByHandle/GetFinalPathNameByHandleW, chỉ local fixed NTFS trên Windows. Pin tất cả ancestors với OPEN_REPARSE_POINT, từ chối reparse/junction; giữ directory handles không FILE_SHARE_DELETE. File nguồn mở read với share READ only, ngăn writer/delete opens tương thích; target CREATE_NEW read/write với share READ only, giữ handle suốt capability lifetime. Kiểm identity volume/file-index, path từ HANDLE, loại hardlink nhiều link, sidecar và đường UNC/device/ADS/traversal. Không dùng realpath/stat một lần để quyết định writer.

Điểm quyết định: **SQLite không nhận filesystem path để mở file trong executor mới**. Source bytes đọc qua SAME pinned HANDLE, checksum chính bytes đó rồi deserialize vào `:memory:`. Online Backup API chỉ giữa hai memory connections. Mọi SQLite connection chỉ main/temp filename rỗng và temp_store=MEMORY; không ATTACH, không journal/WAL/SHM file path IO. Database thực sự SQLite xử lý được xác minh là memory image từ bytes đã bind với pinned source/copy identity. Đây không phải tuyên bố đã lấy native HANDLE bên trong sqlite3; kiến trúc tránh hẳn vấn đề đó.

Migration CREATE-only transaction trong memory: đúng original16 DDL, không init_db/seed/ALTER/business DML. So schema/reference constraints/index/FK, old metadata/data/sequence/triggers/views và integrity trước commit. Recheck grant/expiry. Serialize rồi ghi/flush/readback qua **SAME retained target HANDLE**. Không close/reopen target bằng path. Handle write loop xử lý partial writes, truncate chính xác và kiểm exact bytes/readback. F1/F2 không còn path-based SQLite-open window để chuyển write sang existing other identity.

Supported runtime còn yêu cầu sqlite3 serialize/deserialize, image tối đa 256MiB. Không hỗ trợ OS/FS/API/journal mode hoặc pin acquisition lỗi → fail closed. WAL-format image/sidecar không được bỏ qua để đoán snapshot. Không tự dừng process hay checkpoint production.

## C1 ? Concurrent same-instance HANDLE operations

Reviewer ??c l?p c?n ph?t hi?n C1 trong qu? tr?nh review candidate: m?t read ??ng th?i c? th? ??i shared file pointer gi?a seek v? WriteFile, khi?n owned-copy b? append/corrupt tr??c readback. Regression m?i FAIL tr?n candidate ?? (`logs/p7_db_005_before_c1.xml`) r?i PASS sau s?a (`logs/p7_db_005_after_c1.xml`), ???c ??a v?o test suite c?ng reentrant/concurrent executor v? close-during-write cases.

B?n cu?i d?ng nonblocking operation guard cho to?n b? prepare/plan/apply/close c?a executor v? verify/read/write/close c?a pin. Internal unlocked helpers ch? d?ng b?n trong operation ?ang gi? kh?a; kh?ng ch? lock t?ng Win32 call. Concurrent/reentrant l?i g?i b? BLOCKED tr??c mutation, kh?ng ??i kh?a ho?c t? reenter. Independent native fixture x?c nh?n write g?c nguy?n v?n v? b?n operation c?nh tranh ??u b? ch?n; C1 CLOSED_WITHIN_SCOPE.

L??t full ??u ?? ???c ch? ??ng ng?t ?? s?a defect n?y, l?u l? **INCOMPLETE**, kh?ng g?i l? full PASS v? kh?ng gh?p module v?i l??t sau. Evidence `logs/p7_db_005_initial_full_incomplete/`. B?n cu?i ???c frozen/tested r?i ch?y full m?i ho?n ch?nh. ?i?u n?y ???c ghi r? thay v? n?i ch? c? m?t invocation t? ??u task.

## Data/backup/rollback/idempotency

Backup nguồn lịch sử đã xác minh được đọc dưới pin; không backup production mới. Source checksum và logical snapshot đúng; các copy tests đối chiếu mọi old field, kể cả websites.updated_at/sqlite_sequence. Đủ 16 bảng mới rỗng, required61, integrity ok/FK0. Không UPDATE/DELETE nghiệp vụ.

Exception/interruption/expiry trước physical write rollback memory transaction, target bytes giữ nguyên. Receipt/hash chỉ thành công sau same-handle write/flush/readback và kiểm lại integrity. Repeated apply đúng receipt/file là byte-noop. Unknown process/restart không adopt copy/file/receipt cũ.

**Giới hạn durability:** physical WriteFile lên owned private copy không phải atomic durable replacement. IO failure/crash giữa write có thể làm copy dở/corrupt. Executor revoke/quarantine capability, không replay, không xóa path và không báo success; backup nguồn giữ nguyên. Recovery chỉ restore/create một copy mới từ backup đã xác minh, không tự mở lại partial file hoặc restore production. Không cam kết database production atomic cutover từ cơ chế này.

## Gates và approval

Copy writes đòi explicit decision APPROVED/confirmed, configured authorized operator khớp actor, exact plan/target/identity/version/manifest hash, timezone-aware maintenance window/expiry, checksum + verification time của copy backup trong 1 giờ, stopped-writer/Task Scheduler/rollback-ready attestations. Thiếu field → BLOCKED. Không có hàm phát approval. Các positive grants là **COPY_ONLY test fixtures**, không phải user production approval.

Copy freshness là thời điểm kiểm lại checksum của historical backup để chuẩn bị copy; không biến backup cũ thành fresh maintenance-cohort production backup. Local caller attestations không phải authenticated operational proof.

`production_gate()` luôn BLOCKED/COPY_ONLY_EXECUTOR_NO_PRODUCTION_CAPABILITY, kể cả caller đưa tất cả flags true; đồng thời liệt kê proof nào thiếu. Không có production apply API. Authorized operator/window/fresh maintenance backup/stopped writers/Task Scheduler/authentication thật chưa được nghiệm thu, không tự điền P7-DB-002 approval template hoặc nâng scope.

## Independent review và remaining race risks

Reviewer độc lập `identity_safety_reviewer` đọc final source/Win32 flags/memory boundary và tự chạy native fixture; artifact `logs/p7_db_005_independent_review.json`. Verdict giới hạn **REVIEW_PASS_COPY_IDENTITY_ONLY**, overall **PARTIALLY_FIXED**. Reviewer xác nhận F1/F2 đóng cho “write chỉ vào identity CREATE_NEW đang được giữ handle”; F3 dry-run đã fresh revalidate bytes/schema/data.

Reviewer cũng chứng minh residual: một actor đủ quyền có thể thêm **hardlink alias mới** vào owned identity giữa nlink check và WriteFile; alias thấy bytes mới rồi guard mới phát hiện links tăng. Đây không đổi HANDLE sang existing protected production identity, nhưng không bảo đảm “mọi pathname mang vai trò protected không thể trỏ tới written bytes”. Không che hoặc gọi residual là fixed. Evidence riêng: `logs/p7_db_005_independent_alias_fixture.json`.

Threat boundary: không chống malicious/privileged same-process code đóng/thay handle, hoặc actor có quyền xóa/rebind protected namespaces bên ngoài executor. Cần dedicated private directory/ACL, user/service isolation và kiểm soát vận hành để không có alias-creating actor đồng thời; các điều kiện này chưa được kiểm trên production. Không nâng bounded identity result thành universal namespace isolation. Production gate vẫn permanently BLOCKED trong implementation copy-only.

## Evidence và kết luận

Full regression chạy đúng một lượt final frozen source, finite180s/module/1200s total; không module stitching. JUnit/log/module list/time/checksum ở `logs/p7_db_005_results.json` và `logs/p7_db_005_full.log`. Negative red evidence được giữ riêng, không gọi nó là PASS. Final independent full attestation được lưu riêng sau full.

Files code/test: `core/schema_only_migration.py`, `core/sqlite_file_identity.py`, `tests/test_57_schema_only_executor.py`, `tests/test_58_identity_race_fixes.py`. Không sửa business runtime khác, `.env`, production DB/WAL/approval, website, scheduler/worker/cloud. 5 ai_context + SHA được cập nhật.

**DỪNG sau task.** Không tự sửa alias/global namespace policy hoặc mở production capability như task tiếp theo. Cutover NO-GO đến khi threat model, isolation, operational proofs và approval riêng được review lại.

Nguồn API chính thức: [Windows CreateFileW sharing](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [file identity information](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfileinformationbyhandle), [Python SQLite serialize/deserialize](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.deserialize). Giới hạn trên dựa cả API contract lẫn fixture thực tế, không chỉ đọc tài liệu.
