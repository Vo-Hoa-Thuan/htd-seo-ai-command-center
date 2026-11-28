# Kiến trúc làm việc tối thiểu — HTD SEO AI

Ngày tạo: 12/11/2026. Bộ nhớ hỗ trợ tìm đúng source; không thay thế code hoặc bằng chứng runtime.

## Khi bắt đầu phiên

1. Đọc `progress.json`, sau đó metadata/module cần thiết trong `module_manifest.json`.
2. Nếu có Git, xác minh diff trước; workspace hiện không có Git. Dùng SHA-256 của file liên quan và checkpoint khi Git không khả dụng; không tự khởi tạo Git.
3. File không đổi: tái sử dụng snapshot/dependency đã lưu, không đưa lại toàn bộ source vào context. File đổi: tìm symbol, đọc diff/đoạn cần thiết cùng dependency trực tiếp.
4. Chọn task chưa xong theo dependency; kết thúc task phải cập nhật progress và bằng chứng test. Không suy diễn task đang đề xuất là đã được duyệt.

## Entry points và luồng chính

| Đích | Entry point / dependency chính |
|---|---|
| Mở app Windows | `run_windows.bat` → `scripts/launch_app.ps1` → Streamlit `app.py` / `pages/` |
| Xem trạng thái từ giao diện | `ui/sidebar.py` → runtime health đọc SQLite; không khôi phục worker khi mở trang |
| Khởi động/tiếp tục rõ ràng | Nút Start/Resume/duyệt Plan → orchestrator/scheduler; worker CLI `--service --restore` là entry độc lập UI |
| Worker độc lập UI | `scripts/automation_worker.py --service --restore` → runtime/orchestrator/scheduler |
| Agent | `pages/01_SEO_Agent.py` → `services/seo_agent.py` → contracts / wait / schedule / allowlisted services |
| Kế hoạch và nội dung | `services/autonomous_seo.py` → autonomous_planner → content_optimization → content_generator / qa_pipeline |
| Dữ liệu Google | GSC / GA4 connectors → `services/incremental_sync.py` → SQLite |
| Mục tiêu camera | `services/seo_campaign.py` → page_auditor / GSC / SerpApi; liên kết planner, writer và policy gửi nháp |
| CMS | agent_draft_delivery → human_wp_delivery → WordPress; approvals / QA / runtime là điều kiện trước ghi |
| Kiểm thử | `kiem_tra_tool.bat` → recovery_verify / run_tests; DB tạm và chặn mạng |

Manifest lưu import dependency trực tiếp cho tám module điều phối đã đọc bằng AST. Import trong hàm có thể tạo vòng phụ thuộc lúc chạy; đây là đồ thị import để định hướng, không phải thứ tự khởi động đã được thực thi.

## Ranh giới phải giữ

- SQLite là nơi lưu job, lease, checkpoint, Plan, dữ liệu nguồn, draft, QA và receipt. Không import app/service để lấy metadata nếu có nguy cơ khởi động worker hoặc ghi DB.
- Worker có heartbeat riêng kể cả lúc idle/pause/job dài. HEALTHY cần owner, timestamp và lease còn hợp lệ; RUNNING chỉ là ý định lưu. Không có bằng chứng là UNKNOWN, heartbeat hết hạn là STALE, clean shutdown có dấu STOPPED.
- `automation_leases` giữ worker heartbeat, job/scheduler ownership và Emergency Stop; không thêm bảng. Danh sách lịch từ UI dùng persist=False, giữ nguyên lịch đã lưu.
- Job ghi có checkpoint external_write trước transport. Crash hoặc kết quả UNKNOWN không được đưa lại PENDING: NEEDS_RECONCILIATION, chỉ receipt DELIVERED đúng binding mới cho xác nhận hoàn tất; không tự POST lại.
- Emergency Stop chặn admission/POST mới, yêu cầu Resume rõ ràng để gỡ. Request đã gửi không thể bị thu hồi; có thể phải xác minh receipt. Safe Stop chỉ ngừng nhận thêm việc và để bước đang chạy kết thúc.
- Phương án → Plan riêng → duyệt Plan → thực thi có giới hạn. Không coi duyệt Plan là quyền publish.
- Giữ QA 01–14, phúc khảo độc lập và kiểm tra payload/đích. QA-15 trước deployment phải NOT_APPLICABLE; dữ liệu PASS cũ chưa đủ chứng minh deployment.
- Quyền người dùng đã chọn: tự gửi WordPress draft/autosave sau QA; không tự publish, không ghi đè bài public. Đây là ngoại lệ ghi hẹp, không phải read-only tuyệt đối.
- Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. Không ghi credential hoặc dữ liệu Google/nội dung riêng vào bộ nhớ này.
- Profile đang dùng theo audit trước: Ollama local viết/phân tích, Groq Free review, SerpApi cho SERP. Không tự chuyển provider trả phí. Không khẳng định quota/kết nối hiện tại từ snapshot cũ.

