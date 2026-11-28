# FINAL TASK 1/2 — Offline Migration & Production Readiness

**Kết luận cuối: NO-GO trên môi trường hiện tại. HIGH N1 vẫn OPEN.**
Diễn tập schema-only trên fixture đã đạt. Không tiếp tục sửa executor, không tạo phase
mới và không triển khai production. Phần còn thiếu là bằng chứng cách ly quyền và
nghiệm thu deployment/rollback dưới sự điều khiển của operator được phê duyệt.

## Kết quả có bằng chứng

| Trường | Kết luận |
|---|---|
| OFFLINE_MIGRATION_STATUS | PASS_FIXTURE_ONLY: đủ 16 bảng; backup, integrity/FK, dữ liệu/metadata/sqlite_sequence, idempotency, restore/rollback bản sao đạt |
| HIGH_N1_STATUS | HIGH / OPEN: tiến trình khác cùng SID tạo alias và đọc 516096 byte đã migrate, dù thư mục/file có DACL riêng |
| TEST_RESULTS | 10 test final mới PASS; 76 test liên quan PASS. Không FAIL/ERROR/SKIPPED/TIMEOUT. Xem JUnit/log/checksum trong results JSON |
| PRODUCTION_READINESS | BLOCKED: chưa chứng minh cách ly service principal, quiescence, deployment và rollback thật |
| GO_NO_GO | NO-GO; copy/test approval không phải production approval |

Existing runtime, hai module executor/identity, `.env`, production DB/WAL và approval
không đổi. Full regression không chạy lại vì runtime không đổi. Full 1059 PASS của
P7-DB-006 là lịch sử; không gọi catalog mở rộng là một lượt full PASS mới.

## Phương án C đã diễn tập

1. Tạo **mới** vùng fixture trong Windows TEMP; CreateDirectoryW nhận security
   descriptor ngay lúc tạo, trước khi tạo SQLite. Thư mục staging dùng DACL protected
   chỉ cấp current operator SID và SYSTEM, ACE thừa kế cho file con. Public control
   riêng chỉ chứa dữ liệu tổng hợp và cho phép anonymous/restricted-code SID.
2. Đọc lại owner và DACL của chính thư mục/file đang kiểm tra. Không sửa ACL của
   workspace, production, thư mục cha có sẵn hoặc tài khoản Windows.
3. Tạo synthetic SQLite baseline; dùng SQLite Online Backup API để tạo backup và
   candidate mới. Không dùng full init_db hoặc file-copy production.
4. Dùng DDL hiện có trong core/models.py, một SQLite native EXCLUSIVE transaction,
   journal DELETE + synchronous FULL trên fixture, bổ sung đúng 16 bảng.
5. Kiểm tra schema/constraints, integrity, FK, toàn bộ fingerprints dữ liệu cũ, website
   metadata, sqlite_sequence, user_version và application_id. Bảng mới trống.
6. Migration lần hai ALREADY_MIGRATED, checksum candidate không đổi. Restore backup
   vào một đường dẫn fixture mới khớp checksum backup và baseline logical snapshot.
   Đây là rollback rehearsal, không phải restore đè production.

Manifest chỉ tham chiếu DDL gốc và SHA-256 trong
`FINAL_TASK1_OFFLINE_SCHEMA_MANIFEST.json`; không tạo executor/CLI production mới.
Hai file mới trong tests/ là test support và test cases, không tích hợp runtime/UI.

## SID/ACL — kiểm tra hiệu lực thực tế

- DACL/owner/inheritance: xác minh bằng Windows security APIs, bao gồm chính file
  staging bị tấn công, trước khi chạy child process. Đây là cấu hình có thật.
- Anonymous child: ImpersonateAnonymousToken thành công; token truy vấn được có
  TokenUser anonymous, TokenType 2, impersonation level 2. Sau probe đã RevertToSelf,
  process SID khôi phục, thread không còn token (1008).
- Các phép read/write/delete-access/create/hardlink vào staging bị Access Denied.
  Tuy nhiên public CREATE/read/hardlink controls cũng bị Access Denied. Vì vậy hiệu
  lực cách ly khác principal là **INCONCLUSIVE**, không phải security PASS. Nguyên nhân
  chặn public control chưa xác minh; không tự suy là DACL staging hoạt động đúng.
- Một restricted-token pilot trả WinError 87. Pilot lưu NOT_VERIFIED; nhánh thử đó
  đã bỏ khỏi helper, không tiếp tục vòng workaround hoặc thay chính sách host.
- **Đối chứng quyết định:** child process độc lập cùng SID tạo hardlink ra public
  fixture rồi đọc nội dung candidate thật. Native file identity không đổi, link count
  tăng 2; bytes/hash trùng candidate và có schema mới. Source vẫn nguyên vẹn.

