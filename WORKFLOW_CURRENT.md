# Luồng đang vận hành — 23/11/2026

**Môi trường:** Windows tại D:/htd-seo-ai-command-center. **Chế độ:** AI chuẩn bị và QA; người dùng duyệt, tải gói và tự đăng WordPress.

**Mở tool:** run_windows.bat → SEO Agent. Phiên mặc định đang STOPPED, scheduler tắt. Bấm Bắt đầu phiên Agent khi muốn làm việc. Mở app hoặc xem báo cáo không tự cấp quyền gửi nội dung.

```mermaid
flowchart TD
    DATA[GSC / GA4 / sitemap / MASTER PRODUCT] --> CONTEXT[Ngữ cảnh và bằng chứng HTD]
    GOAL[Bạn nhập mục tiêu] --> OPTIONS[Ollama đề xuất phương án]
    CONTEXT --> OPTIONS
    OPTIONS --> CHOICE[Bạn chọn phương án]
    CHOICE --> PLAN[Plan có URL, đề tài và dependency]
    PLAN --> CONSENT[Bạn duyệt Plan]
    CONSENT --> WORKER[Worker kiểm tra điều kiện và thực hiện]
    WORKER --> CONTENT[Viết hoặc tối ưu, lưu phiên bản]
    CONTENT --> QA[QA 01–14 và Groq phúc khảo toàn bài]
    QA -->|Thiếu bằng chứng| BLOCK[Giữ HOLD / BLOCKED / NOT_VERIFIED]
    QA -->|Chờ quota| WAIT[Lưu checkpoint, tiếp tục khi tới lượt]
    WAIT --> QA
    QA -->|Đủ QA| REVIEW[Bạn xem và duyệt nội dung]
    REVIEW --> ZIP[Tải HTML, metadata, QA và hướng dẫn]
    ZIP --> WP[Bạn tự cập nhật đúng bài hoặc danh mục WordPress]
    WP --> VERIFY[Kiểm tra trang render, index và số liệu sau thay đổi]
```

- Duyệt Plan cho phép thực hiện đúng công cụ/URL/đề tài trong Plan; chưa duyệt bài và không cho xuất bản.
- UPDATE giữ URL; NEW cần kiểm tra trùng intent; HOLD/MERGE_REVIEW phải xử lý bằng chứng/trùng nội dung trước.
- Writer hiện tại là Ollama; reviewer là Groq Free. Không tự chuyển provider trả phí hoặc tăng ngân sách. Hạn mức hiện tại 3 bài/ngày; bài đã duyệt tại máy vẫn được tính.
- QA sơ bộ tại Writer không thay QA đầy đủ. Tại Duyệt & xuất bài, yêu cầu QA nền cho đúng bản đã lưu. Groq Free giữ checkpoint, chờ quota và có thời hạn 24 giờ cho mỗi yêu cầu tiếp tục.
- Bài cần đủ QA 01–14, proof độc lập còn hiệu lực và đúng URL hiện tại mới cho duyệt/tải gói. QA15 chưa PASS trước triển khai. Sửa nội dung/URL làm mất hiệu lực duyệt.
- LOCAL_APPROVED hoàn tất bước chuẩn bị; không phải bằng chứng cập nhật public, index hoặc tăng hạng.
- Bài blog và WooCommerce category có gói bàn giao riêng. Danh mục cập nhật tại Sản phẩm → Danh mục, không tạo bài blog để thay trang danh mục.
- START ALL là chuỗi rộng gồm đồng bộ, crawl, audit, scoring và nội dung. Phiên Agent theo Plan không cần START ALL.

**Cấu hình:** HTD_MANUAL_REVIEW_ONLY=true; WP_READ_ONLY_MODE=true; ALLOW_HUMAN_APPROVED_WP_DRAFTS=false; ALLOW_AUTOPUBLISH=false; WP_ALLOW_DIRECT_PUBLISH=false. Policy Agent tự gửi nháp đã tắt. Chưa triển khai cloud hoặc kênh phân phối LIVE.

Dữ liệu vận hành đã được làm mới ngày 23/11/2026 theo yêu cầu người dùng: database trống, chưa có GSC/GA4, Content Master, thông tin sản phẩm, bản thảo hoặc lịch sử Agent. Các file nguồn cũ đã được tách khỏi sample_data để không tự nạp lại. Cấu hình và credential được giữ nguyên; cần kiểm tra kết nối và nhập/đồng bộ dữ liệu mới trước khi chạy. Bản phục hồi nằm riêng tại _reset_archive/20261123_fresh_start/, không được ứng dụng sử dụng.

[Hướng dẫn thao tác](OPERATIONS_WINDOWS.md). Bản workflow trước sửa được giữ tại logs/operations_20261123/WORKFLOW_CURRENT.md.before; không dùng hướng dẫn policy tự gửi cũ cho profile hiện tại.