## Phạm vi sản phẩm đã biết

Đã có: dữ liệu nguồn, audit, cơ hội, Plan, viết/sửa, QA, draft transport, scheduler/recovery. Chưa nghiệm thu một chu trình camera mới đến CMS thật. Cloud chưa triển khai; taxonomy adapter danh mục WooCommerce mới chỉ nghiệm thu MOCK, ghi LIVE bị khóa. Chưa có tạo ảnh AI hoặc Social.

Mục tiêu đứng đầu vẫn là nhóm camera hành trình ô tô, landing `/danh-muc-san-pham/camera-hanh-trinh-o-to/`. Bài hỗ trợ không thay mục tiêu chính. Không hứa top 3 hoặc Google AI citation.

Worker chỉ tồn tại trong tiến trình web sẽ dừng khi server web tắt. Muốn chạy độc lập cần khởi động entry worker riêng; task P1-WORKER-003 không bật tiến trình production hoặc cài dịch vụ/Task Scheduler. Không dùng test mock để kết luận hệ thống đang chạy thực tế 24/7.

Chi tiết nghiệp vụ và phát hiện tại thời điểm quét: `FULL_TOOL_AUDIT_2026-11-12.md`. Chỉ mở đoạn liên quan khi cần; không nạp lại toàn báo cáo mặc định.

## P2-CATEGORY-001 — ranh giới danh mục

`pages/13_SEO_Growth_Center.py` → `services/category_seo.py` → `connectors/woocommerce_categories.py` → `WordPressConnector.category_request`. Không nối scheduler hoặc Agent tools trong task này. Trang dùng theme/sidebar hiện có; mở trang không gọi API hoặc khởi động worker.

- Discovery chỉ nhận đúng hai URL camera/Android Box. REST index → product_cat taxonomy → collection slug → detail/Term ID/link → OPTIONS và capability; không giả định ID, endpoint plugin hoặc quyền Rank Math. Snapshot lưu HTML, metadata/SEO quan sát, indexability kỹ thuật và hash; Google index vẫn UNKNOWN khi chưa kiểm tra.
- Audit tái dùng PageAuditor; GSC daily store và SERP cache được đọc tại máy với provenance/timestamp. Intent là quy tắc ước lượng; CWV/mobile tương tác/cannibalization chưa đủ bằng chứng giữ UNKNOWN.
- Proposal quy tắc dựa facts VERIFIED có provenance và product URL quan sát được. Mô tả cũ giữ làm tiền tố; không thêm CSS/template hoặc tự bịa thông số. Editor tạo identity mới và thu hồi approval cũ. Video/schema chỉ khuyến nghị, chưa ghi.
- QA tái dùng đủ 15 lớp qua `review_context_extra`: metadata, Term ID, proposal/evidence/snapshot hash và tập trường được ràng buộc vào review/cache. Category reviewer chỉ lấy facts VERIFIED có nguồn; luồng bài viết mặc định không đổi. QA14 pending/không có proof đầy đủ chặn duyệt; QA15 trước deployment N/A.
- Bốn bảng cộng thêm: category_snapshots, category_proposals, category_approvals, category_deployments. Không migration SQLite production trong task. Approval theo actor/term/field/value/snapshot/scope/expiry; độc lập approval blog và quyền tự gửi draft.
- Deployment chỉ MOCK: preflight, strong ETag, lease, ledger, receipt và đọc lại từng trường. UNKNOWN/crash cần reconciliation GET-only, không POST retry. Rollback chỉ từ receipt verified, snapshot đúng, QA và consent ROLLBACK riêng. LIVE public writes bị khóa cứng ngay tại transport; không có cờ môi trường để mở.

Hướng dẫn và giới hạn: `docs/CATEGORY_GROWTH_ENGINE.md`. Test fixtures không phải mapping hoặc nội dung production đã được nghiệm thu.