Kết quả này chứng minh DACL current-user-only chưa cách ly hostile process cùng user.
Không có dedicated service SID đã được xác minh, không đóng N1. Không dùng tăng số
check đường dẫn/link count, thư mục tên ngẫu nhiên, hoặc một lần Access Denied để thay
cho bằng chứng hiệu lực của trust boundary.

## Failure injection — kết luận đúng phạm vi

| Trường hợp | Quan sát |
|---|---|
| N1 hardlink | Child cùng SID thực sự đọc migrated bytes dưới DACL; finding OPEN. Tests P7-007 liên quan vẫn tái hiện exposure ở ranh giới ghi/validation |
| File replacement/open handles | Native sharing pin làm write-open/replacement thất bại; fixture không đổi |
| Concurrent writer | Writer EXCLUSIVE khiến thao tác migration fixture khác bị SQLite locked; dữ liệu không đổi |
| Disk-full | PRAGMA max_page_count trên fixture gây SQLITE_FULL thật; DDL transaction rollback, baseline khớp. Đây là quota SQLite, không phải làm đầy ổ đĩa vật lý |
| Permission/restore failure | Native sharing/write-open denial giữ file fixture nguyên vẹn; không chứng minh distinct-principal DACL-denied restore |
| Crash giữa DDL / trước commit | Child os._exit; SQLite khôi phục hot journal trên fixture, không giữ schema dở dang |
| Crash sau commit | Fixture giữ đủ schema mới; dữ liệu cũ không đổi; restore từ backup vào file mới khớp |
| OS crash / mất điện / crash bên trong kernel replacement | NOT_VERIFIED. Process termination không chứng minh các tình huống này |
| Production commit/deployment/restore | NOT_EXECUTED / NOT_ACCEPTED. Không có production write hoặc service restart trong task |

PASS của test N1 nghĩa là tái hiện đúng lỗi; PASS của test phân loại ACL nghĩa là báo
INCONCLUSIVE đúng, không phải chứng nhận isolation. Không tự phát hành production gate.

## EXACT_OPERATOR_ACTIONS — thứ tự bắt buộc, chưa được thực hiện

**Ngay bây giờ:** giữ NO-GO, không chạy old executor lên production, không dùng
`init_db` để thay migration schema-only và không bấm START ALL để ép readiness.
Không cần sửa executor thêm để đưa ra quyết định này.

**Trước bất kỳ cửa sổ cutover nào, operator/host administrator cần:**

1. Ghi danh operator và maintenance window/expiry cụ thể. Phạm vi DB hiện tại là
   `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\htd_seo.db`.
   Đối chiếu lại runtime configuration, không suy từ nhãn UI. Approval hiện có vẫn
   PENDING; không được tái sử dụng copy approval hoặc Plan approval.
2. Chuẩn bị execution environment có principal migration khác interactive/untrusted
   SID, ví dụ một tài khoản dịch vụ chuyên dụng trong môi trường offline được quản lý.
   Đây là thay đổi host cần quyền riêng, không thực hiện bằng task này. Chọn một vùng
   staging/backup/release mới, ví dụ `C:\ProgramData\HTDSEO\Offline\<release-id>`, với
   owner/DACL/inheritance thiết lập **trước** khi tạo artifact. Đường dẫn ví dụ chưa tồn
   tại và không phải approval destination.
3. Dưới phiên untrusted identity thực tế, chạy positive public create/read/hardlink và
   negative staging read/write/delete/link/file-replace tests; đối chiếu TokenUser,
   effective access, parent DELETE_CHILD, WRITE_DAC/WRITE_OWNER, inherited/duplicated
   handles và process access. Operator phải đọc/ghi được đúng phạm vi. Nếu public
   controls không thành công hoặc peer trái phép còn đọc/link được: giữ NO-GO.
   Administrator/SYSTEM và các quyền takeover/debug/backup phải có threat model được
   phê duyệt rõ; tài liệu này không bảo vệ khỏi actor toàn quyền cùng host.
4. Có QA độc lập nghiệm thu bằng chứng của execution environment và quy trình
   handoff/rollback. Chỉ khi đạt mới lập production cutover approval riêng, ràng buộc
   exact source/candidate/backup/config paths và identities, manifest/source hashes,
   authorized actor, window/expiry, rollback và điều kiện restart. Không tự cấp quyền.

**Trong maintenance đã được phê duyệt riêng:**

