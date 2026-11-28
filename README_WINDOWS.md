> **Vận hành hiện tại — 23/11/2026:** chạy trên Windows, AI chuẩn bị và QA; người dùng duyệt, tải gói và tự đăng WordPress. Tự gửi nháp đã tắt. Hướng dẫn hiện hành: [OPERATIONS_WINDOWS.md](OPERATIONS_WINDOWS.md). Các checkpoint bên dưới là lịch sử.

# Groq Free — tiếp tục QA bản thảo đã lưu (2026-11-07)

Cấu hình hiện tại giữ Ollama local làm writer và Groq làm reviewer độc lập. `GROQ_FREE_REVIEW_MODE=true` được bật theo xác nhận tài khoản Free của người dùng. Không nâng gói, thêm thẻ hoặc bật billing. Giới hạn token của tool không phải số dư ngân hàng; các số USD dự phòng cũ không phải hóa đơn.

**Bước tiếp theo:** làm mới Automation Center bằng Ctrl+F5, giữ Ollama mở và bấm **Tiếp tục QA bản thảo đã lưu** một lần. Nút này không chạy lại đồng bộ hoặc tạo bài mới. Khi QA phát hiện lỗi thật, cơ chế sửa hiện có có thể sửa bản thảo, lưu version và QA lại; tối đa ba lần sửa cho mỗi draft, kể cả sau restart. Chỉ khi toàn bộ QA bắt buộc đạt mới xuất hiện ở Bài chờ duyệt. Nút bị khóa khi Pause/Safe Stop; dùng Tiếp tục trước nếu muốn chạy lại.

QA Free dùng toàn bộ HTML gốc chia theo khoảng ký tự liên tiếp có ngữ cảnh chồng lấn và outline. Mỗi khoảng phải được đối chiếu với đầy đủ facts của từng sản phẩm liên quan. Facts được nén bảng tham chiếu không mất trường, gồm nguồn/sheet/cell. Không cắt bỏ nội dung/thông số hoặc dùng bản tóm tắt AI để thay review. Tokenizer GPT-OSS chạy offline và dữ liệu công khai được kiểm tra SHA256. Mỗi gói có giới hạn cấu hình 8.000 token bao gồm khung dự phòng và tối đa 1.024 token kết quả/reasoning; tài khoản có giới hạn khác vẫn có thể từ chối và phải chờ/cấu hình lại. Không suy diễn limit cấu hình là quota được nhà cung cấp bảo đảm.

Bản #84 cần 36 phần, #85 cần 30 phần theo dữ liệu hiện tại. Đây là 66 phạm vi khác nhau cần xác minh, không phải 66 lần viết lại. Thông thường tối đa một lượt Groq của tool mỗi 65 giây; còn chịu quota ngày, ứng dụng khác dùng cùng tài khoản và ngân sách nội bộ. Có thể phải chờ sang ngày tiếp theo, không bảo đảm hai bài được duyệt ngay hoặc cùng ngày. Xem **Chi tiết và lịch sử → Chẩn đoán → Phần đã xác minh**. Mỗi phần có cache/checkpoint SQLite theo nội dung, nguồn, model, credential fingerprint và phiên bản giao thức. Restart không xóa phần đã làm.

Lịch `pending_qa_review` kiểm tra mỗi phút nhưng chỉ chạy sau khi được kích hoạt bằng nút hoặc một lượt QA người dùng đã khởi động. Khi Pause/Safe Stop không gọi phần mới. Không tạo scheduler mỗi rerun; dùng worker/scheduler/lease SQLite hiện có. API 429 tôn trọng thời gian chờ và không được xem là một lần sinh nội dung thất bại; lỗi thực tối đa ba lần trên một phần. HTTP 413 mới bị chặn để kiểm tra cấu hình, không tự gửi lặp vô ích.

Giữ nguyên ngân sách 500.000 token/ngày, không tự nâng. Các reservation cũ được giữ nguyên. Chỉ phần giữ chỗ mới được điều chỉnh khi provider báo usage hợp lệ; request mới bị từ chối trước sinh nội dung (401/403/413/429) được giải phóng allocation và có audit, không gọi đó là hóa đơn hoặc token thực đã xử lý. Timeout/consumption không rõ vẫn giữ reservation bảo thủ. Theo Free mode, phần QA mới không giữ chỗ USD; chi phí tài khoản thực vẫn do gói trên Groq quyết định. Ollama dùng điện/RAM/GPU; SerpApi vẫn có quota Free riêng.

Source có dependency `tiktoken==0.12.0` và bộ tokenizer công khai kèm license. Máy hiện tại đã được cài; nếu chuyển checkpoint sang máy khác, cài requirements trước. `GROQ_FREE_REVIEW_MODE=false` giữ đường reviewer cũ; đổi cấu hình profile cần restart app/worker. Gemini key vẫn giữ nguyên, không có fallback cloud/paid tự động.

Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. QA-15 không PASS trước deployment; chỉ người dùng duyệt mới gửi draft/revision. **NOT READY FOR LIVE** cho đến khi các phần QA thật hoàn tất và các kiểm tra thực tế bắt buộc có bằng chứng.

Các phần sau là lịch sử checkpoint trước.

---

# Writer Ollama local — cấu hình hiện tại (2026-11-07)

