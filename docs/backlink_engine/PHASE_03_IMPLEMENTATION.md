# Phase 03 — Backlink Intelligence và Monitoring

Reviewer riêng phê duyệt **GO_PHASE_03_LOCAL** trên snapshot Phase 02.3. Phase 03 mở rộng trang Backlink hiện có và dùng cùng SQLite được cách ly. [Gate QA15](QA15_INDEPENDENT_REVIEW.md)

## Phạm vi triển khai

| Năng lực | Cách hoạt động |
|---|---|
| Website Finder và đối thủ | Xếp hạng từ seed, CSV/GSC, metadata HTML đã lưu và fixture. Báo cáo đối thủ dùng danh sách đã đăng ký và Backlink Gap trên các dataset so sánh được. |
| Điểm chất lượng và chủ đề | Điểm HTD 0–100 gồm topical 30, editorial 20, technical 15, cooperation 15, spam safety 10 và confidence 10. Từng phần có điểm, trần và lý do. Phần kỹ thuật cần quan sát HTTP. Mục thiếu dữ liệu giảm điểm và độ tin cậy. |
| Đánh giá rủi ro | Dấu hiệu mua link, PBN và link farm chặn đề xuất. Nguồn thiếu bằng chứng chủ đề bị loại khỏi danh sách phù hợp mặc định và vẫn xem được trong bộ lọc. Điểm quality/relevance là điểm nội bộ dựa trên mẫu quan sát. |
| Anchor và liên hệ | Phân nhóm brand, URL, generic, exact, partial, editorial và missing. Gợi ý riêng theo keyword/đích, lưu wording tự nhiên. HTML người dùng cung cấp chỉ đọc mailbox doanh nghiệp theo vai trò cùng domain và số liên hệ công khai có ngữ cảnh. |
| Monitoring | Lưu lịch, lease chống chạy trùng, batch tối đa 20 và retry lùi có giới hạn. Kiểm tra offline qua SafeHTTPFetcher, ghi HTTP, redirect, anchor, rel, canonical, robots, first/last seen và lịch sử. LOST cần từng quan sát link và lần mới xác nhận vắng mặt. Lỗi tạm giữ bằng chứng trước để so sánh CHANGED khi có quan sát mới. |
| Streamlit | Tổng quan theo dataset, Finder, đối thủ, cơ hội/rủi ro, anchor, monitoring/lost và provider. Lọc theo keyword, domain, nhóm, độ liên quan, điểm, rủi ro, trạng thái và confidence. CSV xuất dùng cùng bảo vệ công thức và URL của Phase 02. |

`DISCOVERED` cho seed/profile, `OBSERVED` cho cặp nguồn–đích được ghi trong mẫu CSV, `UNVERIFIED` cho quan sát thiếu bằng chứng, `VERIFIED` / `CHANGED` / `LOST` cho kết quả kiểm tra trong phạm vi evidence label, `BLOCKED` cho policy hoặc nguồn bị chặn. Bản chạy này có LOCAL, FIXTURE và MOCK. LIVE vẫn BLOCKED. Các tín hiệu indexability chỉ là quan sát kỹ thuật và không đo index của Google. Không có DA/DR, traffic, ranking hoặc backlink count toàn thị trường.

Ưu tiên nhóm camera hành trình và Android Box đã cấu hình, gồm danh mục và từ khóa người dùng yêu cầu. Có thể chọn trang HTD khác như trang thương hiệu, sản phẩm, hướng dẫn hoặc nhật ký lắp đặt.

## Provider và chi phí

| Nguồn | Trạng thái |
|---|---|
| GSC Links CSV | **LOCAL**. Dùng export mẫu cho property có quyền. CSV chỉ có URL nguồn giữ trạng thái thiếu cặp đích. Báo cáo Google là mẫu lịch sử và có thể gồm link đã mất. [Google Links report](https://support.google.com/webmasters/answer/9049606) |
| CSV đối thủ, seed, HTML công khai đã lưu | **LOCAL**. Dữ liệu người dùng cung cấp. Một profile/seed là discovery, CSV đủ cặp là observation. HTML gốc không được lưu trong DB. |
| Common Crawl | **BLOCKED trong runtime hiện tại**. CDX tra bản chụp theo URL, columnar index hỗ trợ lọc URL/WARC. Tìm inbound link cần phân tích nội dung crawl riêng và nguồn tính toán phù hợp. [Common Crawl Index Server](https://index.commoncrawl.org/) · [URL Index](https://www.commoncrawl.org/url-index) |
| SearXNG | **BLOCKED**. Chưa có instance HTD được phép với JSON bật. Instance công cộng có thể tắt định dạng và cần tôn trọng điều kiện sử dụng của instance/engine. Kết quả search chỉ là candidate. [SearXNG Search API](https://docs.searxng.org/dev/search_api.html) |
| Search API được ủy quyền | **BLOCKED**. Chưa có provider và cấu hình được phê duyệt. Google Custom Search JSON API đã đóng với khách hàng mới. [Google Custom Search JSON API](https://developers.google.com/custom-search/v1/overview) |
| Paid backlink API | **BLOCKED** qua adapter chặn có sẵn. Không nhận API key hoặc yêu cầu thanh toán. |
| Google URL Inspection | **Ngoài runtime Phase 03**. API yêu cầu OAuth và URL thuộc property được truy cập. Không thể suy ra index của website đối thủ từ ứng dụng này. [Google URL Inspection API](https://developers.google.com/webmaster-tools/v1/urlInspection.index/inspect) |

Chi phí API bắt buộc **0**. Xử lý rule-based, reuse cache robots trong batch, lưu observation và metadata có giới hạn, dùng FK/unique/index để deduplicate và xử lý lịch đến hạn. SQLite Backlink local nâng schema v1 → v2 theo hướng thêm bảng và index. Hàm tính thời điểm chạy dùng chung với scheduler HTD. Job Backlink chỉ chạy qua nút MOCK trên trang hiện hữu, không ghi job vào scheduler DB chính.

## File chính

- `services/backlink_intelligence.py`, `services/backlink_monitoring.py`, `services/backlink_evidence.py`, `connectors/backlink_http.py`.
- `core/backlink_schema.py`, `core/backlink_storage.py`, `core/backlink_urls.py`, `core/schedule_time.py`, `core/scheduler.py`.
- `ui/backlink_intelligence.py`, `ui/backlink_discovery.py`, `pages/14_Backlink_Discovery.py`, `tests/test_75_backlink_intelligence_monitoring.py`.

[Báo cáo kiểm thử](PHASE_03_TEST_REPORT.md) · [Đề xuất pilot LIVE](PHASE_03_LIVE_PILOT_PROPOSAL.md)
