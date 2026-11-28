# P3-AI-SEARCH-002 — AI Search Growth Engine

Mở **SEO Growth Center**, chọn một trong 5 danh mục P3, rồi dùng 7 tab AI Search. **Phân tích AI Overview từ cache** không gọi Google/SerpApi hoặc AI. LIVE là nhãn nguồn đã lưu, CACHED là cách đang sử dụng bằng chứng; MOCK luôn được tách riêng. Không tự refresh search, theo provider links/page_token hoặc tiêu quota.

## Bằng chứng và citation

Observation gắn query, locale gl/hl, device, provider, timestamp, expiry, URL/domain citation, trạng thái overview/citation và tham chiếu SHA vào cache. Cùng evidence/capture/context được lưu idempotently. Khi đọc, kiểm tra lại evidence hash; dữ liệu hỏng không được dùng làm citation proof.

- PRESENT cần overview content hoặc references thực sự có trong payload. Missing key, lỗi provider hoặc thiếu phần dữ liệu không tự thành ABSENT. Organic HTD top 1 không chứng minh AI citation.
- ABSENT chỉ được hỗ trợ khi có xác nhận đo lường rõ ràng. Trong task này, fixture contract MOCK kiểm thử được nhánh đó; cache SerpApi thiếu overview/error vẫn UNKNOWN. Không giả rằng phần mềm đã đo được absence LIVE.
- NOT_CITED chỉ có ý nghĩa trong **danh sách references trả về đầy đủ** của overview PRESENT. Thiếu/partial references giữ UNKNOWN; citation HTD thực sự có trong partial references vẫn là bằng chứng dương. Không suy ra toàn bộ Google, AI Mode hoặc thứ hạng từ thứ tự references.
- URL dùng HTTPS, bỏ fragment/tracking để đối chiếu; giữ tham số định danh. Reject credential/query nhạy cảm, userinfo, port lạ và URL sai. Chỉ `htd.net.vn`/`www.htd.net.vn` được tính là website HTD; tên miền gần giống không được tính.
- Freshness bị giới hạn bởi expiry cache và tối đa 7 ngày kể từ capture. Dùng timestamp provider cũ hơn nếu cache metadata mâu thuẫn; đọc/touch cache không làm dữ liệu mới hơn. Device/locale không biết giữ UNKNOWN, không tự đoán desktop.
- **AI Mode: NOT_SUPPORTED trong phần mềm hiện tại.** Không sử dụng AIO, organic rank hoặc GSC aggregate như phép đo AI Mode.

Gap analysis nối Keyword Intelligence/Content Cluster và snapshot Category/crawl. Competitor chỉ được ghi nhận là URL đã được trích dẫn khi references hợp lệ; phân tích nội dung cần HTTP snapshot verified còn mới, đúng nhãn. Không fetch trang đối thủ trong task. Chưa có capture thì coverage/FAQ/direct answer/author/business verification/index status giữ UNKNOWN hoặc ghi rõ “không thấy trong capture”, không khẳng định website không có.

## Nội dung, structured data và điểm ưu tiên

Writer được mở rộng bằng hàm local trong `ContentGeneratorService`; không khởi tạo model/provider. Proposal gồm câu trả lời nháp, FAQ, bảng thông tin đối chiếu và link sản phẩm/danh mục từ facts VERIFIED có file/sheet/cell và đúng nhóm. HTML escape dữ liệu nguồn; editor chặn script/CSS/URL nguy hiểm. Giá/thông số/bảo hành chỉ có thể xuất hiện khi có facts được xác minh; không tự bịa chứng nhận, reviews, thử nghiệm, video hoặc ca lắp đặt. Thiếu bằng chứng phải thu thập trước, không tạo trải nghiệm giả. Câu trả lời nháp vẫn cần kiểm tra intent/helpfulness, không mặc nhiên đạt QA.

Schema audit đọc JSON-LD hiện có, gồm graph/nested types và duplicate declarations; reference `@id` không tự là bản khai trùng. Tách **JSON syntax**, **rich-result eligibility** và **actual appearance**. Không tạo Google authority/AI visibility score hoặc tự chèn JSON-LD. Markup có sẵn giữ ở trạng thái review; không thêm trùng Rank Math/WooCommerce. Product/ItemList phải khớp visible content, hiện chưa có nghiệm thu eligibility/rendering thực tế.