## P3-KEYWORD-001 — keyword evidence và roadmap nháp

`SEO Growth Center` → `ui/keyword_growth.py` → `services/keyword_intelligence.py` → daily `IncrementalSync`, `ContentMatcherService`, `OpportunityScorerService`, `InternalLinkService`, `TaskPlannerService`.

- Phạm vi phân tích mở rộng đúng 5 URL user chỉ định: camera, Android Box, TPMS, phụ kiện VinFast, bơm/kích bình. Không đổi whitelist/transport taxonomy P2, campaign camera hoặc quyền ghi CMS.
- Daily GSC/GA4 dùng property/label/watermark/coverage hiện có. Không fallback legacy aggregates; query variants normalize và aggregate có trọng số. SERP chỉ đọc cache SerpApi verified/chưa hết hạn, không có discovery API hoặc provider mới. Không gửi source/Google data tới AI.
- Các service cũ được thêm phương thức thuần để arbitrary query không phụ thuộc 117 đề tài Content Master. Không gọi routine cũ xóa/rebuild toàn bộ task/link; không tạo keyword research app khác. Scorer tái sử dụng bands position cũ; thành phần thiếu là UNKNOWN/null và có coverage riêng.
- Matcher giữ ranh giới entity/feature/intent; root query gắn pillar đã có bằng chứng. Ranking URL chưa xác minh phù hợp bị giữ AUDIT; mismatch intent/coverage có bằng chứng mới cho phép đề xuất gap. Topic dedup theo intent/model/feature/target; cannibalization là risk cần kiểm tra, không tự redirect/canonical.
- Link service chỉ trả proposal với cả hai endpoint cached 200 còn mới; không sửa HTML/website hoặc ghi vào bảng legacy link. Product link cần đúng mã sản phẩm được đề cập và facts VERIFIED có nguồn.
- Hai bảng cộng thêm: keyword_intelligence_runs (immutable scoped input/report hash) và keyword_editorial_roadmaps (draft plan/hash/approval). Không ghi seo_tasks/Agent steps/approval_queue/draft/scheduler. Roadmap 7/14/30/60/90 ngày giữ daily content cap/dependencies; hết capacity thành backlog.
- Approval roadmap chỉ cho planning, theo actor/hash/source hiện tại/expiry; không phải cấp quyền execute hoặc CMS. Task/link vẫn pending và cần consent riêng. QA01–14, independent review, QA15 sau deployment và tất cả policy cũ giữ nguyên.
- UI bổ sung 5 tab trong trang Growth Center; taxonomy P2 vẫn là 8 tab riêng cho 2 danh mục cũ. Xem trang chỉ đọc snapshot; analyze/roadmap/approval là hành động rõ ràng, không khởi động worker hoặc gọi API.

Chi tiết chính sách, freshness/CTR thresholds và giới hạn: `docs/KEYWORD_INTELLIGENCE.md`.

## P3-AI-SEARCH-002 — AIO evidence và local proposal

`Growth Center` → `ui/ai_search.py` → `services/ai_search.py` → SerpApi **cache**, Keyword Intelligence/cluster, category/crawl snapshots và facts VERIFIED. Phạm vi đúng 5 danh mục P3; whitelist taxonomy P2 không đổi.