| Bước | Operator thực hiện | Điều kiện PASS; nếu không đạt |
|---|---|---|
| 1. Inventory | Lập danh sách worker, Streamlit, CLI, Windows service và Scheduled Task thuộc đúng workspace; lưu PID/task full name và trạng thái ban đầu | Không biết hết writers/restart sources => NO-GO |
| 2. Stop writers/restarts | Dừng admission; dùng Safe Stop/graceful shutdown đã được phép. Trong console worker, Ctrl+C gọi stop_worker. Dừng đúng Streamlit instance. Disable/stop **đúng task/service đã duyệt**, ghi trạng thái để phục hồi | Không stop theo wildcard mọi python.exe; không chạy --restore vì lệnh đó mở worker |
| 3. Verify quiescence | Kiểm tra handles/processes và scheduler/service auto-restart; xác minh không còn writer/connection/mapping tới DB và sidecars | PID/badge RUNNING hoặc BEGIN lock probe đơn lẻ không chứng minh quiescence. Access Denied/inventory thiếu => NO-GO |
| 4. Fresh backup | Online Backup API từ identity source đã xác minh vào destination mới đã duyệt; integrity/FK, SHA, schema/data/metadata/sequence fingerprints và restore rehearsal đạt | Không dùng backup checkpoint cũ làm fresh cutover backup; không ghi đè backup |
| 5. Recheck/stage | Xác minh lại không có writer/alias/reparse/namespace drift; migrate candidate offline đúng DDL manifest 16 bảng trong môi trường đã nghiệm thu | Không chạy full init_db/seeds; có drift hoặc SQLITE_FULL => quarantine candidate, giữ offline |
| 6. Validate candidate | Kiểm tra exact schema/index/FK, dữ liệu cũ/website metadata/sqlite_sequence, integrity; smoke app trên **bản sao riêng**, scheduler bị tắt; xác minh source không đổi từ backup | Không smoke trực tiếp production hoặc bỏ qua init_db side effects; mismatch => NO-GO |
| 7. Controlled deployment | Operator dùng cơ chế handoff đã được review riêng để chọn đúng generation/path dưới maintenance; giữ original+backup và inventory. Recheck identities/hashes sau handoff | Task này không cung cấp production commit command. Không gọi os.replace là atomic guarantee; kết quả không rõ => NEEDS_RECONCILIATION, không retry mù |
| 8. Verify/restart | Xác minh DB thực mở đúng identity/config binding, integrity/FK/data và approval còn hạn; operator ra Go quyết định restart đúng services/tasks từng bước | Chưa post-deployment verify thì không mở app/worker hoặc bật LIVE |
| 9. Monitor | Xác nhận heartbeat mới, log/read-only smoke, giữ rollback generation theo retention đã duyệt | Không lấy test code hoặc receipt copy làm kết quả production |

Có thể inventory bằng công cụ quản trị read-only, nhưng chưa có PASS cho production
writer/Task Scheduler state trong task này. Không đoán tên Scheduled Task. Operator có
thể xem Task Scheduler và Resource Monitor/approved handle-inspection tool; nếu không
đủ quyền nhìn tất cả process/handle, phải dừng quy trình.

**Rollback:** vẫn giữ toàn bộ writers/restarts dừng. Bảo toàn DB/WAL/journal/generations,
config và receipts hiện tại. Dùng procedure restore/reselect generation đã review,
xác minh checksum/logical state/config binding trước restart. Nếu có writes phát sinh
sau backup, không restore mù làm mất chúng: giữ artifacts và reconcile trước. Restore
failure, unknown deployment receipt, ACL/identity drift hoặc thiếu backup => tiếp tục
maintenance/NO-GO; không tự xóa sidecars hay tự restart.

## Evidence và giới hạn cuối

- `logs/final_task1_effective_access.json`: descriptor của fixture, actual token và
  effective-access probes, INCONCLUSIVE rõ ràng.
- `logs/final_task1_same_sid_n1.json`: descriptor chính artifact bị tấn công, actual
  child process, link count, bytes/hash và source invariant.
- `logs/final_task1_offline_rehearsal.json`: 16 bảng, backup/restore SHA, invariants.
- `logs/final_task1_target.xml/.log`, `logs/final_task1_related.xml/.log`: fresh tests.
- `logs/final_task1_independent_review.json`, `logs/final_task1_results.json` và checkpoint:
  independent QA, tổng hợp checksums, protected-file verification, quyết định NO-GO.

Nguồn API: [CreateDirectoryW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createdirectoryw),
[security descriptors](https://learn.microsoft.com/en-us/windows/win32/api/sddl/nf-sddl-convertstringsecuritydescriptortosecuritydescriptorw),
[anonymous impersonation](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-impersonateanonymoustoken),
[restricted tokens](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-createrestrictedtoken).

**Dừng FINAL TASK 1/2. Không tự bắt đầu task 2, cutover hoặc phase mới.**
