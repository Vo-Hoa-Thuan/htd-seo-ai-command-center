# HTD SEO Agent — hợp đồng sản phẩm và cloud (09/11/2026)

## Quyền vận hành đã chọn

- AI tự vận hành trong phạm vi website HTD, nguồn đã kết nối, hạn mức và QA.
- Sau đủ QA 01–14, được tự gửi **WordPress draft**. UPDATE bài public chỉ tạo autosave/revision, không đổi nội dung public. Không tự publish.
- Chỉ dùng profile miễn phí; không tự bật billing, mua VM, nâng gói hoặc fallback sang AI trả phí.
- Social chưa bật theo lựa chọn của người dùng.

```mermaid
flowchart LR
    Goal[Mục tiêu chiến dịch] --> Research[GSC / GA4 / website / SERP đã cấu hình]
    Research --> Strategy[Chọn cơ hội và chiến lược từ bằng chứng]
    Strategy --> Plan[Plan, phạm vi, lịch, hạn mức]
    Plan --> Worker[Worker / scheduler độc lập giao diện]
    Worker --> Draft[Viết hoặc tối ưu, chỉ dẫn và facts]
    Draft --> QA[QA 01–14 và phúc khảo độc lập]
    QA -->|Chưa đạt| Repair[Sửa có giới hạn hoặc chờ dữ liệu/quota]
    Repair --> QA
    QA -->|Đạt và có quyền| Outbox[Outbox gửi nháp, chống trùng và đối soát lỗi]
    Outbox --> CMS[WordPress draft / autosave]
    CMS --> Human[Người dùng quyết định xuất bản trong WordPress]
    Human --> Published[URL public thật]
    Published --> Monitor[Sitemap / GSC / GA4 / audit lại]
    Monitor --> Research
```

Đây là kiến trúc đích; bảng dưới phân biệt rõ phần đang có với phần chưa triển khai. Không dùng sơ đồ để coi chức năng còn thiếu là đã hoạt động.

## Tình trạng source

| Khả năng | Tình trạng thực tế |
|---|---|
| GSC/GA4 incremental, cơ hội SEO, audit HTTP, đối thủ/SerpApi | Đã có connector/service; LIVE phụ thuộc cấu hình và kết nối thật |
| Keyword/Search Intent | Đã có dữ liệu Content Master và đối chiếu; chưa phải bộ tự khám phá toàn bộ keyword mới theo mọi mục tiêu |
| Entity/Semantic/E-E-A-T | Có kiểm tra facts/semantic/helpfulness trong QA; chưa có bộ điều tra tác giả, hồ sơ chuyên môn, entity graph hoàn chỉnh |
| AI Search/GEO | Campaign camera đã đo references AI Overview đi kèm SERP và tách khỏi organic rank. Chưa đo AI Mode/request AI riêng, chưa bảo đảm xuất hiện hoặc thứ hạng; xem CAMERA_SEO_PRIORITY_PLAN.md |
| Content Cluster | Đã có nhóm và gợi ý link theo cụm; chưa có bộ tự khám phá/cập nhật cluster động hoàn chỉnh |
| Plan 7/14/30 ngày | Planner hiện có lịch đến 60 ngày; chưa có chế độ chiến dịch 7/14/30 và chu kỳ chiến lược hoàn chỉnh |
| Viết/sửa bài và QA | Đã có pipeline, cache, checkpoint, hạn mức; không tự mở khóa HOLD/MERGE hoặc bịa bằng chứng |
| Tạo ảnh AI | Chưa tích hợp provider ảnh; hiện dùng/bảo toàn ảnh thật. Không tạo ảnh lắp đặt giả để coi là chứng cứ |
| Tự gửi CMS | Đã bổ sung quyền DRAFT_ONLY và outbox riêng; phải đủ QA, đúng đích, chỉ áp dụng bài mới sau khi bật quyền |
| Internal Link | Có gợi ý/link trong nội dung mới; chưa có tự sửa toàn bộ link trên website public |
| Gửi Google Index | Chưa tích hợp submit sitemap/inspection tự động; không dùng sai Indexing API cho bài SEO thông thường |
| Social | OFF theo lựa chọn của người dùng; chưa có connector |
| Worker không phụ thuộc trình duyệt | Có `automation_worker.py --service --restore`; dừng/tiếp tục từ SQLite và xử lý tín hiệu shutdown |
| Cloud 24/7 khi tắt PC | **NOT_DEPLOYED / BLOCKED_BY_CONFIGURATION**: chưa được cấp máy chủ miễn phí, chưa chuyển model/credential/data lên server |

## Chính sách gửi nháp

`agent_draft_policy` lưu ủy quyền riêng, site, thời điểm và mốc draft ID. Không giả `APPROVED`/người duyệt cho bài tự gửi. Policy mới không gửi hồi tố các bản thảo cũ. Có thể tắt tại **Automation Center → Chế độ Agent · quyền gửi bản nháp**.

