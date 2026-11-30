# Triển khai SearXNG và kiểm tra cổng Stage A

Ngày **30/11/2026 (UTC+7)**. Docker Desktop, Compose, image chính thức và container riêng đã được triển khai trên workstation. Dừng tại approval gate Stage A.

## Hạ tầng thực tế

| Mục | Kết quả |
|---|---|
| Docker | Engine **29.4.3**, Compose **5.1.4**, Linux/amd64, context `desktop-linux` |
| Image | Pull `ghcr.io/searxng/searxng:latest`, phiên bản **2026.11.29-254cb8159**, revision `254cb81591b13db0814f1dd2f38e20143839681a`, kích thước 102.788.172 byte |
| Digest chạy | `ghcr.io/searxng/searxng@sha256:ed612bcab7f48e67f0bb70c8aa0b9a8741cc2fa5d3b1ec21ad220441d7187c3f` |
| Container | `htd-searxng-local`, ID `0ec7f88ae3bc4b6faf5eaa1946265b8a9217788cbeb1b8d151b6a0a9419708a1`, **running / healthy** |
| Cổng | Chỉ publish `127.0.0.1:8888 → 8080/tcp`. JSON Search API ở `http://127.0.0.1:8888/search`. |
| Giới hạn | CPU **1,5**, RAM **1 GiB**, giới hạn swap bằng RAM, **128 PIDs**, SHM 16 MiB. Root FS read-only, cache tmpfs 64 MiB, `/tmp` 32 MiB, log xoay 2 file × 2 MiB. |
| Mẫu `docker stats` | CPU **0,17%**, RAM **81,23 MiB / 1 GiB**, **8 PIDs**. Dashboard sau đó hiển thị **0,19%**, **81,29 MiB / 1 GiB**, **8 PIDs**. |
| Cách ly | UID/GID `977:977`, drop ALL capabilities, no-new-privileges, privileged=false. Chỉ bind thư mục config HTD dưới profile, mount read-only. Docker socket không được mount. |

Cấu hình ban đầu chỉ nạp DuckDuckGo. Nguồn SearXNG tại revision đang chạy cho thấy Wikipedia yêu cầu `general.contact_url`. Đã đặt URL công khai `https://htd.net.vn/` và restart riêng container. Sau restart, `/config` xác nhận chính xác **DuckDuckGo và Wikipedia**, `public_instance=false`. [Cấu hình SearXNG](https://docs.searxng.org/admin/settings/settings_general.html) · [Wikipedia engine](https://github.com/searxng/searxng/blob/254cb81591b13db0814f1dd2f38e20143839681a/searx/engines/wikipedia.py#L124-L142)

## Chứng cứ ứng dụng

- Connector gọi đúng ba probe local `GET /healthz` → HTTP 200, `GET /config` → HTTP 200, `GET /search?format=json` → HTTP 400 JSON `No query`. Chốt audit chỉ cho ba request line này và socket `127.0.0.1:8888`. Không gửi `q` hay chuyển hướng.
- Chrome đã mở đúng Backlink Dashboard, hiển thị **Docker READY**, **Container READY**, **JSON API READY**, endpoint, hai engine và CPU/RAM/PID. Chọn đúng `htd-searxng-discovery-01` hiển thị `PILOT_APPROVAL_REQUIRED` và nút Run bị khóa. Bằng chứng tại `logs/searxng_deployment_20261130/backlink-dashboard.png`, `readiness.json`, `dashboard-verification.json` và `dashboard-probes.json`.
- SQLite Stage A được mở chỉ đọc. Hash/identity khớp manifest, expiry còn hiệu lực và 0 approval, 0 visit, 0 request, 0 audit. Endpoint người dùng đã cấu hình, cờ cho phép LIVE vẫn chờ approval.
- Kiểm thử đích **31/31 PASS** trên module 71/81/82, gồm chặn `q` trong probe, từ chối bind ngoài loopback và hiển thị grant đúng. JUnit `logs/searxng_deployment_targeted.xml`. Hồi quy toàn bộ **1.422/1.422** là baseline trước phần bổ sung giao diện readiness.

## Stage A sau khi được duyệt

Ghi HTTP status và lỗi từng query, số GET hạch toán, byte và elapsed. Giữ số kết quả thô, kết quả lọc và URL/domain còn lại riêng. Kiểm tra gộp URL/domain, provenance, điểm HTD và phân loại cơ hội trên Dashboard. Đối chiếu CSV, mở lại SQLite sau restart và kiểm tra counts/budget/audit. Kết quả rỗng hoặc engine bị giới hạn sẽ được ghi theo quan sát. Stage B chỉ lập allowlist riêng sau khi có nguồn thật.

| Hạng mục | Kết quả |
|---|---|
| DOCKER_ENGINE | **READY** |
| SEARXNG_RUNTIME | **READY** |
| SEARXNG_APPLICATION_CONNECTOR | **READY** |
| STAGE_A_LIVE_DISCOVERY | **READY_FOR_APPROVAL** |
| STAGE_B_BACKLINK_VERIFICATION | **BLOCKED_BY_INPUT** |
| LIVE_PUBLISHING | **NOT_APPROVED** |
| PRODUCTION_WRITE | **NO_GO** |

[Manifest chính xác](V1_1_DISCOVERY_APPROVAL.md) · [Lệnh setup và vận hành](V1_1_PROVIDER_SETUP_VI.md)
