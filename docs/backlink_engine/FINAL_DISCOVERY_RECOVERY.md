# Backlink Engine Pro — Final Discovery Recovery

## Triển khai

| Hạng mục | Thay đổi và vị trí |
|---|---|
| Phạm vi | `core/backlink_discovery_scope.py`, `scripts/backlink_discovery_pilot.py` gắn đúng POST payload, endpoint, định danh khóa, expiry và SQLite vào Approval Gate. Lỗi cấu hình dừng trước phê duyệt hoặc gửi. |
| Transport | `connectors/backlink_live_provider.py` dành riêng POST/JSON cho Tavily. Xác thực HTTPS/TLS, phân giải và khóa IP công khai, từ chối redirect, timeout và giới hạn byte. Kiểm tra đặt chỗ quota một lần trước kết nối và trước dispatch. Crawler website giữ cùng cơ chế GET. |
| Kế toán và khả năng phục hồi | `services/backlink_live_discovery.py` lưu request, credit, pacing, cooldown và lỗi provider. Phân biệt credit dự trù với credit provider báo. Quota UTC áp dụng qua nhiều pilot và restart. Lỗi 429, CAPTCHA, quota và upstream có trạng thái riêng. Chuyển provider cần manifest được duyệt riêng. |
| Kết quả và UI | `services/backlink_live_discovery.py`, `ui/backlink_live_discovery.py` chuẩn hóa, gộp URL, tách domain theo Public Suffix List khi libpsl có sẵn và dùng điểm HTD nội bộ. Khi thiếu PSL, CSV ghi hostname và để trống registrable domain. Dashboard hiển thị từng query, cache, lượng dữ liệu, credit và sáu CSV kể cả khi rỗng. |
| Vận hành thủ công | `services/backlink_multi_source.py`, `services/backlink_editorial.py` và Dashboard hiện tại hỗ trợ nhập GSC/Bing/URL, worklist và chứng từ người kiểm duyệt. Draft và outreach dùng luồng local đã có. |

## Kiểm chứng local

- Hồi quy cuối **1.429/1.429** trên **82 module**, đủ **1.422/1.422** định danh baseline, 258 SHA-256 đầu vào giữ nguyên. `pip check` đạt, không thêm gói Python mới. Targeted **55/55** trên module 71/76/81/82. QA độc lập **201/201** trên module 69/71/72/73/74/76/79/80/81/82, thêm năm phép thử riêng cho quota, phản hồi quá giới hạn và chốt readiness. Tất cả bộ kiểm thử có **0 fail, 0 error, 0 skip**. Hồi quy dùng `scripts/recovery_verify.py` theo từng module và guard offline.
- SHA-256 SQLite lịch sử trước và sau `0211db77020613574ac321caa167e3e37333ab3761c30bd142ef197bb753cd79`. SHA-256 biên nhận lịch sử `6dd7dc08052bf3aef5fb18a7e74827d9c90b9c675075762a3c75ba052e030a33`. `PILOT_APPROVAL_REVOKED` giữ nguyên. Lượt gốc thất bại với 1 GET, HTTP 200, DuckDuckGo CAPTCHA, 0 kết quả/URL/domain, 239 byte, 1,3102 s tổng và 0 USD. [Báo cáo Stage A gốc](STAGE_A_LIVE_DISCOVERY_REPORT.md)
- Chrome mở Dashboard thật ở hai tiến trình Streamlit **10416** và **18112** với mạng ngoài bị chặn. Cả hai hiện pilot LIVE FAIL và khóa nút chạy. Query 1 ghi HTTP 200, CAPTCHA, 239 byte, 0,8812 s transport. Query 2–5 ghi `NOT_ATTEMPTED`. Hai lần tải sáu CSV có cùng SHA-256 theo từng file. Số dòng dữ liệu theo thứ tự tổng quan/query/ứng viên/domain/lỗi/ngân sách là **1/5/0/0/1/1**. Hai CSV rỗng có header hợp lệ.
- Smoke test nhập dữ liệu tổng hợp qua cả GSC, Bing và manual URL, gộp thành 2 cơ hội, xuất 3 dòng evidence và bằng chứng xếp hạng theo ngữ cảnh. Mở lại SQLite kiểm tra đủ bản ghi và một chứng từ đã gộp trùng. QA module 76 xác nhận workflow bản nháp/outreach local và yêu cầu reviewer cho chứng từ.
- Thư mục bằng chứng local `logs/final_discovery_recovery_20261130/` có manifest hồi quy, XML QA và báo cáo smoke thủ công. Targeted ở `logs/final_recovery_targeted.xml`. UI ở `logs/final_recovery_ui_20261130/`. Branch `feature/htd-backlink-engine`, Git index rỗng, `main` ở `9280cbe`, HEAD ở `7cef9e1`. Chi phí API recovery **0 USD**.