- SerpApi parser bổ sung overview_state/references_complete/device/source_engine, giữ organic API/quota/cache key hiện có. Không follow page_token/provider URL. Missing overview/refs không phải absence; AI Mode chưa tích hợp nguồn đo, NOT_SUPPORTED.
- ai_search_observations gắn query/locale gl-hl/device/time/provider/label/citations/expiry/evidence SHA; index cache idempotent, revalidate hash khi đọc. Cache metadata không làm provider capture cũ thành mới. Tách CACHED/MOCK và nhãn LIVE, không suy organic rank/GSC thành AI visibility.
- Gap chỉ dùng URL trích dẫn thực và cached competitor HTTP proof đúng nhãn/còn mới cho phần nội dung; thiếu evidence giữ UNKNOWN. HTD coverage/FAQ/answer/author/organization/crawl-index là quan sát snapshot, không phải xác nhận E-E-A-T hoặc Google index. Điểm 8 thành phần là work priority, không phải visibility/trust score.
- PageAuditor thêm static schema inspector (syntax/type/duplicate declarations), không đổi native audit. Eligibility/appearance chưa kiểm tra thực giữ UNKNOWN; FAQ rich results đã retired theo policy đối chiếu 12/11/2026. Không chèn JSON-LD hoặc sửa Rank Math/WooCommerce.
- ContentGeneratorService thêm writer fragment thuần, không khởi tạo provider: facts có source, FAQ/bảng/giải thích/link, thiếu video/ca lắp đặt phải bổ sung tư liệu thật. Không sửa các writer method cũ.
- ai_search_proposals lưu HTML/brief/hash/evidence/QA/consent local. Không tạo article_drafts, seo_tasks hoặc legacy approval_queue để tránh đứng vào luồng auto-draft-delivery. UI Approval Center thêm danh sách typed local, không đưa ID proposal vào nút gửi WP.
- Full QA dùng evaluate_15_layers cũ và method đọc proof require_reviewed_evaluation mới: 15 lớp, QA14 persisted complete proof, QA15 predeploy N/A, đúng rules/model/content/evidence. Native QA methods không đổi. Chỉ Groq Free cho hành động QA rõ ràng; missing credential/quota/pending phải chờ, không paid fallback.
- Local consent actor/hash/expiry/evidence không cấp quyền CMS. Handoff sau consent chỉ tạo Category DRAFT mới (mô tả cũ được giữ), cần QA/field approval P2 riêng; có lease và lookup chống trùng. Ba scope chưa mapping P2 tiếp tục local-only, không đoán Term ID.

Hướng dẫn/nguồn chính thức: `docs/AI_SEARCH_GROWTH.md`. Task không đo LIVE, ghi public hoặc khởi động scheduler; không tự nối execution job.

## P4-TRAFFIC-001 — Distribution workspace, local/mock

`Growth Center` → `ui/distribution.py` → `services/distribution.py` → existing keyword/GSC/crawl/facts cache, pure writer/planner extensions, native QA15 + persisted QA14 proof, RuntimeStore lease/control, encrypted connection registry, GA4 parser. Five scopes reuse SCOPES; priority camera → Android → pump/jump-starter → VinFast → TPMS.

- Seven channel-specific local drafts from cached article topic + verified product facts; no model/media generation during draft preparation. Eight tabs added to existing page. No article_drafts, legacy approval_queue, seo_tasks or core schedules/jobs inserted.
- Five additive tables hold immutable input/evidence campaigns, per-item QA/consent/history, channel encrypted secret references, idempotent receipts and scoped attribution snapshots. Production DB was not migrated by this task.
- Channel status CONNECTED is MOCK-only with explicit capability/account/permission proof and expiry. Defaults NOT_CONNECTED; Groups/partner API adapter NOT_SUPPORTED. LIVE publisher/OAuth/mail transport intentionally absent; manual draft export remains available.
- Distribution QA packet includes actual source, exact outbound payload, CTA/facts and current binding; unchanged native 15-layer pipeline, independent complete QA14 proof and QA15 predeployment N/A. Consent separately binds actor/channel/account/hash/source/metadata/connection/destination/slot/expiry and action. Local plan/CMS consent cannot authorize publication.
- Mock due runner is explicit/bounded, never attached to production scheduler. RUNNING/emergency/lease checks gate sends, UNIQUE item receipt + frozen request fence retries, ambiguous result → NEEDS_RECONCILIATION/readback only; no blind write after crash.
- GA4 export parser uses session source/medium/campaign/content/landing/channel/date. IMPORTED/MOCK ingestion only; snapshots carry immutable hashes and UTC capture times. Latest complete report replaces each overlapping day, including zero days; missing/corrupt reports stay NOT_VERIFIED. Organic Google/social/video/referral/email/direct/paid remain separate. No causal uplift claim or visits/events generated.

See `docs/TRAFFIC_DISTRIBUTION.md` for UI workflow, official API blueprint limitations, permission/asset/consent requirements and rollback boundaries.

## P5-GROWTH-001 — Cached descriptive growth measurement

Growth Center → ui/growth_measurement.py → services/growth_measurement.py → IncrementalSync GSC coverage, KeywordIntelligence weighted aggregate/snapshot, DistributionAttribution GA4 scoped windows, AISearchGrowth observations and CategoryGrowth cached snapshot. No external acquisition or execution adapter is introduced.

Three additive tables: growth_baselines (immutable hash/scope/dates/source/segment/metrics/evidence), growth_comparisons (aligned before/after, confounders, descriptive trends and pending replan proposals), growth_experiments (immutable binding, measurement-only approval, verified mock deployment receipt/hash, outcome). Total schema now 61 tables. No legacy approval/job/draft/schedule inserts.

