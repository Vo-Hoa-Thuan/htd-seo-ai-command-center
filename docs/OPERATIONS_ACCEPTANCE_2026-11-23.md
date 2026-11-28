# Nghiệm thu bản Windows duyệt và tự đăng — 23/11/2026

**Kết quả:** đã bật profile LOCAL_MANUAL_EXPORT tại D:/htd-seo-ai-command-center. App chạy tại http://127.0.0.1:8501/SEO_Agent. Worker và scheduler dừng, chờ người dùng bắt đầu; không tạo công việc SEO hoặc gọi AI thật trong đợt sửa.

## Luồng được bàn giao

Mục tiêu → phương án → chọn phương án → duyệt Plan → thực hiện đúng phạm vi → viết/tối ưu và QA → người dùng duyệt → tải gói HTML/metadata/QA → tự cập nhật WordPress.

Blog và WooCommerce category có hướng dẫn/gói riêng. Phạm vi category adapter hiện có là [camera hành trình](https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/) và [Android Box](https://htd.net.vn/danh-muc-san-pham/android-box-o-to/); các trang public này được dùng để đối chiếu loại trang, không thay thế MASTER PRODUCT hoặc xác minh toàn bộ claim.

## Thay đổi chính

- Profile thủ công chặn policy tự gửi, human delivery API và connector WordPress thường. LOCAL_APPROVED chỉ có quyền tải gói tại máy, không phải quyền CMS.
- Export kiểm tra đủ QA 01–14, proof độc lập còn hiệu lực, QA15 trước triển khai, đúng URL QA, nội dung/metadata và xác nhận người duyệt. Đổi nội dung/URL làm mất hiệu lực duyệt. NEW không dùng để tạo category/product.
- QA nền cho đúng draft đã lưu, không viết bài mới. Groq Free giữ checkpoint, chờ lượt, giới hạn yêu cầu tiếp tục 24 giờ. QA Center không tự gọi AI khi mở trang.
- Bài duyệt tại máy vẫn tính vào hạn mức, không bị xử lý lại với cùng input và không giữ toàn Plan kẹt ở Approval Pending. Không đánh dấu website đã cập nhật.
- Dashboard lấy chuỗi ngày và số truy vấn từ đúng nguồn/property/kỳ; tính vị trí trung bình có trọng số. Sidebar hiển thị ngày cache, không ghi GA4 DEMO cố định hoặc coi source LIVE là kiểm tra kết nối mới.
- Giữ lịch/người phụ trách/trạng thái công việc đã xử lý khi lập lại kế hoạch; không tạo trùng task thu thập tư liệu HOLD.
- Chặn reseed trên database có dữ liệu; bỏ thao tác xóa draft/version/brief. Ảnh không được tự điền bằng URL đoán sẵn; bỏ hướng dẫn cam kết bảo hành thiếu căn cứ.
- Bổ sung đúng bảng seo_review_jobs cho Workbench, không chạy bộ migration/cutover lịch sử. Khởi động kiểm tra schema/integrity/profile trước khi mở app.
- Entry Windows dùng selector loop cho server. Lượt mở đầu gặp WinError 64 trên Streamlit 1.66.1/Uvicorn 0.54.0; sau sửa, HTTP và WebSocket hoạt động. Đây là kết quả trên máy hiện tại; các khả năng loop được mô tả trong [tài liệu Python 3.13](https://docs.python.org/3.13/library/asyncio-platforms.html).
- Test dùng DB/credential giả lập, chặn mở DB/secret production; log từng lượt riêng. Fixture migration không còn phụ thuộc đường dẫn backup C: cũ hoặc ghi đè log lịch sử.

## Kiểm tra cuối

| Kiểm tra | Kết quả |
|---|---|
| Một lượt full cuối, 66 module | **1.157 PASS**, 0 failure/error/skipped/timeout; 692,37 giây |
| Các ca mới manual workflow/preflight trong lượt full | 32 + 4 PASS, nằm trong 1.157 |
| 17 màn hình trên dữ liệu giả lập | PASS trong lượt full |
| 8 màn hình trọng yếu trên bản sao dữ liệu HTD | 8 PASS, network bị chặn, 0 delivery |
| Quick BAT thật | PASS; bằng chứng tại logs/checks_7158_32658 |
| Static/import và kiểm tra undefined names | 192 file cú pháp đạt; core/connector/service/UI import đạt; Ruff đạt |
| Môi trường Python và launcher | pip check đạt; PowerShell parse 0 lỗi |
| Server thật | health và /SEO_Agent HTTP 200; Agent render WebSocket hoàn tất, 0 exception |
| Dữ liệu thật | 59 bảng nghiệp vụ giữ fingerprints; integrity OK, FK 0 lỗi; credential và cấu hình ngoài cờ profile giữ nguyên |
| Tác vụ/ghi website | 0 job mới đang chờ/chạy; worker intent STOPPED, scheduler=0; 0 WordPress writes |

Lượt full đầu có 3 failure/55 setup error ở fixture 57/58/61. Sau khi thay bằng synthetic DB và log riêng, đã chạy lại các nhóm liên quan rồi **chạy lại toàn bộ** đạt kết quả trên. Lượt snapshot UI đầu lỗi quyền trên copy do account khác tạo; harness sau đó tạo private copy trong session TEMP và 8 ca đạt. Không xóa hoặc đổi log lỗi thành PASS.

Bằng chứng máy đọc: [result.json](../logs/operations_20261123/result.json). Source hashes: [source_final.json](../logs/operations_20261123/source_final.json).

## Giới hạn nghiệm thu

Đây là nghiệm thu phần mềm và bản chạy local có người duyệt. Chưa kiểm tra kết nối OAuth/GSC/GA4/Groq/SerpApi hiện tại, chưa gọi reviewer thật hoặc tạo proof QA cho bài production, chưa xác nhận trang sau đăng/index/thứ hạng. GSC/GA4 vẫn lưu đến 14/11/2026. Kiểm tra kết nối và đồng bộ mới trước khi quyết định SEO. Có key/file credential không đồng nghĩa kết nối còn hiệu lực.

Cloud, Social publishing và production cutover/isolation N1 của hồ sơ cũ chưa được nghiệm thu; không gọi chúng là đã hoàn tất trong profile này. Bản chạy hiện tại không cho tự ghi website.

## Bắt đầu sử dụng

1. Mở app → Kết nối API, kiểm tra và đồng bộ GSC/GA4 mới.
2. Vào SEO Agent → Bắt đầu phiên Agent → nhập mục tiêu → chọn phương án → xem và duyệt Plan.
3. Vào Duyệt & xuất bài → full QA → xem bài, nhập tên và duyệt → tải gói → tự cập nhật WordPress.

[Hướng dẫn đầy đủ](../OPERATIONS_WINDOWS.md). [Luồng hiện hành](../WORKFLOW_CURRENT.md).

Backup trước sửa: data/backups/operations_20261123_before/. Chứa dữ liệu riêng và .env; không chia sẻ công khai. Không khôi phục bằng chép đè khi worker còn chạy và không bật lại script reseed cũ.


Mã nguồn sạch: [htd-seo-local-manual-20261123-source.zip](../exports/htd-seo-local-manual-20261123-source.zip). Không chứa database, credential, log hoặc dữ liệu riêng; đây là checkpoint source, không phải bản backup nghiệp vụ.
