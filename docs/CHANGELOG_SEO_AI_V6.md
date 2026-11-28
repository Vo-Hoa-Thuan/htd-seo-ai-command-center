# Changelog — V6 SEO AI Local Workstation (03/11/2026)

- Thêm `pages/12_SEO_AI_Workbench.py`: giao diện tác vụ offline cho kỹ thuật SEO; không API, không WordPress write.
- Thêm `services/seo_ai_workbench.py`: phân tích HTML theo checklist có bằng chứng, indexability tĩnh, answer/evidence, hình ảnh, cấu trúc, internal links, canonical và metadata; không chấm điểm giả Google AI.
- Thêm luồng revision bảo toàn nội dung cũ, chèn duy nhất câu trả lời và bằng chứng nhân viên đã nhập; HTML export đã lọc nội dung thực thi, có bản gốc và unified diff.
- Thêm prompt AI biên tập có kiểm soát `ai_revision_brief.md`, chỉ dùng để sao chép/tham khảo, không tự gọi Gemini.
- Thêm `services/local_media.py`: nhập nhiều ảnh từ máy, JPEG/PNG/WebP → WebP; size/dimension guard, ALT bắt buộc, không tự fetch ảnh.
- Thêm `services/gsc_offline_review.py`: nhập GSC Pages CSV ở hai kỳ do nhân viên chọn, so sánh đúng URL và cảnh báo nguồn/kỳ.
- Mở rộng QA trong Workbench bằng đối chiếu `MASTER PRODUCT` từ database cục bộ; không xác nhận toàn bộ các câu tự do là sự thật.
- Thêm `seo_review_jobs` trong SQLite không phá bảng cũ, lưu fingerprint đầu vào/đầu ra, người duyệt, trạng thái và phê duyệt checklist.
- Sửa `services/image_preserver.py`: tránh `IndexError` khi số ảnh dư; không bịa URL và không tự nhồi từ khóa vào ALT.
- Loại các câu mô tả sản phẩm cố định chưa có nguồn từ kho hướng dẫn theo chủ đề của `content_generator.py`; giữ chỉ dẫn xác minh từ MASTER PRODUCT.
- Cập nhật hướng dẫn biên tập UPDATE, sidebar và phiên bản UI; chạy localhost.
- Thêm `tests/test_16_local_seo_ai_workbench.py` kiểm thử các hành vi offline; tổng test và điều kiện SKIP được ghi trong báo cáo bàn giao.

## Giới hạn còn lại

- Không kiểm thử được Streamlit runtime ở môi trường xây dựng vì thiếu wheel và không tải thư viện; 1 smoke test SKIP.
- Không tự cập nhật website; đường dẫn ảnh `media/` là đường dẫn trong gói bàn giao, nhân viên phải upload lên CMS.
- Không có AI tạo ảnh hoặc xác minh bằng thị giác; ảnh thật phải được nhân viên cung cấp.
- Workbench không tự tạo câu trả lời chuyên môn chính xác từ một HTML bất kỳ khi offline; người biên tập cung cấp facts/answer hoặc dùng AI Writer có kiểm duyệt.
- Không xác nhận bất kỳ kết quả ranking, citation AI hay performance LIVE; cần theo dõi sau triển khai thủ công.
