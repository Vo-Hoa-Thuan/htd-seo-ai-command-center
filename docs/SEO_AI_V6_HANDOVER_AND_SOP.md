# HTD SEO AI Command Center — V6 Local Workstation

**Ngày bàn giao:** 03/11/2026 · **Đối tượng:** nhân viên SEO, biên tập, kỹ thuật sản phẩm HTD · **Hình thức:** chạy trên Windows (localhost), **không cài plugin và không tự đăng website**.

## I. Điều V6 làm và không làm

V6 cung cấp trang **12. SEO AI Workbench** bên cạnh 11 trang cũ. Luồng chính: **nạp bài cũ → rà soát HTML có bằng chứng → đối chiếu MASTER PRODUCT → cung cấp câu trả lời/bằng chứng thật → tối ưu ảnh thật WebP → duyệt → xuất ZIP bàn giao**. Đồng thời có chức năng so sánh 2 kỳ CSV GSC theo đúng URL (khi người vận hành nhập).

- **Không cần WordPress API, OAuth hoặc Gemini API để dùng Workbench.** Kết quả tạo offline, giữ nguyên site; các connector cũ không bắt buộc.
- **Không thể tự xác minh index Google hoặc mức xuất hiện trong AI Overviews/AI Mode** từ HTML tải lên. Cần Google Search Console và kiểm tra URL/HTTP thực tế.
- **Không bảo đảm lên Top, được AI trích dẫn hoặc đạt điểm SEO nào của Google.** Google không có schema hoặc phép đo nội bộ nào cam kết cho AI Overviews/AI Mode.
- Không tự bịa bài case study/ảnh lắp đặt, không tự tạo thông số hoặc giá. Ảnh phải do nhân viên cung cấp, kiểm tra đúng model, bản quyền và nội dung thực tế.
- Nội dung chuyên môn **không tự được viết đầy đủ khi chạy hoàn toàn offline**: V6 hỗ trợ quy trình, chèn nội dung do người dùng xác minh, xuất `ai_revision_brief.md` để dùng với công cụ viết AI do bạn chọn. AI Writer cũ vẫn có thể dùng Gemini *nếu bạn chủ động cấu hình*, nhưng phải kiểm duyệt kết quả.

## II. Triển khai trên máy cá nhân

1. Sao lưu nguyên thư mục dữ liệu, đặc biệt `data/htd_seo.db`.
2. Giải nén ZIP V6, mở PowerShell tại thư mục `htd-seo-ai-command-center`.
3. Chạy `python -m venv .venv`, kích hoạt `./.venv/Scripts/Activate.ps1`, rồi `pip install -r requirements.txt`.
4. Sao chép `.env.example` thành `.env` trên máy nếu cần; Workbench offline không bắt buộc khóa API.
5. Chạy `python scripts/init_db.py` để tạo thêm bảng `seo_review_jobs` **không xóa dữ liệu cũ**; tuyệt đối không chạy `seed_real_data.py` khi đã có dữ liệu.
6. Chạy `python -m pytest -q`. Bài smoke Streamlit chỉ PASS khi đã cài Streamlit/Altair; **SKIP không phải PASS**.
7. Chạy `streamlit run app.py --server.address=127.0.0.1 --server.port=8501` hoặc `run_windows.bat`.
8. Mở `http://127.0.0.1:8501`, trong sidebar chọn **SEO AI Workbench**.

## III. Quy trình 1 bài UPDATE — bắt buộc cho kỹ thuật SEO

### A. Chọn đúng bài cần sửa

- Xác định URL đang có thật; nếu cùng intent thì **UPDATE URL hiện hữu**, không tạo bài mới chỉ để lấy thêm từ khóa.
- Ưu tiên bài có impressions nhưng chưa trả lời tốt intent; bài giảm clicks cần kiểm tra thay đổi nhu cầu, thời điểm, thứ hạng và SERP trước khi sửa.
- Có thể tải **2 file GSC Search Results → Pages → CSV** theo khoảng thời gian bằng nhau, không chồng lấn và cùng bộ lọc. Kết quả GSC là chẩn đoán cơ hội, **không chứng minh nguyên nhân hay lỗi nội dung**.
- Nếu thiếu dữ liệu mới, ghi nhãn là dữ liệu lưu/snapshot và không trình bày như LIVE.