> Đo trên máy hiện tại: lập kế hoạch 7 mục mất khoảng 98 giây; một bản thảo 2.315 từ mất khoảng 9 phút 18 giây sau tối ưu bộ nhớ. Bài dài chạy chậm là giới hạn thực tế của cấu hình local; chưa đạt QA-14 thì chưa xuất hiện ở hàng duyệt. Không bấm START ALL lặp để cố tăng tốc.

> Tối ưu runtime máy này: Ollama dùng user environment `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1`. Đây là thiết lập chung cho Ollama, không phải biến .env của tool. Giá trị cũ được lưu nội bộ tại `logs/ollama_runtime_before.json`. Hoàn tác bằng cách khôi phục ba giá trị user environment cũ rồi thoát/mở lại Ollama. Nén KV có thể ảnh hưởng đầu ra; reviewer/QA vẫn bắt buộc. [Tài liệu Ollama](https://docs.ollama.com/faq#how-can-i-set-the-quantization-type-for-the-kv-cache).

Phần lập kế hoạch, viết và sửa bài đã hỗ trợ Ollama local; cấu hình Gemini được giữ để quay lại sau. Writer không tự fallback sang Gemini hoặc Ollama cloud khi gặp lỗi. Groq vẫn phúc khảo QA-14 độc lập; bạn duyệt mới được gửi bản nháp/revision WordPress.

Cấu hình trong `.env` hiện tại:

```dotenv
WRITER_PROVIDER=ollama
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL_NAME=qwen3:4b-instruct
OLLAMA_CONTEXT_LENGTH=32768
OLLAMA_MAX_OUTPUT_TOKENS=8192
OLLAMA_TIMEOUT_SECONDS=900
```

Mở Ollama trên Windows rồi vào **Connections → Ollama local → Kiểm tra tạo nội dung Ollama local**. Xác minh thành công thì vào **Automation Center → START ALL**. Xem tiến độ, công đoạn Bài viết và nhật ký trong Chi tiết và lịch sử. Bài đủ QA xuất hiện ở Bài chờ duyệt. Không cần nhập Ollama API key; model đã cài trên máy. Cài Ollama mà chưa tải model phù hợp sẽ báo MODEL_NOT_INSTALLED, không tự tải hoặc chuyển cloud.

Ollama local có chi phí API bằng 0, nhưng sử dụng RAM/GPU/CPU và điện. Groq/SerpApi vẫn là dịch vụ riêng có quota/giá của nhà cung cấp; không tuyên bố toàn bộ workflow miễn phí vô hạn. Token được giữ chỗ trước và ghi nhận số đếm của Ollama khi hoàn tất. Lỗi/timeout giữ reservation bảo thủ. Chi phí cloud cũ không được xóa khỏi ledger.

Context là giới hạn tối đa; từng yêu cầu dùng lượng ngữ cảnh vừa đủ theo ước lượng bảo thủ. Nếu bằng chứng vượt giới hạn, báo OLLAMA_CONTEXT_LIMIT và không cắt dữ liệu. Request sinh nội dung có timeout 600 giây; cấu hình cho phép 10–900 giây. Model bị cắt/rỗng/lỗi không thành kế hoạch VERIFIED hoặc bài fallback. Task/plan cache có provider/model digest/cấu hình; đổi model không lẫn cache Gemini. Một lease SQLite giữ chỉ một yêu cầu Ollama của tool cùng lúc, không khóa ứng dụng Ollama khác ngoài tool.

Giữ `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`, reviewer Groq và toàn bộ QA/Approval Gate. Khi muốn dùng lại Gemini, đặt `WRITER_PROVIDER=gemini`; vào Connections hoặc START ALL để nạp lại cấu hình. Key Gemini cũ vẫn được giữ; phải xác minh quyền tạo nội dung và xử lý 403 phía Google trước khi dùng. Nếu có worker chạy bằng process riêng, restart worker sau khi đổi provider để nhận cùng cấu hình.

Các phần bên dưới là lịch sử hướng dẫn Gemini và checkpoint trước.

---

> Cập nhật 2026-11-07: chế độ AI tự lập kế hoạch và thực hiện đã được nối vào pipeline. Gemini lập kế hoạch/viết/sửa; Groq QA-14; SerpApi tự tìm URL đối thủ. Người dùng duyệt để gửi **WordPress draft** (NEW) hoặc **autosave/revision** (UPDATE bài public). Không tự publish. Xem [luồng hiện tại](WORKFLOW_CURRENT.md) và [kết quả kiểm thử](TEST_RESULTS.md). Các số kiểm thử cũ bên dưới là lịch sử.

# Windows / Python 3.13 — HTD SEO AI V5

## Tích hợp Groq và SerpApi (2026-11-07)

Gemini vẫn là writer. Groq được dùng cho reviewer QA-14 độc lập khi `QA_REVIEWER_PROVIDER=groq`; key chỉ đặt trong `.env` tại `GROQ_API_KEY`. `GROQ_MODEL_NAME` mặc định `openai/gpt-oss-120b`; `QA_REVIEWER_MODEL` nếu đặt sẽ override model reviewer. Không nhập Groq key vào biến Gemini. Đổi provider/model làm mất hiệu lực cache/proof cũ; cần QA lại trước khi duyệt. Khi chọn Groq, lỗi/thiếu credential không tự chuyển reviewer sang Gemini hoặc rule-based PASS.

SerpApi: đặt `SERP_PROVIDER=serpapi`, `SERPAPI_API_KEY` trong `.env`. Quốc gia/ngôn ngữ qua `SERPAPI_GL=vn`, `SERPAPI_HL=vi`; `SERPAPI_LOCATION` tùy chọn. Adapter dùng Google Search API chính thức của SerpApi; không cấu hình URL chứa API key.

Vào **Kết nối API → 5. Groq — Reviewer QA-14** để xem trạng thái cấu hình và nút **Kiểm tra Groq** (chỉ đọc Models API). **6. Đối thủ & SerpApi → Kiểm tra SerpApi & quota** gọi Account API, chưa tạo search. Các nút chỉ gọi mạng khi người dùng bấm; mở trang không gọi API.

Trong **Đối thủ & SerpApi**, thêm dòng keyword, URL HTD, URL đối thủ vào bảng, bấm **Lưu keyword & URL đối thủ**. Save chỉ lưu SQLite, chưa audit. Không tự tạo URL từ danh sách thương hiệu. START ALL dùng targets đã lưu; chưa có targets giữ BLOCKED_BY_CONFIGURATION. Audit chỉ SUCCESS khi cả trang và vị trí của URL đó trong SERP được xác minh.

`SERPAPI_CACHE_TTL_HOURS=24` lưu kết quả theo keyword, quốc gia/ngôn ngữ/vị trí và credential scope; timestamp bằng chứng giữ nguyên khi đọc cache. `SERPAPI_MONTHLY_REQUEST_LIMIT=250` là cap cục bộ theo tháng UTC, đếm trước request và gồm cả lỗi/timeout; không phải cam kết còn đủ quota gói miễn phí. Chu kỳ quota thật hoặc usage từ ứng dụng khác có thể khác; Account API hiển thị quota thực. Không tự retry search khi hết quota/lỗi. Cache chỉ lưu kết quả đã kiểm tra, không lưu raw JSON có thể chứa api_key.

Migration additive thêm `serp_search_cache`; các request search giữ chỗ trong `sync_runs`. Không lưu key SerpApi/Groq vào database. Reviewer dùng ledger/budget và cache sẵn có, thêm provider vào cache binding. Token/cost hiển thị có dự phòng bảo thủ; không gọi đó là hóa đơn thật hoặc khẳng định tài khoản free.

Giữ `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`. Khởi động lại app/worker sau sửa `.env`; automation đang PAUSED được giữ PAUSED. Các provider chỉ được nghiệm thu bằng HTTP mock; key có mặt không có nghĩa đã kiểm chứng kết nối LIVE. Chi tiết lần tích hợp mới trong AUDIT_FIX_REPORT.md và TEST_RESULTS.md.

## Tài liệu checkpoint trước (2026-11-06)

**NOT READY FOR LIVE — competitor BLOCKED_BY_CONFIGURATION.** Chưa có URL đối thủ và nguồn SERP hợp lệ trong cấu hình hiện tại. Giữ WordPress read-only và Human Approval Gate. Xem `AUDIT_FIX_REPORT.md` và `TEST_RESULTS.md`; không có kiểm thử API thật trong phiên này. Các hướng dẫn V4 bên dưới là tài liệu cũ; không nạp lại dữ liệu hoặc ghi đè `.env` khi dùng thư mục đang có dữ liệu HTD.

Competitor đọc `integration_settings.config_json` tại `service_name='competitor_monitor'`. Cấu trúc gồm `targets`: danh sách `{keyword, htd_url, competitor_url}` với URL HTTPS đầy đủ; `serp_source`: `{provider, endpoint}` của nguồn HTTP JSON đã được người vận hành xác nhận. Endpoint nhận GET `q=<keyword>`, phải trả `organic_results: [{link, position}]` hoặc `results: [{url, position}]`, trong đó position là số nguyên dương. `data_label` là LIVE, MOCK hoặc IMPORTED; thiếu nhãn được hiểu là phản hồi LIVE từ endpoint đã cấu hình. Không đặt credential trong URL. Danh sách thương hiệu mặc định không thay thế cấu hình URL/SERP. Thiếu cấu hình không sinh thứ hạng hoặc bằng chứng giả; kiểm tra trang thành công riêng lẻ chưa đủ cho SUCCESS toàn audit.

Scheduler có 8 lịch, gồm `daily_content_optimization` mỗi 24 giờ. Chuỗi phụ thuộc: sync → audit/scoring → đề xuất; sitemap/audit chạy độc lập với Google, scoring yêu cầu GSC thành công và technical audit, không bắt buộc GA4 hoặc competitor. Nếu GSC đạt và GA4 lỗi, sync giữ PARTIAL. Đề xuất ưu tiên UPDATE, cần snapshot HTTP 200 và Post ID có sẵn cho UPDATE. Chỉ dữ liệu GSC mới gần đây hoặc lỗi High/Critical đang OPEN mới kích hoạt; fingerprint không đổi không gọi writer lại. Draft cục bộ có checkpoint được dùng lại khi QA chưa xác minh.

Task/checkpoint được lưu trong `seo_tasks`, `content_optimization_runs`; kiểm tra đối thủ lưu trong `competitor_audit_runs`. Khởi động ứng dụng áp dụng migration additive hiện có; bản dữ liệu thật không bị migration trong phiên nghiệm thu. Chi phí task là mức dự phòng (`RESERVED_NOT_BILLED`), không phải hóa đơn API; `actual_cost_usd` giữ NULL khi chưa có số thực. QA 01–14 phải đạt mới vào Approval Center, QA-15 trước deployment giữ NOT_APPLICABLE. Scheduler chỉ tạo draft trong SQLite và không ghi WordPress.

Với dự án hiện tại, dùng PowerShell tại thư mục source:

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts\run_tests.py
```

Runner kiểm thử dùng SQLite tạm, không nạp `.env`, chặn kết nối API thật và dừng cây tiến trình khi quá hạn. Giới hạn: 60 giây/module, 300 giây/toàn bộ; không tự chạy lại. JUnit XML nằm trong `logs/regression_test_*.xml`.

Chạy riêng một nhóm với timeout hữu hạn:

```powershell
.\.venv\Scripts\python.exe scripts\recovery_verify.py --timeout 60 -- -q tests/test_19_recovery_safety.py -p no:cacheprovider
```

Sau khi xem báo cáo, mở ứng dụng cục bộ bằng:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address=127.0.0.1 --server.port=8501
```

Giữ `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`. Không dùng Start All để triển khai WordPress. Approval cũ chưa gắn hash cần chạy QA và duyệt lại. Cập nhật cần Post ID hợp lệ; rollback live cần xác nhận riêng và snapshot remote, chỉ áp dụng cho bài nháp chưa bị sửa từ bên ngoài.

Start All/Resume lưu trạng thái RUNNING và kích hoạt scheduler; Pause lưu PAUSED; Safe Stop lưu STOPPED và tắt lịch. App/worker khởi động lại sẽ khôi phục trạng thái đã lưu, không tạo workflow mới. Máy chưa từng được bật automation sẽ không tự chạy. Lease task 120 giây, heartbeat 10 giây; scheduler có lease riêng 30 giây, heartbeat 5 giây. Task crash được nhận lại khi lease hết hạn, theo retry limit và checkpoint cũ.

### Cấu hình reviewer và incremental sync

- Reviewer mặc định bắt buộc: QA_INDEPENDENT_REVIEW_REQUIRED=true, QA_INDEPENDENT_REVIEW_ENABLED=true. Dùng QA_REVIEWER_API_KEY riêng hoặc GEMINI_API_KEY đã cấu hình tại máy; QA_REVIEWER_MODEL tùy chọn, mặc định dùng model Gemini hiện có. Không đưa giá trị key vào source hoặc lệnh chia sẻ.
- Timeout reviewer mặc định 20 giây; đầu ra tối đa 2048 token. Cache theo HTML, keyword, bằng chứng, context, model và phiên bản quy tắc, TTL dùng CACHE_TTL. Reviewer thiếu key/hết budget/API lỗi/timeout/JSON không hợp lệ trả NOT_VERIFIED và chặn duyệt khi bắt buộc. Mở QA Center để chạy đầy đủ QA; report QA cũ thiếu proof độc lập phải chạy lại trước khi duyệt.
- DAILY_TOKEN_BUDGET và DAILY_API_COST_LIMIT giới hạn tài nguyên. Lượt review giữ chỗ token/cost trước khi gọi API và ghi nhận bảo thủ trên lỗi; QA_REVIEWER_CALL_COST_RESERVE_USD mặc định 0.05 là mức giữ chỗ cấu hình, không phải tuyên bố về giá hoặc hóa đơn thực tế của provider.
- Sync ban đầu mặc định 28 ngày, kết thúc trễ 2 ngày; lookback mặc định 3 ngày để sửa số liệu đến muộn. Watermark lưu theo nguồn/property/dimensions/nhãn trong sync_watermarks; sync_day_coverage theo dõi ngày đã hoàn thành, source_daily_metrics giữ dữ liệu theo ngày.
- Chỉ transaction ghi thành công mới cập nhật coverage/watermark. Khoảng lỗi, pagination TRUNCATED hoặc thiếu ngày liên tục không được đẩy watermark vượt qua. LIVE/MOCK/DEMO/IMPORTED là các khóa riêng; dữ liệu mock không được nâng thành watermark LIVE.
- Các bảng aggregate/CSV lịch sử được giữ nguyên. Không tách tổng của một kỳ thành ngày giả. Dashboard/scoring ưu tiên dữ liệu daily mới đúng scope/nhãn và dùng dữ liệu lịch sử khi chưa có watermark; join GSC/GA4 đòi hỏi cùng kỳ đã phủ đầy đủ.

### Tự khởi động worker bằng Windows Task Scheduler

Không chạy cấu hình này trong phiên kiểm thử mock. Chỉ thiết lập sau khi xem báo cáo và quyết định vận hành trên máy của bạn. Không lưu password/token trong lệnh hoặc file task.

1. Mở **Task Scheduler → Create Task**, đặt tên **HTD SEO Automation Worker**.
2. **Trigger:** chọn **At startup** nếu cần chạy khi máy bật; hoặc **At log on** nếu chạy trong phiên đăng nhập của bạn. Với At startup/Run whether user is logged on or not, nhập thông tin tài khoản qua giao diện Windows và chọn tài khoản có quyền đọc source, SQLite và credential riêng của máy.
3. **Action → Start a program:** Program là đường dẫn tuyệt đối tới **.venv\Scripts\python.exe** của dự án; Arguments là **"C:\Users\Admin\Downloads\htd-seo-ai-command-center\scripts\automation_worker.py" --restore**; Start in là **C:\Users\Admin\Downloads\htd-seo-ai-command-center**. Điều chỉnh cả ba đường dẫn nếu chuyển thư mục.
4. **Settings:** chọn **Do not start a new instance**; có thể bật restart sau lỗi với khoảng chờ 1 phút và số lần hữu hạn. Không đặt giới hạn chạy ngắn khiến task bị kill mỗi ngày. Nếu Windows buộc dừng process, lease hết hạn sẽ cho phép phục hồi sau restart.
5. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false. Worker chỉ khôi phục automation đã được bật trong SQLite; không tự gọi Start All và không tự đẩy WordPress. Human Approval Gate vẫn bắt buộc.

Kiểm tra worker trong một khoảng thời gian hữu hạn (sau khi tự cấu hình hệ thống):

```powershell
.\.venv\Scripts\python.exe scripts\automation_worker.py --restore --run-seconds 30
```

Ctrl+C/SIGTERM dừng process cục bộ và giữ ý định RUNNING/PAUSED để restart. Dùng nút **Safe Stop** trong app để lưu STOPPED và ngăn lần khởi động sau tự chạy. Log nằm trong logs/htd_seo_app.log; hàng đợi, lịch, lease và trạng thái điều khiển nằm trong SQLite. Phiên phục hồi này chỉ cung cấp cấu hình, không tự cài task vào Windows.

ZIP checkpoint chỉ có source, không có SQLite, workbook HTD, ảnh chụp màn hình dữ liệu, `.env`, token hoặc credential. Các test nhập Excel cần workbook trong `sample_data` của workspace riêng hiện tại. Không chia sẻ checkpoint riêng trong `data/backups`.

Với máy mới chưa có môi trường, có thể tạo `.venv` bằng `py -3.13 -m venv .venv` và cài `requirements.txt`; tự cấu hình bí mật tại máy đó. Không dùng các bước seed V4 trên database đang sử dụng.

---

# Tài liệu V4 lưu tham khảo (Python 3.12)

Tài liệu này hướng dẫn giải nén, cài đặt môi trường, chạy bộ kiểm thử tự động 14 suite trong 1 lệnh duy nhất và khởi chạy **HTD SEO AI Command Center V4** an toàn tại `127.0.0.1:8501` trên **Windows 11** với **Python 3.12**.

---

## 1. Các Lỗi Nghiệp Vụ SEO & An Toàn Dữ Liệu Đã Khắc Phục Trong Bản V4

1. **Xác minh ảnh thực tế HTTP & Nhân sự duyệt mở khóa `HOLD` (`services/content_generator.py`, `pages/06_AI_Writer.py`)**:
   - Không mở khóa `HOLD` cho `NHẬT KÝ LẮP ĐẶT` hoặc `SỰ KIỆN` chỉ vì URL có tiền tố `https://htd.net.vn/`.
   - Bắt buộc kiểm tra từng URL trong `real_image_urls` qua HTTP `HEAD`/`GET` đạt `HTTP 200`, có phần mở rộng ảnh hợp lệ và header `Content-Type: image/*` (chặn URL bài viết `text/html` hoặc link lỗi `404`), đồng thời bắt buộc có xác nhận của nhân sự HTD (`evidence_confirmed=True` và `verified_by_staff`).
2. **Chống tự tạo WordPress Draft trùng chủ đề với bài đang Publish cho `ACTION: UPDATE` / `MERGE_REVIEW` (`connectors/wordpress.py`, `pages/08_WordPress_Drafts.py`)**:
   - Chặn hoàn toàn việc gọi `POST /wp-json/wp/v2/posts` tạo bài mới độc lập đối với các bản thảo có `recommended_action` là `UPDATE` hoặc `MERGE_REVIEW`.
   - Bổ sung luồng `stage_existing_post_update_review()` có kiểm tra `target_existing_url`, tự động sao lưu nội dung hiện hữu (`previous_content_backup`), sinh bảng so sánh `diff_preview` (Unified Diff) và lưu trạng thái duyệt thủ công (`APPROVED_UPDATE_REVISION_STAGED`) mà không ghi đè bài đang publish.
3. **Đồng bộ `omit_h1_for_wp_theme` với quy tắc QA `SINGLE_H1_RULE` (`services/content_generator.py`, `services/content_qa.py`)**:
   - Ghi cấu hình `WP_THEME_RENDERS_H1: true/false` vào khối comment metadata đầu bài và cột `article_drafts.wp_theme_renders_h1`.
   - Quy tắc `SINGLE_H1_RULE` tính số lượng H1 thực tế khi render trên WordPress (`effective_h1_count = body_h1_count + theme_h1_count`): khi `wp_theme_renders_h1=True`, `0` thẻ `<h1>` trong `<article>` + `seo_title` hợp lệ đạt chuẩn `1` H1 thực tế (`PASS`); ngược lại nếu `<article>` vẫn chứa `<h1>` khi `wp_theme_renders_h1=True` (`effective_h1_count = 2`) sẽ bị chặn (`BLOCK`).
4. **Độ dài bài viết chuẩn theo từng Search Intent bằng dữ liệu xác thực (`services/content_generator.py`, `services/content_qa.py`)**:
   - Mở rộng bài viết đạt đúng khung độ dài theo từng intent (`Comparison`: 2.200–3.000 từ; `Commercial Investigation`: 1.800–2.500 từ; `Informational`: 1.500–2.200 từ; `Fresh/Informational`: 1.400–2.200 từ; `Troubleshooting`: 1.200–1.800 từ) từ dữ liệu đã xác minh trong `MASTER PRODUCT` (`products` + `product_facts` + `TÍNH NĂNG ĐẶC BIỆT HTD`) và bổ sung chốt chặn `WORD_COUNT_INTENT_CHECK`. Không kéo dài bài khi cơ sở dữ liệu không có thông tin xác minh.
5. **Kiểm tra trùng lặp nội dung với cả bản nháp lẫn bài đã xuất bản trên website (`services/content_qa.py`, `services/page_auditor.py`)**:
   - Hàm `check_near_duplication()` đối chiếu độ tương đồng 3-gram Shingle Jaccard với cả 3 nguồn: `article_drafts`, `wordpress_posts` và nội dung văn bản bài viết đã xuất bản trên website (`crawled_pages.body_text`).
6. **Đối chiếu động `PRODUCT_FACT_CONSISTENCY` trên toàn bộ 29 sản phẩm & 829 thông số `MASTER PRODUCT` (`services/content_qa.py`)**:
   - Truy vấn trực tiếp bảng `products` và `product_facts` cho cả 29 mã sản phẩm (bao gồm cả Camera hành trình `C20/C23/C25/C26`, cảm biến áp suất lốp `TP D22/D23/D24/D26G`, phụ kiện VinFast `MHU/ODO/G1-VF3`, bơm kích bình `P25/PK026`), kiểm tra CPU, RAM/ROM, SIM 4G, GPS, HDMI Out, độ phân giải 2K/4K, loại van TPMS và thời hạn bảo hành (12/24/36 tháng).
   - Không bao giờ tuyên bố xác minh 100% khi bài viết không có thông số sản phẩm hoặc còn mệnh đề số liệu chưa đối chiếu được (`WARNING`).
7. **Lưu và tái sử dụng chính xác GSC Property đã xác minh (`connectors/gsc.py`)**:
   - Khi `GSCConnector.test_connection()` xác nhận một property hợp lệ (ví dụ `sc-domain:htd.net.vn` hoặc `https://htd.net.vn/`), hệ thống lưu property đó vào `self.verified_site_url` và bảng `websites.gsc_property` / `integration_settings.config_json` để mọi lệnh `fetch_search_analytics()` và `inspect_url_index_status()` tiếp theo gọi đúng property đã xác minh.
8. **Giới hạn Streamlit chỉ lắng nghe tại `127.0.0.1` trên máy cá nhân (`run_windows.bat`)**:
   - Sửa lệnh khởi chạy trong `run_windows.bat` thành `streamlit run app.py --server.address=127.0.0.1 --server.port=8501`, ngăn mở cổng dashboard không có lớp đăng nhập ra mạng LAN.
9. **Tối ưu tốc độ chạy toàn bộ 14 bộ kiểm thử trong 1 lần chạy (`services/import_excel.py`, `scripts/run_tests.py`)**:
   - Bổ sung bộ nhớ đệm cấu trúc workbook (`_PARSED_MASTER_CACHE`, `_PARSED_PRODUCT_CACHE`) và `executemany` batch upsert trong `ExcelImportService`, giúp giảm thời gian chạy toàn bộ 14 bộ kiểm thử (21 bài test) xuống chỉ còn **~7–9 giây** trong một lệnh `python scripts/run_tests.py` duy nhất.

---

## 2. Cách Khởi Chạy Nhanh Bằng 1 Cú Click (`run_windows.bat`)

1. Giải nén file `htd-seo-ai-command-center-v4.zip` vào thư mục bất kỳ (ví dụ: `C:\htd-seo-ai-command-center`).
2. Nhấp đúp vào file **`run_windows.bat`**.
   - Script sẽ tự động tạo `.venv`, cài đặt `requirements.txt`, tạo file `.env` kèm khóa mã hóa `Fernet` riêng biệt, khởi tạo cơ sở dữ liệu `data/htd_seo.db` và mở giao diện chỉ trên máy cục bộ tại `http://127.0.0.1:8501`.

---

## 3. Cài Đặt & Chạy Kiểm Thử Thủ Công Trên Windows PowerShell

```powershell
# Bước 1: Tạo và kích hoạt môi trường ảo Python 3.12
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Bước 2: Cài đặt thư viện
python -m pip install --upgrade pip
pip install -r requirements.txt

# Bước 3: Tạo file cấu hình .env và sinh khóa Fernet 32-byte bắt buộc
Copy-Item .env.example .env
python -c "from cryptography.fernet import Fernet; p=open('.env','r',encoding='utf-8').read().replace('replace_with_32_byte_fernet_or_random_secret_key', Fernet.generate_key().decode('ascii')); open('.env','w',encoding='utf-8').write(p)"

# Bước 4: Khởi tạo DB và nạp dữ liệu thực tế của HTD (117 đề tài, 29 sản phẩm, 829 thông số, 182 URL)
python scripts/init_db.py
python scripts/seed_real_data.py

# Bước 5: Chạy toàn bộ 14 bộ kiểm thử (21 tests) trong 1 lần chạy duy nhất (~8 giây)
python scripts/run_tests.py

# Bước 6: Khởi động ứng dụng Streamlit an toàn tại 127.0.0.1:8501
streamlit run app.py --server.address=127.0.0.1 --server.port=8501
```

---

## 4. Phân Biệt Rõ Trạng Thái Kiểm Thử `LIVE` Và `HTTP MOCK`

> **Nguyên tắc minh bạch nghiệm thu:** Môi trường đóng gói hiện tại không chứa khóa bí mật sản xuất của khách hàng (`google_client_secret.json`, `GEMINI_API_KEY`, `WP_APP_PASSWORD`) và không có kết nối mạng ra ngoài, do đó các kết nối API bên ngoài được xác minh qua **HTTP Mock Integration Tests (`tests/test_12_live_api_http_mock.py`, `tests/test_13_v3_regression_suite.py`, `tests/test_14_v4_audit_fixes.py`)** và **không tuyên bố `LIVE PASS`** cho tới khi người vận hành cấu hình khóa thật trên máy Windows có kết nối Internet.

| Hạng mục / Tính năng | Trạng thái kiểm thử trong gói bàn giao | Ghi chú kỹ thuật |
| :--- | :--- | :--- |
| Import Excel (`117` đề tài Master, `32` sheets `MASTER PRODUCT`, `829` facts) | **VERIFIED ON REAL FILE DATA (PASS)** | Đọc trực tiếp từ 2 file Excel gốc đính kèm + bộ nhớ đệm tốc độ cao |
| Import Sitemap (`182` URL bài viết `htd.net.vn`) & Content Matcher | **VERIFIED ON REAL SNAPSHOT (PASS)** | Đối chiếu chính xác `65 UPDATE`, `25 MERGE_REVIEW`, `23 HOLD`, `4 NEW` |
| Khởi chạy Streamlit App thật (`streamlit.testing.v1.AppTest`) | **VERIFIED REAL STREAMLIT HEADLESS SMOKE (PASS)** | Chạy `AppTest.from_file` trực tiếp với thư viện `streamlit` thật |
| Xác minh ảnh thực tế HTTP & nhân sự duyệt mở khóa `HOLD` (V4 Y/c 1) | **VERIFIED VIA HTTP MOCK (PASS)** | Kiểm tra `HTTP 200`, `Content-Type: image/*`, `evidence_confirmed=True` |
| Luồng `ACTION: UPDATE` / `MERGE_REVIEW` có URL đích, backup, diff (V4 Y/c 2) | **VERIFIED VIA INTEGRATION TEST (PASS)** | Chặn tạo bài trùng chủ đề qua `POST /posts`; đóng gói diff & backup an toàn |
| Đồng bộ `omit_h1_for_wp_theme` với QA `SINGLE_H1_RULE` (V4 Y/c 3) | **VERIFIED ON REAL LOGIC (PASS)** | Tính `effective_h1_count = body_h1 + theme_h1` chính xác |
| Độ dài bài theo từng Intent & QA `PRODUCT_FACT_CONSISTENCY` 29 model (V4 Y/c 4, 6) | **VERIFIED ON REAL DB DATA (PASS)** | Đạt chuẩn độ dài mọi intent; đối chiếu trực tiếp 29 sản phẩm & 829 facts |
| Google Search Console & GA4 OAuth2 + Lưu Property đã xác minh (V4 Y/c 7) | **VERIFIED VIA HTTP MOCK (CHƯA LIVE PASS)** | Đã kiểm thử lưu `sc-domain:htd.net.vn` và dùng lại ở `fetch_search_analytics` |
| Gemini API & WordPress REST API (`POST /wp-json/wp/v2/posts`) | **VERIFIED VIA HTTP MOCK (CHƯA LIVE PASS)** | Cần điền `GEMINI_API_KEY`, `WP_USERNAME`, `WP_APP_PASSWORD` thật khi vận hành |

---

## 5. Kiến Trúc Giao Diện Mới (Premium Enterprise SaaS UI/UX)

Hệ thống giao diện được thiết kế và tái cấu trúc toàn diện theo tiêu chuẩn B2B SaaS hiện đại (lấy cảm hứng từ Linear, Vercel Dashboard, Ahrefs, Stripe):

1. **Design System Tập Trung (`ui/`)**:
   - `ui/theme.py`: Quản trị Design Tokens (`#F7F9FC` nền app, `#FFFFFF` surface, `#2563EB` primary accent, `#E2E8F0` border) và chế độ Dark Mode.
   - `ui/styles.py`: Stylesheet chuyên sâu với Google Font Inter, JetBrains Mono, hiệu ứng tương tác, ẩn sidebar mặc định của Streamlit.
   - `ui/sidebar.py`: Left Sidebar 250px phân nhóm nghiệp vụ rõ ràng: `OVERVIEW`, `CONTENT`, `ANALYTICS`, `SYSTEM`, nhận diện thương hiệu HTD và trạng thái kết nối footer.
   - `ui/topbar.py`: Topbar điều hành (60–68px) gồm Breadcrumbs, Website đang quản lý, nhãn kiểm soát dữ liệu trung thực (`LIVE` / `SNAPSHOT` / `DEMO`), thời gian đồng bộ và nút tác vụ nhanh "+ Tạo bài SEO".
   - `ui/components.py`: Thư viện reusable components: `render_kpi_card_v2`, `render_section_header`, `render_empty_state_v2`, `render_action_chip`, `render_workflow_steps`, `render_qa_scorecard_v2`.
   - `ui/charts.py`: Biểu đồ phân tích Altair sắc nét (Clicks/Impressions time-series, Opportunity donut).

2. **11 Màn Hình Nghiệp Vụ Chuẩn Hóa**:
   - `01. Dashboard`: 6 KPI Cards chuẩn 3x2, biểu đồ xu hướng, bảng 10 nhiệm vụ ưu tiên hàng đầu, tình trạng kỹ thuật website.
   - `02. Connections`: Quản lý 4 cổng tích hợp (GSC, GA4, WordPress, Gemini) với mã hóa bí mật Fernet 32-byte và trạng thái khóa Draft-Only.
   - `03. Web Audit`: Khám bệnh kỹ thuật SEO cho từng URL (HTTP status, canonical, noindex, PageSpeed).
   - `04. Keyword Opportunities`: Bảng cơ hội tăng trưởng thứ hạng với 7 tiêu chí tính điểm minh bạch (0–100), phân tích vị trí sát Top.
   - `05. Content Master`: Quản lý 117 đề tài kế hoạch, đối chiếu đa tầng 182 URL sitemap, catalog 29 sản phẩm MASTER PRODUCT.
   - `06. AI SEO Writer`: Workflow 7 bước trực quan, bảng điều khiển Split-Screen (35% Config/Evidence - 65% Studio), preview trực quan, clean Gutenberg HTML, SEO metadata, QA scorecard 5 Trụ Cột Toàn Diện (Dữ liệu kỹ thuật, Thuật ngữ ô tô, Giọng từ Anti-Fluff, Câu từ Mobile, Hình ảnh Media).
   - `07. Internal Links`: Điều phối dòng chảy PageRank theo cụm (Pillar ↔ Supporting ↔ Product), phát hiện trang mồ côi (Orphan URLs).
   - `08. WordPress Drafts`: Hàng đợi bản nháp an toàn, quy trình Staging cập nhật bài cũ (Backup + Unified Diff), chốt chặn cấm ghi đè bài Published, tích hợp bảng điểm kiểm duyệt 5 Trụ Cột và nút chạy lại QA tức thì.
   - `09. 60-Day Plan`: Lộ trình hành động 8 tuần phân theo Sprint, bảng cập nhật tiến độ Kanban (Backlog → Doing → Review → Done).
   - `10. Reports`: Báo cáo tích hợp GSC + GA4, lịch sử phiên bản bản thảo, nhật ký kiểm toán hệ thống.
   - `11. Settings`: Quản trị 21 bảng SQLite cốt lõi, chính sách bảo vệ máy chủ crawler và giới hạn phần cứng theo từng model.


## Vận hành AI tự động, người dùng chỉ duyệt gửi nháp

Cấu hình `.env` trên máy hiện tại:

```dotenv
AUTONOMOUS_MODE=true
AUTONOMOUS_DAILY_ARTICLE_LIMIT=3
AUTONOMOUS_SERP_KEYWORDS_PER_RUN=3
AUTONOMOUS_PLAN_SIZE=32
ALLOW_HUMAN_APPROVED_WP_DRAFTS=true
WP_READ_ONLY_MODE=true
ALLOW_AUTOPUBLISH=false
WP_ALLOW_DIRECT_PUBLISH=false
```

Cần `GEMINI_API_KEY` cho kế hoạch/viết/sửa, `GROQ_API_KEY` và `QA_REVIEWER_PROVIDER=groq` cho phúc khảo, `SERP_PROVIDER=serpapi` và `SERPAPI_API_KEY` để tìm đối thủ. Google cần OAuth read-only, `GSC_SITE_URL`, `GA4_PROPERTY_ID`; WordPress cần `WP_BASE_URL`, `WP_USERNAME`, `WP_APP_PASSWORD` có quyền đọc edit context và tạo draft/autosave. Thiếu quyền/API không được coi là PASS. Không cần nhập target đối thủ thủ công trong chế độ này.

Khởi động bằng `run_windows.bat`, mở Automation Center, bấm START ALL một lần. Sau đó chỉ vào Approval Center để xem nội dung và bấm Duyệt & gửi nháp WP. Không cần bấm tái tạo kế hoạch mỗi ngày. Trạng thái bàn giao PAUSED; chưa dùng quota thật để kiểm thử.

Để tự khôi phục khi Windows khởi động, tạo task trong Windows Task Scheduler:

- Trigger: At startup hoặc At log on cho tài khoản có quyền đọc `.env` và token OAuth.
- Program: đường dẫn tuyệt đối `.venv\Scripts\python.exe` trong thư mục dự án.
- Arguments: `scripts\automation_worker.py --restore`.
- Start in: thư mục gốc dự án.
- Chọn Do not start a new instance; restart task nếu lỗi; không đặt timeout kết thúc task đang vận hành dài hạn.

Worker khôi phục ý định SQLite: PAUSED/STOPPED không tự thành RUNNING. Cần START ALL/RESUME ở giao diện cho lần khởi động vận hành đầu. Lease ngăn hai worker cùng nhận task; không chạy hai thư mục dự án dùng hai bản DB rồi coi chúng là cùng hệ thống. SAFE STOP ngừng nhận việc mới, để task đang chạy kết thúc. Autosave/revision giữ nguyên bài public và không ghi meta RankMath của bài public; vào WordPress kiểm tra bản sửa trước khi xuất bản.
