# Phase 02.1 — Ổn định và phục hồi regression

Phạm vi là nhánh **feature/htd-backlink-engine**, từ **9280cbe**. Phase 02 được giữ trên working tree. Main và database sản xuất nằm ngoài phạm vi thay đổi.

| Nhóm từ full regression Phase 02 | Ca | Root cause và xử lý |
|---|---:|---|
| Content Master, module 01/05/08/09/10/11/12/13/14/20/39 | 35 | File **HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx** vắng mặt. Tạo workbook 7 sheet, 117 chủ đề, cùng hợp đồng nhóm 83/18/10/6 và Prompt Master B2. Chủ đề mẫu bao phủ NEW, UPDATE, MERGE_REVIEW, HOLD, so sánh, tương thích và chẩn đoán. |
| Catalog, module 02 | 1 | File **MASTER_PRODUCT.xlsx** vắng mặt. Tạo workbook 32 sheet, 29 model test, trên 700 facts, ma trận **DANH MỤC** và provenance tại ô **G4**. Bổ sung thông số và URL mà bộ QA đang kiểm tra theo các hợp đồng đã ghi trong source/test. |
| Sitemap, module 03 | 1 | File **sitemap_snapshot.md** vắng mặt. Tạo bảng Markdown 182 URL, có trang trụ, URL UPDATE, cặp URL cạnh tranh và URL riêng cho dữ liệu tổng hợp. |
| 36 · test_display_uses_latest_result_and_real_blocked_dependency | 1 | Source hiển thị bước Guided SEO chưa từng có job ở đầu bảng, làm lệch các hàng và sai trạng thái đọc từ hàng 0. Chỉ hiển thị bước này khi đã có job. Cùng thay đổi giữ nguyên lịch sử khi một job Guided tồn tại. |
| 37 · test_visual_board_shows_six_cards_actual_provider_block_and_no_fake_percentage | 1 | Cùng nguyên nhân source. Bước tùy chọn chưa chạy làm số thẻ và mẫu số tiến độ tăng lên 7. Sửa ở snapshot dùng chung, giữ nguyên UI của bước đã chạy. |
| 68 · test_request_is_idempotent_and_never_runs_reads_before_explicit_start | 1 | Fixture parent sai schema (*) |
| 68 · test_one_job_reads_site_builds_report_and_plan_without_scheduling_or_writing | 1 | Fixture parent sai schema (*) |
| 68 · test_empty_sitemap_is_partial_and_does_not_block_other_evidence | 1 | Fixture parent sai schema (*) |
| 68 · test_changed_parent_binding_never_calls_read_tools | 1 | Fixture parent sai schema (*) |
| 68 · test_stop_between_stages_does_not_continue_to_landing | 1 | Fixture parent sai schema (*) |
| 68 · test_guided_ui_stays_on_agent_and_shows_only_required_input_after_work | 1 | Fixture parent sai schema (*) |

(*) Test data chèn **agent_requests** thiếu **analysis_job_id**, **created_at** và **updated_at**. Dựng analysis job hoàn tất và gắn ID/thời điểm cùng request. Giữ ràng buộc schema và các assertion.

Git chỉ có commit nền, không có lịch sử theo dõi ba file mẫu. Kiểm tra tên mục trong hai checkpoint ZIP cũng không tìm thấy chúng. Dữ liệu được tái tạo bằng **tests/fixtures/legacy_samples.py** từ schema importer, ví dụ trong test và hợp đồng source. Workbook, Markdown và bản sao hai CSV demo chỉ sinh trong thư mục tạm của pytest. Không nạp dữ liệu khách hàng hay đọc file khóa.

## Dữ liệu Backlink qua phiên và restart

| Chế độ | Đường dẫn và vòng đời |
|---|---|
| **FIXTURE** | Mặc định. Mỗi phiên Streamlit có SQLite tạm. Rerun cùng phiên giữ dữ liệu. Phiên mới hoặc restart tạo store tạm mới. |
| **LOCAL_PERSISTENT** | Bật bằng **HTD_BACKLINK_LOCAL_PERSISTENT=1** trong tiến trình local. Dữ liệu nằm ở **data/backlink_local/backlinks.sqlite3**, đã được Git ignore. Mở trang lại sẽ hiển thị kết quả gần nhất theo keyword và URL đích. Dùng **Kết quả đã lưu** để mở run khác. |
| **PRODUCTION** | Module Backlink không có adapter cho DB sản xuất. Không đăng ký migration Backlink vào luồng khởi tạo của ứng dụng chính. |

Local adapter tái sử dụng DatabaseManager, FK và SQLite timeout. Bootstrap lấy khóa **BEGIN IMMEDIATE**, ghi schema Backlink, bảng audit và **application_id** trong một giao dịch. Mỗi lần mở kiểm tra version và identity. Adapter từ chối SQLite ngoại lai, symlink/junction, hardlink và sidecar không phù hợp. Thư mục local cần nằm dưới quyền quản lý của người vận hành, tránh cấp quyền ghi cho tác nhân không tin cậy đang chạy cùng máy.

Chiến dịch được phân vùng theo **keyword + URL đích**. Dataset, đối thủ, snapshot, claim và các lần quan sát được lưu theo run. Cùng một import được gửi lại cho cùng scope chỉ tạo một run và một audit event. Claim giữ cặp nguồn–đích duy nhất trong một run, kèm các biến thể anchor/rel. Cặp URL xuất hiện ở snapshot khác được giữ cho lịch sử. Backup và restore dùng SQLite backup API và đã thử trên bản sao fixture. Nhãn nguồn **FIXTURE/MOCK/IMPORTED** độc lập với chế độ lưu **LOCAL_PERSISTENT**.

Để dùng, mở ứng dụng bằng hướng dẫn local trong báo cáo Phase 02 và đặt **$env:HTD_BACKLINK_LOCAL_PERSISTENT = '1'** trước lệnh Streamlit. Dùng **Export CSV** cho bản xuất di động. Tùy chọn này giữ dữ liệu trên máy, không bật crawler LIVE, AI hay paid API.

## Diff và commit đề xuất

| Nhóm | File để review |
|---|---|
| Khôi phục tests cũ | **tests/conftest.py**, **tests/fixtures/legacy_samples.py**, hai **tests/fixtures/demo_*.csv**, **tests/test_06_gsc_ga4_connectors.py**, **tests/test_20_real_streamlit_smoke.py**, **tests/test_36_workflow_progress.py**, **tests/test_68_guided_seo.py**, **services/workflow_status.py** |
| Backlink và lưu local | **core/backlink_schema.py**, **core/backlink_storage.py**, **core/backlink_urls.py**, **services/backlink_discovery.py**, **services/backlink_evidence.py**, **connectors/backlink_http.py**, **connectors/backlink_providers.py**, **pages/14_Backlink_Discovery.py**, **ui/backlink_discovery.py**, **ui/sidebar.py** |
| Kiểm thử và cách ly | **scripts/recovery_verify.py**, **tests/test_69_backlink_http.py**, **tests/test_70_backlink_discovery.py**, **tests/test_71_backlink_persistence.py** |
| Báo cáo | Các báo cáo Phase 01/02 đang có trong **docs/backlink_engine/** và ba tài liệu tạo/cập nhật theo yêu cầu Phase 02.1 |

Commit message đề xuất **Stabilize HTD backlink discovery and recover offline regressions**. Working tree dành cho review, chưa stage, commit hay push.

[Kết quả kiểm thử](PHASE_02_1_TEST_REPORT.md) · [Quyết định nghiệm thu](PHASE_02_GO_NO_GO.md)
