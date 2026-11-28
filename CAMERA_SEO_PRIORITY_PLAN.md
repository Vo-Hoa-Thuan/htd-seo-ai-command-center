# Plan ưu tiên: camera hành trình ô tô — 09/11/2026

**Mục tiêu kinh doanh:** cải thiện thứ hạng tự nhiên hướng tới top 3 và tăng khả năng HTD được Google AI Overview trích dẫn. Đây là mục tiêu cần theo dõi, không phải kết quả được cam kết hoặc đã đạt.

**Một trang đích chính cho ba biến thể từ khóa:**

- camera hành trình
- camera hành trình ô tô
- camera hành trình cho ô tô

Trang chính: https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/

## Bằng chứng ban đầu

Đo lúc 22:52 ngày 09/11/2026 (UTC+7); SERP dùng Google Việt Nam, `gl=vn`, `hl=vi`, chưa khóa một tỉnh/thành cụ thể.

| Hạng mục | Kết quả thực tế | Ý nghĩa |
| --- | --- | --- |
| HTTP/robots/canonical | Trang đọc được, HTTP 200, qua kiểm tra indexability kỹ thuật | Có cơ sở tiếp tục tối ưu trang hiện hữu |
| Google URL Inspection | Google báo đã lập chỉ mục | Không coi việc gửi index lại là giải pháp xếp hạng |
| Nội dung trang | Khoảng 2.485 từ theo cách đếm khoảng trắng của auditor | Cảnh báo 24 từ cũ là lỗi chọn thẻ sản phẩm, đã sửa; số từ không phải mục tiêu xếp hạng |
| SERP ba từ khóa | API trả 7 / 8 / 7 hàng organic, không có HTD trong các hàng trả về | Chưa chứng minh được mục tiêu top 3 ở mẫu này; không suy ra thứ hạng ngoài mẫu |
| AI Overview ba từ khóa | Có danh sách nguồn tham chiếu; chưa thấy HTD | Có baseline riêng cho citation, không dùng thứ tự nguồn làm thứ hạng AI |
| AI Mode | Chưa đo | Không đồng nhất với AI Overview |
| Liên kết bài hỗ trợ | 15/16 bài camera trong bản HTML WordPress đã lưu có href tới trang chính | Cần kiểm tra vị trí/ngữ cảnh liên kết, không kết luận toàn bộ cụm thiếu liên kết |

Bằng chứng riêng tại máy: `logs/camera_campaign_live_audit.json`, `logs/camera_campaign_strategy_evidence.json`. Số liệu GSC chi tiết giữ ở SQLite/log riêng, không đưa vào ZIP source.

