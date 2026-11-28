# Báo cáo toàn bộ HTD SEO AI / SEO Agent — 12/11/2026

**Kết luận:** tool đã có nền Agent vận hành SEO, đọc dữ liệu thật, lập Plan, viết/tối ưu và kiểm tra nội dung. Chưa có bằng chứng hoàn tất chu trình mới từ mục tiêu camera đến bản nháp WordPress thật; chưa tự sửa được trang danh mục camera chính; chưa triển khai cloud. Chưa đủ cơ sở kết luận đáp ứng Agent SEO tự động toàn bộ hoặc đã đạt mục tiêu top 3/Google AI của bạn.

**Phạm vi rà soát:** source hiện tại, cấu hình đã che credential, SQLite mở read-only, JUnit/log/checkpoint hiện có và HTTP localhost. Phân tích cú pháp 146 file Python; rà các luồng Agent, planner, writer, reviewer, Google, đối thủ, scheduler, WordPress, UI, script và packaging. Không gọi API bên ngoài, không sinh nội dung AI, không ghi SQLite sản xuất, không sửa code/cấu hình hoặc WordPress. Chỉ tạo báo cáo và snapshot bằng chứng trong logs. Đây không phải lần nghiệm thu LIVE mới hoặc kiểm toán bảo mật toàn diện.

**Bằng chứng lần quét:** `logs/full_tool_audit_snapshot_20261112.json`, chụp lúc 14:47 ngày 12/11/2026 (UTC+7), có bổ sung đối chiếu trong cùng lượt rà soát. Số hàng dưới đây là dữ liệu đang lưu, không mặc nhiên là kết quả hợp lệ hoặc dữ liệu mới hôm nay.

**Tool đang ở trạng thái nào?**

| Hạng mục | Kết quả kiểm tra hiện tại | Ý nghĩa vận hành |
|---|---|---|
| Giao diện Streamlit, cổng 8501 | Không kết nối được, WinError 10061; netstat không thấy cổng 8501 | App chưa mở tại địa chỉ mặc định lúc quét. Không tự bật trong lượt chỉ rà soát này |
| Trạng thái SQLite | RUNNING, scheduler_enabled=1; không có job PENDING/RUNNING/PAUSED | Đây là ý định đã lưu, không chứng minh worker/scheduler còn sống |
| Heartbeat/lease lưu trong DB | Chỉ còn lease giới hạn Groq đã hết hạn từ 10/11 | Chưa có bằng chứng worker đang chạy liên tục hiện tại |
| Ollama localhost 11434 | HTTP 200, có `qwen3:4b-instruct` | Có dịch vụ/model local; chưa gọi inference trong lượt quét |
| Writer / reviewer | Ollama `qwen3:4b-instruct` / Groq `openai/gpt-oss-120b`, Free review mode | Đã cấu hình hai vai trò riêng; không tự đổi sang provider trả phí |
| SERP | Chọn SerpApi, cache và giới hạn cục bộ 250 request/tháng | Có key không đồng nghĩa còn quota; không kiểm tra tài khoản thật hôm nay |
| Google LIVE | Watermark GSC và GA4 đều đến 07/11/2026 | Đã có dữ liệu thật, nhưng chưa đồng bộ đến ngày quét 12/11 |
| Plan camera ưu tiên | PLAN_READY, chưa có approved_at, 0 execution job | Mới chuẩn bị để bạn xem; chưa thực hiện Plan này |
| Gửi WordPress theo transport mới | 0 receipt tự động, 0 receipt thủ công | Chưa chứng minh gửi nháp thật thành công qua hai luồng có biên nhận này |
| Cloud | Có Docker/Compose/worker template; chưa triển khai | Tắt máy cá nhân vẫn làm ngừng Ollama local; chưa có vận hành 24/7 độc lập PC |

**Tool đã có gì và giúp bạn làm gì?**

