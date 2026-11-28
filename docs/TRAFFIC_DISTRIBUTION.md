# P4-TRAFFIC-001 — Phân phối nội dung, local/mock

Triển khai cho camera hành trình, Android Box, bơm/kích bình, phụ kiện VinFast và TPMS, theo thứ tự ưu tiên này. Đây là công cụ chuẩn bị phân phối và đọc báo cáo; không tạo lượt truy cập, click, tương tác, email hoặc bài đăng thật. Chưa chứng minh tăng traffic/chuyển đổi.

## Cách dùng

Mở **SEO Growth Center**, chọn danh mục và kéo đến **Phân phối nội dung & đo lường**. Tám tab mới giữ nguyên trang Streamlit và các engine trước.

1. **Distribution Overview / Channel Connections**: trạng thái kênh và mode. Mặc định YouTube, Facebook Page, TikTok, Zalo OA và email là NOT_CONNECTED. Facebook Groups và website đối tác là NOT_SUPPORTED cho publisher API hiện tại, vẫn tạo được bản nháp thủ công. CONNECTED chỉ có trong kiểm thử MOCK; không có OAuth/publisher LIVE trong bản này. ERROR/expiry không được biến thành CONNECTED.
2. **Content Repurposing**: chọn bài đã cache, kênh, nhãn, ngày và lịch 7/14/30 ngày. Nhập mã account/page dự kiến nếu muốn duyệt đúng đích. Mã này không xác minh quyền đăng. Tạo chiến dịch local, xem/tải từng bản nháp. Chưa QA hoặc duyệt vẫn có thể tải để biên tập; file xuất ghi rõ chưa có quyền public.
3. **Campaign Calendar**: xem slot đề xuất UTC; chưa đăng ký production scheduler. Mỗi bản được xếp một lần, không lặp bài giống hệt cả tháng. Ưu tiên theo danh mục, nhu cầu GSC còn mới, facts, landing, CTA và tài sản được xác nhận. UNKNOWN khi thiếu bằng chứng nhu cầu; không suy ra volume/CPC/traffic dự kiến.
4. **Approval Queue**: sau đủ QA mới duyệt từng bản. Consent gắn channel, account, payload hash, metadata/source/connection hash, URL, slot, actor và expiry. Expiry phải bao phủ giờ đăng. Consent Plan/roadmap/WordPress không có tác dụng ở đây. Nút duyệt thủ công không cấp quyền API. Chỉnh payload/đích/account/giờ/facts làm proof cũ hết hiệu lực.
5. **UTM Builder**: tạo bốn UTM bằng vocabulary cố định và hash opaque. Không nhập tên, email, số điện thoại hoặc danh sách khách vào UTM. Link không tự được mở để tạo traffic.
6. **Traffic Attribution**: chỉ đọc snapshot đúng property/nhãn/kỳ. Không chuyển dữ liệu MOCK/IMPORTED thành LIVE. Cache GA4 organic-only cũ thiếu nguồn/campaign không được giả làm báo cáo attribution đầy đủ. Chưa có nguồn đúng kỳ thì NOT_VERIFIED, không báo zero hoặc SUCCESS giả.
7. **Publishing Receipts**: kiểm thử MOCK mới có biên nhận. VERIFIED/MOCK không phải bài đã lên mạng. Không có nút gửi API/email thật.

## Nội dung và QA

Writer thêm hàm thuần chuyển thể theo chủ đề bài nguồn và facts VERIFIED đúng nhóm, có file/sheet/cell. Các payload khác nhau theo kênh: tiêu đề/mô tả/outline YouTube; bài Facebook Page/Groups; caption/script TikTok; nội dung Zalo; email/outreach draft. Không gọi LLM khi tạo chúng. Không tạo ảnh/video, không đưa claim chưa được xác minh, review hay kết quả dùng sản phẩm vào template.

QA tạo packet local gồm toàn bộ bài nguồn, đúng bản chuyển thể, CTA và facts. Packet không phải nội dung xuất bản. Dùng nguyên pipeline 15 lớp: QA01–13, QA14 phúc khảo độc lập đầy đủ với hash/evidence/model/rules/TTL; QA15 trước deployment là NOT_APPLICABLE, không PASS giả. Groq Free là provider duy nhất được phép cho nút QA này theo cấu hình hiện tại. Task phát triển chỉ dùng mock và dữ liệu tổng hợp; không gửi nội dung production cho AI. Thiếu key/quota/review phải chờ, không fallback trả phí.

YouTube/TikTok yêu cầu manifest video thật có hash, người xác minh và quyền sử dụng trước QA. Đây là attestation, chưa phải upload/kiểm định file video. Email cần hash danh sách opt-in, số người đã đồng ý, account, thời hạn, người xác nhận và unsubscribe URL HTD có HTTP snapshot 200 còn mới. Groups cần quyền đăng, đối tác cần thỏa thuận, cùng account/expiry. Không lưu danh sách người nhận vào campaign. UI hiện chưa có bước đăng ký video/danh sách consent; thiếu dữ liệu giữ QA_PENDING, không tự giả định đủ quyền.

