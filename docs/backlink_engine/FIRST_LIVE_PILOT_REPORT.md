# Pilot LIVE đầu tiên — Manifest và kết quả thực thi

**FIRST_LIVE_PILOT: FAIL.** Fetcher nhận HTTP 200 từ `robots.txt`, sau đó dừng ở `PILOT_HOST_PACING` trước khi gửi GET trang Camera. Trang Android Box chưa được gọi.

| Trường | Giá trị |
|---|---|
| Pilot ID | `htd-backlink-readonly-v1-01` |
| Hash được duyệt và ghi vào ledger | `92b8101895459b228d85a5d561e82088f56abb8976562f300562097030aae07b` |
| Tạo lúc | 29/11/2026 21:06:32 UTC+7 |
| Hết hạn | **30/11/2026 21:06:32 UTC+7** · `2026-11-30T14:06:32+00:00` · Unix `1796047592` |
| Workspace NTFS tách biệt | `C:\Users\Admin\AppData\Local\Temp\htd-live-pilot-01-7fnslr86` |
| File SQLite cố định | `C:\Users\Admin\AppData\Local\Temp\htd-live-pilot-01-7fnslr86\data\backlink_local\backlinks.sqlite3` |
| Identity file | Device `1507185439207393758`, inode `159877786771778782`. Hash cũng ràng buộc nonce trong SQLite. |

## Phạm vi chính xác

| URL | Vai trò và thứ tự dự kiến |
|---|---|
| `https://htd.net.vn/robots.txt` | Hạ tầng cho origin duy nhất. Fetcher kiểm tra trước khi đọc trang. Tính vào ngân sách request. Redirect của robots bị chặn. |
| `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/` | Trang đích số 1, Camera hành trình ô tô (P1). |
| `https://htd.net.vn/danh-muc-san-pham/android-box-o-to/` | Trang đích số 2, Android Box ô tô (P2). |

Phê duyệt chỉ bao gồm HTTPS GET tuần tự. Tối đa **2 trang đích và 20 HTTP request**, gồm robots, retry, redirect và lượt lỗi. Tối đa 2 redirect cho mỗi lượt xử lý URL, chỉ tới URL đích đã liệt kê. Tối thiểu 3 giây giữa các lần gửi cùng host. DNS **3 giây**, deadline mỗi lượt xử lý URL **25 giây**, toàn pilot **300 giây** kể từ lần bắt đầu xử lý đầu tiên. Thời hạn duyệt 24 giờ tách biệt với thời lượng chạy.

Giới hạn body **2.000.000 byte mỗi phản hồi** và **10.000.000 byte toàn pilot**. Số byte hạch toán là mức lớn hơn giữa payload truyền và payload giải nén. Header, TLS và phần đệm socket nằm ngoài phép đo. Lượt lỗi giữ khoản dự trù. Không AI API, paid API, publishing, outreach hoặc ghi production.

### Dữ liệu kế hoạch của ứng dụng

```json
{
  "version": 1,
  "id": "htd-backlink-readonly-v1-01",
  "urls": [
    "https://htd.net.vn/danh-muc-san-pham/android-box-o-to/",
    "https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/"
  ],
  "expires": 1796047592,
  "mode": "LIVE",
  "limits": {
    "requests": 20,
    "concurrency": 1,
    "response_bytes": 2000000,
    "total_bytes": 10000000,
    "duration": 300
  },
  "robots": [
    "https://htd.net.vn/robots.txt"
  ],
  "dns_seconds": 3,
  "request_seconds": 25,
  "host_interval": 3,
  "redirects": 2
}
```

Trước khi chạy, hash gắn file, phạm vi, hạn mức, hạn duyệt và identity đều khớp. Hash riêng của kế hoạch là `235d6ef87f92cf9885e5018214090b0e07374b9d822cd459c66a30f71ac617ef`. Phê duyệt của người dùng được ghi trong ledger. Fetcher chạy qua `SafeHTTPFetcher.for_pilot(ledger, plan)`.

## Quan sát thực tế ngày 29/11/2026

| URL | Kết quả |
|---|---|
| `/robots.txt` | **HTTP 200**, **114 byte body được đo**, không có redirect được theo. Kết nối HTTPS đến IP đã ghim `103.28.36.200`. Fetcher tiếp tục qua bước kiểm tra robots cho Camera. Attempt `51b43a17eea548a4abf2c96d36c37646`. |
| Camera hành trình | Resolving và kết nối tới cùng IP đã ghim. Guard `PILOT_HOST_PACING` chặn trước khi gửi GET. Không có HTTP status, response body hay redirect của trang. Attempt `55417023e03d4252a3d623edd94eddd5`. |
| Android Box | Chưa được gọi sau lệnh dừng. |

| Chỉ số | Kết quả |
|---|---|
| DNS / TCP / HTTP GET đã gửi | **2 / 2 / 1**. Mọi sự kiện mạng quan sát đều thuộc origin đã duyệt. |
| Ledger | **2/20** attempt đã hạch toán. Một hoàn tất, một bị chặn và giữ dự trù. |
| Byte | **114 byte** body thực đo. Hạch toán **2.000.114/10.000.000 byte**, gồm dự trù 2.000.000 byte của attempt Camera. |
| Elapsed | **3,5431 giây** cho lượt chạy, trong giới hạn 300 giây. |
| Bằng chứng HTML | **0 trang đích thành công**. Canonical, meta robots, title, H1, link và rel của hai trang chưa quan sát được. |
| Dừng và chi phí | `PILOT_EMERGENCY_STOP`, **0** visit đang hoạt động, **0 USD** AI/paid API. |

## Đối chiếu sau khi mở lại SQLite

Tiến trình đọc lại offline kiểm tra đúng file, hash và reviewer. `integrity_check=ok`, không có lỗi foreign key. Hai attempt, số byte, một GET đã gửi và trạng thái dừng giữ nguyên. `audit_logs` ID **1–3** lần lượt lưu phê duyệt/bắt đầu, thất bại Camera và kết thúc. Việc mở lại không phát sinh DNS hoặc HTTP. Ledger lưu trạng thái và byte đo của robots. Body robots thô không được fetcher trả về cho tiến trình báo cáo.

Pacing cục bộ đặt lịch trước DNS/TLS. Ledger kiểm tra 3 giây theo thời điểm **gửi GET** trước đó. Hai mốc lệch khiến lần gửi Camera đến chốt quá sớm. Chốt đã ngăn GET và pilot dừng theo yêu cầu. Chạy lại cần sửa pacing để bám mốc dispatch bền vững, giữ chốt tối thiểu 3 giây, rồi xin duyệt manifest/hash mới. Pilot ID này đã dừng.

[Quyết định vận hành và Pilot 02](LIVE_OPERATIONAL_ACCEPTANCE.md)