| Chức năng | Source hiện có | Khả năng sử dụng và giới hạn |
|---|---|---|
| Agent nhận mục tiêu bằng tiếng Việt | `services/seo_agent.py`, `pages/01_SEO_Agent.py` | Phân tích yêu cầu, đề xuất tối đa 3 phương án, chuyển phương án thành Plan riêng để xem và duyệt. Chỉ thực thi công cụ có trong danh sách cho phép, không chạy lệnh tùy ý |
| Plan có phạm vi và dependency | `services/agent_contracts.py`, `services/agent_schedule.py` | Lưu Plan/hash, lựa chọn, điều chỉnh và approval trong SQLite; kiểm tra lại đích và điều kiện trước chạy. Có thể nối lập lịch → viết → QA mà không nhập lại yêu cầu |
| Đọc Google Search Console | `connectors/gsc.py` | Đọc query, URL, impressions/clicks/CTR/vị trí trung bình; kiểm tra index bằng URL Inspection. GSC average position không phải thứ hạng SERP tức thời |
| Đọc GA4 | `connectors/ga4.py` | Đọc Organic Search landing metrics, phiên và key events theo cấu hình. Không sửa website |
| Đồng bộ tăng dần | `services/incremental_sync.py` | Watermark riêng theo nguồn/phạm vi/nhãn; upsert theo ngày, lookback, coverage và dữ liệu chồng lấn. Chỉ ghi watermark sau ghi dữ liệu thành công |
| Nhánh đồng bộ lỗi một phần | `core/orchestrator.py` | Tách trạng thái GSC/GA4; nhánh SEO độc lập có thể tiếp tục, nhánh thật sự phụ thuộc nguồn lỗi bị chặn |
| Sitemap và audit website | `services/sitemap_crawler.py`, `services/page_auditor.py` | Đọc URL và kiểm tra HTTP, redirect, canonical, robots/indexability, title/H1, cấu trúc, ảnh thiếu alt… Lưu lỗi để xử lý; phát hiện không đồng nghĩa đã sửa public |
| PageSpeed | `connectors/pagespeed.py`, Web Audit | Có đo theo yêu cầu và cache; không có kết quả đo mới trong lượt này |
| Đối chiếu keyword với URL | `services/content_matcher.py` | Gợi ý UPDATE/NEW/MERGE_REVIEW/HOLD theo URL, intent và bằng chứng, giảm trùng nội dung. Không tự mở khóa đề tài thiếu tư liệu |
| Chấm cơ hội SEO | `services/opportunity_scorer.py` | Điểm ưu tiên nội bộ 0–100 từ vị trí, impressions, mục tiêu kinh doanh, content gap, lỗi và bằng chứng. Không phải xác suất lên top |
| Đối thủ và SERP | `services/competitor_monitor.py`, `connectors/serpapi.py` | Kiểm tra HTTP URL đối thủ, bằng chứng và thời điểm; có discovery từ nguồn SERP đã cấu hình. Thiếu/bị chặn trả NOT_VERIFIED thay vì bịa số liệu |
| Mục tiêu camera riêng | `services/seo_campaign.py` | Khóa ba keyword chính và một landing; kiểm tra landing/index/SERP; ưu tiên ứng viên, task và link liên quan thay vì đi sang Android Box |
| Đo AI Search một phần | `connectors/serpapi.py`, `services/seo_campaign.py` | Đọc references AI Overview đi kèm phản hồi SERP. Tách citation khỏi organic rank; chưa đo AI Mode hay coi thứ tự nguồn trích dẫn là top 3 |
| Lập lịch nội dung | `services/autonomous_planner.py`, `services/task_planner.py` | Planner chọn đề tài có bằng chứng và lịch đến 60 ngày, giữ hạn mức. Agent chọn tối đa 2 đề tài mỗi bước; chưa phải bộ tự tạo chiến dịch keyword mới toàn diện |
| Tối ưu hằng ngày | `services/autonomous_seo.py`, `services/content_optimization.py` | Ưu tiên bài cũ, kiểm tra dữ liệu/vấn đề thay đổi, cache/hash, task/checkpoint/token để hạn chế viết lặp. Có thể bị chặn khi thiếu URL/Post ID, chưa đến hạn hoặc QA chưa đủ |
| Viết và sửa nội dung | `services/content_generator.py`, prompts | Tạo brief, evidence pack và HTML; dùng facts sản phẩm, hướng dẫn biên tập, baseline và phiên bản. Writer hiện tại là local; chất lượng bài thật phải qua reviewer, không suy từ test mock |
| Ảnh | `services/image_preserver.py`, writer | Bảo toàn/chèn ảnh đã có và kiểm tra URL ảnh thật; chưa có provider tự tạo ảnh AI |
| QA 15 lớp | `services/qa_pipeline.py` và các reviewer | Có kiểm tra kỹ thuật/intent/ngôn ngữ/facts/helpfulness/semantic/ảnh/link và phúc khảo độc lập. Lớp 14 thiếu review thật phải chờ; lớp 15 của luồng trước deployment hiện trả NOT_APPLICABLE |
| Reviewer độc lập | `services/independent_reviewer.py`, `services/groq_free_review.py` | Groq Free có chia phần, cache theo nội dung/bằng chứng/quy tắc, retry giới hạn và phục hồi bản đã lưu. Một phần PASS chưa chứng minh cả bài PASS |
| Internal Link | `services/internal_links.py`, writer | Gợi ý link theo cụm và chèn link đã xác minh trong bản thảo, có link tới landing chính khi đủ bằng chứng. Chưa tự sửa toàn bộ liên kết public |
| WordPress | `services/human_wp_delivery.py`, `services/agent_draft_delivery.py` | Có luồng thủ công và policy tự gửi draft sau đủ QA. UPDATE bài public dùng autosave/revision, không ghi đè public trong transport chính. Chưa có receipt gửi thật của transport mới |
| Worker và lịch chạy | `core/automation_runtime.py`, `core/scheduler.py`, `scripts/automation_worker.py` | Lưu trạng thái SQLite, lease/heartbeat chống nhận trùng, restart/retry, Pause/Resume/Safe Stop. Có entry point độc lập UI; phải có tiến trình thực đang chạy |
| Giao diện theo dõi | `pages`, `ui/workflow_*` | Có Agent, Automation Center, tiến độ, hoạt động, chẩn đoán, ngân sách, QA, Plan, Drafts và báo cáo. Một số nhãn trạng thái cũ chưa phản ánh dữ liệu thật, xem bên dưới |
| Khởi động và kiểm thử | `run_windows.bat`, `kiem_tra_tool.bat` | Nhấp đúp để mở app hoặc chạy kiểm tra mock; không cần gõ lệnh. Mở app có thể phục hồi lịch RUNNING đã lưu; không nhầm mở app với một phiên test an toàn |