## Mock publisher và khôi phục

`DistributionConnections.register_mock` chỉ nhận Mock không wrap client thật, xác minh account/OAuth/scope bằng fixture và dùng EncryptedTokenStore/Fernet hiện có cho secret tham chiếu. Không ghi token vào SQLite/UTM/log. Mỗi kết nối mock có TTL; không coi mã page hay có token là kết nối LIVE.

`publish_mock` / `run_due_mock` chỉ dành cho kiểm thử, không được nối vào scheduler production. Runtime phải RUNNING, không emergency, có lease owner trước ghi. Dùng ledger UNIQUE theo item và idempotency key theo payload/account/slot; lưu SENDING trước gọi mock. Public action cần approval riêng với action MOCK_PUBLISH và full QA hiện hành. Pause/Safe Stop/Emergency ngăn nhận/gửi mới; một lỗi preflight không làm dừng các item khác. Lease + receipt ngăn gửi trùng khi restart; không chạy lại VERIFIED/FAILED.

API timeout/response mơ hồ/SENDING bị gián đoạn → NEEDS_RECONCILIATION. Không POST lại. `reconcile_mock` chỉ đối soát bằng readback đúng channel/account/hash/URL/external ID. Readback sai hoặc chưa có proof giữ NEEDS_RECONCILIATION. Không tự route sang provider/credential/kênh khác. Không có đường gọi HTTP/SMTP/browser/Measurement Protocol trong publisher này.

## Attribution và giới hạn

`DistributionAttribution.cache_report` nhận export/fixture dạng GA4 runReport, nhãn IMPORTED/MOCK. Cần dimension: date, sessionSource, sessionMedium, sessionCampaignName, sessionManualAdContent, landingPagePlusQueryString, sessionDefaultChannelGroup; metric sessions, engagedSessions, và keyEvents nếu đã cấu hình. Không mở đường ingest LIVE ở task này.

Parser chặn lỗi API, thiếu dimensions, truncated, thresholded/sampled, ngày ngoài kỳ, metric không hợp lệ và daily identity trùng. Số key events phân số được giữ nguyên; chưa cấu hình là UNKNOWN. Snapshot bất biến có hash, property, kỳ, captured_at UTC. Report chọn snapshot mới nhất cho từng ngày, thay số liệu cập nhật muộn và cả ngày zero, không cộng chồng hai kỳ. Hash hỏng/kỳ thiếu không thành PASS.

Tách Google organic search, organic search khác, organic social, organic video, referral, email, direct và paid. Báo cáo session-scoped, không phải causal uplift hay xác nhận chuyển đổi do chiến dịch. Ngày snapshot không chứng minh dữ liệu mới nhất của tài khoản; cần nguồn report thật theo đúng phạm vi và cấu hình key event.

## Tích hợp và rollback

`pages/13_SEO_Growth_Center.py` → `ui/distribution.py` → `services/distribution.py` → writer/planner thuần, KeywordIntelligence/GSC cache, QA15, RuntimeStore, registry secrets và GA4 parser. Năm bảng additive: distribution_channels/campaigns/items/receipts/attribution_snapshots. Không tạo article_drafts, legacy approval_queue, seo_tasks hoặc jobs/schedules nên không đứng vào luồng WordPress tự gửi draft đã tồn tại.

Task không sửa .env, production DB, WordPress/approval/core runtime policy; không khởi động worker. Backup source/memory trước sửa nằm trong `data/backups/p4_traffic_001_20261113_001003`; chỉ rollback file code của task khi cần, bảo toàn lịch sử campaign/QA/approval/receipt. Không xóa bảng hay dữ liệu khi rollback.

Muốn nghiệm thu LIVE cần task riêng để triển khai official adapter, OAuth/quyền đúng account, quota, asset/consent, readback và báo cáo GA4 đầy đủ. Chưa có evidence đó thì NOT_VERIFIED/NOT_CONNECTED, không tự bật publish.

## Tài liệu chính thức

- [YouTube videos.insert](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert): cần OAuth và media; quota/cost theo tài khoản/tài liệu tại thời điểm triển khai, không giả định miễn phí.
- [TikTok Content Posting](https://developers.tiktok.com/doc/content-posting-api-get-started): quyền publish và xác minh app/account/media trước tích hợp thật.
- [GA4 API schema](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema): dimension/metric báo cáo session.
- [Meta Pages API](https://developers.facebook.com/docs/pages-api/posts/), [Meta changelog](https://developers.facebook.com/docs/graph-api/changelog/version19.0/) và [Zalo OA](https://developers.zalo.me/docs/official-account): blueprint tham khảo. Không truy cập xác minh đầy đủ trong task này; không cam kết quyền/endpoint hiện hành hoặc tự bật adapter.

Không có social search scraping, bot/proxy traffic, mua tương tác, email hàng loạt hoặc bất kỳ bảo đảm lên hạng nào.
