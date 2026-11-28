# P7 — Cutover plan để duyệt, chưa được thực hiện

**P7 chỉ diễn tập. Không có lệnh ghi production nào được chạy hoặc được tài liệu này cấp quyền.** Kết quả chi tiết và đường dẫn backup: `docs/P7_DB_MIGRATION_REPORT.md`, `logs/p7_db_001_results.json`.

## Preflight và phạm vi approval

1. Xác nhận DB thực tế từ `core.config.settings.sqlite_path`, mọi process dùng cùng file, OS/service account và thư mục sidecar. Không giả định file mặc định nếu runtime/env đổi. Đối chiếu hash `core/db.py`, `core/models.py`, config và schema manifest của rehearsal; nếu source/schema khác thì diễn tập lại, không dùng kết quả cũ.
2. Đối chiếu `user_version`, application ID, bảng/index/trigger/FK/counts/hash và thời điểm backup. Source hiện user_version=0, không có migration ledger đánh số. Dùng source/schema fingerprint làm bằng chứng, không tự gán user_version=7 hoặc sửa PRAGMA version.
3. Approval riêng phải nêu DB path, maintenance window (Asia/Bangkok), operator, migration `DatabaseManager.init_db`, 16 bảng mới, các giá trị seed được phép thay và rollback cutoff. `init_db` còn cập nhật `websites.updated_at` và có thể tăng AUTOINCREMENT của `integration_settings` khi INSERT ON CONFLICT. Đây không phải phép ghi schema hoàn toàn no-op. Nếu yêu cầu tuyệt đối không có metadata drift, cần task sửa seed riêng và kiểm thử lại trước cutover; P7 không sửa source.
4. Readiness P7 không cấp quyền WP/social/AI/API hoặc bật worker. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false; không sửa .env. Persisted RUNNING intent không phải permission để resume các task cũ.

## Maintenance window / worker shutdown

- Thông báo maintenance, ngăn mở UI/START ALL và mọi CLI ghi DB. UI gọi init_db lúc mở nên không dùng nó để kiểm tra production trước khi cutover được duyệt.
- Sau approval riêng, operator dùng Safe Stop để drain tác vụ được phép đang chạy, dừng worker/service/task Windows, scheduler và toàn bộ Streamlit/process/script ghi DB. Không tự cancel/clear pending jobs hoặc sửa saved RUNNING intent. Nếu cần PAUSED/STOPPED trong DB, phải có authorization tương ứng trước.
- Kiểm tra heartbeat/lease/job đang dở, active process/open handles và transaction/lock. External write không rõ kết quả phải NEEDS_RECONCILIATION; không retry trong maintenance. Không coi lease hết hạn là bằng chứng tất cả process đã dừng.
- Khóa cửa sổ bảo trì cho đến verification xong; không cho app khác ghi xen. Không đóng cưỡng bức nếu chưa có quyền hoặc còn side effect chưa đối soát.

## Fresh backup trước cutover

- Backup P7 là cohort diễn tập, không mặc nhiên đủ mới ở thời điểm cutover. Tạo **backup mới** bằng SQLite Online Backup API sau khi tất cả writers đã dừng. Đường dẫn mới, ngoài DB path, ACL chỉ operator/SYSTEM/Administrators, không vào ZIP/cloud công khai.
- Source connection `mode=ro`, query_only; snapshot read transaction, integrity/FK, schema/count/row-value fingerprints. Có finite timeout; lock, IO/full disk hoặc thiếu consistency → NO-GO. Không dùng copy file thô hoặc `immutable=1` với DB có thể đang ghi; không tự xóa WAL/SHM/journal.
- Đối chiếu toàn bộ logical snapshot với backup, integrity ok/FK0, dung lượng/checksum, thử reopen. SQLite schema cookie có thể thay khi backup; không lấy giá trị đó làm application migration version. Lưu checksum/source version/ACL metadata.

## Migration được duyệt