Agent hiện được phép gọi các tool: `inspect`, `sync_google`, `audit_pages`, `audit_campaign`, `competitor_audit`, `score_opportunities`, `plan_content`, `generate_content`. Ngoài danh sách này phải báo chưa hỗ trợ. Đây là Agent SEO có phạm vi, chưa phải Agent có thể làm mọi công việc trên website.

**Đã tạo được những dữ liệu và kết quả gì?**

| Dữ liệu đang lưu | Số lượng | Cách hiểu đúng |
|---|---:|---|
| Đề tài Content Master | 117 | Danh mục nhập sẵn, không phải 117 keyword mới do Agent tự khám phá |
| Sản phẩm / facts sản phẩm | 29 / 856 | Có nguồn cho nội dung; số lượng không tự chứng minh toàn bộ claim của một bài đã được xác minh |
| URL sitemap / trang đã crawl | 191 / 192 | Có snapshot của website; không phải bằng chứng mọi URL đều index hoặc đã sửa hết lỗi |
| WordPress posts cache | 202 | Dữ liệu đã đọc từ WordPress; không phải 202 bài Agent đã viết/đăng |
| Dữ liệu daily LIVE chuẩn mới | GSC 5.617; GA4 1.105 hàng | Khoảng ngày 09/10–07/11; không cộng chồng với bảng snapshot aggregate cũ |
| Keyword–URL matches / cơ hội | 117 / 117 | Đối chiếu và ưu tiên nội bộ đã có |
| SEO tasks / đề xuất internal link | 80 / 120 | Có kế hoạch/gợi ý; chưa phải 80 việc hoàn tất hoặc 120 link đã lên web |
| Đối thủ: lịch sử các loại lượt | 81 | Có cả discovery, kiểm tra xác minh và NOT_VERIFIED; không tính tất cả là thành công |
| Bản thảo local / phiên bản | 30 / 37 | Nội dung lưu tại máy; không đồng nghĩa bài public hoặc đủ QA hiện tại |
| Lịch chạy lưu SQLite | 10 | Có sync, sitemap, audit, scoring, đối thủ, tối ưu, backup, tiếp tục QA và gửi nháp theo policy |

