> **Vận hành hiện tại — 23/11/2026:** chạy trên Windows, AI chuẩn bị và QA; người dùng duyệt, tải gói và tự đăng WordPress. Tự gửi nháp đã tắt. Hướng dẫn hiện hành: [OPERATIONS_WINDOWS.md](OPERATIONS_WINDOWS.md). Các checkpoint bên dưới là lịch sử.

> Cập nhật 2026-11-07: chế độ AI tự lập kế hoạch và thực hiện đã được nối vào pipeline. Gemini lập kế hoạch/viết/sửa; Groq QA-14; SerpApi tự tìm URL đối thủ. Người dùng duyệt để gửi **WordPress draft** (NEW) hoặc **autosave/revision** (UPDATE bài public). Không tự publish. Xem [luồng hiện tại](WORKFLOW_CURRENT.md) và [kết quả kiểm thử](TEST_RESULTS.md). Các số kiểm thử cũ bên dưới là lịch sử.

# HTD SEO AI Command Center (`https://htd.net.vn`)

> Tích hợp Groq + SerpApi — 2026-11-07: Gemini viết bài, Groq phúc khảo QA-14; SerpApi lấy bằng chứng Google SERP. Cấu hình keyword/URL tại **Kết nối API → Đối thủ & SerpApi**. Key chỉ lưu `.env`; không đóng gói credential. Giữ WordPress READ-ONLY và Approval Gate. Kết nối LIVE chưa nghiệm thu; xem [AUDIT_FIX_REPORT.md](AUDIT_FIX_REPORT.md), [TEST_RESULTS.md](TEST_RESULTS.md) và [hướng dẫn Windows](README_WINDOWS.md).

Phần mềm điều hành chiến dịch SEO 60 ngày, kiểm toán kỹ thuật (Technical SEO Audit), đối chiếu từ khóa chống trùng lặp (Cannibalization Detection), sinh nội dung AI chuẩn xác theo hồ sơ **MASTER PRODUCT** và xuất bản an toàn ở chế độ **WordPress Draft** dành riêng cho **HTD Việt Nam** (`https://htd.net.vn`).

## 1. Kiến trúc Hệ thống & Nguồn Dữ liệu Thực tế Đã Tích hợp

Hệ thống được thiết kế theo mô hình Modular Python 3.11+ (Streamlit Desktop-first UI + SQLite/SQLAlchemy 21 bảng + Services + Connectors) và đã nạp sẵn toàn bộ 3 nguồn dữ liệu thực tế của HTD Việt Nam trong thư mục `sample_data/` & `data/htd_seo.db`:

1. **`HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx` (7 sheets, 117 đề tài)**:
   - `01 - MASTER BÀI VIẾT`: 117 đề tài chia chính xác thành **83 bài `HƯỚNG DẪN`**, **18 bài `NHẬT KÝ LẮP ĐẶT`**, **10 bài `Ô TÔ MỚI`**, **6 bài `SỰ KIỆN`**.
   - `06 - PROMPT MASTER!B2`: Quy tắc biên tập gốc của HTD được nhúng cứng vào bộ sinh bài (`services/content_generator.py`) và bộ kiểm duyệt QA (`services/content_qa.py`).
2. **`MASTER_PRODUCT.xlsx` (32 sheets, 29 mã sản phẩm, 829 thông số có tọa độ ô nguồn)**:
   - Bao gồm sheet `DANH MỤC`, `TÍNH NĂNG ĐẶC BIỆT HTD` và 29 sheet sản phẩm chi tiết (`HTD-AP 168`, `HTD-D12SE NEW`, `HTD-D12S PRO`, `HTD-D14 ULTRA NEW`, `HTD-D15 ULTRA NEW`, `HTD-D14ULTRA ADAS`, `HTD-D15 ULTRA ADAS`, `HTD-D10 PLUS`, `HTD-D10 PRO`, các dòng Camera hành trình `C20/C23/C25/C26`, cảm biến áp suất lốp `TPMS D22/D23/D24/D26G`, màn hình `MHU/ODO/Gương điện VinFast VF3/VF5`, bơm kích bình `P25/PK026`).
   - Lưu vết nguồn dữ liệu (`source_file`, `sheet_name`, `cell_or_range`, `last_imported_at`, `verification_status`) tới từng ô Excel (ví dụ: `DANH MỤC!G4:H4` xác nhận `HTD-AP 168` **không có CH Play/SIM 4G** và **không có GPS độc lập**).