GSC web/ALL-device/ALL-country only; unsupported segmentation rejected. Coverage must exist for every date, oldest refresh determines freshness. Query-row metrics do not pretend to be full property totals. GA4 retains channel/property/campaign scope and key-event UNKNOWN when not configured. Source counts never mixed. AI Mode and AI conversion attribution unsupported; cited evidence remains observational.

Eight new tabs coexist with category/keyword/AI/distribution (36 total on camera/Android page). UI explicit baseline/compare/experiment consent only; no scheduler start, model call, publish or live receipt bypass. Replan outputs retain risk, hypothesis, dependencies and separate approval; do not replace an approved roadmap. Minimum-sample gates and no-control warnings prevent causal/AB claims.

See docs/GROWTH_MEASUREMENT.md and logs/p5_growth_001_results.json. LIVE deployment receipt integration and live performance acceptance remain separate work.

## P6-LIVE-001 — Read-only acceptance snapshot

No runtime architecture/source changes. Existing P5 source was revalidated; one full offline run and a separate continuous fixture/readback/restore drill establish VERIFIED_LOCAL only. Production immutable DB integrity OK, but 16 required P2–P5 tables absent (61 declared required tables; 47 total table entries including internal tables). Opening UI calls init_db, so migration/cutover needs separate backup/rehearsal/approval before any production app start. Actual UI/worker health and Docker final image remain NOT_VERIFIED. No LIVE API authorization/calls in P6. Category LIVE transport hard-disabled, distribution LIVE publishers/Growth LIVE receipt absent. All external write NO-GO. See docs/P6_ACCEPTANCE_REPORT.md, readiness matrix and rollout plan; no stage/job/next task started.

## P7-DB-001 — Current-production migration rehearsal

No runtime architecture changes. Runtime DB resolved via normal core.config settings; production read-only Online Backup into a new ACL-restricted backup directory. Current-copy init_db twice adds the 16 missing P2–P5 tables and matches reference constraints/indexes. Production still unmigrated. user_version remains 0 (no numbered migration ledger); source/schema hashes identify actual version. All old business fields/counts preserved except websites.updated_at seed; SQLite AUTOINCREMENT may advance on conflicted seed inserts. Schema/business-data idempotency is distinct from byte/no-op idempotency. Backup/restore, private WAL concurrent writer and three-page startup tested without scheduler/API. See docs/P7_DB_MIGRATION_REPORT.md and P7_PRODUCTION_CUTOVER_PLAN.md; approval required before maintenance/cutover or any production write.

## P7-DB-002 — PREFLIGHT ONLY, cutover BLOCKED

No runtime/schema changes or new production backup. Read-only current path/schema/journal/trigger/ACL/disk snapshot; production still missing 16 tables, user_version0, delete journal. Host process basic snapshot available but CIM/Task Scheduler/DB handle attribution NOT_VERIFIED; effective operator write rights/quiescence unverified. Schema-only feasibility on historical backup temp copy preserves all old metadata and is byte-noop second run; no production executor exists. Separate P7-DB-003 task proposal NOT_STARTED. Pending exact-path/source/spec/hash/runbook approval template has null operator/window/expiry/executor and cannot authorize execution. Startup init_db seed side effects remain a separate decision. See docs/P7_DB_002_PREFLIGHT_REPORT.md and cutover runbook. No stop/backup/migrate/restart/rollback/LIVE/next task.

## P7-DB-003 — Copy-only schema executor implemented

Explicit authorization in P7-DIAG-001 supersedes historical NOT_STARTED proposal. core/schema_only_migration.py imports only schema definitions/stdlib, never DatabaseManager/config/init_db/worker. Owns newly created verified-backup copies in private roots, binds file identity/plan/source/DDL/data/schema hashes and expiring COPY_ONLY consent. Dry-run default; transaction CREATE-only + authorizer and postvalidation preserve every old value including timestamp/sequence, with rollback before commit on failure/expiry. In-memory receipt fences second apply; unknown process/restart cannot adopt existing file. No production executor or CLI, no current approval template modification. App startup seed policy remains unchanged/separate. See docs/P7_DB_003_SCHEMA_ONLY_EXECUTOR.md and logs/p7_db_003_results.json; current task P7-DB-003 is implemented on copies, not P7-DB-002 preflight.