Dữ liệu cũ vẫn còn nhãn DEMO riêng trong bảng snapshot. Dữ liệu mới ở `source_daily_metrics` hiện là LIVE. Không nên cộng hai kho này để báo thành tích hoặc dùng mẫu DEMO như số liệu thật.

**Vì sao bạn chưa thấy Agent tạo ra kết quả camera trên website?**

1. Plan camera `f4827cb3c0a04049965a7bcb718c2d0d` vẫn **PLAN_READY, chưa duyệt, chưa tạo execution job**. Đây là Plan được trợ lý chuẩn bị để bạn xem từ bằng chứng, không phải một chiến dịch đã chạy xong.
2. Plan này gồm audit landing → lập lại lịch cho đề tài 66 (2K/4K), 69 (3 mắt) → viết/tối ưu và QA. Hai bài chỉ hỗ trợ mục tiêu chính, không thay thế landing và ba keyword của bạn.
3. Trang chính là **danh mục sản phẩm WooCommerce** `/danh-muc-san-pham/camera-hanh-trinh-o-to/`. Tool audit được trang nhưng **chưa có transport sửa/draft nội dung taxonomy này**. Tạo draft bài blog không tự tối ưu nội dung public của trang danh mục.
4. Bốn lượt tối ưu đang **QA_PENDING**; lỗi lưu gồm `INVALID_OR_FAILED_REVIEW`, `QA14_PARTS_PENDING`, `QA14_RETRY_LIMIT`. Có thêm một lượt PENDING cũ đã dừng theo thay đổi mục tiêu. Các lượt này chủ yếu thuộc Android Box, không chứng minh chiến dịch camera đã thực hiện.
5. Có 36 phần review PASS, 3 phần INVALID_OR_FAILED_REVIEW, nhưng **0 bản review hoàn chỉnh trong `independent_reviews`**. Không có bằng chứng phúc khảo toàn bài còn hợp lệ để coi các bản thảo này sẵn sàng gửi.
6. Chính sách tự gửi chỉ áp dụng **draft ID > 87**, trong khi ID lớn nhất hiện là 87. Vì vậy 30 bản cũ không được tự gửi hồi tố. Không nên bật/tắt policy để cố xuất chúng khi chưa nghiệm thu lại.
7. Transport chính không publish. Với chính sách bạn đã chọn, nội dung chỉ thành draft/autosave; cần bạn xuất bản thay đổi phù hợp trên WordPress thì nội dung public mới thay đổi.
8. App chưa mở tại cổng 8501 lúc quét; DB RUNNING không có nghĩa hệ thống đang hoạt động 24/7.

**Riêng ba keyword bạn quan tâm nhất**

- `camera hành trình`
- `camera hành trình ô tô`
- `camera hành trình cho ô tô`

Đã lưu campaign ACTIVE và landing chính đúng mục tiêu. Bằng chứng gần nhất **22:52 ngày 09/11/2026 (UTC+7)**:

| Chỉ tiêu | Bằng chứng đã lưu | Giới hạn |
|---|---|---|
| Landing chính | HTTP 200, canonical về chính nó, indexability kỹ thuật phù hợp | Không phải kiểm tra mới ngày 12/11 |
| Google index | URL Inspection báo đã gửi và lập chỉ mục | Index không đồng nghĩa top 3 |
| Organic SERP | Không thấy HTD trong 7/8/7 hàng provider trả cho ba query | Chỉ là mẫu kết quả trả về lúc đo; không suy ra mọi vị trí, địa điểm hoặc hiện trạng hôm nay |
| AI Overview | Có references thật nhưng chưa thấy HTD trong references của cả ba phản hồi | Không phải bằng chứng cho mọi lần Google hiển thị; chưa đo AI Mode |

