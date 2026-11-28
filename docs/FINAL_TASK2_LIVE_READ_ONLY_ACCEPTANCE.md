# FINAL TASK 2/2 — SEO Acceptance & Final Go/No-Go

Ngày nghiệm thu: **13/11/2026 (UTC+7)**. Không gọi API LIVE trong task này vì chưa có
phê duyệt riêng. Không sửa runtime/executor/hardlink, production DB, `.env`, WordPress
hoặc approval; không tạo phase hoặc tự chạy worker/scheduler.

**Quyết định:** **GO_LOCAL** cho phân tích cache/proposal trên database bản sao bằng
harness được kiểm thử bên dưới. **GO_LIVE_READ_ONLY: NOT_VERIFIED, chưa được cấp GO.**
**NO_GO_PRODUCTION_WRITE.** GO_LOCAL không phải nghiệm thu Agent tự động toàn bộ hoặc
cho phép mở UI đang gắn production DB.

## Trạng thái từng module

| Module / report field | Phân loại hiện tại | Bằng chứng và giới hạn |
|---|---|---|
| GSC / GSC_STATUS | NOT_VERIFIED — LIVE_NOT_VERIFIED | OAuth files/property đã cấu hình; cache 5617 hàng gắn nhãn LIVE, 09/10–07/11/2026. Không refresh token hoặc kiểm tra property thật trong task |
| GA4 / GA4_STATUS | NOT_VERIFIED — LIVE_NOT_VERIFIED | Property cấu hình hợp lệ về định dạng; cache 1105 hàng Organic Search landing. Không xác minh quyền/token/API/key-event config hiện tại |
| WordPress/WooCommerce / WORDPRESS_STATUS | NOT_VERIFIED — LIVE_NOT_VERIFIED | HTTPS base URL và credential presence có; không gọi users/me, taxonomy hoặc term discovery; không gửi nháp/revision |
| Category SEO / CATEGORY_SEO_STATUS | BLOCKED | Không có VERIFIED taxonomy snapshot/Term ID trong backup. Camera có crawl metadata cũ; URL Android Box yêu cầu không có exact crawl snapshot. Không giả lập mapping để mở gate |
| Keyword Intelligence / KEYWORD_STATUS | READY_LOCAL_ONLY | Chạy engine thật trên verified backup cache cho cả hai scopes; mapping, scoring, roadmap, cannibalization và link proposals lưu ở bản sao, execution=false |
| AI Search / AI_SEARCH_STATUS | READY_LOCAL_ONLY | Ingest/analyze observations từ SERP cache thật đã lưu; tạo local fragment bằng facts. Observations đều stale; không kết luận citation hiện tại. AI Mode NOT_SUPPORTED |
| Competitor Monitor | NOT_VERIFIED — LIVE_NOT_VERIFIED | Có 81 stored runs với nhiều trạng thái; không tính mọi run là thành công. Không thực hiện HTTP/SerpApi mới hoặc kiểm tra quota hiện tại |
| QA14 / QA14_STATUS | BLOCKED cho nội dung đang nghiệm thu | Không có independent_reviews toàn bài trong backup; native QA của hai proposal trả NOT_VERIFIED, reason MISSING_CREDENTIAL trong session cố ý bỏ credentials. Không phải kết luận key production bị thiếu |
| Growth Analytics | READY_LOCAL_ONLY | Baseline GSC thật từ cache, tách metrics và scope. GA4 Organic landing tổng hợp riêng; P4 UTM/channel attribution snapshots thiếu, conversion/AI attribution không được suy diễn |
| Traffic Distribution | BLOCKED cho publishing | Không có LIVE publisher đã xác minh hoặc channel account proof; chỉ có blueprint/mock/draft capability. Không từ test mock suy ra channel CONNECTED |

**READY_MODULES:** Keyword Intelligence, AI Search cached analysis, Growth Analytics
descriptive cache — cả ba chỉ READY_LOCAL_ONLY, có bằng chứng chạy bằng dữ liệu đã lưu.
**READY_READ_ONLY:** không có module nào được cấp nhãn này cho kết nối LIVE mới.
**BLOCKED_MODULES:** Category verified proposal/deployment, QA14 actual independent
review, public Traffic Distribution, production write/worker/scheduler. GSC/GA4/WP và
monitoring LIVE giữ NOT_VERIFIED, không tự đổi thành READY vì có key hoặc test PASS.

## Preflight cấu hình — không phải connection test

- `GOOGLE_OAUTH_CLIENT_SECRETS_FILE`, `GOOGLE_OAUTH_TOKEN_FILE`: files hiện diện;
  `APP_SECRET_KEY` có. Chưa chứng minh decrypt/refresh/login thành công.
- `GSC_SITE_URL=https://htd.net.vn/`; `GA4_PROPERTY_ID` đã nhập và là số. Không in ID
  hoặc token/credential values trong báo cáo này.
