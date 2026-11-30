# V1.1 — Kiểm thử LIVE Discovery

| Cổng | Kết quả |
|---|---|
| Full regression offline | **1.422/1.422 PASS**, 82 module, 343,12 giây, 0 FAIL/ERROR/SKIP/XFAIL. |
| Targeted offline | **29/29 PASS** trên module 71/81/82, gồm 12 ca mới, 26,76 giây. |
| QA15 độc lập | **PASS local/MOCK**, **167/167** trên 8 module, 97,10 giây, 0 FAIL/ERROR/SKIP/XFAIL. |
| Bảo toàn V1.1 | Đủ **1.410/1.410** testcase, cả 81 module test cũ không đổi byte. |
| Dependency | `pip check` đạt, không cài thêm thư viện. |
| Stage A thực tế | Bind hash và identity qua SQLite chỉ đọc, **0 approval, 0 request**, integrity OK. |
| Stage B thực tế | Chưa có cặp URL thật được phê duyệt; **BLOCKED_BY_INPUT**. |

## Bằng chứng và giới hạn

- Cấu hình, exact query/engine/page, báo lỗi trước egress khi chưa approve hoặc hết hạn, burst/cooldown, 302/429, JSON sai, timeout, body/raw cap và CSV injection kiểm tra offline. Transport SearXNG loopback và Overpass/Brave pin IP/TLS đã thử với mock. Token mẫu chỉ có trong header Brave; budget thiếu bị chặn trước transport.
- QA kiểm tra hardlink manifest, sai định danh SQLite, nguồn sau redirect và credential trong URL/anchor. Stage B yêu cầu URL nguồn cuối khớp cặp duyệt. GSC/Bing, pilot cũ và hành vi Dashboard phiên trống giữ nguyên. AppTest xác nhận nút disabled khi thiếu cấu hình và dữ liệu fixture không có nhãn LIVE.
- Thử nghiệm **MOCK** trên SQLite local với **10.000 URL**, **100 domain**, **20.000 occurrence**. Hai lượt insert/gộp ghi **226,26 ms**, mở lại store và đọc 50 dòng trang cuối **34,20 ms**. Phép đo gồm mở kết nối và giao dịch. Đây là pipeline tổng hợp, tốc độ provider chưa được đo.
- SHA-256 của cả hai ledger V1.0 khớp baseline. SQLite production giữ nguyên kích thước và mtime, không có WAL/SHM/journal.
- Manifest hồi quy giữ **257 hash input** trước/sau và toàn bộ JUnit. So khớp testcase gzip module 69 chuẩn hóa đúng phần MTIME header từng được xác minh; payload và assertion gốc giữ nguyên. QA độc lập đối chiếu tập **278** input code/config với hash tổng `eff5e8724612f8b5f4076e4cc23ae084911e03f0b22f76758c869d816c7f33ad`.

```powershell
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 210 -- -q -rA --tb=short -p no:cacheprovider --junitxml=logs/live_discovery_targeted_final.xml tests/test_71_backlink_persistence.py tests/test_81_backlink_multi_source.py tests/test_82_backlink_live_discovery.py
.\.venv\Scripts\python.exe -B -m pip check
```

Full regression qua cùng harness `recovery_verify.py`, 6 worker cô lập, 240 giây tối đa mỗi module. JUnit và manifest nằm trong `logs/live_discovery_regression_20261130/`. QA độc lập `logs/live_discovery_qa15_independent.xml`.

[Quyết định](V1_1_LIVE_DISCOVERY_GO_NO_GO.md)

## Kiểm thử recovery ngày 30/11/2026

Hồi quy cuối 1.429/1.429, targeted 55/55 và QA độc lập 201/201. Bộ hồi quy giữ đủ 1.422 ca trên báo cáo baseline ở trên. Dashboard đọc lại ledger SearXNG bị thu hồi, giữ nguyên trạng thái FAIL và tải được sáu CSV trên hai phiên Chrome. [Bằng chứng recovery](FINAL_DISCOVERY_RECOVERY.md#kiểm-chứng-local)
