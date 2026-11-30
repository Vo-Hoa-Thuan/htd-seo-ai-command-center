# V1.1 — Thiết lập provider trên Windows

## Workstation đã triển khai

Docker Desktop đang chạy context `desktop-linux`, Docker Engine **29.4.3**, Compose **5.1.4**, WSL2. Container `htd-searxng-local` ở trạng thái **running / healthy**. App đọc endpoint `http://127.0.0.1:8888/search` từ biến người dùng `HTD_SEARXNG_ENDPOINT`. Mở tiến trình Dashboard mới để nhận cấu hình này; cổng approval vẫn áp dụng. [Báo cáo triển khai](SEARXNG_DEPLOYMENT_REPORT.md)

## SearXNG tự host

Lần triển khai dùng `ghcr.io/searxng/searxng:latest` để tải image chính thức, rồi chạy bằng digest cố định. Cấu hình nằm ngoài repo tại `%LOCALAPPDATA%\HTDBacklink\searxng\config\settings.yml`, mount read-only. YAML bật `html,json`, `default_lang: vi`, hai engine DuckDuckGo/Wikipedia, `public_instance: false` và `image_proxy: false`. Wikipedia yêu cầu URL liên hệ công khai; đã đặt `general.contact_url: https://htd.net.vn/`. Khóa cục bộ được sinh riêng và giữ trong file cấu hình. [Image chính thức](https://docs.searxng.org/admin/installation-docker.html) · [Cấu hình liên hệ](https://docs.searxng.org/admin/settings/settings_general.html)

```powershell
# Lệnh triển khai đã chạy. Bảo toàn config riêng nếu dựng lại container.
docker desktop start --timeout 180
docker --context desktop-linux compose version
docker --context desktop-linux pull ghcr.io/searxng/searxng:latest

# Bản cài này luôn chạy digest đã đối chiếu, kể cả tag latest có đổi.
$pinned = 'ghcr.io/searxng/searxng@sha256:ed612bcab7f48e67f0bb70c8aa0b9a8741cc2fa5d3b1ec21ad220441d7187c3f'
docker --context desktop-linux image inspect $pinned --format '{{.Id}}'
```

Các tham số `docker run` thực tế để dựng lại cùng container:

```text
docker --context desktop-linux run -d --name htd-searxng-local --pull=never --restart=no
  --publish 127.0.0.1:8888:8080/tcp --user 977:977 --read-only
  --cap-drop ALL --security-opt no-new-privileges:true --cpus 1.5
  --memory 1g --memory-swap 1g --pids-limit 128 --shm-size 16m
  --log-driver json-file --log-opt max-size=2m --log-opt max-file=2
  --mount type=bind,source=C:\Users\Admin\AppData\Local\HTDBacklink\searxng\config,target=/etc/searxng,readonly
  --tmpfs /var/cache/searxng:rw,nosuid,nodev,noexec,size=64m,uid=977,gid=977,mode=0700
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m,mode=1777
  --env GRANIAN_HOST=0.0.0.0 --env GRANIAN_WORKERS=1 --env FORCE_OWNERSHIP=false
  --env HTTP_PROXY= --env HTTPS_PROXY= --env ALL_PROXY=
  --env http_proxy= --env https_proxy= --env all_proxy=
  --health-cmd /usr/local/searxng/.venv/bin/python -c "import urllib.request as u; assert u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:8080/healthz',timeout=2).read() == b'OK'"
  --health-interval 15s --health-timeout 4s --health-start-period 15s --health-retries 3
  ghcr.io/searxng/searxng@sha256:ed612bcab7f48e67f0bb70c8aa0b9a8741cc2fa5d3b1ec21ad220441d7187c3f
```

### Vận hành container riêng HTD

```powershell
docker --context desktop-linux stop htd-searxng-local
docker --context desktop-linux start htd-searxng-local
docker --context desktop-linux restart htd-searxng-local
docker --context desktop-linux inspect --format '{{.State.Status}} {{.State.Health.Status}}' htd-searxng-local
docker --context desktop-linux stats --no-stream htd-searxng-local
# Gỡ container khi không còn dùng. Giữ config bên ngoài để dùng lại.
docker --context desktop-linux stop htd-searxng-local
docker --context desktop-linux rm htd-searxng-local
```

Probe connector kiểm tra `/healthz`, `/config`, và `/search?format=json` không có `q`. HTTP 400 JSON `No query` xác nhận định dạng được bật trước khi nhánh tìm kiếm chạy. Không tự dò kết quả hoặc retry khi gặp hạn chế upstream. [Search API](https://docs.searxng.org/dev/search_api.html) · [Logic tại revision triển khai](https://github.com/searxng/searxng/blob/254cb81591b13db0814f1dd2f38e20143839681a/searx/webapp.py#L587-L621)

## Nguồn khác

- **Overpass** dùng bbox Việt Nam tối đa **0,25°** mỗi chiều. Scope mẫu TP.HCM là `10.72 106.61 10.87 106.78`, một GET và timeout phía Overpass 15 giây. Nhập các tag `car, car_parts, car_repair, tyres`, dịch vụ điện/audio; tần suất phụ thuộc dữ liệu OSM. Chỉ giữ object ID, tên, website, category và attribution. Bật `HTD_OVERPASS_ENABLED=1` sau phê duyệt riêng. [Fair use](https://dev.overpass-api.de/overpass-doc/en/preface/commons.html) · [Tag dịch vụ](https://wiki.openstreetmap.org/wiki/Key:service:vehicle:electrical) · [ODbL](https://www.openstreetmap.org/copyright)
- **Brave** mặc định tắt. Bật trong đợt có phê duyệt billing riêng với `HTD_BRAVE_BILLING_AUTHORIZED=1`, `HTD_BRAVE_MAX_COST_MICROUSD` và `HTD_BRAVE_SEARCH_API_KEY` qua cấu hình bảo mật. Header token chỉ gửi tới endpoint Brave đã duyệt. Hạn mức tính 0,005 USD/request theo giá công bố và không phụ thuộc credit. Phiên này dùng 0 request, chi phí 0. [API](https://api-dashboard.search.brave.com/app/documentation/web-search/get-started) · [Giá](https://api-dashboard.search.brave.com/documentation/pricing)
- **Common Crawl** CDX tra record URL cho một domain/release, không trả inbound backlink đầy đủ. Đề xuất lọc release đã chọn và domain liên quan ở nguồn dữ liệu. Nhập cặp `source_domain,target_domain` từ phần graph đã trích, tối đa 2.000 dòng/1 MB mỗi file qua adapter hiện hữu. Duyệt riêng trước mọi tải archive, chọn một phần nhỏ trước và đo thời gian/byte. Không tự tải CDX, WARC hoặc đồ thị. [CDX Index](https://index.commoncrawl.org/) · [Web Graph Index](https://index.commoncrawl.org/web-graphs-index.html)

## Nhập backlink thật

- **GSC** chọn property HTD đã xác minh → **Links → External links** → **Latest links**, **More sample links** hoặc mở bảng **Linking pages** sau khi chọn đích → Export CSV. Giữ đích/ngày quan sát trống nếu file không có dữ liệu. [GSC Links](https://support.google.com/webmasters/answer/9049606)
- **Bing** chọn site → **Backlinks → Referring Pages** hoặc **Backlinks to any site** → Download CSV. Chọn đúng site/đối thủ và dùng adapter Import Bing của Dashboard. [Bing Backlinks](https://www.bing.com/webmasters/help/backlinks-c3a334e8)
- Bài OtoSaigon, Tinhte, Otofun, đối tác hoặc báo ô tô cần URL đã đăng do người dùng cung cấp và đích HTD kỳ vọng. Nhập CSV `source_url,target_url,anchor` qua nguồn thủ công để rà soát. Hai stage dùng manifest khác nhau. [Phạm vi phê duyệt](V1_1_DISCOVERY_APPROVAL.md)
