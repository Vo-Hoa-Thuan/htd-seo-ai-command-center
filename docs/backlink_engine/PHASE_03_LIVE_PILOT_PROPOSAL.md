# Đề xuất pilot Backlink LIVE

**Chờ phê duyệt riêng. LIVE_EXTERNAL_CRAWL: NOT_APPROVED. PRODUCTION_WRITE: NO_GO.**

1. Duyệt từng URL trong danh sách tối đa **20 URL công khai** đã chuẩn hóa và đối chiếu quyền truy cập. Pin lại allowlist theo origin. Loại URL chứa credential, yêu cầu đăng nhập, CAPTCHA hoặc dấu hiệu cấm công cụ tự động.
2. Chạy ở môi trường cô lập với SafeHTTPFetcher. Một request đồng thời, tối thiểu 3 giây giữa các request cùng host, tối đa 60 HTTP request cho cả đợt gồm robots và redirect. Tối đa hai redirect đã được phê duyệt, không retry khi bị chặn hoặc yêu cầu hạn chế.
3. Kiểm tra robots cho mọi origin được duyệt. Dùng DNS/overall deadline, pin validated IP, revalidate redirect và TLS. Dừng trước origin vượt allowlist, host/IP không an toàn hoặc response vượt ngân sách.
4. Audit các mục ID URL đã xử lý, quyết định robots, HTTP status, lý do dừng và số request. Giữ kết quả trong store pilot tách biệt. Loại URL chứa dữ liệu nhạy cảm khỏi log. Đối chiếu thủ công evidence trước khi dùng kết quả rộng hơn.
5. Công tắc dừng phải chặn dispatch URL tiếp theo, hủy tác vụ đang chờ và chờ deadline tác vụ đang chạy. Dừng pilot khi thấy lỗi cách ly, egress ngoài phạm vi, CAPTCHA, 403, 429 hoặc dấu hiệu phát sinh thao tác ghi.

Pilot chỉ đọc và kiểm tra backlink. Posting, outreach và ghi production giữ trạng thái bị chặn.