3. **`sitemap_snapshot.md` / `Markdown đã dán (1).md` (182 URL bài viết thực tế)**:
   - Tự động đối chiếu với 117 từ khóa Master (không tin mù quáng vào trạng thái `Chưa viết` trong Excel): phát hiện **65 đề tài cần `UPDATE`**, **25 đề tài có nguy cơ tự cạnh tranh (`MERGE_REVIEW`)**, **23 đề tài `HOLD`** (do thuộc `NHẬT KÝ LẮP ĐẶT` hoặc `SỰ KIỆN` chưa có tư liệu thật) và **4 đề tài `NEW` (Content Gap)**.

## 2. Hướng dẫn Cài đặt & Chạy Trực tiếp trên Windows PowerShell

Mở **Windows PowerShell** tại thư mục giải nén `htd-seo-ai-command-center` và chạy tuần tự các lệnh sau:

```powershell
# Bước 1: Tạo môi trường ảo Python 3.11+
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Bước 2: Cài đặt thư viện
pip install --upgrade pip
pip install -r requirements.txt

# Bước 3: Tạo file cấu hình môi trường .env từ mẫu
Copy-Item .env.example .env

# Bước 4: Khởi tạo 21 bảng cơ sở dữ liệu và nạp toàn bộ dữ liệu thực tế HTD
python scripts/init_db.py
python scripts/seed_real_data.py

# Bước 5: Chạy bộ kiểm thử tự động (10 bộ test nghiệm thu)
python scripts/run_tests.py
# Hoặc chạy bằng pytest:
pytest -v

# Bước 6: Khởi động giao diện điều hành HTD SEO AI Command Center
streamlit run app.py
```

Sau khi chạy lệnh `streamlit run app.py`, trình duyệt sẽ tự động mở tại địa chỉ `http://localhost:8501`.

## 3. Hướng dẫn Chạy bằng Docker / Docker Compose

```powershell
Copy-Item .env.example .env
docker compose up --build -d
```

Truy cập ứng dụng tại `http://localhost:8501`. Dữ liệu SQLite (`data/htd_seo.db`), file HTML xuất ra (`exports/`) và nhật ký (`logs/`) được gắn volume lưu bền vững trên máy chủ.

## 4. Hướng dẫn Cấu hình Xác thực An toàn (GSC, GA4, WordPress, Gemini API)

### A. Kết nối Google Search Console (GSC) & Google Analytics 4 (GA4) — Quyền Đọc Tối Thiểu (Read-Only)
1. Truy cập [Google Cloud Console](https://console.cloud.google.com/), bật 3 API: **Google Search Console API**, **Google Analytics Data API**, **PageSpeed Insights API**.
2. Tạo **OAuth 2.0 Client ID** (loại *Desktop App*), tải file JSON về và lưu vào `secrets/google_client_secret.json`.
3. Cấp quyền `Viewer` / `Read-only` cho tài khoản Google trên GSC Property `https://htd.net.vn/` và GA4 Property của HTD.
4. Điền `GSC_SITE_URL=https://htd.net.vn/` và `GA4_PROPERTY_ID=<Mã_Property_Số>` vào file `.env`.
   - Scopes tối thiểu được sử dụng:
     - `https://www.googleapis.com/auth/webmasters.readonly`
     - `https://www.googleapis.com/auth/analytics.readonly`
   - Refresh token sau khi cấp quyền được mã hóa tự động (Fernet AES-128/SHA256) tại `secrets/google_oauth_token.enc`.

### B. Kết nối WordPress REST API (`https://htd.net.vn`) — Chế độ Draft-Only Mặc Định
1. Đăng nhập trang quản trị WordPress `https://htd.net.vn/wp-admin`.
2. Tạo một tài khoản biên tập riêng cho tích hợp (ví dụ: `htd_seo_bot`, vai trò *Editor* hoặc *Author*).
3. Vào **Users → Profile → Application Passwords**, tạo mật khẩu ứng dụng mới.
4. Điền vào file `.env`:
   ```ini
   WP_BASE_URL=https://htd.net.vn
   WP_USERNAME=htd_seo_bot
   WP_APP_PASSWORD=xxxx xxxx xxxx xxxx xxxx xxxx
   WP_DEFAULT_STATUS=draft
   WP_ALLOW_DIRECT_PUBLISH=false
   ```
5. Hệ thống khóa cứng chế độ `draft` (chỉ tạo bản nháp sau khi người vận hành tích ô xác nhận duyệt trên màn hình `08. WordPress Draft`).

### C. Kết nối Gemini API
Điền khóa API vào `.env`:
```ini
GEMINI_API_KEY=AIzaSy...
GEMINI_MODEL_NAME=gemini-2.5-flash
ALLOW_SEND_GSC_GA4_TO_AI=false
```
Khi chưa điền `GEMINI_API_KEY`, hệ thống tự động sử dụng **Deterministic Evidence-Pack Engine** tích hợp sẵn để tạo SEO Brief và mã HTML WordPress sạch chuẩn `MASTER PRODUCT` ngay lập tức.