- Dùng đúng `DatabaseManager.init_db()` và `REQUIRED_TABLES` theo source đã được duyệt, không viết lại 16 CREATE TABLE rời rạc để bỏ qua constraints. SQLite cho phép FK forward references khi tạo bảng; sau toàn bộ transaction phải đủ parent tables và foreign_key_check sạch.
- Harness phải bảo đảm DB **chỉ đúng file đã duyệt** và không import/khởi động worker. Giữ đúng cấu hình sitemap/wp_base_url hiện hữu khi seed; không dùng cấu hình test ghi đè website metadata. Không đưa credential hoặc cell values vào logs.
- Không chỉnh content, approval, reviewer proof, jobs, lịch hoặc tự điền dữ liệu DEMO vào các bảng mới. Bảng mới rỗng không có nghĩa tính năng LIVE đã được nghiệm thu.
- Nếu exception/schema/constraints khác rehearsal: dừng, lưu evidence; không thử sửa production tại chỗ hoặc lặp vô hạn.

## Verification và Go/No-Go

GO cho mở UI kiểm tra có kiểm soát chỉ khi: backup mới nhất đã xác minh; đủ 61 required tables (không nhầm tổng table gồm internal với required count); đúng 16 bảng được thêm; schema/index/FK khớp reference; tất cả old business rows/count/hash giữ nguyên ngoài seed timestamp đã duyệt; trigger/view/legacy index giữ nguyên; AUTOINCREMENT không giảm; integrity ok/FK0. Lần init thứ hai không thêm schema/bản ghi trùng, chỉ có metadata seed drift đã biết.

Khởi động **UI trước**, trong khi worker/scheduler vẫn dừng; đối chiếu ba page như rehearsal và kiểm tra không tự resume. Consent khởi động UI và consent worker khác nhau. Production AppTest/view có thể ghi timestamp seed nên vẫn thuộc maintenance approval, không phải read-only.

Chỉ kết thúc maintenance sau khi lưu checksum/log/counts và rollback checkpoint. Việc bắt đầu Stage A LIVE read-only, inference, WP draft/category/channel write và worker schedule vẫn cần approval/acceptance riêng theo P6. GO cho schema không phải GO cho Agent autonomous LIVE.

NO-GO khi: chưa dừng hết writers, thiếu/sai backup, schema/source khác, disk/ACL lỗi, missing constraints, old rows đổi ngoài scope, FK/integrity lỗi, unknown external receipt hoặc app tự tạo task/chạy worker. Không tự mở LIVE để kiểm tra.

## Rollback

- Dừng/giữ dừng mọi writer; đánh giá đã có writes mới sau backup/cutover chưa. Nếu đã có dữ liệu mới hoặc external side effect chưa rõ, **không restore backup cũ mù**: giữ hiện trạng, backup hiện tại mới và lập phương án reconcile/chuyển dữ liệu được duyệt. Rollback từ backup cũ có thể mất writes mới.
- Nếu xác minh không có writes nghiệp vụ mới và rollback được duyệt, khôi phục bằng Online Backup API vào **file mới**, kiểm integrity/FK/logical hashes và permissions; không downgrade bằng DROP TABLE. Giữ file đã migrate và journal/sidecars nhất quán làm evidence, không xóa lịch sử.
- Chỉ thay file production khi mọi connection đóng, paths đã kiểm tra và operator được phép thay đúng file. Không ghép DB cũ với WAL mới, không xóa journal để ép mở. Việc swap/rename hoặc checkpoint WAL là hành động ghi production cần scope approval riêng; P7 không chạy các lệnh đó.
- Reopen DB đã restore trong maintenance, đối chiếu snapshot. Nhớ rằng bản restore trước migration thiếu các bảng mới; không mở UI source mới để nó tự migrate lại ngay. Giữ worker down, chọn source/schema tương thích trong kế hoạch rollback đã duyệt. Không reset sqlite_sequence để tái sử dụng ID.

**Approval cần:** người dùng phê duyệt window/operator/DB path/fresh backup/migration + metadata seed effects/verification/rollback cutoff. Chưa có approval cutover trong P7; không tự bắt đầu.
