# Phase 01 — Kiến trúc HTD Backlink Engine Pro

Giữ một ứng dụng Streamlit, một hàng đợi và một DB SQLite. Module backlink bổ sung luồng **nhập nguồn → chuẩn hóa → duyệt phạm vi → xác minh trang nguồn → phân tích → tạo nháp nếu được yêu cầu**. UI dùng lại sidebar và thành phần hiển thị nguồn. Đường ghi CMS được tách khỏi luồng thu thập và chỉ được thử trong mock khi có Phase phù hợp.

## Mục tiêu và nguồn dữ liệu

| Ưu tiên | Trang đích | Chọn trang theo ngữ cảnh |
|---|---|---|
| 1 | [Camera hành trình ô tô](https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/) | Danh mục cho bài tư vấn lựa chọn, sản phẩm cho trang bàn đúng model, hướng dẫn hoặc nhật ký khi có tư liệu lắp đặt phù hợp. |
| 2 | [Android Box ô tô](https://htd.net.vn/danh-muc-san-pham/android-box-o-to/) | Danh mục cho bài so sánh, sản phẩm cho đúng cấu hình, hướng dẫn hoặc nhật ký theo đời xe và bằng chứng tương thích. |

Hai URL khớp cấu hình nhóm trong `services/keyword_intelligence.py:22,25` và nội dung trang công khai đã quan sát. Nhận thêm trang HTD qua sitemap/catalog sau khi xác minh host, chủ đề và canonical. Ưu tiên báo/chuyên trang ô tô, gara, đại lý, phụ kiện, công nghệ và đối tác đã xác minh. Bắt đầu bằng danh sách đối tác và URL do người vận hành nhập, danh bạ công khai được phép dùng và quan hệ đại lý thực tế.

| Nguồn | Dữ liệu sử dụng và giới hạn | Chi phí và điều kiện |
|---|---|---|
| GSC Links export và CSV thủ công | Mẫu backlink của property HTD, nhập theo cấu trúc file. Export chỉ có URL nguồn hoặc tổng theo domain được giữ dạng ứng viên/tổng hợp; không suy ra URL đích, anchor hay quan hệ đã thấy. Search Console API không có endpoint Links report. | 0 phí API cho import. File do người có quyền export từ giao diện, ứng dụng không yêu cầu cookie hay tự động đăng nhập. [Links report](https://support.google.com/webmasters/answer/9049606) · [Search Console API](https://developers.google.com/webmaster-tools/v1/api_reference_index) |
| Crawl trang nguồn đã biết | HTML công khai để kiểm tra cạnh nguồn → đích, rel và trạng thái. Chỉ quan sát URL trong phạm vi được duyệt; quá trình này không tạo inbound index toàn Internet. | 0 phí API cho MVP, có chi phí máy và băng thông. Tôn trọng robots và điều khoản website. |
| GSC URL Inspection và GA4 | Inspection đọc phiên bản Google đã lập chỉ mục trong property được cấp quyền, kết quả kỹ thuật crawl lưu riêng. GA4 đo referral sessions/key events theo landing và nguồn có dữ liệu, không suy ra từng backlink hay tác động nhân quả. | OAuth chính thức và quota. Phiên bản MVP có thể hiển thị dữ liệu đã lưu và trạng thái thiếu quyền. [URL Inspection](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect) |
| Dataset đối thủ do người dùng nhập hoặc Common Crawl | So sánh tập cạnh có provenance. Web Graph Common Crawl là snapshot theo host/domain, dùng làm tín hiệu khám phá; thường cần xử lý tập lớn và xác minh URL trang nguồn riêng. | Dữ liệu công khai có thể tải miễn phí; xử lý có chi phí lưu trữ/máy. Hoãn đến khi có thử nghiệm độ phủ và ngân sách compute riêng. [Common Crawl Web Graphs](https://commoncrawl.org/web-graphs) |
| API backlink index | DataForSEO hoặc provider tương đương cho discovery/gap rộng hơn. Tách định danh provider, cửa sổ quan sát và độ phủ; xác minh live theo URL. | Cần credential, quota và chi phí. Adapter bị vô hiệu khi `ALLOW_PAID_API=false`, không gọi thử để tính phí. [DataForSEO Backlinks API](https://docs.dataforseo.com/v3/backlinks/backlinks/live/) |
| Blogger v3 và WordPress REST | Blogger dùng OAuth scope riêng và `blogId` đã cấp quyền, chỉ `posts.insert(isDraft=true)`. WP dùng HTTPS + Application Password riêng cho tài khoản tối thiểu quyền, chỉ `POST /wp/v2/posts` với `status=draft` trên tài khoản/host được duyệt. | API có tài liệu chính thức, phí hosting/quota tùy tài khoản. Quyền thực tế chưa kiểm chứng. Mock trước, cần phê duyệt riêng để thử staging; mặc định export để đối tác xử lý. [Blogger](https://developers.google.com/blogger/docs/3.0/reference/posts/insert) · [WP Posts](https://developer.wordpress.org/rest-api/reference/posts/) · [WP Authentication](https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/) |

## Module mapping

| # | Chức năng | Tích hợp và giới hạn |
|---:|---|---|
| 1 | Backlink Discovery | **NEW** parser Links export/CSV/manual, nhóm theo nguồn/snapshot. Gợi ý URL hoặc hostname chưa xác minh được ghi riêng. Phase 02. |
| 2 | Competitor Backlink Analysis | **EXTEND** danh sách đối thủ từ `CompetitorIntelligenceService`, đọc cạnh từ import hoặc nguồn cấp phép. Không dùng SERP làm số backlink. Phase 03. |
| 3 | Backlink Gap | **NEW** so sánh tập referring domains với target, thời gian, loại dữ liệu và độ phủ tương ứng. Chênh lệch ngoài tập quan sát là UNKNOWN; không trình bày tổng quy mô Internet. Phase 03. |
| 4 | Automotive Website Discovery | **EXTEND** seed đại lý/đối tác được duyệt, phân nhóm theo topic và khu vực dựa trên cấu hình HTD. Search tùy chọn chỉ cấp ứng viên. Phase 03. |
| 5 | Domain Quality Audit | **NEW** tiêu chí về liên quan ngành, danh tính độc giả/chủ sở hữu, bằng chứng biên tập và khả năng kiểm tra kỹ thuật. Điểm nội bộ có lý do, phiên bản và UNKNOWN khi thiếu dữ liệu. Phase 03. |
| 6 | Spam Risk Detection | **NEW** rule xét nội dung mỏng, link bán hàng, link nhồi, mạng site đáng ngờ, ngữ cảnh và consent. Manual review khi mơ hồ. Phase 03. |
| 7 | Anchor Text Management | **NEW** lưu anchor thực tế, loại brand/URL/chủ đề/tự nhiên/ảnh/rỗng; hiển thị tỷ trọng trên mẫu đã quan sát. Duyệt gợi ý theo ngữ cảnh, không đặt quota exact match. Phase 02/03. |
| 8 | AI Guest Post | **EXTEND** `make_writer()`, facts đã xác minh, kiểm tra tư liệu, QA nháp. Soạn nội dung có giá trị cho độc giả đối tác, yêu cầu quyền ảnh và xác minh tuyên bố. Phase 04. |
| 9 | Outreach Management | **EXTEND** outreach draft từ `DistributionEngine`, thêm owner, consent, trạng thái, suppression, lịch sử liên hệ và export. Email gửi thủ công ngoài tool, không bật SMTP hay auto-outreach. Phase 04. |
| 10 | Blogger API Publisher | **NEW**, BLOCKED cho LIVE. Adapter mock tạo draft và đọc lại receipt theo grant riêng. Phase 05. |
| 11 | WordPress REST API Publisher | **EXTEND**, BLOCKED cho LIVE. Tái sử dụng mẫu draft-only và đối soát từ `HumanDraftDelivery`; adapter mock cho partner, không nới đường ghi HTD. Phase 05. |
| 12 | Backlink Live Checker | **NEW** transport URL ngoài có giới hạn, parser HTML dựa trên bs4, lưu bằng chứng từng lần. Phase 02. |
| 13 | Lost Backlink Recovery | **NEW** tạo việc kiểm tra lại và nháp liên hệ khi đủ bằng chứng mất link; không tự gửi. Phase 04. |
| 14 | Indexability Checker | **EXTEND** tín hiệu HTTP/robots/meta/X-Robots-Tag/canonical; `GSCConnector.inspect_url_index_status()` chỉ với property đủ quyền. Phase 02. |
| 15 | Backlink Analytics | **EXTEND** UI và cách phân lớp nguồn từ `DistributionAttribution/GrowthMeasurement`, tính KPI live/lost/unknown, domain, anchor, tỷ lệ kiểm tra và GA4 referral. Phase 02/06. |
| 16 | Automated Scheduler | **EXTEND** `JobScheduler/WorkflowOrchestrator/RuntimeStore`; handler giới hạn để verify read-only, lease/idempotency và dừng khẩn cấp. Phase 06. |
| 17 | Approval Gate | **EXTEND** scope riêng cho danh sách domain được quét, export nháp và mock draft. Binding theo actor, quyền/consent, account/host, nội dung, URL, QA, hành động và hạn. Thay đổi binding thì duyệt lại. Phase 02/04/05. |
| 18 | Backlink Dashboard | **EXTEND** một trang Streamlit trong HTD; hiển thị target, provider, cửa sổ, số cạnh đã xác minh, lý do thiếu và thời điểm check cuối. Không gộp MOCK, IMPORTED và mạng live. Phase 02/06. |

## Đề xuất lưu trữ và vận hành

| Bảng mới | Khóa, dữ liệu và trách nhiệm |
|---|---|
| `backlink_targets` | FK website → `websites`; unique `(website_id, canonical_url)`; loại category/product/guide/install/competitor, nhóm và trạng thái duyệt. |
| `backlink_domains` | Unique hostname chuẩn hóa; thông tin role, topic, scope đã duyệt, bằng chứng/phiên bản đánh giá. Khi cần đếm registrable domain, kiểm thử PSL có phiên bản; thiếu PSL thì hiển thị số hostname, không gộp bằng hai thành phần cuối. |
| `backlink_import_runs`, `backlink_claims` | Nguồn, loại LIVE/IMPORTED/MOCK, timestamp hoặc snapshot, file hash và thống kê hàng lỗi. Unique import `(website_id, provider, scope_key, snapshot_key, input_hash)`. Claim có khóa theo `(run_id, claim_key)`, dữ liệu chưa đầy đủ nằm ở đây. Không giữ CSV gốc chứa dữ liệu ngoài mục đích. |
| `backlink_edges`, `backlink_observations` | Cạnh unique `(target_id, source_url_key)`; observations append-only, FK edge/run, unique `(edge_id, check_id)`; index cạnh theo target/domain và quan sát theo `(edge_id, observed_at)`. Lưu HTTP/final URL, anchor, rel theo token, số/vị trí link, nguồn, bằng chứng rút gọn và thời gian. Provenance cùng loại/scope được giữ qua các observation, dữ liệu mock đi qua fixture riêng hoặc phân vùng theo dataset. |
| Phase 03–05 | `backlink_domain_reviews`, `backlink_outreach_cases`, `backlink_action_approvals` và `backlink_delivery_receipts` bổ sung khi cần. Receipt có unique idempotency key theo account/action/content/version, trạng thái chưa rõ cần đối soát thủ công. Dùng lại `workflow_jobs`, `audit_logs`, `token_usage_log`; liên kết draft hiện hữu, không tạo kho nháp trùng. |

Thêm DDL có phiên bản, FK và index trên fixture mới hoặc bản sao được cấp quyền. Chạy lặp, kiểm tra fingerprint dữ liệu cũ, mất điện/rollback, cạnh tranh và idempotency trước khi xin phê duyệt cutover. Không gắn migration vào đường audit hoặc khởi tạo UI tự động. Tách transaction nhập liệu khỏi I/O mạng; query dashboard từ DB, không crawl khi render.

**Định danh và xác minh.** Giữ URL quan sát và định danh riêng, chuẩn hóa IDNA/host/port mặc định và bỏ fragment; giữ scheme, query và trailing slash có ý nghĩa ở site ngoài. Dùng href đã resolve, base URL hợp lệ, target alias được duyệt và tùy trường hợp kiểm tra redirect đích. Mỗi observation phân biệt HTTP, có link, `nofollow/sponsored/ugc` và indexability; đích đổi hướng ghi riêng. `LIVE` cần response HTML phân tích được và link trỏ đúng đích. Lỗi mạng, 403, 429, challenge, no body, robots deny hoặc nghi thiếu JS là `UNKNOWN`/`BLOCKED`; `LOST` chỉ sau các lần tái kiểm đáng tin và từng có LIVE. Dùng `ETag/Last-Modified` nếu có, 304 chỉ tái dùng bằng chứng phù hợp với phiên bản parser. Dashboard hiển thị cả cửa sổ, mẫu số và tỷ lệ thiếu dữ liệu.

**Ranh giới mạng và dữ liệu.** Request HTTP(S) tới domain công khai được duyệt, kiểm tra địa chỉ DNS và đích kết nối ở từng redirect, chặn IP không public và mạng nội bộ bằng egress policy. Giữ giới hạn redirect, byte đã giải nén, thời gian và đồng thời theo host; không gửi cookie/auth cho crawler, không tải file hoặc chạy script. Tôn trọng robots, Retry-After và dừng bằng runtime. Parse CSV/HTML như dữ liệu không tin cậy; giới hạn kích thước, escape UI và công thức CSV, lọc PII, giữ giải thích tóm tắt với TTL. Secret chỉ lưu ở kho mã hóa, tách OAuth Blogger khỏi GSC/GA4. Áp dụng `READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `ALLOW_AUTO_OUTREACH=false`, `ALLOW_PAID_API=false` ở mọi đường tương ứng. Chính sách read-only chặn side effect bên ngoài; Phase 02 chỉ được ghi dữ liệu module vào fixture/bản sao được phép.

**Chi phí và AI.** Phase 02 có **0 phí API, 0 token**. Quy tắc, chuẩn hóa, dedup, cache có TTL/watermark và check tăng dần đi trước AI. Khi có Phase 04, chỉ gọi writer được duyệt trên brief có facts, trích đoạn đã rút gọn và các ID bằng chứng, với giới hạn input/output, cache theo hash/prompt/model/evidence version. Cô lập nội dung web khỏi chỉ dẫn, không cấp tool cho model. Xuất nháp chỉ nếu QA đạt. Dùng anchor biên tập tự nhiên, khai báo rel phù hợp cho placement được tài trợ nếu có thỏa thuận hợp lệ, loại comment spam, forum spam, mua link thao túng, PBN và đổi link hàng loạt. [Chính sách spam Google](https://developers.google.com/search/docs/essentials/spam-policies#link-spam) · [Thuộc tính rel](https://developers.google.com/search/docs/crawling-indexing/qualify-outbound-links)

## Roadmap có cổng nghiệm thu

| Phase | Đầu ra và cổng |
|---|---|
| 02 | Fixture SQLite, import manual/CSV/GSC export theo mẫu, checker HTTP mock, trang theo dõi hai target. Đạt tiêu chí trong báo cáo GO/NO-GO trước khi thử một tập URL thật đã duyệt. |
| 03 | Automotive discovery, đánh giá domain/spam, competitor/gap trên mẫu có provenance. Chấp nhận độ phủ hữu hạn và trạng thái thiếu dữ liệu. |
| 04 | Nháp guest post, approval/export, outreach thủ công có consent và lost recovery. Kiểm tra giới hạn token và không phát sinh gửi ngoài. |
| 05 | Adapter mock Blogger/WP draft, test quyền và read-back/idempotency. Staging chỉ sau khi có quyền và phê duyệt cụ thể. |
| 06 | Scheduler opt-in, cache/retry/stop và dashboard KPI/referral; đánh giá vận hành và rollback trước khi xin nghiệm thu triển khai. |
