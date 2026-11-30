# Manifest phát hành HTD Backlink Engine Pro V1.1

**READY_FOR_APPROVAL** trên nhánh `feature/htd-backlink-engine`. Base `7cef9e15685d8a7b968b7e85b183b2252c4d8f17`. Index rỗng. Danh sách chính xác gồm **35 file** dưới đây. Thông điệp đề xuất `feat(backlink): finalize HTD Backlink Engine Pro v1.1 operational release`.

## File xin duyệt

- `connectors/backlink_live_provider.py`
- `connectors/backlink_sources.py`
- `core/backlink_discovery_scope.py`
- `docs/backlink_engine/FINAL_ACCEPTANCE_REPORT.md`
- `docs/backlink_engine/FINAL_DISCOVERY_RECOVERY.md`
- `docs/backlink_engine/FINAL_OPERATIONAL_RELEASE.md`
- `docs/backlink_engine/MANAGEMENT_REPORT_20261130.md`
- `docs/backlink_engine/OPERATIONAL_RELEASE_STATUS.md`
- `docs/backlink_engine/RELEASE_MANIFEST.md`
- `docs/backlink_engine/SEARXNG_DEPLOYMENT_REPORT.md`
- `docs/backlink_engine/STAGE_A_LIVE_DISCOVERY_REPORT.md`
- `docs/backlink_engine/STAGE_A_REAL_OPPORTUNITIES.md`
- `docs/backlink_engine/STAGE_B_VERIFICATION_APPROVAL.md`
- `docs/backlink_engine/TAVILY_LIVE_APPROVAL.md`
- `docs/backlink_engine/TAVILY_LIVE_DISCOVERY_REPORT.md`
- `docs/backlink_engine/TAVILY_SETUP_VI.md`
- `docs/backlink_engine/USER_OPERATION_GUIDE_VI.md`
- `docs/backlink_engine/V1_1_DISCOVERY_APPROVAL.md`
- `docs/backlink_engine/V1_1_GO_NO_GO.md`
- `docs/backlink_engine/V1_1_LIVE_DISCOVERY_GO_NO_GO.md`
- `docs/backlink_engine/V1_1_LIVE_DISCOVERY_IMPLEMENTATION.md`
- `docs/backlink_engine/V1_1_LIVE_DISCOVERY_TEST_REPORT.md`
- `docs/backlink_engine/V1_1_PROVIDER_SETUP_VI.md`
- `pages/14_Backlink_Discovery.py`
- `scripts/backlink_discovery_pilot.py`
- `services/backlink_editorial.py`
- `services/backlink_live_discovery.py`
- `services/backlink_multi_source.py`
- `services/searxng_deployment.py`
- `tests/test_76_backlink_editorial_publishing.py`
- `tests/test_82_backlink_live_discovery.py`
- `ui/backlink_discovery.py`
- `ui/backlink_editorial.py`
- `ui/backlink_intelligence.py`
- `ui/backlink_live_discovery.py`

Preflight file list và mẫu token đạt. Loại `.env`, credential, OAuth, SQLite, logs, dữ liệu khách, file tạm và venv. Không có dependency mới hoặc migration production trong phạm vi. Cần phê duyệt riêng trước khi stage, commit hoặc push. [Báo cáo vận hành](FINAL_OPERATIONAL_RELEASE.md)

## Phạm vi lưu trữ V1.0

### Manifest phát hành HTD Backlink Engine Pro V1.0

**Ứng viên local** trên nhánh `feature/htd-backlink-engine`, mốc `9280cbe747fe45503179a8fbebde9a43d3ccda98`. Phạm vi đề xuất gồm 87 đường dẫn trong working tree, với 13 file tracked đã sửa và 74 file mới. Index còn trống. Preflight kiểm tra tên file và các mẫu khóa phổ biến. Lệnh chạy, hash và testcase nằm trong [báo cáo readiness](LIVE_ACTIVATION_READINESS.md).

## Danh sách đề xuất