Tool hiện giúp **chọn đúng đích, đo, tìm vấn đề, chuẩn bị và sản xuất nội dung hỗ trợ có kiểm soát**. Chưa có bằng chứng giúp ba keyword đạt top 3 hoặc được Google AI trích dẫn. Muốn đánh giá hiệu quả cần thay đổi public có chủ đích và số liệu trước/sau; không dùng điểm QA hoặc test code làm kết quả thứ hạng.

**Những điểm cần xử lý trước khi coi đây là Agent vận hành đáng tin cậy**

| Mức ưu tiên | Phát hiện | Hệ quả / việc cần hoàn thiện |
|---|---|---|
| Cao | Hai script cũ POST WordPress trực tiếp: `scripts/update_post_4529_perfect.py:269,284`, `scripts/regenerate_draft_63.py:264` | Không đi qua QA/approval/policy/read-only của transport chính; có payload sửa post 4529 với status draft và một script sửa Rank Math. Nếu chạy thủ công có thể sửa nội dung hoặc chuyển trạng thái bài. Không chạy hai script này; cần vô hiệu hóa hoặc đưa qua cùng gate trong lượt sửa riêng. Chúng bị loại khỏi ZIP sạch nhưng vẫn tồn tại trong workspace; chưa thấy được gọi từ luồng UI chính |
| Cao | Chưa nghiệm thu một chu trình camera thật đến CMS | Cần xác minh đúng keyword/URL → Plan được duyệt → nội dung → toàn bộ QA → receipt draft/autosave đọc lại thành công, public giữ nguyên |
| Cao | Chưa có luồng sửa landing taxonomy camera | Đây là khoảng thiếu sát mục tiêu thương mại; cần bản đề xuất/diff nội dung danh mục và cách áp dụng được kiểm soát, không thay bằng blog draft |
| Cao | App không mở; ý định DB RUNNING đã cũ | Cần xác nhận tiến trình/heartbeat khi vận hành, tự khởi động có kiểm soát; không dựa vào badge RUNNING một mình |
| Vừa | Nhãn giao diện và registry kết nối không đồng nhất | `ui/sidebar.py` đang viết cố định GA4=DEMO, WordPress=DRAFT-ONLY và nhãn phiên bản cũ. Registry GA4/WP cũng còn DISCONNECTED cũ dù log đọc thật 09/11 PASS. Người dùng có thể hiểu sai trạng thái; nên dùng kết quả có timestamp/nguồn |
| Vừa | QA PASS lịch sử chưa đủ bằng chứng hiện tại | Hai evaluation ngày 04/11 có QA-14/15 PASS, không có proof review hoàn chỉnh trong kho hiện tại. Không tính là nghiệm thu mới hoặc cho phép gửi; cần chạy lại QA đúng phiên bản. Chưa đủ bằng chứng kết luận có deployment tương ứng |
| Vừa | Báo cáo cũ có nhiều mốc test và hướng dẫn quyền WP khác nhau | `TEST_RESULTS.md` còn phần 494 PASS ở đầu, phần 544 PASS cập nhật nằm cuối; các chỉ dẫn duyệt từng bài cũ khác policy mới. Cần đọc đúng mốc hoặc hợp nhất tài liệu trong lượt chỉnh riêng |
| Vừa | Dữ liệu/campaign audit đã cũ | Cần refresh khi chạy, theo cache/quota, không coi kết quả 09/11 là LIVE mới ngày 12/11 |
| Vừa | Thực tế có lỗi output/dependency/review | Lịch sử có OLLAMA_INCOMPLETE_OUTPUT, INVALID_AGENT_DEPENDENCIES và review chưa hoàn chỉnh. Có xử lý bounded repair/wait nhưng chưa thể gọi chất lượng chiến lược tự động là đã nghiệm thu hoàn toàn |

