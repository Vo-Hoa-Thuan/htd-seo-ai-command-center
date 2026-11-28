# P3-KEYWORD-001 — Keyword Intelligence & Content Cluster

Trong **SEO Growth Center**, chọn một trong **5 danh mục** và nhãn dữ liệu LIVE/IMPORTED/MOCK/DEMO. Năm tab keyword có thể dùng mà không cần snapshot taxonomy; quyền taxonomy P2 vẫn chỉ ở hai danh mục cũ và không mở ghi LIVE.

**Phân tích dữ liệu đã lưu** đọc kho daily GSC/GA4 hiện có, SERP cache hợp lệ, sitemap/crawl và product facts VERIFIED có provenance. Không gọi Google, SerpApi, AI hoặc WordPress. Đồng bộ thật tiếp tục dùng connector/chức năng hiện có; harness `sync_cached_mock` chỉ nhận MOCK/IMPORTED/DEMO và không thể đẩy fixture vào watermark LIVE.

## Hiểu đúng bằng chứng

- Query GSC được normalize bằng tokenizer tiếng Việt hiện có; giữ variants và nguồn. Clicks/impressions cộng theo ngày, position tính trung bình có trọng số impressions, CTR tính clicks/impressions. Không cộng dữ liệu legacy aggregate, không trộn property hoặc nhãn nguồn.
- Window hiện tại tối đa 28 ngày, kết thúc ở watermark liên tục. Thiếu coverage giữ UNKNOWN; watermark quá 7 ngày hoặc nằm tương lai không được dùng như dữ liệu hiện tại. Trend chỉ tính khi đủ hai window 28 ngày, query có mẫu trước và mẫu số dương. Giá trị cũ có thể xem nhưng không cho current-position/CTR/trend points như mới.
- Sàng lọc CTR thấp dùng **quy tắc cục bộ** impressions ≥100 và CTR <2%, không phải benchmark SERP/ngành. “Gần Top 3” = GSC average position >3 đến 10; “gần Top 10” = >10 đến 20. Đây không phải thứ hạng tức thời hoặc xác suất lên top.
- SERP chỉ dùng cache `serpapi`, verified, đúng nhãn/query, chưa hết hạn, URL/vị trí hợp lệ. Không có cache hợp lệ thì competition UNKNOWN. Search volume, CPC, keyword difficulty luôn UNKNOWN; không suy từ impressions hoặc tạo con số giả.
- Brand/non-brand dựa tập token cấu hình trong rules, không khẳng định nhận diện mọi thương hiệu. Intent/impact/priority là đánh giá theo quy tắc, không phải LLM-reviewed. Gợi ý AI nhập vào có nhãn riêng; nếu chưa có GSC/SERP tương ứng thì không có metric đo được.
- GA4 là organic landing-page evidence; key events/session không được gọi là conversion attribution của một query. Facts chỉ dùng đúng nhóm sản phẩm, VERIFIED và có file/sheet/cell nguồn.

## Cơ hội, cluster và liên kết

Engine tái sử dụng `ContentMatcherService`, `OpportunityScorerService`, `TaskPlannerService` và `InternalLinkService`. Bộ mẫu camera/Android Box bao phủ các nhóm người dùng yêu cầu; ba danh mục còn lại nhận query có bằng chứng và topic root. Mẫu biên tập chưa có demand được giữ `RESEARCH_NEEDED`, không coi là keyword đã đo.

Mười thành phần ưu tiên có value/weight/reason/evidence riêng. UNKNOWN là `null`, không phải số 0 đo được; không cộng điểm cho thành phần thiếu. Tổng là điểm công việc nội bộ 0–100, kèm coverage để so sánh độ đầy đủ bằng chứng.

Tìm thấy URL đúng intent thì ưu tiên UPDATE. Ranking URL chưa rõ nội dung hoặc cache cũ/broken thì AUDIT, không tạo blog trùng. GSC có nhu cầu và ranking page **được cache xác minh lệch intent/coverage** có thể tạo đề xuất CREATE với slug chưa tồn tại, phải audit inventory trước thực hiện. Không có inventory thì content gap UNKNOWN. URL slug dự kiến đụng URL có sẵn bị giữ để audit.

Cannibalization là **nguy cơ cần kiểm tra**, không phải kết luận chắc chắn: cần nhiều ranking URL đủ impression và cùng intent; alias canonical không tính hai lần, khác intent rõ ràng không tự coi là xung đột. Không tự redirect, canonical hoặc merge.

Topic trùng normalization, cùng target/intent hoặc gần giống với cùng model/feature được nhóm lại; roadmap không tạo nhiều content task cùng target. Internal links chỉ đề xuất khi cả hai endpoint có cached HTTP 200 còn mới: bài→danh mục, danh mục→hướng dẫn, hướng dẫn→sản phẩm đúng mã/facts, bài→bài. Mỗi link có anchor/context/reason/risk/evidence và PENDING; không tự chèn và chưa chứng minh link đang thiếu trên public page.

## Roadmap và quyền duyệt

Hỗ trợ 7/14/30/60/90 ngày. Mỗi task có cluster, keyword, target, CREATE/UPDATE/LINK/AUDIT, priority, evidence, dependencies, due date, giả thuyết outcome, QA và trạng thái duyệt. Giữ daily article cap hiện có; quá sức chứa đưa backlog, dependency chưa được xếp lịch sẽ chặn task sau.

Hai bảng cộng thêm: `keyword_intelligence_runs` (snapshot/hash) và `keyword_editorial_roadmaps` (plan/approval). Không ghi vào `seo_tasks`, Agent execution, scheduler, draft hoặc CMS. Không xóa kế hoạch cũ. Cùng input/rules/scope/label/period cho cùng run; cùng plan/horizon/start cho cùng roadmap.

**Duyệt roadmap để lập kế hoạch** cần actor, xác nhận, hash đúng và bằng chứng hiện tại. Approval chỉ dùng để lập kế hoạch, hết hạn sau 1 giờ và phải kiểm tra lại input/hash khi tái sử dụng. Không phải consent chạy tool, publish, đổi canonical hoặc ghi WordPress. Link/task vẫn cần duyệt riêng; nội dung cần QA01–14 và independent review đầy đủ; QA15 chỉ sau deployment có bằng chứng.

## Giới hạn nghiệm thu

Task chạy local/mock và SQLite riêng. Không sửa `.env`, SQLite production, flags WordPress, website hoặc scheduler. Chưa có keyword performance LIVE mới, bản thảo/public change hoặc kết quả top 3/Google AI mới từ task này. Cache có nguồn nhưng không thay cho kiểm tra website hiện tại; chất lượng cluster/intent cần người dùng xem trước khi đưa sang một task triển khai được phê duyệt riêng.

## Bằng chứng kiểm thử

62 test keyword mới và 177 targeted tests PASS. Full regression chạy một lượt trọn vẹn: **755/755 PASS, 53 module, 585,78 giây**, không timeout/error/skip; giới hạn 90 giây/module và 720 giây tổng. Source runtime giữ nguyên hash trong toàn bộ lượt full. 16 Streamlit AppTests toàn bộ page, 2 case UI keyword mới và case UI category cũ PASS. Migration hai lần trên bản sao SQLite PASS.

Chi tiết, SHA-256 và checkpoint: `logs/p3_keyword_001_results.json`, `docs/ai_context/progress.json`, `module_manifest.json`, `test_baseline.json`. `.env`, SQLite production và 13 module policy/transport/runtime/connector được bảo vệ giữ nguyên hash (16 kiểm tra kể cả DB/WAL). Không gọi API thật, không gửi AI, không chạy worker/scheduler production.
