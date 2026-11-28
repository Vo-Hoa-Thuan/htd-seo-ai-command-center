# HTD SEO AI Command Center — SAFE V5 (03/11/2026)

**Đây là bản vá kỹ thuật và làm sạch gói phân phối, không phải chứng nhận production.**

## Các thay đổi quan trọng

1. **Bảo mật & bản phân phối:** Loại toàn bộ `.env`, OAuth/Google client secrets, khóa, token, ZIP cũ, `.venv` Windows, logs và cache khỏi ZIP. `.env.example` chỉ chứa placeholder hoặc giá trị rỗng; bật `WP_READ_ONLY_MODE=true` mặc định. `Dockerfile` dùng tài khoản không phải root và `docker-compose.yml` chỉ mở `127.0.0.1`.
2. **Dashboard:** Tách `LIVE`/`DEMO`/`SNAPSHOT`; chỉ dùng snapshot đúng kỳ 7/28/90 ngày hoặc bảng GSC daily thực; không cộng trùng nhiều kỳ. Kỳ thiếu dữ liệu hiện `—`, có ngày bắt đầu/kết thúc và nguồn.
3. **WordPress:** Chặn UPDATE thiếu linked post ID, MERGE_REVIEW, post `publish`, slug bị chiếm, QA WARNING/BLOCK/PENDING và hash HTML đã đổi sau QA; mặc định chặn toàn bộ LIVE, chỉ cho phép LOCAL_MOCK offline hoặc export HTML. Không tự gọi RankMath hay đặt điểm SEO ảo. Tắt batch WP và xóa script cập nhật trực tiếp WP post ID cố định.
4. **AI Writer và hình ảnh:** Tắt mở rộng nội dung chỉ nhằm nhồi đủ từ khi thiếu bằng chứng (`ENABLE_FACT_EXPANSION=false`). Không gọi trang ngoài để lấy ảnh nếu chưa chủ động bật (`ALLOW_PUBLIC_MEDIA_FETCH=false`); không chèn ảnh đại diện sai thực tế; giữ placeholder để operator xử lý rồi chạy QA mới.
5. **Task Planner:** Ngày bắt đầu tùy chỉnh; upsert theo opportunity, không xóa việc đang làm hoặc đã hoàn tất, giữ người phụ trách và change log; chỉ tái lịch Backlog khi chọn.
6. **Dữ liệu:** Bản ZIP đầy đủ chứa nguyên dữ liệu SQLite/workbook và ảnh chụp tài liệu. Tránh chạy seed lại. `scripts/seed_real_data.py` từ chối reseed nếu đã có draft trừ khi operator chủ động cấp cờ reset sau backup.
7. **Kiểm thử:** Thêm các test nguồn và kỳ Dashboard, dữ liệu daily, giữ Kanban, QA hash, chống WP API ngoài ý muốn, offline ảnh, chống đóng gói secrets và khóa seed. Test runner hiển thị `SKIP` trung thực.

## Kiểm thử tại thời điểm đóng gói

- `python -m compileall -q .`: không có lỗi cú pháp.
- `python -m pytest -q`: **30 PASS, 1 SKIP**, không lỗi. 1 SKIP là Streamlit smoke test vì môi trường hiện tại chưa cài `streamlit`/`altair`.
- `python scripts/run_tests.py`: **15 suite; 31 tests; 30 PASS, 1 SKIP; 0 FAIL, 0 ERROR**.
- Giải nén và chạy pytest trực tiếp từ ZIP phiên bản đầy đủ: **30 PASS, 1 SKIP**.
- **Không thực hiện bất cứ lệnh gọi API LIVE** nào (Google, Gemini, WordPress). Kiểm thử HTTP được mock nội bộ.

## Những việc vẫn cần nghiệm thu ở máy triển khai

- Chạy UI bằng Streamlit/Altair được cài đầy đủ, kiểm tra luồng click/đổi kỳ từng trang và phân quyền truy cập trước khi đưa lên máy chủ nhiều người dùng.
- Khôi phục mật khẩu/khóa API *mới* trên máy tin cậy, không dùng lại bí mật từng nằm trong ZIP cũ. Xác minh GSC/GA4 LIVE, Gemini, WordPress Draft trên staging khi đủ điều kiện và có người duyệt.
- Mọi bài QA WARNING hoặc có placeholder phải được biên tập và duyệt lại. **Hệ thống không tự chứng minh xếp hạng SEO thực tế, độ chính xác của tất cả thông số hay tương thích mọi plugin WordPress**.
- Kỳ 7/90 ngày chưa có dữ liệu trong SQLite gốc: hiển thị trống là đúng; cần đồng bộ thêm đúng dữ liệu từ nguồn GSC sau này.

## Cách chạy thử an toàn

1. Giải nén bản full-data trên Windows; sao lưu `data/htd_seo.db`.
2. `python -m venv .venv` và cài `pip install -r requirements.txt`.
3. `Copy-Item .env.example .env`; tạo khóa `APP_SECRET_KEY` riêng **chỉ khi cần OAuth**. Không chép `.env` cũ.
4. `python scripts/init_db.py` (không chạy `seed_real_data.py`).
5. `python -m pytest -q` rồi `streamlit run app.py --server.address=127.0.0.1 --server.port=8501`.
6. Chọn Dashboard `LIVE` kỳ 28 ngày; thử AI Writer và `LOCAL_MOCK`. Giữ WordPress LIVE read-only cho tới khi nghiệm thu.
