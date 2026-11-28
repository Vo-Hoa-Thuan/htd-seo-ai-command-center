# Đề xuất task P7-DB-003 — NOT STARTED

Lý do: full init_db có DML seed và không strict no-op; P7-DB-002 chỉ cho preflight, không sửa production migration code.

Phạm vi đề xuất sau authorization riêng: thêm executor schema-only có dry-run mặc định, dùng DDL_STATEMENTS/REQUIRED_TABLES hiện có để chỉ CREATE đúng missing set đã hash; không gọi DatabaseManager.init_db, seed/ALTER/DML hoặc worker. Có transaction, source/schema/approval binding, paths chính xác, FK/index validation, rollback transaction, fail khi drift và idempotency chỉ cùng version. Không fallback full init.

Kiểm thử bắt buộc: bản sao production backup đã xác minh; mọi old field/timestamp/sequence/trigger/index/count giữ nguyên; chạy hai lần không đổi schema/data/bytes lần hai; FK/unique constraints; interrupted transaction; path/hash/approval mismatch/expiry; unknown journal/state; restart/smoke metadata policy. Xuất code/hash/evidence để review trước mọi production approval.

Task này không được bắt đầu tự động. P7-DB-002 chỉ có prototype DDL trong test trên file tạm, không có production executor. Nếu yêu cầu app startup cũng hoàn toàn không seed/update, phải nêu rõ phạm vi sửa startup/init và chạy regression liên quan. Source runtime hiện tại giữ nguyên.
