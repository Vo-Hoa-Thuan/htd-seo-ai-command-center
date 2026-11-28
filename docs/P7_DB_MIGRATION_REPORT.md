# P7-DB-001 — SQLite Production Migration Readiness

Ngày 13/11/2026 (Asia/Bangkok). **DONE rehearsal; production chưa migrate. Cutover chỉ được thực hiện sau approval riêng.** Không sửa runtime source, .env, DB production, website hoặc chạy worker/scheduler/API.

## Runtime database và audit

Đường dẫn thực tế lấy từ `core.config.settings.sqlite_path`, theo precedence runtime .env: `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\htd_seo.db`. Connection production duy nhất dùng URI `mode=ro`, query_only và read transaction; không dùng file copy thô hoặc immutable để bỏ qua locks. Source DB/env/WAL hashes cuối không đổi. Rehearsal harness chặn mọi attempt mở đúng production path.

Source có 47 table entries (bao gồm internal/non-required); source khai báo 61 required tables, thiếu 16. Sau migration bản sao có 63 table entries và đủ 61 required tables. Không nhầm total sqlite_master count với required count.

`PRAGMA user_version=0`, application_id=0; init_db không dùng numbered migration ledger và không tăng user_version. Schema cookie source 53, backup 1; đây là bộ đếm nội bộ có thể đổi sau Backup API, không phải version ứng dụng. Version nghiệm thu được nhận diện bằng source/schema hashes và ordered DDL manifest.

FK, indexes, triggers, views, column declarations, toàn bộ counts và hashes từng bảng ở `logs/p7_db_001_schema_audit.json`. Không lưu cell/row values trong log/report. Các dependency được lấy từ actual PRAGMA foreign_key_list; old tables là dependency sẵn có.

| Bảng thiếu | Phase / migration source | FK parent tables |
|---|---|---|
| `ai_search_observations` | P3-AI-SEARCH-002 |  |
| `ai_search_proposals` | P3-AI-SEARCH-002 | category_proposals, category_snapshots, keyword_intelligence_runs |
| `category_approvals` | P2-CATEGORY-001 | category_proposals |
| `category_deployments` | P2-CATEGORY-001 | category_proposals, category_snapshots |
| `category_proposals` | P2-CATEGORY-001 | category_snapshots |
| `category_snapshots` | P2-CATEGORY-001 |  |
| `distribution_attribution_snapshots` | P4-TRAFFIC-001 |  |
| `distribution_campaigns` | P4-TRAFFIC-001 |  |
| `distribution_channels` | P4-TRAFFIC-001 |  |
| `distribution_items` | P4-TRAFFIC-001 | distribution_campaigns, distribution_channels |
| `distribution_receipts` | P4-TRAFFIC-001 | distribution_items |
| `growth_baselines` | P5-GROWTH-001 |  |
| `growth_comparisons` | P5-GROWTH-001 | growth_baselines |
| `growth_experiments` | P5-GROWTH-001 | growth_baselines |
| `keyword_editorial_roadmaps` | P3-KEYWORD-001 | keyword_intelligence_runs |
| `keyword_intelligence_runs` | P3-KEYWORD-001 |  |

Không có migration mới viết lại: chạy đúng `DatabaseManager.init_db()` theo `REQUIRED_TABLES` và DDL hiện có. Ordered list đầy đủ được lưu trong rehearsal evidence. Sau toàn bộ transaction kiểm tra parent/constraints thay vì tự đoán thứ tự từ tên phase.

## Backup

Backup mới: `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\backups\p7_db_001_20261113_092411_52ad41c6\production_online_backup_verified.db`; **15,650,816 bytes**; SHA-256 `08e7f9355a441d4bfd792a2ef2738add23b9fb0b3dcbb9187b22d7536655a90b`. Có `.sha256` cạnh backup. Thư mục mới được loại kế thừa ACL và chỉ cấp current user/SYSTEM/Administrators; không ghi đè backup cũ, không đưa vào ZIP/export.

SQLite Online Backup API trong read transaction, pages/bounded deadline; đối chiếu source snapshot và backup gồm mọi table/count/value hash/DDL/index/FK/trigger/view, integrity ok/FK0. Source và backup logical snapshot khớp; schema cookie khác được ghi riêng. Không dùng copy file khi source có thể ghi. Test riêng private WAL writer commit 20 transactions vẫn tạo backup đúng snapshot và integrity ok.

