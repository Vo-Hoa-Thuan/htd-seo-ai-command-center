# P6 — Rollout có điều kiện, chưa thực hiện

Mọi external write mặc định NO-GO. Task P6 không tự bắt đầu stage nào. Không đổi `.env`, DB, website hoặc cấp approval bằng tài liệu này.

## Tiền điều kiện vận hành (task riêng)

- Xác nhận process hiện tại và saved automation intent trước bảo trì; không khởi động/resume để khám phá trạng thái.
- Backup SQLite nhất quán bằng backup API và bộ source/config/secrets được mã hóa, ghi checksum và lưu ngoài máy; không đưa secrets vào ZIP phát hành.
- Rehearsal migration trên bản sao **DB production hiện tại**: 16 required tables còn thiếu, khởi tạo idempotent, integrity/FK và counts/history giữ nguyên. Rehearsal restore trên đường dẫn riêng. Không coi test từ backup cũ là bằng chứng đã diễn tập migration hiện tại.
- Trình diff/schema/test evidence rồi xin approval migration/cutover riêng. Chọn chính sách PAUSED/STOPPED đã được user duyệt trước khi mở app/worker; không tự đổi saved RUNNING cũ. Source hiện tự init_db khi mở UI nên phải kiểm soát lần mở đầu.
- Docker: chỉ build khi daemon được người dùng vận hành; kiểm tra final image không có legacy scripts, `.env`, secrets/data. Không tự start daemon/cloud. Actual image inspection phải có evidence riêng.

## Stage A — LIVE READ-ONLY

**Preconditions:** migration/cutover đã được phê duyệt nếu dùng UI/current engine; nguồn Google/WP hợp lệ, quyền đọc và quota/cost được xác nhận. Có thể dùng harness đọc riêng không ghi cache production trước cutover.

**Approval:** user cho phép rõ các dịch vụ GSC, GA4, WP/WooCommerce và SerpApi account/quota; không mặc định cho phép search tốn quota. Giới hạn hai category URLs, property/accounts, thời gian và số request. Approval này không cho inference hay ghi public.

**Acceptance:** GSC property đúng, quyền đọc, newest complete window và hai category URLs, ghi rõ web/device/country thực hỗ trợ. GA4 property/timezone/landing/key-event config, session source/medium/campaign/content report; nguồn thiếu phải UNKNOWN. WP GET taxonomy product_cat, collection/term exact URL/slug, Term IDs thật, GET identity/REST metadata readable Rank Math; read permission không chứng minh write. SerpApi account quota trước, zero search nếu phí/quota chưa biết. Không gọi AI Mode chưa hỗ trợ. Ghi timestamps/redacted receipts; chỉ lưu evidence riêng đã che dữ liệu cần thiết.

**Rollback:** đóng harness, không có website changes để hoàn tác; evidence local giữ lịch sử. **Stop:** invalid_grant/403/429, sai property/account, metadata không đọc được, budget chưa rõ, stale/incomplete scope. Không retry mù hoặc sửa credential tự động.

## Stage B — QA với dữ liệu thật, không CMS write

**Preconditions:** Stage A PASS đúng scope; product facts verified/còn mới, nội dung/ảnh có quyền sử dụng; policy dữ liệu và free provider quota hợp lệ.

**Approval:** riêng cho gửi bài/evidence công khai cần thiết sang reviewer/model được chọn, budget và phạm vi dữ liệu; không gửi GSC/GA4 raw cho AI khi chưa cho phép. Không tự route provider trả phí.

**Acceptance:** actual generation và QA01–14, full independent proof/hash/model/rules/TTL; partial/quota/timeouts giữ pending, QA15 trước deploy N/A. So sánh preview đúng target/category, không bịa giá/thông số/claims. Không article nào vào publisher chỉ từ consent Plan.

**Rollback:** giữ phiên bản/QA evidence, reject draft local hoặc tạo revision mới. **Stop:** thiếu facts, content hash đổi, unverified claims, budget/review error; không ép PASS.

