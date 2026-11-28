# P6-LIVE-001 — Nghiệm thu và production readiness

Ngày 13/11/2026 (Asia/Bangkok). Phạm vi: read-only acceptance; ưu tiên camera và Android Box. Không kích hoạt LIVE, deploy, worker production, WordPress/social/email hoặc thay đổi public. Chưa có user authorization cho LIVE read-only trong task P6; không thử credential hoặc dùng quota để suy ra trạng thái LIVE.

**Kết quả full regression: 962/962 PASS; 56 modules; 606.72 seconds; 0 failures/errors/skips/timeouts; one complete run.** Trạng thái production: **NO-GO**. Bằng chứng test local không chứng minh dịch vụ thật đang vận hành hoặc thứ hạng/traffic đã cải thiện.

## Bằng chứng và phạm vi kiểm tra

- Checkpoint P5 và checksum năm file bộ nhớ, source/checkpoint và 56 JUnit lịch sử được xác minh trước khi chạy. Chỉ đọc dependency/acceptance test liên quan, không quét lại repository. 25 file source/build được giữ hash, không sửa runtime hoặc core policy. Backup bộ nhớ: `data/backups/p6_live_001_20261113`.
- Full mới chạy đúng một lượt bằng offline wrapper: tối đa 120 giây/module, 1080 giây tổng; không retry toàn bộ, không ghép các module để gọi một lượt PASS. Chi tiết từng module, thời gian, totals, checksum trong `logs/p6_live_001_results.json` và `logs/p6_live_001_full.log`. Các giới hạn này chỉ dành cho test, không tăng ngân sách API.
- Fixture E2E riêng: `logs/p6_live_001_e2e.py/.xml/.log`. Chuỗi orchestrator DISCOVER/sync → PLAN/scoring → GENERATE → native QA → persisted independent review validation → explicit fixture approval → HumanDraftDelivery draft transport → independent mocked GET readback và idempotent receipt. `user_confirmed=False` bị chặn trước POST. Writer/LLM/SERP/WP đều mock; facts/nội dung là tổng hợp, không phải chứng nhận chất lượng bài production. Actor FIXTURE_ONLY không phải approval của người dùng.
- Các attempt pending QA, changed hash, expired/wrong-scope approval, unknown receipt/no repost, category stale snapshot, concurrent worker claim, pause/emergency và attribution consistency được đối chiếu bằng test 19/21/23/24/33/47/49–56 trong full run. Không bỏ các bài bảo vệ để tiết kiệm thời gian.
- Migration hai lần trên SQLite bản sao và private backup/restore drill PASS. Chỉ rollback/restore fixture, không migrate/restore DB production.

## Inventory thực tế và giới hạn LIVE

Ma trận theo subsystem: [P6_PRODUCTION_READINESS_MATRIX.md](P6_PRODUCTION_READINESS_MATRIX.md). Rollout có điều kiện: [P6_ROLLOUT_PLAN.md](P6_ROLLOUT_PLAN.md).

**SQLite production** được mở immutable/read-only khi không có WAL đang hoạt động: integrity `ok`, foreign key violations `0`. Có 47 entry table trong sqlite_master (bao gồm bảng nội bộ); source khai báo 61 required tables, **16 required tables chưa có**: category_snapshots/proposals/approvals/deployments; keyword_intelligence_runs/keyword_editorial_roadmaps; ai_search_observations/ai_search_proposals; distribution_channels/campaigns/items/receipts/attribution_snapshots; growth_baselines/experiments/comparisons. Không so chênh lệch số table thô thành số migration, vì có table nội bộ.

Đây là blocker vận hành: các phase P2–P5 mới được kiểm thử trên DB riêng. Mở app có thể gọi init_db và migrate; vì vậy **không mở app production như một cách chỉ xem trong task read-only này**. Cần backup nhất quán, rehearsal bản sao hiện tại và approval migration riêng trước khi cho UI/worker dùng DB này. Task P6 không sửa DB.

**UI localhost**: health endpoint không kết nối được tại lúc kiểm tra. AppTests PASS là VERIFIED_LOCAL, không chứng minh cổng 8501 hoặc worker đang sống. Không tự mở app hoặc phục hồi persisted RUNNING intent.

**Worker**: entry point độc lập Streamlit có thật; health/lease/restart/emergency được kiểm thử local. Chưa có heartbeat/runtime production mới để công nhận HEALTHY. DB RUNNING không phải proof tiến trình sống. Không chạy worker để thử.

