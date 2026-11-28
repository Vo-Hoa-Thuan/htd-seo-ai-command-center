# LIVE READ-ONLY — Đề nghị phê duyệt riêng

**PENDING. Chưa cấp approval và chưa gọi API LIVE.**

## Account và phạm vi

- Google account do bạn xác nhận: **mkt.htdvietnam@gmail.com**. Email này chưa được API identity xác minh; lượt đọc sẽ kiểm tra quyền property và GA4 account resource. Không tự đổi tài khoản.
- GSC property: **https://htd.net.vn/**.
- GA4 property: **557097147**; đọc metadata/account/data stream để đối chiếu website HTD.
- WordPress: dùng bản sao credential đang cấu hình ở WP_USERNAME; không hiển thị giá trị credential. GET users/me xác minh user ID thật.
- Hai danh mục: `/danh-muc-san-pham/camera-hanh-trinh-o-to/` và `/danh-muc-san-pham/android-box-o-to/`.

## Phiên riêng đã chuẩn bị

Database là bản sao từ backup đã kiểm SHA; integrity/FK đạt, bổ sung 16 bảng chỉ trên copy. Token/client secret dùng bản sao; OAuth token được mã hóa lại bằng session key mới, profile secrets được mã hóa. Thư mục có DACL operator + SYSTEM.

Child chặn dotenv override=True về production, bind DB/token/logs/exports vào session và chặn SQLite ngoài session. WordPress read-only; autopublish và ngoại lệ gửi nháp đều false. Không mở UI, START ALL, worker, scheduler, Social hoặc AI provider.

Đây là cách ly vận hành path/config đã kiểm thử, không tuyên bố đóng N1 hoặc bảo vệ khỏi actor toàn quyền/cùng SID trên host.

## OAuth scopes

- `https://www.googleapis.com/auth/webmasters.readonly`
- `https://www.googleapis.com/auth/analytics.readonly`

Copied token đã được kiểm scopes/token_uri offline. Không xin quyền write, không tự re-consent hoặc đổi account.

## Endpoint allowlist

| Method | Endpoint | Mục đích / giới hạn |
|---|---|---|
| POST | `https://oauth2.googleapis.com/token` | Chỉ grant_type=refresh_token, tối đa 1 lần nếu cần; ghi token mới ở copy |
| GET | `https://www.googleapis.com/webmasters/v3/sites` | Xác minh quyền exact property HTD, 1 lần |
| POST | `https://www.googleapis.com/webmasters/v3/sites/https%3A%2F%2Fhtd.net.vn%2F/searchAnalytics/query` | Đọc query/page/date, tối đa 2 pages |
| POST | `https://analyticsdata.googleapis.com/v1beta/properties/557097147:runReport` | Organic landing/day, tối đa 2 pages |
| GET | `https://analyticsadmin.googleapis.com/v1beta/properties/557097147` | Xác minh property metadata |
| GET | `https://analyticsadmin.googleapis.com/v1beta/accounts/{parent-account}` | Chỉ account được trả từ property trên |
| GET | `https://analyticsadmin.googleapis.com/v1beta/properties/557097147/dataStreams` | pageSize=50; không tự phân trang |
| GET | `https://htd.net.vn/wp-json/` | REST index |
| GET | `https://htd.net.vn/wp-json/wp/v2/users/me` | REST authentication |
| GET | `https://htd.net.vn/wp-json/wp/v2/taxonomies` | Xác minh product_cat |
| GET | `https://htd.net.vn/wp-json/{product_cat-namespace}/{rest_base}` | Chỉ route được index/taxonomy quảng bá, đúng 2 slug đã nêu |
| GET | `https://htd.net.vn/wp-json/{product_cat-namespace}/{rest_base}/{TermID}` | ID phải lấy từ collection đúng slug/link/taxonomy, không đoán ID |
| GET | `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/` | HTTP status và canonical |
| GET | `https://htd.net.vn/danh-muc-san-pham/android-box-o-to/` | HTTP status và canonical |

WordPress **chỉ GET**. Không OPTIONS, POST, PUT, PATCH hoặc DELETE lên website.

## Dữ liệu, thời gian và quota

- Window cố định: **04/11/2026–10/11/2026**, inclusive, cùng date range cho GSC/GA4. Ghi rõ timezone của property; không cộng clicks với sessions.
- GSC đọc tối đa **2.000 query/page/date rows của property**; GA4 tối đa **2.000 Organic Search landing/day rows**. Phân tích tập trung hai URL. Page size 1.000; tối đa 2 pages/source. Truncated/error không được báo complete hoặc nâng watermark.
- Tối đa **18 HTTP requests**: 1 refresh + 1 GSC sites + 2 GSC query + 2 GA4 report + 3 GA4 Admin + 9 WordPress/public GET.
- Watchdog tối đa **25 giây/request**, kể cả streaming; toàn child tối đa **10 phút**, không vượt approval expiry. Timeout dừng child; không retry mù.
- Không automatic retry, redirect, proxy, TLS verification override. Chỉ chạy một lượt execute; counter và execution claim được lưu.
- Approval hết hạn **30 phút từ lúc bạn phê duyệt**. Không tự gia hạn hoặc mở rộng dữ liệu/quota.
- Ngân sách mua dịch vụ thêm: **0 USD**. Không gọi AI/Groq/Gemini/SerpApi, không bật billing. Google API dùng quota tài khoản hiện có; quota/billing còn lại chưa xác minh, không cam kết giới hạn cứng hóa đơn nhà cung cấp.
- Nếu API/quota/auth lỗi: lưu đúng trạng thái; không fallback mock thành LIVE, không tự trả phí hoặc đổi provider.

## Nơi lưu kết quả

Session:
`C:\Users\Admin\AppData\Local\Temp\htd_live_readonly_12c8b6a064f2491f8cb0ee3ab2170b6a`

- `acceptance.db`: dữ liệu mới, taxonomy snapshots, analysis/proposals/QA trên copy.
- `results/request_audit.json`, `request_counts.json`, `live_reads.json`, `seo_analysis.json`, `acceptance_results.json`: bằng chứng đã bỏ auth headers/tokens/password.
- `private/`: key/secrets copy/encrypted profile; không đưa vào ZIP hoặc gửi ra ngoài.
- Báo cáo tóm tắt và checkpoint ở workspace; không ghi DB/.env/token production.

## Không thuộc approval này

- Reviewer thật / gửi nội dung cho AI: **không được phép**. QA14 giữ NOT_VERIFIED hoặc REVIEW_PENDING khi chưa có proof. QA15 không PASS trước deployment.
- Không SerpApi LIVE; AI Overview chỉ phân tích cache có nhãn tuổi, không xác nhận citation/AI Mode hiện tại.
- Không production migration, draft/revision, human content approval, Social, fake traffic hoặc deploy.

Plan hash: `c776d6aa2016f33160a9e7f9c5fbe47a78f328e4bcca07932d5a70a46be8fc3a`

**Chỉ thực hiện sau câu trả lời phê duyệt riêng cho đúng gói này. Prompt giao nhiệm vụ và xác nhận email không phải approval.**