### B. Nạp bản gốc

- Nếu bài là bản nháp trong SQLite: chọn mã số rồi nhấn **Nạp bản thảo**.
- Nếu đã có bài đăng: xuất HTML từ công cụ bạn dùng, rồi nạp file `.html`/`.txt` UTF-8 (giới hạn 4MB). V6 **không tự tải web** trong Workbench.
- Ghi URL đích, chủ đề, SEO Title và Meta Description. Đối với fragment WordPress, title/H1 có thể do theme sinh — phải kiểm tra trang render.

### C. Nhận danh sách lỗi và ưu tiên sửa

Workbench đánh dấu bằng **BLOCK / REVIEW / OPPORTUNITY / PASS**:

- **BLOCK:** thiếu nội dung cơ bản; noindex/nosnippet nằm trong HTML đưa vào; ảnh trống/placeholder hoặc ALT không hợp lệ; thông số sản phẩm bị MASTER PRODUCT bắt lỗi.
- **REVIEW:** chưa có bằng chứng chuyên môn; cần người xác nhận câu trả lời và nguồn; không thể kết luận index vì thiếu HTTP/robots/GSC; H1/canonical có thể do theme cấu hình.
- **OPPORTUNITY:** nơi có thể cải thiện meta, internal links, ảnh minh họa, schema phù hợp — **không phải lỗi chắc chắn của Google**.
- **PASS:** riêng quy tắc kiểm tra đơn lẻ vượt qua; **không được hiểu là toàn bài đủ điều kiện lên AI**.

### D. Tối ưu nội dung đúng cách

1. Đọc câu hỏi người dùng định giải quyết và search intent. Với bài thông tin/hướng dẫn, viết câu trả lời trực tiếp, có điều kiện và ngoại lệ, không nhồi từ khóa.
2. Chỉ điền **câu trả lời chuyên môn đã kiểm chứng** và **ghi chú bằng chứng/nguồn** từ kỹ thuật viên hoặc MASTER PRODUCT. Nếu chưa có nguồn, **không thêm khẳng định**.
3. So sánh đoạn cũ và mới. Không viết lại hết phần tốt, không cố kéo bài đủ 1.500/2.500 từ.
4. Kiểm tra mã thiết bị, RAM/ROM, 4G, GPS, HDMI, tương thích xe, bảo hành theo từng model; ghi rõ thông số chưa xác minh.
5. Thêm bảng/thí nghiệm/hình ảnh thật **khi giải thích tốt hơn**, không phải để đủ số lượng hình.
6. Tránh lời quảng cáo tuyệt đối, trải nghiệm tự bịa, so sánh đối thủ thiếu bằng chứng, thông tin giá và cam kết bảo hành không có nguồn.

### E. Hình ảnh

- Chọn ảnh JPEG/PNG/WebP thật từ máy; có thể chọn nhiều tệp. Ghi ALT mô tả chính xác **từng ảnh**, caption nếu hữu ích.
- Ứng dụng chuyển ảnh đầu vào sang WebP, giới hạn kích thước/tệp và không gọi nguồn ảnh bên ngoài. V6 không kiểm chứng sự thật trong ảnh bằng thị giác máy tính; con người vẫn phải duyệt.
- Ảnh trong ZIP dùng đường dẫn tương đối `media/ten-anh.webp`. **Trước khi đưa lên website**, kỹ thuật SEO phải tải ảnh lên Media Library/CMS đang dùng và thay `src` trong HTML bằng URL ảnh trên website. Đừng copy nguyên `media/...` vào CMS rồi cho rằng ảnh sẽ tự hiển thị.
- Kiểm tra ảnh mobile, zoom, nội dung bị sai model hoặc không có quyền dùng ảnh; không lạm dụng ALT lặp từ khóa.

### F. QA và bàn giao