## P7-DB-004 — REVIEW_FAILED, source unchanged

Fresh review identified confirmed prepare-copy and apply file identity check-to-open races F1/F2. Protected fake-production temp sentinels/clones were overwritten/migrated via target alias replacement; real production untouched. Normal copy data/metadata/sequence/constraints/idempotency PASS and one full994 PASS do not establish no unwanted production write. Dry-run stale preview F3; copy envelope lacks production operator/window/fresh-backup/writers/scheduler/authenticated gate (L1). All write/cutover safety acceptance withdrawn pending separate fix/review; module remains unchanged for reproducible evidence. P7-DB-005 fix proposal only, NOT_STARTED. See docs/P7_DB_004_INDEPENDENT_REVIEW.md and logs/p7_db_004_results.json. No production execution/approval change.

## P7-DB-005 — Identity-bounded remediation / PARTIALLY_FIXED

core/sqlite_file_identity.py pins Windows local-NTFS source/CREATE_NEW copy and ancestors for lifetime, denies write/delete sharing, checks handle identity/reparse/nlink/sidecars and fails closed elsewhere. core/schema_only_migration.py never passes a filesystem path to SQLite: verified same-handle bytes→deserialize memory→backup/migrate memory→serialize→same-handle write/flush/readback. No DB path reopen or sidecar write; no init_db/seed. Whole-operation nonblocking guards reject concurrent/reentrant executor and pin calls, resolving independently discovered C1 shared-pointer corruption. Copy grant binds operator/window/expiry/identity/manifest/verified-copy-backup and stopped-state/rollback attestations; production_gate ALWAYS BLOCKED even with flags true.

F1/F2 closed for writes to original owned identity, F3 fresh dry-run fixed; independent REVIEW_PASS_COPY_IDENTITY_ONLY, overall PARTIALLY_FIXED because new hardlink alias/privileged namespace promotion is not globally prevented. Physical copy write can fail nonatomically: quarantine/revoke, no receipt/restart adoption, restore only new copy from intact backup. Windows/NTFS/256MiB/image API constraints; no production capability or approval. Initial full interrupted for C1 is INCOMPLETE; final full1032 PASS is separate complete run, no stitching. See docs/P7_DB_005_IDENTITY_FIX_REPORT.md and independent evidence. No cutover or next task started.

## P7-DB-006 — Immutable input and new generation, production BLOCKED

Selected B safe subset: prepare verifies/backs up in memory, CREATE_NEW input then API seal; plan/copy approval binds explicit output path, input identity/hash and DDL/source hashes. Schema-only memory transaction serializes only into a new retained CREATE_NEW output, FlushFileBuffers/readback/schema/data/FK checks precede API seal and live-instance receipt. Input never overwritten, output production role denied even if absent, replay checks both artifacts. read_output requires same-instance capability. No rename/replace, durable receipt/restart adoption, production commit or rollback API. Exceptions revoke capability and retain untrusted orphans; restore means a new owned copy from verified backup. Nine real process-exit boundaries preserve input/backup. Hardlink aliases can still observe generation bytes before rejection; global N1 HIGH OPEN, host/power-loss durability unverified; overall safety BLOCKED. See docs/P7_DB_006_CRASH_SAFE_ARCHITECTURE.md.

## P7-DB-007 — N1 OPEN, C conditional deployment decision

Runtime remains P7-DB-006; no ineffective path/identity polling layer added. Native fixture proves actual generation bytes readable through alias before postwrite validation/receipt; source/input aliases never receive new schema. Alias added after final validation can coexist with returned copy receipt; later read_output rejects it. Neither receipt nor SQLite maintenance lock proves namespace isolation. Production architecture C selected as DESIGN ONLY: offline candidate under distinct trusted OS SID/private pre-created ACL namespace, independently verified quiescence/fresh backup, separately approved controlled deployment and rollback. No new deployer/config switch/production commit implemented. Original universal N1 HIGH stays OPEN; effective ACL/handle isolation, host power-loss and production handoff/restore unverified; NO-GO. See docs/P7_DB_007_HARDLINK_CUTOVER_DECISION.md.

## FINAL TASK 1/2 — C offline readiness conclusion, NO-GO