Trước POST, kiểm tra lại payload, đích, QA đã gắn hash và đủ 14 lớp cùng QA-15 NOT_APPLICABLE, bằng chứng phúc khảo còn hợp lệ, trạng thái RUNNING và policy còn bật. Receipt/grant tách khỏi luồng duyệt thủ công. Hai luồng dùng chung lease theo draft/đích; kết quả HTTP chưa rõ chỉ đối soát GET tối đa ba lần, không POST lặp mù. Bài đã gửi vẫn tính vào hạn mức bài/ngày.

`WP_READ_ONLY_MODE=true` vẫn chặn các endpoint ghi thông thường. DRAFT_ONLY là quyền hẹp riêng, tương tự luồng gửi nháp được người dùng ủy quyền trước đây; khi bật không gọi chế độ này là READ-ONLY tuyệt đối. Giữ ALLOW_AUTOPUBLISH=false và WP_ALLOW_DIRECT_PUBLISH=false. Luồng Agent không có quyền publish hoặc sửa bài public.

## Nền triển khai đã chuẩn bị

- `.dockerignore` loại `.env`, secrets, data, workbooks, logs, exports, backups và thư mục công cụ khỏi build context. Dockerfile chỉ COPY các thư mục mã nguồn/cấu hình đã chỉ rõ, không còn COPY toàn bộ workspace hoặc seed/init dữ liệu lúc build. Compose local cũng chỉ bind 127.0.0.1.
- `docker-compose.cloud.yml` tách web và worker; cùng SQLite trên ổ đĩa máy chủ, restart policy và shutdown grace period. Web chỉ nghe 127.0.0.1; chưa công khai khi chưa có TLS/xác thực.
- Profile này dành cho một máy chủ Linux. `network_mode: host` cho phép cả hai tiến trình gọi Ollama tại loopback của **máy chủ đó**, giữ giới hạn local-only. Không trỏ về Ollama trên PC rồi nói tắt PC vẫn chạy. [Docker host networking](https://docs.docker.com/engine/network/drivers/host/).
- `cloud.env.example` chỉ là mẫu trống credential, profile Ollama/Groq Free/SerpApi Free, giới hạn API USD bằng 0. Không phải tài khoản cloud hoặc cấu hình đã xác minh.
- Không sao chép credential/dữ liệu riêng lên bất kỳ dịch vụ nào trong lần sửa source này. Khi có server thực, cần chuyển dữ liệu/secret qua kênh riêng, cấu hình model chạy trên server, kiểm tra refresh OAuth và restore backup, sau đó mới nghiệm thu khi PC tắt.

## Giới hạn của yêu cầu miễn phí

Chưa thể cam kết 24/7 chỉ bằng việc sửa source. Cần được cấp VM/tài nguyên luôn bật; free tier còn phụ thuộc quota, năng lực còn trống và chính sách tài khoản. Ví dụ Oracle có thể thu hồi compute miễn phí bị đánh giá nhàn rỗi; không dùng tải giả để né chính sách. [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

Ollama không có phí API cho suy luận local, nhưng vẫn dùng RAM/CPU/GPU/điện. Groq/SerpApi Free có quota; hết quota phải chờ, không nâng gói. Chưa có nguồn ảnh AI miễn phí đã tích hợp và được xác minh trên server, nên không báo tạo ảnh 24/7.

“Gửi index” không phải “Google đã index”. Indexing API chỉ dành cho JobPosting hoặc BroadcastEvent trong VideoObject; bài tư vấn camera cần tuyến sitemap/indexability phù hợp, không giả schema tuyển dụng/livestream. [Google Indexing API](https://developers.google.com/search/apis/indexing-api/v3/quickstart), [gửi sitemap](https://developers.google.com/webmaster-tools/v1/sitemaps/submit).

SEO vẫn là nền tảng cho khả năng xuất hiện trong AI Search; không có cam kết top 3, index hoặc được AI trích dẫn. [Google AI features](https://developers.google.com/search/docs/appearance/ai-features).

## Thứ tự hoàn thiện tiếp

1. Nghiệm thu nền worker/outbox bằng mock, giữ dữ liệu và QA; chọn/cấp server miễn phí thực sự trước mọi tuyên bố chạy cloud.
2. Hoàn thiện mục tiêu → keyword/intent mới → URL đích/cannibalization → chiến dịch 7/14/30 ngày → cluster và lịch có bằng chứng. Giao diện tập trung mục tiêu, việc đang làm và kết quả; số liệu chi tiết nằm trong phần mở rộng.
3. Tích hợp ảnh có provider/tài nguyên miễn phí hợp lệ, metadata nguồn và QA; không dùng ảnh tạo sinh như ảnh lắp đặt thật.
4. Theo dõi URL public sau khi người dùng xuất bản; kiểm tra sitemap/indexability và hiệu quả, điều chỉnh chiến lược theo dữ liệu mới. Social vẫn ngoài phạm vi đang bật.

**Không kết luận phần mềm đã đủ toàn bộ danh sách hoặc đã chạy cloud 24/7.** Báo cáo kiểm thử của nền mới ở TEST_RESULTS.md; kết quả mock không thay bằng chứng LIVE.