Một số nguồn hiện được AI Overview tham chiếu là [ChungAuto](https://chungauto.vn/camera-hanh-trinh-c23.html), [AKauto](https://akauto.com.vn/camera-hanh-trinh) và [Navicom](https://navicom.vn/camera-hanh-trinh). Cần đối chiếu nội dung và bằng chứng từng nguồn; danh sách trích dẫn không chứng minh yếu tố nào gây ra thứ hạng của họ.

## Đợt triển khai đầu tiên

1. **Giữ đúng trang chính và intent mua/chọn camera.** Rà soát bảng so sánh, câu trả lời đang có, đường dẫn đến sản phẩm và điều kiện lắp đặt. Giữ thông số chưa xác minh ở trạng thái chưa xác minh; chỉ sử dụng đúng model và nguồn MASTER PRODUCT, không bổ sung giá, bảo hành hoặc trải nghiệm thử nghiệm tự tạo.
2. **Củng cố bằng chứng thực tế của HTD.** Tận dụng nhật ký lắp đặt, ảnh/video gốc và hướng dẫn đã có nguồn; trình bày rõ người/đơn vị chịu trách nhiệm, điều kiện áp dụng và thông tin dịch vụ thật. Những bằng chứng chưa có cần được bổ sung từ thực tế, không dùng AI để giả lập.
3. **Rà soát liên kết theo ngữ cảnh.** Bài `/top-4-camera-hanh-trinh-cho-o-to-gia-re-duoi-3-trieu/` chưa có href tới trang chính trong snapshot đang lưu: xác minh lại bản live trước khi chuẩn bị bản sửa. Bài này chưa có ánh xạ Content Master được xác minh nên không tự gán STT hoặc viết trùng. Với bài mới/sửa đủ điều kiện, writer ưu tiên liên kết đến trang chính vừa được kiểm tra và có canonical phù hợp.
4. **Nội dung hỗ trợ có vai trò rõ ràng.** Chỉ lập lịch các đề tài camera đã có bằng chứng và đủ điều kiện. Các bài 2K/4K, 3 mắt, ADAS… phục vụ câu hỏi cụ thể và liên kết phù hợp đến trang chính; chúng giữ URL/intent riêng và không thay thế mục tiêu ba từ khóa chính. Giữ hạn mức ngày và QA 01–14.
5. **Chuẩn bị thay đổi để duyệt.** Bài blog đủ QA có thể gửi draft/autosave theo quyền DRAFT_ONLY hiện tại. Danh mục WooCommerce chưa có cơ chế draft trong transport: bản sửa trang chính chỉ là đề xuất tại máy, cần duyệt và áp dụng riêng; chưa có thay đổi public nào từ đợt này.

## Theo dõi và quyết định tiếp

- So sánh cùng từ khóa, trang đích, ngôn ngữ và thị trường; ghi thời điểm và số hàng nguồn trả về. GSC là số liệu tổng hợp theo kỳ, không phải thứ hạng tức thời của SERP.
- Ghi riêng: vị trí/URL tự nhiên quan sát được; click/impression của đúng trang chính; HTD có được AI Overview trích dẫn hay không; URL HTD nào được trích dẫn.
- Chỉ xác nhận đạt khi có bằng chứng mới. Nếu API lỗi/thiếu references/cần request AI riêng thì giữ NOT_VERIFIED; không tự đổi thành PASS.
- Đợt 0–7 ngày là thời gian xử lý công việc đầu tiên, không phải hạn cam kết lên top. Đánh giá lại theo dữ liệu mới và theo từng thay đổi đã áp dụng; không chạy AI viết lại liên tục khi dữ liệu không đổi.

Google xác nhận nền tảng SEO vẫn áp dụng cho AI Overview/AI Mode và không bảo đảm trang được chọn: [Google Search Central](https://developers.google.com/search/docs/appearance/ai-features). Dữ liệu references có thể đi kèm SERP hoặc cần request riêng: [SerpApi AI Overview](https://serpapi.com/ai-overview). Phần mềm hiện chỉ đo references đi kèm SERP, không theo URL/token request riêng và không tự bật dịch vụ trả phí.

## Cách chạy trong giao diện

Đã có Plan cụ thể do trợ lý chuẩn bị từ bằng chứng và phương án, chưa được bạn duyệt. Mở **SEO Agent → Mở Plan ưu tiên đã chuẩn bị → xem phạm vi → Duyệt Plan & bắt đầu chạy**. Ba bước: đánh giá trang chính; lập lịch sớm theo hạn mức cho STT 66/69; viết/tối ưu chính hai bài và QA. Không tạo kết quả inference/approval giả cho Plan này.

Nếu muốn phân tích lại khi dữ liệu/mục tiêu thay đổi: **Phân tích mục tiêu ưu tiên → Chọn phương án → Lập Plan → xem phạm vi → Duyệt Plan & bắt đầu chạy**.

Plan sẽ có bước đánh giá đúng trang chính trước các bước nội dung. START ALL/scheduler trong chế độ ưu tiên cũng giới hạn planner và task đến hạn vào đề tài camera liên quan. Những draft ngoài ưu tiên không được Agent tự gửi theo policy hiện tại; dữ liệu và đường duyệt thủ công được giữ.