| Nhóm | File |
|---|---|
| Connector | `connectors/backlink_http.py`, `backlink_providers.py`, `backlink_publish_mock.py` |
| Core và schema | `core/approvals.py`, `config.py`, `backlink_campaign_schema.py`, `backlink_editorial_schema.py`, `backlink_pilot.py`, `backlink_pilot_scope.py`, `backlink_pilot_schema.py`, `backlink_schema.py`, `backlink_storage.py`, `backlink_urls.py`, `backlink_win32.py`, `schedule_time.py`, `scheduler.py` |
| Service | `services/backlink_campaign.py`, `backlink_campaign_queue.py`, `backlink_discovery.py`, `backlink_editorial.py`, `backlink_evidence.py`, `backlink_growth.py`, `backlink_intelligence.py`, `backlink_monitoring.py`, `backlink_outreach.py`, `backlink_publication.py`, `content_generator.py`, `workflow_status.py` |
| UI | `pages/14_Backlink_Discovery.py`, `ui/backlink_campaign.py`, `ui/backlink_discovery.py`, `ui/backlink_editorial.py`, `ui/backlink_intelligence.py`, `ui/sidebar.py` |
| Scripts | `scripts/offline_guard.py`, `scripts/recovery_verify.py`, `scripts/run_backlink_scheduler.py` |
| Test | `tests/conftest.py`, `test_06_gsc_ga4_connectors.py`, `test_20_real_streamlit_smoke.py`, `test_36_workflow_progress.py`, `test_68_guided_seo.py`, các module Backlink `test_69` đến `test_78`, `test_79_backlink_live_pilot.py` và 3 fixture tổng hợp `fixtures/demo_ga4_landing.csv`, `fixtures/demo_gsc_queries.csv`, `fixtures/legacy_samples.py` |
| Tài liệu | 31 file Markdown trong `docs/backlink_engine/`, gồm audit/Go-No-Go Phase 01–06, QA15, hướng dẫn, manifest, runbook, `LIVE_ACTIVATION_READINESS.md` và `LIVE_PILOT_APPROVAL_REQUEST.md`. |

Schema Backlink chỉ chạy qua adapter được cách ly. Các bảng pilot thêm trên `LocalBacklinkDatabase`; phiên bản schema hiện hữu giữ nguyên. Không có migration production trong ứng viên.

## Runtime, dependency và cấu hình

- Đã kiểm tra **Windows 11 AMD64, NTFS, Python 3.13.12, SQLite 3.50.4**. Python cần `datetime.UTC` và `zoneinfo` (3.11+ về mặt API). Combo đã nghiệm thu là bản Windows/Python nêu trên. Streamlit **1.66.1**, pytest **9.2.0**, tzdata **2026.6**, cryptography **50.0.2**, python-dotenv **1.2.4**.
- Dùng `requirements.txt` và cấu hình mẫu `.env.example`, `cloud.env.example`, `pytest.ini` hiện hữu. `pip check` đạt. Không có dependency mới. 23 dependency trực tiếp được rà từ metadata cục bộ và file license của tiktoken. Các license là Apache, BSD hoặc MIT theo khai báo của bản cài. `scripts/run_app.py`, `scripts/launch_app.ps1`, `run_windows.bat` và `kiem_tra_tool.bat` là entry point đã có.
- Kho local không có giấy phép phát hành cấp gốc được xác nhận. Giữ thông báo giấy phép trong `prompts/tokenizers/LICENSE.md` và xác nhận quyền phân phối với chủ repo trước khi phát hành ngoài phạm vi nội bộ đã duyệt.

## Exclusions, rollback và đề nghị commit

- Loại `.env` thật, secret/OAuth token, cookie, credential, dữ liệu khách, DB/sidecar, backup nhạy cảm, `logs/`, cache, venv, ZIP và artefact tạm khỏi danh sách commit/release. Chỉ xuất fixture tổng hợp đã kiểm tra.
- Trước cutover sau này, lưu snapshot SQLite với adapter và ghi ref đã duyệt. Dừng scheduler và publisher trước rollback. Phục hồi snapshot vào workspace mới, kiểm tra integrity/FK, schema, lịch sử và checkpoint rồi quyết định cutover. Rollback trạng thái dữ liệu đã có bằng chứng. Chạy lại binary phát hành cũ chưa được kiểm chứng.
- Cần phê duyệt riêng trước khi stage/commit. Thông điệp đề xuất `feat(backlink): release HTD Backlink Engine Pro v1.0 local`.

[Nghiệm thu](PHASE_06_FINAL_ACCEPTANCE.md) · [Go/No-Go](PHASE_06_GO_NO_GO.md) · [Runbook LIVE](LIVE_PILOT_RUNBOOK.md) · [Phạm vi xin duyệt](LIVE_PILOT_APPROVAL_REQUEST.md) · [Hướng dẫn Windows](USER_GUIDE_VI.md)
