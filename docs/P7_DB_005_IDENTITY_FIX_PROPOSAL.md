# Proposed P7-DB-005 — NOT STARTED

Review P7-DB-004 tái hiện F1/F2 file replacement races trên temp fake-production files. Đây là task sửa riêng đề xuất, không có quyền production cutover.

Phạm vi đề xuất: bind file identity với actual OS open/write lifetime, thay vì chỉ stat trước sqlite3.connect(path). Thiết kế Windows phù hợp phải pin identity/ngăn rename/reparse replacement trước Backup API hoặc DDL và trong suốt transaction; fail closed khi platform/filesystem không hỗ trợ guarantee. Thêm một lần stat sau connect không đủ nếu replacement đã ghi hoặc có thể xảy ra trước SQLite open tiếp theo. Protected identity/alias/source validation và trusted private-dir assumptions phải được nêu rõ. Không hứa chống malicious Python có toàn quyền trong cùng process.

Không ghi/overwrite file chưa được chứng minh là owned copy; không tự delete/quarantine path đã bị thay sang identity khác. Preserve evidence và rollback khi có thể, không coi rollback DDL giải quyết được backup overwrite trước gate. Bind snapshot/hash reads vào cùng stable connection/cohort; dry-run phải phân biệt stored-plan preview và fresh validation.

Tests bắt buộc: giữ hai reproduction và đổi acceptance thành write bị chặn trước khi fake production bytes thay; real concurrent replacement nếu môi trường hỗ trợ, hardlinks/junctions/reparse, prepare failure, schema/data/source drift, interruption/expiry, full old data/sequence preservation, idempotency. Unit/targeted rồi một full regression phù hợp trên final source. Không sử dụng DB thật để tái hiện.

Production operational approval gate không thuộc copy-only scope hiện tại; nếu mở rộng cần task riêng với authenticated operator, window, fresh backup, writer/Task Scheduler proof và explicit permission. Không tự tạo approval, không migrate production, không sửa env hoặc dừng worker.