Phát hiện script cũ không đồng nghĩa chúng đã được chạy trong lượt quét hoặc đã thay đổi website. Trong lượt này không thực thi các script đó. Bộ test đã có không loại trừ các rủi ro ở file ngoài luồng được kiểm thử. Ngoài ra, Dockerfile đang COPY toàn bộ `scripts/`, còn `.dockerignore` chưa loại riêng hai script này: build trực tiếp từ workspace hiện tại sẽ đưa chúng vào image, khác với ZIP sạch đã loại chúng. Chưa build/deploy trong lượt rà soát này.

**So với hình thức Agent bạn yêu cầu, phần nào còn thiếu?**

| Nhu cầu của bạn | Mức đáp ứng hiện tại |
|---|---|
| AI phân tích website, cơ hội và đề xuất | Có nền và đã lưu kết quả thật; chất lượng chiến lược theo mục tiêu còn cần nghiệm thu |
| Phương án → Plan → bạn duyệt → chạy | Đã có luồng, lưu consent riêng và chống chạy trùng |
| Keyword/Search Intent mới hoàn toàn | Một phần: chủ yếu dựa danh mục nhập sẵn và dữ liệu Google/SERP; chưa có discovery keyword mới toàn diện |
| Entity/Semantic/E-E-A-T chuyên sâu | Một phần: facts và QA semantic/helpfulness; chưa có điều tra tác giả/chuyên môn/entity graph hoàn chỉnh |
| GEO / Google AI | Một phần: kiểm tra cấu trúc/nội dung và references AI Overview; chưa có tối ưu–đo lường AI Mode toàn diện |
| Xây Content Cluster động | Có cluster/gợi ý link; chưa có bộ khám phá/cập nhật cluster đầy đủ |
| Chiến dịch 7/14/30 ngày từ mục tiêu | Có lịch đến 60 ngày; chưa có các chế độ chiến dịch và vòng tái hoạch định tương ứng hoàn chỉnh |
| Viết/sửa bài tự động | Có, nhưng chịu điều kiện bằng chứng/lịch/ngân sách và QA; thực tế hiện có các bản chờ QA |
| Tạo ảnh AI tự động | Chưa tích hợp |
| Đăng CMS | Có transport draft/autosave có gate; chưa có receipt thật của luồng mới, không tự publish |
| Sửa public trang danh mục chính | Chưa có luồng tương ứng |
| Gửi Google index | Có kiểm tra index; chưa có workflow submit sitemap/index hoàn chỉnh, không đồng nghĩa có thể buộc Google index |
| Internal Link toàn website | Có gợi ý và link trong bản thảo; chưa tự sửa tất cả trang public |
| Phân phối Social | Chưa có connector; đang OFF theo lựa chọn của bạn |
| Theo dõi → tối ưu tiếp | Có đồng bộ, scoring, lịch và cache; chưa nghiệm thu vòng khép kín với nội dung mới đã public |
| Chạy cloud 24/7, tắt PC | Chưa triển khai máy chủ/model trên cloud; template không phải dịch vụ đã chạy |

**Chi phí và quyền ghi hiện tại**

- `.env` chọn Ollama local để phân tích/viết, Groq Free cho reviewer, SerpApi cho SERP. Provider khác đã có code/credential không đồng nghĩa đang được dùng hoặc có thể dùng miễn phí.
- Hạn mức: 3 bài/ngày; ngân sách token mặc định source 500.000/ngày; API cost limit mặc định source 5 USD/ngày. Hai giá trị ngân sách sau không có override tương ứng trong `.env` lúc đọc. Đây là hạn mức trong phần mềm, không phải bảo đảm không bị nhà cung cấp tính phí hoặc giới hạn thanh toán cứng của tài khoản.
- Ledger có cả khoản giữ chỗ/lịch sử, bao gồm Gemini; không thể kết luận hóa đơn bằng 0 từ con số UI. Không kiểm tra billing/quota thật trong lượt rà soát.
- `QA_INDEPENDENT_REVIEW_REQUIRED=true`, `QA_INDEPENDENT_REVIEW_ENABLED=true`, reviewer chọn Groq; `ALLOW_SEND_GSC_GA4_TO_AI=false`.
- `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`. Transport chính không có quyền tự publish. **Policy DRAFT_ONLY đã bật là ngoại lệ ghi hẹp được bạn cho phép**, nên không gọi toàn bộ hệ thống là read-only tuyệt đối; hai script cũ nêu trên cũng chưa qua các gate chính.