- Xem tab HTML gốc và bản sửa; xác minh nội dung cũ được giữ đúng. Đừng bỏ qua lỗi `BLOCK`.
- Ghi tên người duyệt và kiểm 3 xác nhận: **sự thật sản phẩm**, **ảnh/links**, **SEO/preview**.
- Tải ZIP gồm `original.html` (hoàn tác), `optimized.html` (bản đề xuất an toàn), `changes.diff` (thay đổi), `qa_evidence.json`, `seo_metadata.json`, `editorial_handoff.md`, `ai_revision_brief.md`, và `media/` (nếu có).
- Lưu trạng thái công việc (Backlog / Doing / Review / Done) trong SQLite. `Done` chỉ cho phép khi không có BLOCK và đã có người duyệt + 3 xác nhận.
- `qa_evidence.json` là phiếu review **tại thời điểm xuất**, không phải chứng nhận Google hoặc nghiệm thu site trực tiếp.

### G. Khi áp dụng thay đổi thủ công lên website

1. Giữ URL đích đúng cho UPDATE; lưu backup bài gốc trước khi chỉnh sửa.
2. Kiểm tra title, meta description, canonical, H1 của trang render; chỉ một H1 hữu ích sau khi theme sinh. Schema phải khớp nội dung hiển thị.
3. Đưa ảnh đã tối ưu lên CMS, cập nhật đường dẫn đúng, kiểm tra trên điện thoại và xử lý 404.
4. Kiểm tra `robots.txt`, HTTP response, meta robots, canonical, redirect, Google Indexing trong Search Console.
5. Ghi ngày sửa thực tế và người chịu trách nhiệm; không tự thay `dateModified` chỉ để “làm mới”.
6. Theo dõi **28/56/90 ngày sau thay đổi**, so với các kỳ tương đương, cùng phân khúc truy vấn/thiết bị/quốc gia. Xem clicks/impressions/CTR/position, chuyển đổi nếu có. Điều chỉnh theo kết quả, không dựa riêng vào điểm nội bộ.

## IV. Phân công nhân sự và tiêu chí nghiệm thu

| Vai trò | Trách nhiệm |
|---|---|
| SEO Analyst | Chọn đúng URL và intent; GSC/báo cáo; ưu tiên tác vụ, link, duplicate/canonical |
| Content Editor | Lập dàn ý, chỉ cập nhật phần thiếu, viết ngắn gọn, giữ đoạn hiệu quả, xuất diff |
| Kỹ thuật sản phẩm HTD | Xác minh thông số/cấu hình/compatibility, phạm vi áp dụng, ảnh thực tế, case có chứng cứ |
| SEO Lead | Duyệt các cảnh báo, metadata, kiểm chứng SEO render, cho phép Done và theo dõi sau cập nhật |

**Điều kiện tối thiểu trước Done:** đúng URL, không còn blocker, thông số có nguồn, ảnh đã xác nhận, QA HTML được duyệt, 3 ô xác nhận và tên reviewer. **Điều kiện nghiệm thu trên site:** đã áp dụng thủ công, kiểm tra URL render/mobile, indexability và theo dõi GSC. Đây là hai cấp nghiệm thu riêng nhau.

## V. Nguồn Google dùng làm căn cứ

- [AI features and your website](https://developers.google.com/search/docs/appearance/ai-features) — Không có yêu cầu SEO AI đặc biệt, vẫn cần trang indexed & eligible for snippet.
- [Helpful, reliable, people-first content](https://developers.google.com/search/docs/fundamentals/creating-helpful-content) — Thông tin hữu ích, chính xác, có giá trị gốc.
- [Image SEO best practices](https://developers.google.com/search/docs/appearance/google-images) — ảnh liên quan, ALT có ý nghĩa, không nhồi từ khóa.

**Ghi chú vận hành:** SEO Search/AI là hệ thống tìm kiếm có nhiều tín hiệu và thay đổi; không công cụ nào đo chắc xác suất được AI trích dẫn. Hãy coi đánh giá phần mềm là **hỗ trợ quyết định có bằng chứng**.