No runtime executor change or new phase. Test-only Windows staging creates protected operatorSID+SYSTEM DACL before artifacts, verifies actual parent/attacked-file descriptors/inheritance. Anonymous token is real(type2/level2), reversion verified, but public controls also denied: effective isolation INCONCLUSIVE. Same-SID independent child creates alias and reads516096 migrated bytes under that DACL; N1HIGH OPEN. Offline native SQLite schema16/OnlineBackup/data-metadata-sequence integrity/idempotency/restore/rollback and process-crash fixtures PASS; SQLFULL is pagequota and restore denial is sharing denial, not broader power-loss or distinct-service enforcement. C operational runbook finalized; production deployment/restore not executed or accepted. Exact operator prerequisites in docs/FINAL_TASK1_OFFLINE_READINESS.md. Stop, do not start task2.

## FINAL TASK 2/2 — GO_LOCAL bounded cache; no LIVE GO

Application runtime unchanged. Acceptance-only prep reads SHA-verified historical backup, OnlineBackups to TEMP and adds16tables in copy without init_db/production access. Existing offline recovery wrapper prevents dotenv override, strips credentials, disables WP draft exception/autonomous and network; no worker/scheduler. Keyword/AI Search/Growth engines run on stored REAL-labelled cache for2URLs, local proposals endREVIEW_PENDING with QA14NOT_VERIFIED/QA15NOT_APPLICABLE. Category mapping absent; separate mock positive control reachesHumanAPPROVAL_PENDING without approval/deploy. GO_LOCAL only for this process/copyharness. GSC/GA4/WP/CompetitorLIVE_NOT_VERIFIED; Category/QA14/TrafficDistributionpublic BLOCKED; noREADY_READ_ONLY withoutfreshauthorizedAPIproof. ProductionwriteNO_GO retained. Report docs/FINAL_TASK2_LIVE_READ_ONLY_ACCEPTANCE.md; stop, no next task.

## LIVE READ-ONLY acceptance preparation (no new phase)

Isolated encrypted profile/token/client copy and verified SQLite backup copy; dotenv override trapped before config import, DB/secrets/logs/exports rebound, SQLite outside session denied. Default-deny socket/DNS/Session.send; bounded approved private transport only. WP GET-only verified taxonomy parser avoids native OPTIONS; write capabilities false. Scope2RO,18requests,2krows/source,04-10Nov2026,25s child requestwatchdog/600s session/30min grant. F1deadline-cleanup and F2body-channel bypass reproduced and fixed;43PASS/independentPREAPPROVAL_READY. Actualoperatorartifact PENDING, zeroLIVE, no executionclaim. Wait for separate operatorgrant; no reviewer/publish/productionwrite authority.

## LIVE read-only acceptance conclusion — 2026-11-14

The preceding paragraph records the historical preparation state. The operator subsequently granted the exact c776d6aa…be8fc3a plan; the isolated runner executed once with an immutable execution claim. Only OAuth refresh POST and WP users/me GET were reserved; neither recorded an HTTP response. GSC/GA4/WP remain BLOCKED, taxonomy and LIVE SEO E2E unverified, QA14 NOT_VERIFIED with no reviewer authority. No API-derived account/property proof exists; a template account_basis string in raw output must not be treated as verification. No cache fallback is accepted as fresh LIVE evidence. Application runtime unchanged; protected production file hashes unchanged. GO_LOCAL remains limited to the earlier cache-copy harness; no GO_LIVE_READ_ONLY and no production write. No retry or next task is authorized by this exhausted one-execution packet. Report: docs/LIVE_READ_ONLY_ACCEPTANCE_REPORT.md.


## Local test recovery - 16 Nov 2026

Source moved to D:\htd-seo-ai-command-center. Offline child now owns a fresh pytest basetemp beneath its isolated DB session; host PYTEST_ADDOPTS cannot override it. Existing shared pytest-of-Admin ACL/history unchanged. Full offline budget is finite120s/module,1800s total (historical59modules took700.83s). Application runtime, WordPress transport and migration executors unchanged. Regression red1fail/green6pass; actual batch/full remain blocked by automatic safety review while the separately running production worker/scheduler updates heartbeats. Need operator safe shutdown and verified integration tests; no GO_LIVE or production-write acceptance.


## 23 November 2026 — local manual operations

Active local flow: Windows launcher → read-only startup preflight → Streamlit Windows selector entry → scoped Agent Plan → writer/QA jobs → local human approval → ZIP handoff. Manual profile blocks every WordPress draft transport; local approval never grants CMS authority. See OPERATIONS_WINDOWS.md and current acceptance report.
