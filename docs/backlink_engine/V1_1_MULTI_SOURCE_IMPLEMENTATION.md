# HTD Backlink Engine Pro V1.1 — Triển khai

## Checkpoint V1.0

Preflight trên `feature/htd-backlink-engine`, HEAD, main và origin/main cục bộ đều ở `9280cbe747fe45503179a8fbebde9a43d3ccda98`. Index trống. Danh sách chụp trước khi sửa V1.1 gồm 96 đường dẫn (13 tracked sửa, 83 untracked). 60 file ngoài tài liệu khớp byte với manifest hồi quy 267 đầu vào. 36 tài liệu Backlink thuộc các phase V1.0 và nghiệm thu. Đối chiếu tên file, kiểu file, fixture tổng hợp, giới hạn kích thước và các mẫu private key/token phổ biến. Báo cáo và ledger vận hành V1.0 giữ nguyên. Loại toàn bộ .env thật, secret/OAuth, dữ liệu khách, SQLite/sidecar, cache, venv, log và backup. Hai fixture CSV kiểm thử có tên trong allowlist.

Commit đề xuất `feat(backlink): checkpoint HTD Backlink Engine Pro v1.0 and live acceptance`. Đây là manifest để tạo checkpoint từ snapshot V1.0, cần duyệt riêng trước stage/commit. Khi đã có thay đổi V1.1, các phiên bản file giao nhau phải lấy từ snapshot V1.0, không stage cả working tree.

<details><summary>96 đường dẫn checkpoint V1.0</summary>

```text
connectors/backlink_http.py
connectors/backlink_providers.py
connectors/backlink_publish_mock.py
core/approvals.py
core/backlink_campaign_schema.py
core/backlink_editorial_schema.py
core/backlink_pilot.py
core/backlink_pilot_schema.py
core/backlink_pilot_scope.py
core/backlink_schema.py
core/backlink_storage.py
core/backlink_urls.py
core/backlink_win32.py
core/config.py
core/schedule_time.py
core/scheduler.py
docs/backlink_engine/FIRST_LIVE_PILOT_REPORT.md
docs/backlink_engine/LIVE_ACTIVATION_READINESS.md
docs/backlink_engine/LIVE_DASHBOARD_INTEGRATION.md
docs/backlink_engine/LIVE_OPERATIONAL_ACCEPTANCE.md
docs/backlink_engine/LIVE_PILOT_APPROVAL_REQUEST.md
docs/backlink_engine/LIVE_PILOT_RECOVERY_REPORT.md
docs/backlink_engine/LIVE_PILOT_RUNBOOK.md
docs/backlink_engine/PHASE_01_ARCHITECTURE.md
docs/backlink_engine/PHASE_01_AUDIT.md
docs/backlink_engine/PHASE_01_GO_NO_GO.md
docs/backlink_engine/PHASE_02_1_STABILIZATION.md
docs/backlink_engine/PHASE_02_1_TEST_REPORT.md
docs/backlink_engine/PHASE_02_2_SECURITY_REMEDIATION.md
docs/backlink_engine/PHASE_02_2_TEST_REPORT.md
docs/backlink_engine/PHASE_02_3_TEST_REPORT.md
docs/backlink_engine/PHASE_02_3_TOCTOU_REMEDIATION.md
docs/backlink_engine/PHASE_02_GO_NO_GO.md
docs/backlink_engine/PHASE_02_IMPLEMENTATION.md
docs/backlink_engine/PHASE_02_TEST_REPORT.md
docs/backlink_engine/PHASE_03_GO_NO_GO.md
docs/backlink_engine/PHASE_03_IMPLEMENTATION.md
docs/backlink_engine/PHASE_03_LIVE_PILOT_PROPOSAL.md
docs/backlink_engine/PHASE_03_TEST_REPORT.md
docs/backlink_engine/PHASE_04_GO_NO_GO.md
docs/backlink_engine/PHASE_04_IMPLEMENTATION.md
docs/backlink_engine/PHASE_04_TEST_REPORT.md
docs/backlink_engine/PHASE_05_GO_NO_GO.md
docs/backlink_engine/PHASE_05_IMPLEMENTATION.md
docs/backlink_engine/PHASE_05_TEST_REPORT.md
docs/backlink_engine/PHASE_06_FINAL_ACCEPTANCE.md
docs/backlink_engine/PHASE_06_GO_NO_GO.md
docs/backlink_engine/PHASE_06_TEST_REPORT.md
docs/backlink_engine/QA15_INDEPENDENT_REVIEW.md
docs/backlink_engine/RELEASE_MANIFEST.md
docs/backlink_engine/SECOND_LIVE_PILOT_REPORT.md
docs/backlink_engine/USER_GUIDE_VI.md
pages/14_Backlink_Discovery.py
scripts/offline_guard.py
scripts/recovery_verify.py
scripts/run_backlink_scheduler.py
services/backlink_campaign.py
services/backlink_campaign_queue.py
services/backlink_discovery.py
services/backlink_editorial.py
services/backlink_evidence.py
services/backlink_growth.py
services/backlink_intelligence.py
services/backlink_monitoring.py
services/backlink_outreach.py
services/backlink_pilot_dashboard.py
services/backlink_pilot_observations.py
services/backlink_publication.py
services/content_generator.py
services/workflow_status.py
tests/conftest.py
tests/fixtures/demo_ga4_landing.csv
tests/fixtures/demo_gsc_queries.csv
tests/fixtures/legacy_samples.py
tests/test_06_gsc_ga4_connectors.py
tests/test_20_real_streamlit_smoke.py
tests/test_36_workflow_progress.py
tests/test_68_guided_seo.py
tests/test_69_backlink_http.py
tests/test_70_backlink_discovery.py
tests/test_71_backlink_persistence.py
tests/test_72_backlink_security_hardening.py
tests/test_73_backlink_dns_deadline.py
tests/test_74_backlink_toctou.py
tests/test_75_backlink_intelligence_monitoring.py
tests/test_76_backlink_editorial_publishing.py
tests/test_77_backlink_campaign_automation.py
tests/test_78_backlink_release_acceptance.py
tests/test_79_backlink_live_pilot.py
tests/test_80_backlink_pilot_recovery.py
ui/backlink_campaign.py
ui/backlink_discovery.py
ui/backlink_editorial.py
ui/backlink_intelligence.py
ui/backlink_pilot.py
ui/sidebar.py
```

