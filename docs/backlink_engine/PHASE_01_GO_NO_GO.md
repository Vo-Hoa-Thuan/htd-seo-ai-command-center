# Phase 01 — Quyết định và nghiệm thu

**CONDITIONAL_GO** cho Phase 02 ở phạm vi nội bộ, dùng fixture và HTTP mock. Kiến trúc hiện tại đủ để xây import và theo dõi backlink đã biết trong HTD mà không thêm framework. Còn một lỗi hồi quy trong bộ test đã chạy và chưa có bằng chứng rằng transport hiện tại an toàn cho URL bên ngoài do người dùng nhập. Báo cáo này không cấp quyền bắt đầu Phase 02.

## Kết quả 15 nhóm QA

| QA | Trạng thái | Bằng chứng hoặc phần còn thiếu |
|---|---|---|
| QA01 Source Inventory | PASS | HEAD cục bộ khớp GitHub. Đã kiểm kê entry point, 62 bảng DDL, 23 dependency trực tiếp, 68 module test và tài liệu vận hành liên quan. |
| QA02 Existing Module Reuse | PASS | Audit truy được các entry point của UI, DB, connector, QA/approval, worker và distribution. Test offline xác nhận hành vi đã chọn, gồm lịch, mock receipt và manual export. |
| QA03 Repository Authenticity | PASS | GitHub API xác nhận canonical owner/repo và SHA nhánh mặc định của các upstream được liệt kê. Phạm vi PASS là nhận diện repo/snapshot, chưa xác minh chữ ký của release artifact. |
| QA04 License Compliance | WARNING | Đã đọc license nguồn ở các SHA. Không đưa mã ngoài vào HTD. License base HTD chưa được khai báo ở HEAD, và điều kiện GPL/AGPL cần đánh giá nếu chọn tích hợp sau. |
| QA05 Malware & Backdoor Risk | NOT VERIFIED | Đã kiểm tra tĩnh nhóm manifest, tài liệu và một service tham chiếu. Chưa review toàn bộ source, build pipeline và artifact nên chưa phê duyệt cài bất kỳ ứng viên nào. |
| QA06 Dependency Security | WARNING | `pip check` đạt, OSV không trả advisory cho 23 dependency trực tiếp ở bản đã cài. Chưa kiểm tra toàn bộ dependency bắc cầu. SearCrawl ghim bản Crawl4AI nằm trong dải advisory và bị loại ở snapshot đã xem. |
| QA07 Credential Protection | WARNING | Có Fernet, OAuth read-only và redaction. Test dùng runner bảo vệ file nhạy cảm, không đọc secret thật. Scope Blogger và redaction cho connector mới chưa có triển khai để kiểm thử. |
| QA08 Architecture Compatibility | PASS | Cùng Python/Streamlit/SQLite, workflow worker và pattern duyệt nháp có sẵn. MVP thiết kế trên dependency hiện tại và không chọn framework/gói ngoài. |
| QA09 Database Compatibility | WARNING | DDL hiện tại qua kiểm tra SQLite in-memory/rollback; test executor copy-only đạt trong tập đã chạy. Schema backlink và migration trên fixture đại diện còn phải nghiệm thu. |
| QA10 Backlink Data Accuracy | NOT VERIFIED | Chưa có tập placement/target được gán nhãn và fixture Links export đủ loại. Chưa thể đo độ đúng của dedup, anchor, LIVE/LOST hay gap. |
| QA11 API Feasibility | WARNING | Tài liệu chính thức xác nhận Links export, URL Inspection theo property và API CMS draft. Connector GSC/GA4 đạt HTTP mock. Quyền Blogger/WP đối tác và dữ liệu competitor theo provider chưa xác minh. |
| QA12 Token Optimization | WARNING | Phase 02 được thiết kế không gọi AI. Chưa kiểm thử thực thi giới hạn token với guest post, xử lý ngân sách chi phí bằng 0 hoặc concurrent jobs. |
| QA13 SEO Spam Prevention | WARNING | Thiết kế yêu cầu consent, ngữ cảnh biên tập, nháp và approval; chặn comment/forum spam, PBN, bán/đổi link để thao túng. Rule và luồng duyệt chưa có test thực thi. |
| QA14 Regression Risk | FAIL | 193 passed, 1 failed trong 8 module. `test_gsc_ga4_mocked_and_canonical_join` phụ thuộc hai CSV demo vắng mặt, trả 0 dòng so với kỳ vọng >5. Test HTTP mock riêng đạt 1 bài. Chưa chạy toàn bộ suite. |
| QA15 Production Safety | BLOCKED | Policy Phase 01 giới hạn ở audit. Chưa nghiệm thu transport URL ngoài, migration/cutover sản xuất, tài khoản CMS hoặc quyền vận hành LIVE. |

## Điều kiện để tiếp tục

1. **Khi được giao Phase 02**, khôi phục độ lặp lại của kiểm thử baseline bằng fixture CSV tổng hợp, version được trong repo hoặc trong test. Chạy lại bài join thất bại và tập hồi quy liên quan qua `scripts/recovery_verify.py`. Đây là sửa fixture kiểm thử trong Phase 02, không yêu cầu dữ liệu Google thật.
2. **Nghiệm thu MVP trên fixture.** Chọn import manual/CSV/GSC export → SQLite → checker mock → dashboard. Bắt buộc có case export chỉ có domain hoặc source, nhập trùng, redirect/alias, rel nhiều token, robots/challenge, timeout/429, link mất rồi xuất hiện lại và tách MOCK/IMPORTED/LIVE. Xác nhận tỷ lệ đối chiếu theo mẫu có nhãn và bảo toàn dữ liệu cũ khi chạy DDL lặp/rollback.
3. **Trước khi crawl URL bên ngoài**, chứng minh giới hạn DNS/egress/redirect, loại body quá cỡ và không gửi credential qua HTTP transport. Thử lỗi qua fixture hoặc mock trong môi trường kiểm thử. Pilot chỉ với tập domain công khai được duyệt và giới hạn tải đã định.
4. **Giữ những phần phụ thuộc bên ngoài ở trạng thái khóa.** Competitor gap cần file hợp lệ và độ phủ rõ hoặc quyền cho data provider ở Phase 03. CMS draft cần grant đúng tài khoản và kiểm thử staging được phê duyệt ở Phase 05. Outreach vẫn ở dạng nháp/export thủ công, scheduler chỉ làm việc đọc và tắt mặc định.

Đối chiếu chi tiết trong [Audit](PHASE_01_AUDIT.md) và [Kiến trúc](PHASE_01_ARCHITECTURE.md).