- `WP_BASE_URL=https://htd.net.vn`; `WP_USERNAME`/`WP_APP_PASSWORD` có giá trị, nhưng
  chưa xác minh quyền read/taxonomy thật.
- `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`.
  `ALLOW_HUMAN_APPROVED_WP_DRAFTS=true` trong cấu hình hiện tại là ngoại lệ ghi hẹp;
  session nghiệm thu đặt nó **false trong process riêng**, không sửa `.env`.
- Groq/SerpApi credential có về mặt cấu hình. Không gọi reviewer/SERP, không đo quota,
  billing hoặc suy ra kết nối còn hoạt động. Không tự chuyển provider.

`LIVE_READ_ONLY_STATUS=LIVE_NOT_VERIFIED`. Các log LIVE lịch sử không phải kiểm tra mới.

## Dữ liệu và hai URL đã phân tích

Nguồn là backup Online Backup đã có từ P7-DB-001, kiểm tra SHA-256 trước khi dùng.
Tạo một TEMP DB copy mới, thêm 16 bảng **chỉ trong copy**, giữ nguyên dữ liệu cũ và
kiểm tra integrity/FK. Không mở SQLite production để migration hoặc chạy init_db.
Ngày dữ liệu GSC/GA4 tối đa **07/11/2026**, không phải 13/11. Window phân tích thống
nhất dưới đây là **11/10–07/11/2026**, web/ALL devices/ALL countries theo cache hỗ trợ.

| Chỉ tiêu cache | Camera hành trình ô tô | Android Box ô tô |
|---|---:|---:|
| Keyword opportunity records | 29 | 89 |
| Trong đó có GSC_OBSERVED | 18 | 79 |
| Cannibalization candidates cần review | 0 phát hiện; không chứng minh không có | 5 |
| Internal-link suggestions | 5, PENDING | 0, không tự bịa link |
| GSC clicks / impressions | 0 / 20 | 22 / 871 |
| GSC CTR / average position | 0% / 23,15 | khoảng 2,53% / 16,85 |
| GA4 Organic landing sessions / engaged | 35 / 27 | 68 / 51 |
| AI Overview cache observations | 4 | 19 |
| AI evidence freshness | STALE | STALE |
| Local proposal state | REVIEW_PENDING | REVIEW_PENDING |
| QA14 / QA15 | NOT_VERIFIED / NOT_APPLICABLE | NOT_VERIFIED / NOT_APPLICABLE |

Opportunity records còn chứa editorial seeds chưa được xác minh; không gọi toàn bộ
29/89 là keyword mới có nhu cầu thật. GSC metrics là tổng các query rows được trả,
không phải toàn bộ property total. Average position không phải thứ hạng SERP tức thời;
20 impressions của Camera là mẫu nhỏ, không đủ kết luận mạnh hoặc dự đoán Top 3.
Không cộng GSC clicks với GA4 sessions. GA4 ở bảng là Organic landing lịch sử cùng
date window; không phải attribution theo keyword, UTM hay AI Overview.

### Camera

URL: `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/`

Crawl metadata lưu ngày 09/11/2026 có HTTP 200, canonical self, 2485 words và 1 ảnh
thiếu alt. Đây là snapshot cũ, không xác nhận website hiện tại. Khuyến nghị local:
refresh/audit đúng landing, xem ảnh thiếu alt trong ngữ cảnh, review 5 link suggestions,
đối chiếu facts trước nội dung hướng dẫn/so sánh. Ba observation cũ có overview PRESENT
và NOT_CITED trong references provider trả; không suy ra Google hiện tại không trích dẫn.

### Android Box

URL: `https://htd.net.vn/danh-muc-san-pham/android-box-o-to/`

Có dữ liệu landing trong GSC/GA4 cache nhưng thiếu exact crawl snapshot cho URL này.
Không suy URL đang 404, không tạo taxonomy mapping từ slug. Ưu tiên xác minh URL/term,
audit landing và review 5 cannibalization candidates theo intent. Không tự redirect,
canonical hoặc tạo bài trùng. AI evidence cũ/UNKNOWN không được biến thành absence.

**Category recommendations** ở đây là đề xuất AUDIT/review từ bằng chứng cache.
Native CategoryGrowth.create vẫn bị chặn vì chưa có verified taxonomy snapshot;
hai fragment được tạo là local AI Search proposals, không giả gọi chúng là Category
deployment proposals đã đủ điều kiện.

## End-to-end và QA gate

**Dữ liệu thật đã lưu:** verified backup → engine SEO thật → keyword/roadmap + local
AI Search proposal → native QA → **REVIEW_PENDING, QA14 NOT_VERIFIED**. Session cố ý
không nạp credential AI và không có proof review toàn bài hợp lệ; chưa đạt
READY_FOR_APPROVAL. Human approval giữ PENDING, chưa được cấp và chưa actionable.
QA15 không PASS trước deployment. Không gửi nội dung production tới AI.