</details>

Snapshot kiểm tra nội dung lưu dưới thư mục ignored logs/backlink_v1_0_checkpoint_20261130. SHA-256 archive 86bdaaaea2725fd502ec3be727c716e1908c058d535ab6d87c924af4f1053c86. Manifest file kèm theo ghi SHA-256 từng đường dẫn.

## Luồng V1.1

| Điểm tích hợp | Hành vi |
|---|---|
| `connectors/backlink_sources.py` | Registry provider, health, quota metadata và adapter CSV/JSON. Reuse Claim, parser CSV và guard URL/evidence hiện hữu. Input, dòng và format giới hạn. |
| `services/backlink_multi_source.py` | Gắn scope, chuẩn hóa date/provenance, transaction, idempotency, dedup URL/domain, giữ các anchor/nguồn mâu thuẫn và so sánh các mẫu cùng provider. Dùng scoring HTD, review intent tiếng Việt, và trạng thái monitor hiện hữu. |
| `core/backlink_source_schema.py` | Hai bảng additive chỉ tạo khi nhập file qua engine Backlink. Khóa batch/evidence giữ ổn định qua restart. Render ban đầu chỉ đọc, không sửa legacy hay ledger pilot. |
| `ui/backlink_sources.py` + `pages/14_Backlink_Discovery.py` | Thêm tab nguồn, truy vấn, cơ hội, bằng chứng, gap và phục hồi trên trang Streamlit cũ. CSV chống công thức. UI cho chọn source để xem manifest trước khi duyệt. |
| `core/backlink_pilot_scope.py`, `core/backlink_pilot.py`, `connectors/backlink_http.py` | Giữ nguyên các guard V1.0. Proposal tái sử dụng PilotPlan. Khi có phê duyệt mới, quy trình vận hành sẽ bind SQLite và dùng fetcher hiện hữu. Scheduler và publisher giữ nguyên; module V1.1 không tạo job ngoài. |

Google/Bing có thể cung cấp **OBSERVED_BACKLINK** khi file ghi rõ cặp trang nguồn/đích. Mục chỉ có domain hoặc thiếu đích giữ trạng thái thận trọng. Dữ liệu SearXNG/Brave là kết quả tìm kiếm hoặc nguồn tiềm năng. Common Crawl ghi cạnh domain. OSM ghi doanh nghiệp. Cùng URL giữ một mục tổng hợp, các dòng quan sát và nguồn được giữ riêng. Các nhãn MOCK/FIXTURE của monitor và LIVE của pilot V1.0 giữ nguyên. Dữ liệu bên ngoài được hiển thị như văn bản và không cấp quyền cho tool hoặc AI. Các số điểm là tín hiệu nội bộ HTD dựa trên nội dung có sẵn. Không suy diễn DA/DR, traffic, thứ hạng hay trạng thái Google index.

Chiến dịch P1 Camera hành trình ô tô và P2 Android Box ô tô đều có truy vấn công nghệ, review, lắp đặt, phụ kiện, cộng đồng, gara, đại lý, thương hiệu và tài nguyên/đối tác. Người dùng có thể thêm tên sản phẩm hay bài lắp đặt đã xác nhận. Kết quả gap chỉ diễn giải thiếu trong mẫu so sánh. Broken/lost dùng bằng chứng monitor MOCK hiện có với trạng thái phân biệt, chưa xác nhận LIVE.

Hai chức năng còn chờ triển khai/duyệt là transport provider LIVE và xác minh tập source LIVE. Các URL discovery không tự đi vào allowlist. [Ma trận](V1_1_PROVIDER_MATRIX.md) · [Đề xuất pilot](V1_1_BACKLINK_PILOT_APPROVAL.md)