**Docker**: CLI tồn tại, nhưng Docker daemon/pipe không có; CLI cũng báo không đọc được config trong sandbox. Không build/run image, không tự khởi động Docker hoặc xin quyền để bật dịch vụ. Dockerfile có guard fail-closed và .dockerignore loại legacy, .env, data/secrets/logs; static isolation tests PASS. **Build/final-image verification NOT_VERIFIED**, không gọi là build PASS.

**GSC/GA4/WP/SerpApi**: tất cả LIVE read-only **NOT_VERIFIED trong task này**, không API call. Các log cũ không được nâng thành xác minh mới. Term ID thật, Rank Math REST metadata, data freshness mới, key-event config, quota và external write đều UNKNOWN/NOT_VERIFIED. AI Mode NOT_SUPPORTED; AI Overview chỉ dùng evidence có nguồn. Không lấy organic SERP thay cho AI citation, không lấy social sessions làm organic Google.

Safety flags đọc từ .env: WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false; đây là cấu hình file, không phải chứng minh effective config của một process đang chạy. Policy gửi WP draft hẹp từng được user cho phép là ngoại lệ ghi, không gọi toàn hệ thống read-only tuyệt đối. P6 không sử dụng hoặc cấp thêm quyền đó. External writes đều NO-GO.

## Category và content acceptance

Hai URL đúng scope:

- `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/`
- `https://htd.net.vn/danh-muc-san-pham/android-box-o-to/`

Category mapping phải lấy từ REST product_cat đã xác minh, không dùng ID fixture cho LIVE. Snapshot/audit/proposal/field diff/native QA/independent review/field consent/preview/conflict/rollback/reconciliation được VERIFIED_LOCAL. Rollback cần proposal/QA/approval scope riêng; không tự khôi phục ghi public. Native LIVE category write vẫn bị hard-disable; Stage D đòi task triển khai/acceptance riêng, không chỉ bật một biến.

Content fixture chứng minh protocol đến mocked draft và readback; không chứng minh bài camera thật đủ chất lượng hoặc đã có draft thật trên CMS. QA14 partial/pending/hash mismatch không đủ quyền gửi; QA15 trước deployment không PASS giả. UPDATE public giữ parent và dùng revision/autosave theo transport đã kiểm thử. Unknown external write giữ để reconciliation, không POST lại mù. Các entry legacy bị vô hiệu hóa và loại khỏi Docker context qua guard/tests; không chạy script legacy.

## Distribution và Growth

Bảy loại bản chuyển thể local; mặc định registry không có proof kết nối thì NOT_CONNECTED (Groups/partner publisher NOT_SUPPORTED). CONNECTED/MOCK không phải OAuth thật. Có UTM opaque, đầy đủ QA/consent channel/account/hash/destination/slot/expiry, lease/idempotency/receipt mock, attribution phân nguồn và chống cộng trùng. Không có live publisher adapter; không đăng hoặc gửi email.

Growth baseline/comparison/experiment/replan VERIFIED_LOCAL, yêu cầu đúng property/date/segment/label và threshold. Receipt LIVE chưa tích hợp nên outcome LIVE không thể được nghiệm thu ở đây. Confounder/no-control được giữ; không gọi trước/sau là A/B hoặc causal uplift. GSC hiện web/ALL device/ALL country; phân đoạn khác phải NOT_SUPPORTED. Chưa có tăng trưởng SEO/AI citation/traffic thật được chứng minh bởi P6.

## Remaining blockers và quyết định

1. Chưa có authorization LIVE read-only cho P6; cần approval Stage A riêng, xác minh account/property/Term ID/quota trước khi gọi dữ liệu thật.
2. Production DB chưa migrate 16 bảng bắt buộc; cần backup và rehearsal/approval migration, không tự mở UI để migrate.
3. UI/worker production chưa xác minh đang sống; cần explicit operational start sau migration, kiểm tra heartbeat/lease và dừng an toàn.
4. Docker daemon không khả dụng, final image chưa kiểm tra.
5. Category LIVE write hard-disabled; social LIVE publisher và Growth LIVE receipt adapter chưa có. Không hứa có thể bật bằng cấu hình đơn thuần.
6. Chưa có QA với bài production thật, receipt CMS thật, controlled category change, attribution/tăng trưởng thật hoặc cloud 24/7.

**Go:** tiếp tục thử nghiệm local/offline trên bản sao. **No-Go:** tự động LIVE, mọi external write, publish/deploy hoặc workflow production từ checkpoint này. Không tự bắt đầu task tiếp theo.