**Bằng chứng kiểm thử: phân biệt cũ và mới**

| Kiểm tra | Kết quả | Thời điểm/phạm vi |
|---|---|---|
| Syntax source | PASS 146 file, 0 lỗi parse | Thực hiện mới trong lần quét 12/11; không phải import/runtime mọi module |
| SQLite integrity / foreign key | `ok`, 0 vi phạm | Thực hiện mới, mở DB read-only |
| So source với checkpoint đã kiểm thử | 141 file Python trong ZIP trùng byte, 0 khác biệt | Thực hiện mới. Năm file Python workspace khác bị loại khỏi ZIP, gồm script legacy nêu trên |
| Full regression gần nhất có log | 544/544 PASS, 48 module, 328,43 giây | JUnit/log cũ; timeout 60 giây/module, 360 giây tổng |
| Kiểm tra sau sửa cuối ở checkpoint | 26 contract + 33 Agent + 20 Plan = 79 PASS; thêm 2 AppTest snapshot PASS | JUnit cũ sau sửa nhỏ; catalog checkpoint là 545, chưa có full 545 chạy lại |
| Kết nối GSC/GA4/WP/Groq/Ollama | Có log read-only PASS ngày 09/11 | Không xác minh API bên ngoài lại hôm nay |
| Workflow CMS thật mới, category public, Google ranking mới, cloud khi PC tắt | Chưa xác minh / chưa triển khai | Không gọi là PASS từ kết quả mock |

Không chạy lại full regression trong lượt chỉ báo cáo này. Không sửa source nên không tạo ZIP mới trùng chức năng; checkpoint sạch gần nhất vẫn là `exports/htd-seo-agent-camera-priority-20261109.zip`.

**Trình tự sử dụng và nghiệm thu sát nhu cầu của bạn**

1. Nhấp đúp `run_windows.bat` để mở ứng dụng; xác nhận worker/heartbeat và lịch thực. Lưu ý runtime đang RUNNING và policy gửi nháp đã bật nên mở app có thể phục hồi lịch cũ, không phải chỉ xem một giao diện tĩnh.
2. Vào SEO Agent → **Mở Plan ưu tiên đã chuẩn bị**. Xem ba bước, hai đề tài hỗ trợ và landing chính; nếu đồng ý thì bấm **Duyệt Plan & bắt đầu chạy**. Việc quét source này không thay bạn duyệt Plan.
3. Kiểm tra lần chạy có refresh bằng chứng camera, lưu lịch/bản thảo và hoàn tất QA thật. Nếu NOT_VERIFIED, xem nguyên nhân cụ thể; không chỉ bấm START ALL lặp để ép kết quả.
4. Xác minh gửi draft/autosave đúng đích bằng receipt và đọc lại WordPress; đây mới là bằng chứng phần mềm làm được việc trên CMS. Không lấy APPROVED_WP_LIVE_DRAFT lịch sử, số bản thảo hoặc job COMPLETED làm bằng chứng thay thế.
5. Ưu tiên hoàn thiện đường tối ưu trang danh mục camera chính cùng nội dung/link hỗ trợ, trước khi mở rộng ảnh/Social hoặc thêm dashboard. Chỉ xuất bản thay đổi đã được bạn xem và chấp nhận.
6. Sau thay đổi public, theo dõi cùng bộ keyword/URL/phạm vi đo bằng GSC, SERP và AI references theo thời gian. Chưa có dữ liệu chứng minh top 3 hoặc citation thì giữ trạng thái chưa đạt.

**Trạng thái tổng thể:** nền Agent SEO và CMS draft có điều kiện đã hiện diện; dữ liệu Google/website thật đã từng được đọc thành công; chưa hoàn thành mục tiêu SEO thương mại và chưa đủ bằng chứng cho tự động toàn bộ trên cloud. Giữ **NOT READY FOR FULL AUTONOMOUS LIVE**.
