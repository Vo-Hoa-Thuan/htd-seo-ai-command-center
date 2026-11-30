# HTD Backlink Engine Pro V1.1 — Phát hành vận hành

**CONDITIONAL_GO · workstation local.** Có thể bàn giao Backlink Discovery, nhập và xếp hạng thủ công, Content Studio, xuất draft, kiểm tra lịch local và đọc bằng chứng LIVE đã có. Luồng xác minh nguồn, chạy LIVE bổ sung và phát hành GitHub chờ quyết định riêng.

## Hạng mục đã giao

- Dashboard hiện hữu có chọn nhanh Camera hành trình và Android Box, từ khóa và nguồn, worklist URL gộp theo từng sổ provider, chọn nguồn lập phạm vi xác minh, Studio, phê duyệt, xuất bản nháp và Monitoring. Quy trình chạy chiến dịch một nút tiếp tục dùng job/checkpoint local và dừng ở gate phê duyệt. Tavily sử dụng manifest riêng chính xác.
- Pilot Tavily đã kết thúc giữ nguyên `FAIL`. Dashboard phân biệt truy vấn thành công, truy vấn lỗi trước POST và truy vấn chưa thử. Native POST đòi hỏi batch đang `RUNNING` cùng khoản dự trù credit đã ràng buộc. Thành công từng query được lưu trước query kế tiếp.
- Stage B lưu cả trang khớp backlink, cơ hội phù hợp, trang thiếu bằng chứng và lỗi bị chặn. Quan sát dùng fetcher/ledger đã có. Monitoring đọc lịch sử LIVE từ sổ xác minh và hiển thị bước ngoài tiếp theo chờ quyền. Scheduler tiếp tục chạy local/MOCK. [Đề xuất Stage B](STAGE_B_VERIFICATION_APPROVAL.md)
- Ollama loopback có `qwen3:4b-instruct` và `qwen3:4b`. Studio có các trần độ dài 320/650/1.000 token. Preset kỹ thuật, hướng dẫn lắp, bài đánh giá, bài Blogger/diễn đàn và đề xuất hợp tác dùng mẫu local hoặc nội dung có grounding. Bản nháp qua QA và human review.
- Blogger LIVE ở trạng thái `BLOCKED_BY_CONFIGURATION`. Chưa có OAuth Blogger và blog test đã được cấp quyền riêng. Scope Google chính thức cho tạo draft là `https://www.googleapis.com/auth/blogger`, dùng `posts.insert` với `isDraft=true`. Tiếp tục dùng review và kênh xuất thủ công cho Blogger, OtoSaigon, Tinhte và đối tác. [Google Blogger API](https://developers.google.com/blogger/docs/3.0/reference/posts/insert)

## Truy vấn Tavily còn lại — Manifest mới chờ phê duyệt

| Trường | Giá trị |
|---|---|
| Pilot | `htd-tavily-discovery-02` |
| Approval hash | `afe44a8301df70e80bd5c3a551f4c14fc008bc8559669ae9fca9589e58de0898` |
| Hết hạn | **01/12/2026 12:00:00 UTC+7** |
| Endpoint và mục tiêu | `POST https://api.tavily.com/search` · [Danh mục Camera HTD](https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/) |
| SQLite | `C:\Users\Admin\AppData\Local\HTDBacklink\discovery-tavily\data\backlink_local\backlinks.sqlite3` |
| NTFS identity | device `1507185439207393758`, inode `16607023626616268` |
| Phạm vi | 3 POST tuần tự, 3 credit basic, 20/query, tối đa 60 raw, 60 URL và 60 miền |
| Thời gian và byte | DNS 3 s, deadline 25 s/request, pacing tối thiểu 3 s, 1 MB/response, tổng 3 MB, phiên tối đa 300 s |
| Chi phí và guard | 0 USD, PAYG và auto upgrade tắt. Cache 900 s. 0 retry hoặc redirect. Không fallback hay crawl kết quả. |

Giữ nguyên cấu hình Basic `general`, tiếng Việt, `include_usage=true`, tắt answer, ảnh, raw content và auto-parameters.

| Query chưa từng gửi | SHA-256 của payload |
|---|---|
| camera hành trình ô tô gara ô tô lắp đặt | `1d43cba39b029d08c4a84d7e9ac8a06b42d324cc0067f9384646c90b2f3024d7` |
| camera hành trình ô tô "HTD" trải nghiệm | `e42f2ea42038bbbca8b4db162cb0b27b8cd723a3abb8bd0bdaca63aadf54f3b6` |
| camera hành trình ô tô bài đánh giá chuyên trang ô tô | `dbbac16605f596794fc3f044f2a91b05e9152f0ad4c71f81773b77054bb755cd` |

Manifest JSON ở `C:\Users\Admin\AppData\Local\HTDBacklink\discovery-tavily\htd-tavily-discovery-02.json`. Hash ràng buộc định danh khóa đã kiểm tra local. Phê duyệt và request cho phạm vi này đều bằng 0. SHA-256 JSON `45fb608b53785ebe62dde4281303a09a17591d2c6e09507c34fd844881307f4d`. Query 2 của pilot cũ giữ trạng thái lỗi và không có trong lần đề xuất này.

## Ngưỡng free-first và vận hành

| Ngân sách | Đang cưỡng chế | Đề xuất chờ duyệt và đối chiếu Billing |
|---|---:|---:|
| Tavily Basic | 5/ngày UTC | 20/ngày UTC |
| Kết quả mỗi query | 20 | 20 |
| Kết quả thô mỗi ngày | Tối đa 100 theo cap 5 query | Tối đa 400 |
| Credit mỗi tháng theo ứng dụng | 100 | 600 |
| Free plan theo xác nhận operator | 1.000/tháng | Duy trì 1.000/tháng |
| Paid API | 0 USD | 0 USD |

Ưu tiên cache, gộp URL nhiều lượt và xử lý bằng chứng theo chiến dịch. Khi CAPTCHA xuất hiện, breaker provider chặn lượt mới trong thời gian cooldown. Chuyển provider cần duyệt riêng. Trước lần gọi LIVE tiếp theo, xác nhận quota còn đủ, PAYG và auto upgrade đều tắt.

[Hướng dẫn vận hành và dừng khẩn cấp](USER_OPERATION_GUIDE_VI.md) · [QA](FINAL_ACCEPTANCE_REPORT.md) · [File Git đề xuất](RELEASE_MANIFEST.md) · [Báo cáo điều hành](MANAGEMENT_REPORT_20261130.md)