Chính sách Google được đối chiếu ngày **12/11/2026**: FAQ rich results đã được ngừng hiển thị từ 07/05/2026; vẫn có thể đề xuất FAQ hữu ích cho người đọc nhưng không đề xuất chèn FAQPage để hứa rich results. Google không yêu cầu schema đặc biệt cho AI features và không bảo đảm index/serve/citation. Nguồn chính thức: [Search documentation updates](https://developers.google.com/search/updates), [AI features and your website](https://developers.google.com/search/docs/appearance/ai-features). Format references/page_token được đối chiếu [SerpApi AI Overview documentation](https://serpapi.com/ai-overview); không gọi search API để kiểm thử.

Tám thành phần ưu tiên có lý do/evidence: query relevance, GSC, overview observation, content gap, product relevance, citation gap, evidence confidence và effort. Đây là **ước lượng ưu tiên công việc nội bộ**, không phải độ hiển thị AI, điểm uy tín Google hoặc xác suất citation. Thành phần thiếu dữ liệu là UNKNOWN/null, không tạo metric giả. GSC chỉ là Web aggregate, không được gọi là AI-specific traffic.

## QA và approval

Hai bảng cộng thêm: `ai_search_observations`, `ai_search_proposals`. Không tạo runnable job, article_draft hoặc legacy approval_queue row; tránh policy tự gửi draft cũ tự nhận proposal mới. Proposal local xuất hiện trong Approval Status của Growth Center và mục AI Search tại màn hình WordPress Drafts, tách khỏi nút gửi CMS.

QA dùng đủ 15 lớp hiện có. Reviewer chỉ được gọi qua cấu hình Groq Free trên hành động QA rõ ràng; thiếu credential/quota/coverage phải chờ, không fallback provider trả phí. QA14 cần full persisted proof đúng hash/model/rules/expiry; QA15 trước deployment là NOT_APPLICABLE. Hàm kiểm tra proof bổ sung trong pipeline không thay native layers cũ.

Approval local cần actor/xác nhận/proposal hash/QA proof và evidence còn đúng, hết hạn sau 1 giờ. Sửa nội dung tạo proposal mới, thu hồi consent cũ. Approval **LOCAL_ONLY không cấp quyền CMS**.

Với 2 danh mục có mapping P2 verified phù hợp, có thể **chuẩn bị proposal Category** sau local approval: giữ nguyên mô tả cũ và thêm fragment, tạo Category DRAFT mới. Không sao chép QA hoặc duyệt từng trường; phải qua QA/category approval riêng. Handoff idempotent, có lease và truy vết. Ba danh mục mới chưa có taxonomy adapter vẫn dừng local proposal, không suy đoán Term ID.

Task không ghi WordPress/public HTML/schema, không sửa `.env` hoặc SQLite production, không bật worker/scheduler. Chưa có phép đo/citation LIVE mới hoặc đánh giá chất lượng nội dung production. Mọi PASS nghiệm thu là phần mềm trên dữ liệu tổng hợp/mock và DB riêng, không phải kết quả SEO.

## Bằng chứng kiểm thử

62 test AI Search mới và 324 targeted tests PASS. Full regression chạy một lượt hoàn chỉnh: **817/817 PASS, 54 module, 506,02 giây**, không timeout/error/skip; 16 AppTests toàn bộ page và 2 case AI UI mới PASS. Migration hai lần trên SQLite bản sao PASS. 11 file runtime/test cố định trong lượt full; 18 hash env/production DB/module được bảo vệ giữ nguyên. Đã giữ bằng chứng lỗi navigation ban đầu và AppTest chạy lại sau sửa, không nới QA để vượt test.

Kết quả, source/evidence SHA và checkpoint nằm tại `logs/p3_ai_search_002_results.json`, `docs/ai_context/progress.json`, `module_manifest.json`, `test_baseline.json`. Tài liệu Google/SerpApi được tra cứu công khai để xác minh policy/format; không gọi API tài khoản hoặc phép đo LIVE, không gửi dữ liệu riêng cho web search. Task tiếp theo chưa bắt đầu.