## Vận hành thủ công trên workstation

1. Khởi động ứng dụng local ở loopback theo [hướng dẫn HTD](USER_GUIDE_VI.md#1-mở-ứng-dụng-local-lần-đầu). Giữ `HTD_BACKLINK_LOCAL_PERSISTENT=1` để lưu nhập liệu và chứng từ vào SQLite Backlink local. Đặt `HTD_BACKLINK_DISCOVERY_ENABLED=0`, `HTD_BACKLINK_MOCK_REVIEWER=0`, `HTD_BACKLINK_MANUAL_REVIEWER=1`. Cờ cuối cấp quyền ghi chứng từ trên loopback. Giữ crawler, lịch ngoài, paid API và publisher LIVE tắt.
2. Trong **Nguồn dữ liệu và cơ hội Backlink**, chọn Camera hoặc Android Box. Tại **Nguồn và nhập dữ liệu**, tải CSV **Google Search Console Links** hoặc **Bing Webmaster Tools** của tài sản có quyền. Chọn **Nguồn do người dùng cung cấp** cho CSV các URL đã được phép, với cột `source_url,target_url` và `anchor`, `context` (mô tả hoặc tiêu đề đã quan sát) nếu có. Giữ ngày và tên báo cáo để truy xuất. Báo cáo chỉ có miền vẫn ở mức bằng chứng miền.
3. Mở **Cơ hội và bằng chứng**, lọc các nguồn phù hợp, xem độ liên quan và điểm HTD nội bộ, gộp trùng URL rồi tải **CSV bằng chứng đa nguồn** làm worklist. Sắp xếp giảm dần theo `internal_score` để ưu tiên xem. Để trống điểm khi thiếu ngữ cảnh. Ưu tiên chuyên trang ô tô, gara và đối tác có ngữ cảnh phù hợp. Ghi rõ nguồn là `IMPORTED` và giữ trạng thái xác minh của từng dòng.
4. Dùng **Backlink Content Studio → Bản nháp và QA** để nhập nội dung và chọn kênh WordPress, Blogger, OtoSaigon hoặc Tinhte. Dùng **Outreach Manager** lưu đề xuất và theo dõi phản hồi. Nếu cần luồng duyệt và xuất nháp outreach, reviewer local dùng quyền `HTD_BACKLINK_MOCK_REVIEWER=1` theo runbook. Việc gửi và đăng thực hiện thủ công ngoài ứng dụng sau khi được phê duyệt.
5. Khi đã có bài do người vận hành xác nhận, vào **Chứng từ thủ công**, nhập URL bài đã đăng, mã chứng từ, nền tảng và xác nhận đã đối chiếu. Bản ghi gộp trùng, xuất CSV và giữ nhãn `IMPORTED · HUMAN_REVIEWED · UNVERIFIED`. Chỉ chuyển thành verified LIVE trong một lượt xác minh URL được duyệt riêng.


## Chốt còn lại

Sau recovery, pilot Tavily đã được duyệt và thu 20 URL từ query đầu tiên. Lỗi kết nối trước POST của query 2 khiến pilot dừng. Kết quả, CSV và SQLite qua restart đã kiểm tra. Stage B có manifest riêng từ năm URL thực và đang chờ phê duyệt. [Nghiệm thu Tavily LIVE](TAVILY_LIVE_DISCOVERY_REPORT.md) [Thiết lập Tavily](TAVILY_SETUP_VI.md) · [Manifest đã duyệt](TAVILY_LIVE_APPROVAL.md) · [Quyết định phát hành](OPERATIONAL_RELEASE_STATUS.md)
