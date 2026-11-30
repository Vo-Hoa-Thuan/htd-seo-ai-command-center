# Tavily LIVE — Manifest đã duyệt

| Trường | Giá trị |
|---|---|
| Trạng thái lúc trình | **READY_FOR_APPROVAL** · `PILOT_APPROVAL_REQUIRED` |
| Pilot ID | `htd-tavily-discovery-01` |
| Approval hash | `1a6a40d853776e63cd6a12eedcc4e40a94ad761d27c903d9bdf977ef10569bf3` |
| Hết hạn | **30/11/2026 23:59:59 UTC+7** · epoch `1796057999` |
| Stage / mode / version | `SEARCH_DISCOVERY` / `LIVE` / `1` |
| Endpoint | `POST https://api.tavily.com/search` · JSON, không query params |
| Chiến dịch | [Camera hành trình ô tô](https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/) |
| SQLite | `C:\Users\Admin\AppData\Local\HTDBacklink\discovery-tavily\data\backlink_local\backlinks.sqlite3` |
| NTFS identity | device `1507185439207393758` · inode `16607023626616268` |
| Định danh khóa | SHA-256 `769edafb646cb571991526ca41db50f50bd2574ad6712ebcfabde5e5b14bd654` |
| Ledger lúc trình | `integrity_check=ok` · 0 phê duyệt, 0 request, 0 visit |

Khóa Tavily từ cấu hình local đã qua kiểm tra định dạng và gắn định danh vào manifest. Khi lập manifest, việc kiểm tra chỉ diễn ra local. Người vận hành xác nhận Researcher Free, 1.000 credit/tháng, 0 đã dùng, 1.000 còn lại, PAYG và auto upgrade tắt, không có hóa đơn sắp tới và không cho phép phát sinh phí.

## Payload được yêu cầu duyệt

`query` lấy nguyên văn từng dòng bên dưới. Các trường còn lại giống nhau trong cả năm payload:

```json
{"auto_parameters":false,"include_answer":false,"include_images":false,"include_raw_content":false,"include_usage":true,"language":"vi","max_results":20,"search_depth":"basic","topic":"general"}
```

| # | Query | SHA-256 payload |
|---:|---|---|
| 1 | camera hành trình ô tô đánh giá trải nghiệm | `8222036f16ec25cde6d966a703b115eca75768b0e97d47769b1cf97e440e5a54` |
| 2 | camera hành trình ô tô hướng dẫn lắp đặt gara | `76840b89f66ff5240c6c9b29378a1d7edb3c9e2d5696980a9e88fbd1790d0593` |
| 3 | camera hành trình ô tô gara ô tô lắp đặt | `1d43cba39b029d08c4a84d7e9ac8a06b42d324cc0067f9384646c90b2f3024d7` |
| 4 | camera hành trình ô tô "HTD" trải nghiệm | `e42f2ea42038bbbca8b4db162cb0b27b8cd723a3abb8bd0bdaca63aadf54f3b6` |
| 5 | camera hành trình ô tô bài đánh giá chuyên trang ô tô | `dbbac16605f596794fc3f044f2a91b05e9152f0ad4c71f81773b77054bb755cd` |

| Giới hạn | Giá trị |
|---|---|
| Trình tự | 1 luồng · 5 query · 1 trang/query · tối đa 5 POST và 5 basic credit |
| Kết quả | Tối đa 20/query, 100 kết quả thô được chấp nhận, 100 URL và 100 miền · điểm sàn 0 |
| Kích thước | 1.000.000 byte/phản hồi · 5.000.000 byte toàn pilot |
| Thời gian | 300 s/pilot · 25 s/request · 3 s DNS · cách dispatch ít nhất 3 s · cache 900 s |
| Ngân sách | 0 USD · chỉ quota miễn phí · 0 redirect · 0 retry · không fallback |
| Phạm vi | Tavily Search cho đúng năm payload. Crawl ứng viên, xác minh backlink, xuất bản, outreach và ghi production chưa được cấp quyền. |

JSON local ở `C:\Users\Admin\AppData\Local\HTDBacklink\discovery-tavily\htd-tavily-discovery-01.json`. SHA-256 tệp JSON `f67a29fa00b39fba9f4c89a27aec1fd8124f504ce9837b016ab6d3d9cae5e8c2`. Bản nháp có định danh `PENDING` được giữ riêng. Chỉ bắt đầu sau khi nhận phê duyệt tường minh cho đúng pilot ID và approval hash ở trên.

Phê duyệt chính xác ID và hash được ghi ngày 30/11/2026 lúc 14:40:54 UTC+7. Lượt chạy kết thúc FAIL vì lỗi kết nối ở query 2. Query 1 đã trả 20 kết quả. [Nghiệm thu và số liệu](TAVILY_LIVE_DISCOVERY_REPORT.md)
