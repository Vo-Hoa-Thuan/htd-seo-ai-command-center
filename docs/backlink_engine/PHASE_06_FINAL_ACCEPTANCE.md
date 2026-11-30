# HTD Backlink Engine Pro V1.0 — Nghiệm thu Phase 06

Phạm vi nghiệm thu là workstation Windows tin cậy, NTFS local, dữ liệu fixture/JSON/CSV được phép và HTTP MOCK. Baseline Phase 05 đã được đối chiếu độc lập với đủ 258 hash, 1.352/1.352 hồi quy và 173/173 targeted. Các chức năng Backlink Phase 01–05 được giữ nguyên. Phase 06 thay đổi lớp bootstrap kiểm thử và bổ sung kịch bản nghiệm thu.

## Sự việc nạp cấu hình ở lượt thăm dò Phase 05

Reviewer dựng lại lệnh `python -B -m pytest -p no:cacheprovider -q tests/test_76_backlink_editorial_publishing.py tests/test_77_backlink_campaign_automation.py`, các chunk `0fd6c1` và `467f15`. Lượt này thiếu thiết lập offline tường minh, kết thúc với 24 PASS, 1 FAIL và 2 ERROR. Giá trị biến môi trường kế thừa không được ghi. Đường import mock publisher → Google OAuth → `core.config` khi ấy có thể gọi dotenv trong collection. Metadata xác nhận file tồn tại. Các lượt cùng cách khởi tạo bị loại khỏi bằng chứng.

| Hạng mục | Kết luận từ dấu vết còn lại |
|---|---|
| `.env` và credential thật | **NOT_VERIFIED**. Không có trace open/credential. Đường đọc tự động là khả dĩ. Không mở lại `.env` hoặc kho credential để suy diễn nội dung. |
| HTTP và AI API | **NOT_VERIFIED** cho hoạt động thực tế của tiến trình cũ. Các ca nhìn thấy dùng fixture HTTP và Ollama đã patch. Tiến trình đó chưa có guard mạng toàn quy trình. |
| GSC/GA4 LIVE | **NOT_VERIFIED**. Không có receipt hoặc network trace để xác nhận. Các ca liên quan dùng fixture/snapshot. |
| Publishing và email | **NOT_VERIFIED** ở cấp tiến trình cũ. Luồng được kiểm tra thực hiện transport MOCK và xuất tay. Không thấy receipt thật hay log gửi thật trong bằng chứng lưu. |
| Ghi SQLite production | **NOT_VERIFIED** bằng trace tiến trình cũ. Metadata tại baseline, sau rà soát và lúc nghiệm thu đều khớp, cả ba sidecar chuẩn vắng mặt. Output của ca cũ có DB fixture tạm. |
| Secret trong output | Không phát hiện giá trị credential trong output/chunk và báo cáo đã rà. Việc tiến trình cũ có ghi vào log ứng dụng ngoài các bằng chứng còn giữ là **NOT_VERIFIED**. Chưa xác nhận lộ credential. |

Hành vi hiện tại được chặn trước cấu hình bằng `scripts/offline_guard.py`, runner và fallback khi pytest import `core.config`. Credential kế thừa liên quan bị vô hiệu hóa, cấu hình thử nghiệm dùng workspace riêng. Audit hook chặn đường dẫn bảo vệ và I/O Python qua socket, với ngoại lệ socketpair nội bộ do Windows cần. Trình chạy chính thức bỏ auto-load plugin bên thứ ba. Các ca chống tái phát dùng canary tổng hợp; lớp guard Python không thay thế chính sách egress cấp OS. [Bằng chứng QA và sự việc](PHASE_06_TEST_REPORT.md)

## Nghiệm thu 18 module

