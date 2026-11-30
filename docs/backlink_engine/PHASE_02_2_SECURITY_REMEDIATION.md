# Phase 02.2 — Security hardening và QA15 remediation

**feature/htd-backlink-engine · baseline 9280cbe.** Phạm vi gồm hai blocker QA15 và deadline DNS. Các test dùng SQLite canary, dữ liệu tổng hợp và HTTP/DNS mock.

| Finding | Trạng thái | Root cause, mã sửa và bằng chứng |
|---|---|---|
| QA15-01 · High | **FIXED** | Adapter chưa đối chiếu đường dẫn DB chính trước khi mở kết nối. **core/backlink_storage.py** dùng **_protect_application_db()**, **_hold_paths()**, **_resolve_active_db_path()** để so đường dẫn tuyệt đối, canonical và file identity. Đối chiếu cả cấu hình đã nạp, biến môi trường hiện tại, DB manager đang dùng, đường dẫn mặc định và sidecar. Lặp lại trước khi mở SQLite. **guard_fixture_path()** bảo vệ cả khởi tạo và migration fixture. Test blocker ban đầu không ném lỗi, sau sửa từ chối trước khi tạo thư mục. Canary hiện hữu đúng bytes/schema/dữ liệu, không tạo journal/WAL/SHM. |
| QA15-02 · Medium | **FIXED** | URL giữ query nguyên văn, kể cả tham số credential. **core/backlink_urls.py** dùng **normalize_external_url()** và **_credential_parts()** để kiểm tra userinfo, query và fragment trước canonicalization. Kiểm tra nhiều lớp percent decoding có giới hạn, tên không phân biệt hoa thường, tham số trùng, tham số ký và URL sai cú pháp. **services/backlink_evidence.py**, **services/backlink_discovery.py** và **ui/backlink_discovery.py** áp dụng tại import/GSC, lưu DB/evidence/audit, cache, kết quả UI và CSV. Test trước sửa thấy canary trong CSV, sau sửa không có trong bản ghi mới hay kết quả export. Query thông thường, thứ tự và tham số lặp giữ nguyên. |
| QA15-03 · Medium | **FIXED** cho transport offline | Resolver trước đây được gọi đồng bộ ngoài timeout. **connectors/backlink_http.py** dùng **_bounded_resolution()** với mặc định **3 giây** và tối đa **4** tác vụ. **SafeHTTPFetcher.fetch()** đặt ngân sách tổng mặc định **25 giây** cho robots, redirect, rate limit, retry và socket. Mock chứng minh DNS treo không kết nối, kết quả đến muộn bị bỏ và hết slot bị từ chối. Kiểm thử giữ xác minh IP ghim, IP peer, IPv4/IPv6, redirect và TLS. |
| QA15-04 · Low | **NOT_FIXED** trong runner | **scripts/run_tests.py**, hàm **main()**, chỉ ghi trạng thái từng module và xuất JUnit. Lượt full regression lần này dùng wrapper ghi HEAD, phiên bản môi trường và hash từng file input trước/sau vào **logs/regression_phase02_2_20261128/evidence_manifest.json**. Lượt chạy trực tiếp sau này vẫn cần ghi manifest riêng. |

## Ranh giới và rủi ro còn lại

- **SQLite.** Persistent store dùng đường dẫn cố định **data/backlink_local/backlinks.sqlite3**. Windows giữ handle thư mục và file DB qua kết nối, cho SQLite đọc/ghi và chặn đổi tên thông thường. Kiểm tra đường dẫn và sidecar ngay trước khi mở. Hardlink, junction và khóa đổi tên được thử bằng filesystem thật. File symlink native chưa thử trực tiếp do tài khoản Windows thiếu quyền tạo link. Kiểm tra metadata symlink và nhánh từ chối đã chạy bằng mock. Các bước kiểm tra đường dẫn không thay thế quyền thư mục và không bảo vệ trước tiến trình đặc quyền có thể sửa cùng workspace.
- **URL cũ.** Bản ghi cũ có URL không an toàn bị ẩn khỏi kết quả và CSV. Observation nhiễm URL bị bỏ khỏi cache sử dụng. SQLite cũ không bị tự sửa. Để làm sạch, làm việc trên bản sao local được duyệt hoặc dựng store mới từ CSV đã kiểm tra, xác nhận canary không còn trong dữ liệu mới, rồi xem xét giữ hoặc xóa bản cũ theo chính sách lưu trữ. Không chia sẻ file cũ hoặc backup thô và không sao chép query nhạy cảm vào báo cáo.
- **DNS.** Synchronous resolver của hệ điều hành có thể còn chạy sau timeout. Nó giữ slot cho tới khi hoàn tất, tối đa 4 tác vụ. Caller đã hết hạn không dùng kết quả muộn và không kết nối. LIVE vẫn cần nghiệm thu egress theo môi trường.

## Diff đề xuất

- SQLite và URL policy: **core/backlink_storage.py**, **core/backlink_schema.py**, **core/backlink_urls.py**.
- Transport và bảo vệ dữ liệu: **connectors/backlink_http.py**, **services/backlink_evidence.py**, **services/backlink_discovery.py**, **pages/14_Backlink_Discovery.py**, **ui/backlink_discovery.py**.
- Test mới: **tests/test_72_backlink_security_hardening.py**, **tests/test_73_backlink_dns_deadline.py**. Hai báo cáo Phase 02.2 và cập nhật **PHASE_02_GO_NO_GO.md**.

Giữ nguyên dependency và test cũ. Git preflight trên **feature/htd-backlink-engine** kiểm tra 36 file trong working tree, gồm các thay đổi Phase 01/02/02.1 và QA15 có từ trước. Index trống, **HEAD**, **main** và **origin/main** cục bộ cùng **9280cbe**. Danh sách dự kiến commit không có file cấu hình bí mật, DB, backup hoặc chữ ký credential phổ biến. Commit message đề xuất **Stabilize and harden HTD backlink discovery**.

**QA15: PENDING_INDEPENDENT_RECHECK · LIVE_EXTERNAL_CRAWL: NOT_APPROVED · PRODUCTION_WRITE: NO_GO.**

[Bằng chứng test](PHASE_02_2_TEST_REPORT.md) · [Quyết định](PHASE_02_GO_NO_GO.md)
