# V1.1 — Kiểm thử và bằng chứng

| Lượt | Kết quả |
|---|---|
| Targeted trên bản chốt | **17/17 PASS** gồm module 71 gốc và 9 ca V1.1 ở module 81. Không đổi assertion module 71. |
| Hồi quy nghiệm thu | **PASS 1.410/1.410 trên 81 module**, 436,42 giây, 0 FAIL/ERROR/SKIP/XFAIL. Đủ 1.401 ca V1.0 và 9 ca mới. |
| QA15 độc lập | **PASS local, 123/123 trên 7 module**, 186,62 giây, 0 FAIL/ERROR/SKIP/XFAIL; 272 hash trước/sau khớp. JUnit `logs/multi_source_independent_acceptance_20261130.xml`. |
| Kiểm tra bổ sung | Đọc SQLite không DDL. Hai writer nhập trùng chỉ tạo một batch. SQLite integrity/FK và CSV chống công thức đạt, mạng bị chặn. `pip check` và kiểm tra cú pháp/import offline đạt. |

## Phạm vi kiểm thử

- Provider thiếu cấu hình, capability không hỗ trợ, CSV sai cấu trúc, lỗi row, hạn mức byte và quota batch. Không có adapter dispatch HTTP. Hồi quy V1.0 có pacing, Retry-After, budget, allowlist, DNS, redirect và TLS trong fixture/mock; không tạo thêm lượt LIVE.
- Dữ liệu thiếu đích/ngày quan sát giữ unknown. Bằng chứng cạnh domain, doanh nghiệp, CSV khai thủ công, snapshot tìm kiếm và backlink có cặp từ GSC/Bing phân biệt. Dedup URL/domain giữ nhiều anchor và provenance. Gap loại nguồn HTD, so sánh mẫu cùng provider.
- Credential URL trong query nhạy cảm, mẫu token đã mã hóa lồng trong tham số thông thường, trong path và trong trường chỉ có domain đều bị loại. HTML snapshot là dữ liệu không thực thi. CSV chống công thức, OSM có ODbL. Cấu hình và field nhập không phù hợp không bị chuyển từ provider trước.
- AppTest chạy trang Backlink Discovery thật với fixture: chọn Bing, nhập CSV, chuyển sang GSC, xác nhận bảng quan sát và điều khiển CSV. Mở lại native SQLite cô lập giữ nguyên bằng chứng. Tính toàn vẹn lịch sử xác minh qua SHA-256 của cả hai ledger và metadata production không đổi.

Một lượt trước khi chốt phát hiện phiên fixture trống có thêm bảng kết quả rỗng. Đã thay bằng thông báo rỗng, giữ nguyên assertion gốc. Kiểm tra lại trên source cuối xác nhận bản sửa.

## Lệnh và chứng cứ

```powershell
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 220 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/v1_1_backlink_targeted.xml tests/test_71_backlink_persistence.py tests/test_81_backlink_multi_source.py
.\.venv\Scripts\python.exe -B scripts/recovery_verify.py --timeout 100 -- --static
.\.venv\Scripts\python.exe -B -m pip check
```

Hồi quy chạy cùng cách cô lập của runner trên mọi `tests/test_*.py`, tối đa 6 tiến trình, mỗi module một workspace tạm và timeout 240 giây. Báo cáo JUnit và đối chiếu testcase key theo từng module lưu dưới `logs/backlink_v1_1_regression_verified_20261130/`. SHA-256 manifest thô `67d54ad942f93abddd2b00329f955dc12fe63203c7d9093eec1499968270a8dc`, 251 hash input kiểm lại khớp. Lượt chạy QA15 độc lập ghi 272 input hash tổng `ca23837ef010b4a6389240be3ebc1ccd69a9a7512c670b6174d24009a7866b48`, SHA-256 JUnit `a522b4d189c4dcc93f4ea94641a8c4f638d2619adde718073bf360c5d5ae62c9`.

Cả 81 tiến trình module thoát 0. Bộ so khớp ID của wrapper ban đầu thoát 1 vì một ID tham số gzip của module 69 chứa timestamp. `case_id_reconciliation.json` xác nhận hai ID chỉ khác 4 byte MTIME của header, payload giải nén và giới hạn 64 byte giống nhau, và ca đạt trong cả hai JUnit. Sau đối chiếu, đủ 1.401 ca và toàn bộ 80 module test gốc vẫn khớp byte với baseline. Giữ nguyên JUnit cùng manifest thô.

[Quyết định](V1_1_GO_NO_GO.md)