**Positive control riêng, ghi MOCK_ONLY:** Data → analysis → proposal → mocked
independent QA → APPROVAL_PENDING. Worker start bị mock; không grant human approval,
không deploy. Control này chứng minh code gate, không nghiệm thu chất lượng bài thật
hoặc LIVE integration. Không báo real end-to-end đã hoàn tất qua QA14.

Final tests: **337 SEO module tests + 116 connector/QA/policy tests + 2 acceptance
cases = 455 PASS**, 0 FAIL/ERROR/SKIPPED/TIMEOUT. Các test module chủ yếu mock; nhãn
READY_LOCAL_ONLY dựa thêm vào cached-data execution thực tế, không chỉ test counts.
Hai harness lỗi đầu tiên đã được sửa (schema field assertion và mock free-review
configuration); log cũ giữ riêng. GA4 window được căn lại trước lần acceptance cuối.
Không có thay đổi runtime nên không chạy lại full regression; full 1059 PASS trước
đó vẫn là lịch sử, không gọi là full PASS mới cho task này.

## Safe operating mode và thao tác chính xác

1. Để chạy lại **cache-only acceptance**, từ workspace này dùng:

   ```powershell
   .\.venv\Scripts\python.exe -B -m logs.final_task2_prepare_cache
   .\.venv\Scripts\python.exe -B scripts\recovery_verify.py --timeout 180 -- -q logs\final_task2_local_acceptance.py -p no:cacheprovider
   ```

   Lệnh đầu chỉ đọc verified historical backup và tạo TEMP copy. Lệnh sau vô hiệu
   dotenv loading trong child, bind DB copy cụ thể, bỏ credentials, chặn network,
   tắt publish/draft exception/autonomous mode và không start worker/scheduler. Kết
   quả chi tiết ở `logs/final_task2_seo_acceptance.json`. Không dùng script này để
   tạo backup fresh hoặc migration production. TEMP copy chứa dữ liệu cache riêng;
   không đưa nó, context file hoặc secrets vào ZIP công khai.

2. `READ_ONLY_MODE=true` là **session policy của nghiệm thu**, không phải biến global
   hiện có trong AppConfig. Biến native của WordPress là `WP_READ_ONLY_MODE`.
   Production `.env` được core.config load với `override=True`; chỉ set `SQLITE_PATH`
   trong shell rồi mở app bình thường chưa đủ bảo đảm isolation. Không tuyên bố toàn
   app read-only tuyệt đối vì cờ WP=true khi vẫn có ngoại lệ gửi draft.

3. Không dùng `run_windows.bat`, START ALL hoặc UI đang gắn production để nghiệm thu
   này. App init_db có thể ghi schema/seeds; worker có thể ghi workflow. GO_LOCAL chỉ
   áp dụng harness/process copy ở trên, không phải giấy phép chạy production app.

4. Muốn nghiệm thu LIVE read-only, operator phải cấp **phê duyệt riêng**: account/site/
   property, hai URL, date range/row limit, số request/quota, thời hạn và DB output copy;
   cho phép OAuth refresh nếu cần, chỉ API đọc và không lưu vào production DB/secrets.
   Google read APIs có thể dùng POST cho token/report; không nhầm HTTP POST với
   WordPress content write. Cấm WP POST/PUT/PATCH/DELETE và mọi Social publish.

5. Sau khi có approval và phiên thật đã được xác minh bind DB/secrets copy, vào
   Connections (`pages/02_Connections.py`) theo thứ tự **Cấp quyền OAuth** nếu cần →
   **Kiểm tra GSC** → **Kiểm tra GA4** → **Kiểm tra WordPress REST API**. OAuth source
   dùng webmasters.readonly và analytics.readonly; WP connection đọc users/me. Kiểm
   tra category taxonomy/Term ID bằng GET đúng hai URL, không dự đoán REST namespace.
   Không bấm Đồng bộ vào production hoặc START ALL. Chưa có approved LIVE session
   được dựng/nghiệm thu trong task này; không coi các bước tương lai là đã PASS.

6. Lưu timestamp/account/property/scope/readback và trạng thái nguồn thực tế khi
   được phép kiểm tra. Từng module chỉ được nâng READY_READ_ONLY sau bằng chứng kết
   nối thật mới. Reviewer thật cần approval riêng về nội dung được gửi và budget;
   không lấy mock PASS thay QA14. Nếu thiếu/quota/API lỗi, giữ NOT_VERIFIED và dừng gate.

## Kết luận cuối

`PRODUCTION_DB_STATUS=BLOCKED_FOR_WRITES_UNCHANGED`; N1 và production migration giữ
NO-GO của task1. Khả năng phân tích SEO local đã được chứng minh trên dữ liệu cache
mà không phụ thuộc migration production. Kết nối LIVE, cập nhật public, deploy và
autonomous operation chưa được nghiệm thu.

Đã cập nhật 5 file ai_context và SHA-256. **Dừng sau FINAL TASK 2/2; không tự tạo task
tiếp theo, sửa executor, chạy worker hoặc deploy.**