## Stage C — Controlled WordPress draft

**Preconditions:** A/B PASS, QA current, destination đúng, private backup, existing public baseline/readback; review đúng luồng draft/autosave. Không áp dụng retroactive bulk send.

**Approval:** riêng một payload/hash/account/target và thời hạn. Chỉ NEW draft hoặc UPDATE autosave/revision; không publish/chuyển public về draft. Existing policy không được thay quyền cho acceptance case mới một cách ngầm định.

**Acceptance:** đúng một write đã cho phép; receipt + GET readback đúng title/content/ID/status draft hoặc parent/revision. Parent public giữ nguyên. Retry/idempotency và QA15 đúng proof, không fake deployment PASS.

**Rollback:** dừng queue; chỉ discard/revise draft của test sau approval phù hợp, không xóa dữ liệu public. **Stop:** timeout/unknown → NEEDS_RECONCILIATION/readback, sai parent/destination/content, lease loss/emergency; không POST lại.

## Stage D — Controlled category deployment

**Preconditions:** triển khai/acceptance LIVE category adapter trong **task riêng** vì source hiện hard-disable LIVE write. Real Term ID, REST/meta field capabilities và conditional conflict protection verified; baseline/preview/backup/rollback proposal đã reviewed.

**Approval:** từng field đúng category/scope/hash/actor/TTL; không dùng draft/Plan consent. Rollback cũng cần QA + field approval scope riêng.

**Acceptance:** chỉ thay field đã duyệt, readback/HTTP snapshot/schema integrity đúng; không chạm theme/CSS/product inventory; idempotent receipt và unchanged-field proof. **Rollback:** proposal phục hồi đúng baseline nếu remote không đổi, approval riêng. **Stop:** stale snapshot/ETag mismatch/unregistered meta/unknown outcome; giữ để reconciliation.

## Stage E — Organic channel publishing

**Preconditions:** task triển khai official adapter, OAuth/account/page/scopes/permission; video/ảnh thật và rights; email opt-in/unsubscribe, groups permission, partner agreement. Chưa có trong checkpoint này.

**Approval:** riêng channel/account/content hash/URL/slot/expiry/actor. Không dùng content Plan approval hoặc MOCK CONNECTED. Không batch spam.

**Acceptance:** một case trên một kênh được phép, real receipt/readback và UTM hợp lệ; GA4 sessions phải được phân nguồn đúng. Không tạo traffic để làm đẹp báo cáo. **Rollback:** dừng queue, xử lý chính post/draft được phép theo chính sách kênh/approval, giữ receipts. **Stop:** quota/permission revoked, media consent thiếu, content changed, unknown receipt; không retry send mù.

## Stage F — Continuous measurement / replan

**Preconditions:** dữ liệu đủ/còn mới và actual verified change receipt; LIVE Growth receipt adapter cần triển khai trong task riêng. Worker độc lập có HEALTHY proof, lease/recovery, operator runbook và hosting thực; cloud 24/7 chưa triển khai.

**Approval:** vận hành lịch trong phạm vi rõ và limits; consent phép đo không cho publish/redirect/replan execution. Đề xuất mới quay về Plan/QA/approval riêng.

**Acceptance:** baseline/scopes/property/timezone/date alignment đúng, GSC/GA4 tách biệt, UTM không trùng; min samples/confounders và cited/not cited/unknown rõ. Không causal/A/B claim khi thiếu đối chứng. Không đảm bảo top 3/AI citation.

**Rollback:** pause measurement/replan jobs, giữ baseline/history; không hoàn tác website tự động. **Stop:** stale/missing days, tracking/schema changes, inconsistent attribution, stale heartbeat/lease, budget hoặc approval hết hiệu lực.

**Required user approvals:** task migration/cutover (trước app start); Stage A dịch vụ/phạm vi/quota; Stage B inference/privacy/budget; từng case C/D/E; vận hành lịch/hosting F. P6 không cấp hoặc thực thi các approval này.
