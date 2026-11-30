# Stage A — Báo cáo lần khám phá Internet LIVE đầu tiên

**FAIL.** Lúc **11:39 ngày 30/11/2026 (UTC+7)**, ứng dụng gửi truy vấn đầu tiên tới SearXNG. API trả HTTP 200 nhưng có **0 kết quả**, **0 infobox** và lỗi **CAPTCHA từ DuckDuckGo**. Runner dừng ở `DISCOVERY_UPSTREAM_UNAVAILABLE`. Bốn truy vấn còn lại chưa gửi.

## Phạm vi và chốt

Preflight khớp ID `htd-searxng-discovery-01`, hash `a8fb6ec6b9e45915ec2808fac96ae5f809fc1dafec26c87083477107710a8528`, expiry **10:50:20 ngày 01/12/2026 (UTC+7)**, device `1507185439207393758` và inode `187743809466236696`. SQLite có 0 approval, 0 request trước chạy. Docker 29.4.3, container healthy, image chính thức đã pin digest `sha256:ed612bcab7f48e67f0bb70c8aa0b9a8741cc2fa5d3b1ec21ad220441d7187c3f`, endpoint chỉ loopback và hai engine khớp. Ba probe cấu hình trước chạy không có `q`. [Manifest được duyệt](V1_1_DISCOVERY_APPROVAL.md)

Approval được ghi bằng `PilotLedger.approve`. `execute_manifest` gọi connector thực. Audit tiến trình chỉ cho phép đúng đường dẫn GET đã duyệt, theo đúng thứ tự, tới `127.0.0.1:8888`. Các điểm quan sát ghi nhận phản hồi, giữ nguyên xử lý hiện hữu. Hết lượt, approval được thu hồi và không còn visit hoạt động. Nhật ký có `PILOT_APPROVED`, `DISCOVERY_START`, `DISCOVERY_FINISH FAIL`, `PILOT_STOPPED`.

## Theo từng truy vấn

| # | Query | Thực thi | HTTP | Thô / Nhận / Loại | Body | Transport | Cache | Upstream |
|---:|---|---|---:|---:|---:|---:|---|---|
| 1 | camera hành trình ô tô đánh giá trải nghiệm | Gửi một lần | 200 | 0 / 0 / 0 | 239 | 0,8812 s | MISS | DuckDuckGo: CAPTCHA. Wikipedia: không có kết quả hoặc infobox được báo. |
| 2 | camera hành trình ô tô hướng dẫn lắp đặt gara | Chưa gửi | — | — | — | — | — | — |
| 3 | camera hành trình ô tô gara ô tô lắp đặt | Chưa gửi | — | — | — | — | — | — |
| 4 | camera hành trình ô tô "HTD" trải nghiệm | Chưa gửi | — | — | — | — | — | — |
| 5 | camera hành trình ô tô bài đánh giá chuyên trang ô tô | Chưa gửi | — | — | — | — | — | — |

SearXNG trả JSON với `results` rỗng và lỗi DuckDuckGo. Dữ liệu không có dấu hiệu để kết luận Wikipedia đã cung cấp kết quả hoặc bị lỗi. SHA-256 body `f74da1841711771079b0b0013eb28dd3ea2fa2333f6bc77b6d645012c45580a4`. Chốt dừng hoạt động đúng và không lặp request. Chỉ một dispatch nên không có khoảng pacing thực tế để đo.

| Chỉ số | Thực tế |
|---|---:|
| Request đặt chỗ / dispatch / GET xác nhận | 1 / 1 / 1 |
| GET còn lại theo cap trước khi thu hồi | 4 |
| Byte dự trù ban đầu | 1.000.000 |
| Byte wire / decoded / accounted | 239 / 239 / 239 |
| Thời gian chạy application | 1,3102 s |
| Query thành công về discovery / có kết quả dùng được | 0 / 0 |
| Raw rows / URL duy nhất / hostname / miền đăng ký | 0 / 0 / 0 / 0 |
| Kết quả cache / AI / paid API / chi phí API | 0 / 0 / 0 / 0 USD |

Vì mảng kết quả rỗng, bộ chuẩn hóa, gộp URL/miền, chấm điểm và phân loại chưa có đầu vào thực tế. Không có bản ghi backlink được xác minh. [Kết quả cơ hội](STAGE_A_REAL_OPPORTUNITIES.md)

## Dashboard, CSV và persistence

- Chrome mở đúng trang Backlink Discovery ở hai tiến trình Streamlit khác nhau, PID **10252** và **3628**. Cả hai hiển thị đúng pilot, nhãn **LIVE**, trạng thái **FAIL**, approval đã thu hồi và lịch sử batch. AppTest đối chiếu đúng row đã render với SQLite, gồm **1 request**, **239 byte**, **0 raw rows** và mã lỗi đầy đủ.
- Dashboard hiện chỉ có lịch sử cấp batch cho lượt này. Chi tiết CAPTCHA theo engine và status từng query nằm trong evidence riêng; hai phiên không có kết quả, điểm hoặc domain để hiển thị. **LIVE_DISCOVERY_DASHBOARD FAIL** theo tiêu chí đầy đủ.
- Dashboard không xuất hiện nút CSV ứng viên khi danh sách rỗng. Exporter của ứng dụng tạo file chỉ có header, **214 byte**, SHA-256 `23407092e0efeb679993199316122b0f2decaf151d3475d642e09b1a0d14e9bc`. Sau mở lại, output khớp từng byte. **LIVE_DISCOVERY_CSV_EXPORT FAIL** cho tải CSV dữ liệu ứng viên bằng UI.
- SQLite integrity `ok`. Sau restart, lịch sử FAIL, ngân sách và audit giữ nguyên. **LIVE_DISCOVERY_PERSISTENCE PASS** cho bằng chứng đã thu. Persistence ứng viên không có dữ liệu để thử.
- Tệp `preflight.json`, `live-receipt.json`, `query-observations.json`, `dashboard-model-verification.json`, hai ảnh Dashboard và CSV header-only nằm trong `%LOCALAPPDATA%\HTDBacklink\discovery\operator-evidence\htd-searxng-discovery-01`.

[Quyết định V1.1](V1_1_LIVE_DISCOVERY_GO_NO_GO.md) · [Stage B](STAGE_B_VERIFICATION_APPROVAL.md)
