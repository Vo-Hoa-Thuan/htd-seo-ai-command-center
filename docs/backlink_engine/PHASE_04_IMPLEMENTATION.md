# Phase 04 — Content Studio, Outreach và Publisher

Phase 04 mở rộng trang Backlink hiện có. Các bảng bổ sung cho bản nháp, revision, duyệt, hàng đợi, receipt, đối tác và ngân sách chỉ được cài trong SQLite Backlink local hoặc fixture. Discovery giữ schema version 2 để bảo toàn tương thích.

| Phần | Cách dùng và phạm vi |
|---|---|
| Studio | Chọn keyword/URL đích HTD, dataset cơ hội, nền tảng và mục đích. FIXTURE và nhập tay dùng được ngay. Đề xuất tiếng Việt có đối tượng, intent, intro/body, ảnh gợi ý, anchor, disclosure, bằng chứng, ước tính token và QA. Loại nội dung gồm biên tập, kỹ thuật, mẫu nhật ký lắp đặt, guest post, hợp tác, recovery và outreach. |
| Nền tảng | OtoSaigon và Tinhte xuất bản nháp văn bản cho quy trình thủ công. Blogger/WordPress dùng nội dung HTML đã escape, metadata và liên kết HTD đã kiểm tra. Email có chủ đề, nội dung cá nhân hóa, danh tính HTD và bản follow-up. |
| QA | Dùng hàm Jaccard của Content QA, hàm hash của Approval Gate và truy vấn product facts VERIFIED sẵn có khi store cô lập có dữ liệu. Rule kiểm tra duplicate, title/anchor lặp, stuffing, spam, trải nghiệm/thông số thiếu chứng cứ và liên kết. Thiếu fact chuyển sang nội dung giáo dục hoặc hiện cảnh báo. Reviewer vẫn cần đọc các nhận định định tính. |
| Outreach | Chỉ hộp thư theo vai trò cùng domain với URL bằng chứng và được người dùng xác nhận công khai. Có REVIEWED → DRAFT_READY → APPROVED, trạng thái đối tác, lịch đề xuất, lịch sử, chứng từ thủ công và suppression. Draft recovery gắn với quan sát LOST cùng domain/đích. Thư được quản lý chỉ có thể xuất khi vẫn được duyệt và đối tác còn đủ điều kiện. |
| Publish MOCK | Xem chính xác revision, QA, nội dung, account và đích trước khi duyệt. Duyệt riêng DRAFT/UPDATE/PUBLISH, hạn mặc định 15 phút, nội dung thay đổi thì thu hồi. Queue dùng idempotency, giao dịch, dừng khẩn cấp và đối soát receipt mơ hồ. Receipt PUBLISHED MOCK có thể đăng ký vào Monitoring. |

## Cấu hình local

1. Chạy trang Backlink từ Streamlit trên loopback. Content Studio dùng chế độ FIXTURE hoặc nhập tay theo mặc định.
2. Chỉ trên workstation tin cậy, chạy với `--server.address 127.0.0.1` và `HTD_BACKLINK_MOCK_REVIEWER=1` để bật quyền reviewer MOCK. Với Blogger, bật cấu hình OAuth giả lập trong tab Cấu hình. Account mẫu `blogger-demo/10001` và WordPress `wp-demo/publisher.example` là allowlist cố định.
3. Chọn bản nháp, xem nội dung và QA, duyệt chính xác thao tác, đưa vào queue, rồi chọn chạy MOCK. Mọi account, URL và token trong transport này là fixture. Base URL HTD bị từ chối trong Publisher MOCK.
4. Tùy chọn `HTD_BACKLINK_ENABLE_OLLAMA=1` dùng connector Ollama hiện có, cấu hình model cục bộ được ủy quyền trong HTD. Giới hạn Phase 04 là 8.000 token ước tính mỗi tác vụ, 12.000/ngày, 120.000/tháng, tối đa 650 token đầu ra một lần và chi phí API được phép **0 USD**. Cache dựa trên prompt, bằng chứng, model và endpoint; retry lỗi cần thao tác lại sau cooldown và giữ khoản đã dự trù. Mặc định có 0 lệnh gọi AI.

## Hợp đồng API và giới hạn

- Blogger dùng cấu trúc v3 `posts.insert?isDraft=true`, `posts.patch` và `posts.publish`. Mock kiểm tra scope `blogger`, chọn blog, mã hóa token bằng Fernet, mô phỏng refresh và bearer. Tích hợp LIVE cần project OAuth được duyệt, consent của tài khoản có quyền trên đúng blog, credential store riêng và duyệt mở LIVE. Phase này chỉ có transport mock; thiếu cấu hình fixture trả `BLOCKED_BY_CONFIGURATION`. [Blogger API v3](https://developers.google.com/blogger/docs/3.0/reference) · [Blogger draft](https://developers.google.com/blogger/docs/3.0/reference/posts/insert) · [OAuth desktop và refresh](https://developers.google.com/identity/protocols/oauth2/native-app)
- WordPress mô phỏng hợp đồng REST `/wp-json/wp/v2/posts` với metadata và trạng thái draft. Connector WordPress hiện hữu gắn với runtime HTD và quyền ghi khác, nên Phase 04 dùng transport tách biệt. LIVE cần website/account được duyệt, HTTPS và credential riêng. [WordPress REST Posts](https://developer.wordpress.org/rest-api/reference/posts/) · [WordPress REST Authentication](https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/)
- Phase 04 không triển khai API forum hoặc gửi thư. Hai kênh forum có workflow xuất tay. Pilot crawl Phase 03 chờ phê duyệt riêng.
- Fingerprint payload hỗ trợ deduplicate trong toàn store. So sánh thân bài, tiêu đề và anchor đối chiếu tối đa 200 bản nháp gần nhất. Quyền reviewer áp dụng cho workstation loopback tin cậy. Xác thực nhiều người dùng chưa được triển khai.

**File chính:** `core/backlink_editorial_schema.py`, `core/backlink_schema.py`, `core/backlink_storage.py`, `core/approvals.py`, `services/content_generator.py`, `services/backlink_editorial.py`, `services/backlink_outreach.py`, `services/backlink_publication.py`, `connectors/backlink_publish_mock.py`, `ui/backlink_editorial.py`, `pages/14_Backlink_Discovery.py` và `tests/test_76_backlink_editorial_publishing.py`.

[Kiểm thử](PHASE_04_TEST_REPORT.md) · [Go/No-Go](PHASE_04_GO_NO_GO.md)
