# V1.1 — Manifest phê duyệt Discovery

## Stage A — htd-searxng-discovery-01

**READY_FOR_APPROVAL · CHƯA PHÊ DUYỆT.** Docker, container và JSON local đã READY. Đã kiểm tra đúng endpoint và hai engine bằng probe không có q. Mở lại SQLite chỉ đọc để xác minh identity, hash, expiry, 0 approval và 0 request. Các tham số Stage A giữ nguyên. [Báo cáo triển khai](SEARXNG_DEPLOYMENT_REPORT.md)

| Trường | Giá trị |
|---|---|
| Pilot ID | `htd-searxng-discovery-01` |
| Approval hash gắn SQLite | `a8fb6ec6b9e45915ec2808fac96ae5f809fc1dafec26c87083477107710a8528` |
| Hết hạn | **10:50:20 ngày 01/12/2026 (UTC+7)**, Unix `1796097020` |
| SQLite | `C:\Users\Admin\AppData\Local\HTDBacklink\discovery\data\backlink_local\backlinks.sqlite3` |
| Định danh file | device `1507185439207393758`, inode `187743809466236696` |
| Provider, method và endpoint | SearXNG, **GET** `http://127.0.0.1:8888/search` |
| Campaign | `https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/` |
| Params cố định | `format=json`, `language=vi`, `pageno=1`, `engines=duckduckgo,wikipedia` |
| Ngân sách | 5 GET, tuần tự, 1.000.000 byte/response, 5.000.000 byte tổng, 300 giây, 25 giây/request, pacing 3 giây, 0 redirect/retry, cache 900 giây |
| Dữ liệu | 20 kết quả chấp nhận/query, tối đa 100 dòng thô, 100 URL và 100 domain, điểm tối thiểu 0 đồng thời loại spam |
| Chi phí | 0 USD, 0 AI, 0 paid API |

Các query dưới đây là giá trị `q` theo thứ tự gửi. Query được encode qua `urlencode`; không có tham số tự bổ sung.

| # | Query chính xác |
|---:|---|
| 1 | camera hành trình ô tô đánh giá trải nghiệm |
| 2 | camera hành trình ô tô hướng dẫn lắp đặt gara |
| 3 | camera hành trình ô tô gara ô tô lắp đặt |
| 4 | camera hành trình ô tô "HTD" trải nghiệm |
| 5 | camera hành trình ô tô bài đánh giá chuyên trang ô tô |

File runtime `C:\Users\Admin\AppData\Local\HTDBacklink\discovery\htd-searxng-discovery-01.json` chứa cấu trúc đầy đủ của 5 GET. Sửa endpoint, thứ tự, query, engine, ngân sách, expiry hoặc DB thì lập manifest mới. Phê duyệt setup Docker/image và phê duyệt Stage A là hai quyết định. Sau khi user duyệt đúng hash và provider sẵn sàng, dùng `approve`, sau đó `run` hoặc nút trong Dashboard cô lập.

```powershell
$env:HTD_BACKLINK_DISCOVERY_ENABLED = '1'
$env:HTD_SEARXNG_ENDPOINT = 'http://127.0.0.1:8888/search'
# Chỉ ghi approval sau khi nhận quyết định chính thức, đúng manifest.
.\.venv\Scripts\python.exe -B -m scripts.backlink_discovery_pilot approve htd-searxng-discovery-01 --reviewer USER_REVIEWER --hash a8fb6ec6b9e45915ec2808fac96ae5f809fc1dafec26c87083477107710a8528
.\.venv\Scripts\python.exe -B -m scripts.backlink_discovery_pilot run htd-searxng-discovery-01
```

`status <ID>` đọc counters sau khi duyệt. `stop <ID> --reviewer … --hash …` gọi emergency stop hiện hữu. Mở UI operator qua lệnh `dashboard` cùng env đã duyệt. Ứng viên chỉ được lưu và xuất, không được tự fetch.

## Stage B — BACKLINK_VERIFICATION_BLOCKED_BY_INPUT

Chưa có URL bài thật hoặc export GSC/Bing được cấp trong đợt này. Kết quả search nếu phát sinh sẽ qua rà soát thủ công. Không có allowlist nguồn, hash phê duyệt Stage B hay lượt xác minh mới.

Khi có dữ liệu, chuẩn bị JSON tối đa 10 cặp `{"source_url":"…","target_url":"…"}` lọc từ nguồn được người dùng xác nhận. Lệnh `prepare-source <tên-batch> <file-cặp>` lập exact HTTPS allowlist và robots theo origin trong SQLite cô lập. ID Stage B gắn hash cặp nguồn/đích; cần approve hash Stage B riêng. Ngân sách 30 attempt kể cả robots/redirect, 1 MB mỗi response, 10 MB tổng, 300 giây, tuần tự. Evidence link chỉ được ghi khi HTML của đúng URL nguồn chứa href khớp đích HTD. [Hướng dẫn setup và nhập](V1_1_PROVIDER_SETUP_VI.md)