| Module | Phân loại | Bằng chứng và điều kiện |
|---|---|---|
| 1. Backlink Discovery | VERIFIED_LOCAL | `test_70` kiểm tra seed, CSV, dedup và nhãn. Provider LIVE chưa duyệt. |
| 2. Competitor Backlink Analysis | VERIFIED_LOCAL | `test_70/75` dùng đối thủ đăng ký và dataset mẫu. Phạm vi phụ thuộc export được phép. |
| 3. Backlink Gap | VERIFIED_LOCAL | `test_70/77/78` so dataset cùng scope, nhãn và ngày. Hiển thị `OBSERVED_SAMPLE`. |
| 4. Automotive Website Discovery | VERIFIED_LOCAL | `test_75/77` phân loại và xếp cơ hội ô tô từ seed, HTML lưu offline và fixture. Search LIVE còn chặn. |
| 5. Domain Quality Audit | VERIFIED_LOCAL | `test_75/78` chấm từng thành phần có lý do. Chỉ số là điểm nội bộ; tín hiệu HTTP dùng MOCK. |
| 6. Spam Risk Detection | VERIFIED_LOCAL | `test_75` lọc link farm, PBN, thiếu chủ đề và truy được dấu hiệu rủi ro. |
| 7. Anchor Text Management | VERIFIED_LOCAL | `test_75/76` kiểm tra phân nhóm, gợi ý, dedup, QA và xuất CSV. |
| 8. AI Guest Post Writer | VERIFIED_LOCAL | `test_76/78` xác minh fixture, nhập tay và QA. Connector Ollama/budget có test MOCK. Inference thật **NOT_VERIFIED**. |
| 9. Outreach Management | VERIFIED_LOCAL | `test_76` kiểm tra đối tác, opt-out, bản nháp, xuất tay, receipt thủ công. Gửi email thật ngoài phạm vi đánh giá. |
| 10. Blogger API Publisher | VERIFIED_MOCK | `test_76` mô phỏng OAuth, refresh, mã hóa token và phân biệt thao tác. OAuth và blog thật cần duyệt. |
| 11. WordPress REST API Publisher | VERIFIED_MOCK | `test_76/78` kiểm tra đích, idempotency, trạng thái mơ hồ/đối soát và giao dịch duyệt. |
| 12. Backlink Live Checker | VERIFIED_MOCK | `test_75/78` xác minh trạng thái link qua HTTP MOCK; external crawl còn chặn. |
| 13. Lost Backlink Recovery | VERIFIED_MOCK | `test_75/76` yêu cầu quan sát cũ và lần vắng mặt có căn cứ mô phỏng. Soạn đề xuất recovery cục bộ. |
| 14. Indexability Checker | VERIFIED_MOCK | `test_75` xác minh robots, status, canonical và tín hiệu kỹ thuật. Google index status **NOT_VERIFIED**. |
| 15. Backlink Analytics | VERIFIED_LOCAL | `test_77/78` thống kê campaign, nhãn HTTP MOCK, snapshot, coverage, CTR, organic/referral và 7/28/90. |
| 16. Automated Scheduler | VERIFIED_LOCAL | `test_77/78` đồng hồ giả, lưu job, lease/retry, khôi phục, dừng và dedup. Đăng ký Windows Task Scheduler còn chặn. |
| 17. Approval Gate | VERIFIED_LOCAL | `test_76/78` vai trò, hash/revision, đích/account và thao tác, hết hạn/thu hồi. |
| 18. Backlink Dashboard | VERIFIED_LOCAL | AppTest ở `test_70/75/76/77` xác minh Discovery, Studio, Monitoring, Campaign và UI quản lý. |

## Chi phí và điều kiện vận hành

Phân tích rule-based, nội dung tay/fixture, scheduler, cache và lưu trữ local có **0 USD chi phí API bắt buộc**. Ước tính token theo tác vụ/ngày/tháng và ngân sách campaign phục vụ kiểm soát dự trù. GSC/GA4, Blogger và WordPress thật cần cấu hình/quyền riêng. Provider thương mại, hosting và model cloud có thể tính phí và cần phê duyệt chi phí. Ollama thật cần tài nguyên máy và kiểm chứng riêng. [Readiness theo tích hợp](LIVE_PILOT_RUNBOOK.md)

Bảo đảm lưu trữ trong threat model workstation tin cậy, NTFS đã kiểm tra. Native file symlink bị môi trường từ chối cấp quyền tạo, kiểm tra reparse thay thế được ghi nhãn MOCK. Đăng nhập Windows bằng tài khoản khác, workload production, OAuth LIVE và rollback binary cũ chưa được xác minh. Phục hồi dữ liệu và rollback snapshot vào store cô lập đã được kiểm tra.

[Quyết định phát hành](PHASE_06_GO_NO_GO.md) · [Hướng dẫn Windows](USER_GUIDE_VI.md) · [Danh sách phát hành](RELEASE_MANIFEST.md)