Lần kiểm tra đầu quá chặt đã coi schema cookie khác là lỗi; giữ nguyên artifact/backup đầu. Backup xác nhận mới được tạo tên riêng và validation phân biệt internal cookie với dữ liệu/schema thật. Không gọi lần kiểm tra lỗi là PASS.

## Migration / idempotency / dữ liệu

Migration rehearsal tại `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\backups\p7_db_001_20261113_092411_52ad41c6\migration_rehearsal_e2e27323.db` dùng backup production hiện tại qua Backup API. Init lần một thêm đúng 16 bảng; tất cả mới rỗng. Cột/defaults/DDL/FK/indexes khớp reference tạo mới từ cùng source; test orphan FK và duplicate unique key bị chặn. Old indexes/triggers/views giữ nguyên. Integrity ok/FK0 sau cả hai lần.

Toàn bộ old business row counts/values hashes giữ nguyên, **trừ `websites.updated_at`** do init seed cập nhật. Cấu hình sitemap/wp_base_url trong process rehearsal được đặt khớp dữ liệu cũ, không dùng default test để ghi đè metadata. `.env` không đổi.

**Idempotency có giới hạn:** schema, số row và business data (ngoài timestamp seed) idempotent. Raw byte/no-op idempotency **không đạt theo thiết kế hiện tại**, vì timestamp và `sqlite_sequence` có thể đổi khi seed INSERT ON CONFLICT. Quan sát `integration_settings` high water mark tăng; các sequence cũ đều không giảm, không reset hoặc tái sử dụng ID. Lần rehearsal đầu đã cảnh báo khác hash `sqlite_sequence`; validator sau đó kiểm riêng metadata này và bảo toàn tất cả business fields. Runtime source không được sửa để che side effect. Operator phải duyệt các side effect này; nếu yêu cầu strict no-op thì cần task source riêng trước cutover.

## Rollback / startup / tests

Rollback diễn tập bằng Online Backup API vào **file riêng** `C:\Users\Admin\Downloads\htd-seo-ai-command-center\data\backups\p7_db_001_20261113_092411_52ad41c6\rollback_rehearsal_e2e27323.db`, không DROP bảng và không thay production. Integrity/FK/logical schema/count/value hashes khớp backup; checksum bytes cũng bằng backup trong lần diễn tập này. Backup gốc không đổi. Khả năng không mất writes mới trong cutover thật còn phụ thuộc freeze writers và thời điểm backup, không được suy từ fixture.

Dashboard (`app.py`), Automation Center và Growth Center AppTests trên migrated current-production copy đều PASS; worker/scheduler boot hooks và HTTP bị chặn. Old business data hashes sau startup vẫn giữ nguyên (ngoài timestamp seed). Không tự đổi saved RUNNING intent.

- Rehearsal migration/rollback/reference constraints/startup: 1 comprehensive test PASS, chứa 3 AppTest pages.
- WAL writer Online Backup: 1 PASS.
- Targeted integration 8 modules: **421/421 PASS**, không FAIL/error/skip/timeout.
- Tổng cuối: 423 passing test executions; initial validator failures giữ riêng, không cộng vào PASS. Full regression không chạy lại vì không thay application/shared contract; full P6 962 PASS giữ nguyên evidence lịch sử.

## Cutover readiness

**READY FOR CUTOVER REVIEW, không phải permission để migrate.** [Kế hoạch cutover](P7_PRODUCTION_CUTOVER_PLAN.md) quy định preflight, maintenance, stop writers, backup mới, migration, verification và rollback. Production vẫn thiếu 16 bảng vì P7 không sửa nó.

Blockers/approval: user duyệt maintenance window/operator/DB path/fresh backup, metadata seed drift, migration/verify/rollback cutoff; xác minh mọi writer đã dừng và đủ disk/ACL tại thời điểm thật. Nếu có writes mới sau backup thì không restore cũ mù. LIVE API/WP/cloud/channel/worker approvals từ P6 vẫn riêng, chưa được thực hiện. Không bắt đầu task tiếp theo hoặc cutover.
