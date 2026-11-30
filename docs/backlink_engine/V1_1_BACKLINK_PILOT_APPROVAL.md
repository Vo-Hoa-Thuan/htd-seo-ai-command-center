# V1.1 — Phê duyệt pilot xác minh backlink nguồn

**BLOCKED_BY_INPUT.** Chưa có URL bài OtoSaigon, Tinhte, đối tác đã xác nhận hoặc bản GSC/Bing Links thật được cấp cho đợt này. Chưa tạo approval hash gắn SQLite, chưa phê duyệt, không thực hiện HTTP ngoài phạm vi V1.0 đã nghiệm thu.

## Nhập thông tin trước khi lập manifest

1. Trong GSC chọn property HTD đã xác minh. Mở **Links → External links**. Xuất Latest links / More sample links, hoặc chọn trang đích rồi mở bảng Linking pages và tải CSV. Lưu ngày báo cáo nếu có. Với mẫu chỉ có URL nguồn, giữ đích chưa biết; chỉ bổ sung đích sau khi người dùng đối chiếu với bộ lọc hoặc báo cáo gốc. [GSC Links](https://support.google.com/webmasters/answer/9049606)
2. Trong Bing Webmaster Tools mở **Backlinks → Referring Pages** hoặc **Backlinks to any site**. Tải bảng page/domain hoặc bảng so sánh. Chọn đúng site mốc. Giữ các URL đích xuất hiện trong file; phần thiếu để trống. [Bing Backlinks](https://www.bing.com/webmasters/help/backlinks-c3a334e8)
3. Với bài OtoSaigon, Tinhte hoặc đối tác, chuẩn bị CSV UTF-8 gồm `source_url,target_url,anchor`. Cần URL HTTPS thật đã xuất bản và URL HTD kỳ vọng. Nếu export lớn, chia thành CSV liên tiếp giữ header, dưới 2.000 dòng dữ liệu và 1 MB mỗi file. Không để cookie, token, thông tin khách hàng hoặc URL ký trong file.
4. Trong **Backlink Discovery → Nguồn và nhập dữ liệu**, chọn chiến dịch, provider và file. Xem số dòng loại và provenance trong **Cơ hội và bằng chứng**. URL từ import, search hoặc đồ thị chỉ là ứng viên. Campaign được chọn phục vụ phân nhóm, không xác nhận đích chưa biết.
5. Chọn tối đa 10 URL nguồn thu thập được trong **Xem trước batch xác minh nguồn**. Đối chiếu từng cặp nguồn/đích và hash rà soát với danh sách chính xác. Payload truy vấn tìm kiếm phải nằm trong hồ sơ kiểm soát riêng; kết quả tìm kiếm không tự nhập allowlist.

## Ràng buộc và nghiệm thu

- Mỗi batch xác minh dùng `PilotPlan` và store SQLite cô lập mới qua runbook hiện hữu. Thông tin trình duyệt phải gồm pilot ID, approval hash ràng buộc plan + định danh file + nonce, expiry, đường dẫn SQLite, review hash của cặp nguồn/đích, URL chính xác, và robots.txt cho từng origin. Bản xem trước chỉ chứa plan và review hash. Người dùng phải phê duyệt đúng manifest hoàn chỉnh trước khi kích hoạt.
- Dự kiến tối đa 10 cặp, tuần tự, 30 attempt kể cả robots/redirect, 2.000.000 byte/response, 10.000.000 byte toàn batch và 300 giây. Pacing 3 giây, DNS 3 giây, URL 25 giây. GET HTTPS, không theo link trích xuất, đích HTD là giá trị đối chiếu anchor. Redirect chỉ nằm trong exact allowlist hiện hữu; không tự bổ sung.
- Một backlink chỉ đủ điều kiện VERIFIED_BACKLINK khi GET LIVE có audit và provenance, trang nguồn hợp lệ có liên kết HTML khớp đúng URL HTD cần xác minh, và evidence ghi ngày, source/final URL, anchor và rel. Khi nguồn trả lỗi, HTML không dùng được hoặc không tìm thấy link, lưu lý do phù hợp. LOST_BACKLINK cần bằng chứng đã từng thấy link và quan sát mới đủ căn cứ. Lượt Pilot 02 chỉ thu trang đích HTD.
- Discovery provider LIVE cần phê duyệt riêng theo origin, quy cách endpoint, query/locale/page, credential chỉ định server-side, quota request/bytes, cost, redirect và expiry. Luồng source verification dùng allowlist HTTPS nêu trên và độc lập với mức phí provider. [Runbook](LIVE_PILOT_RUNBOOK.md) · [Provider matrix](V1_1_PROVIDER_MATRIX.md)
