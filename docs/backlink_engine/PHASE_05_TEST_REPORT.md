# Phase 05 — Kiểm thử và QA

**Targeted nghiệm thu** đạt **173/173 PASS trên 9 module trong 85,01 giây**, 0 FAIL / ERROR / SKIPPED / XFAIL. JUnit `logs/phase05_targeted_frozen_20261129.xml`. Module mới đạt **15/15** trong lượt riêng và **15/15** do reviewer chạy độc lập.

**Hồi quy toàn bộ bản chốt** đạt **1.352/1.352 PASS trên 77 module** trong 860,77 giây, exit 0 và 0 FAIL / ERROR / SKIPPED / XFAIL. Đối chiếu JUnit giữ đủ 1.337 ca của Phase 04. Cả 76 module kiểm thử cũ giữ nguyên hash. Manifest xác nhận 258 đầu vào có cùng hash trước/sau lượt chạy và khớp working tree.

`logs/regression_phase05_final_20261129/evidence_manifest.json` · SHA-256 tổng `1601ad62fe289484563f11f14a8964d30cc9ec949227d02f1f455347194e9e7f`.

```powershell
$m = rg --files tests | Where-Object { $_ -match 'test_(69|70|71|72|73|74|75|76|77)_' }
.\.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 240 -- -q -p no:cacheprovider --tb=short -o junit_family=xunit1 --junitxml=logs/phase05_targeted_frozen_20261129.xml @m
.\.venv\Scripts\python.exe scripts/run_tests.py --output-dir logs/regression_phase05_final_20261129
```

| Gate | Bằng chứng nghiệm thu |
|---|---|
| QA01–QA02 | Hai chiến dịch, thứ tự ưu tiên, scope riêng. E2E Discovery → Gap → Score → Filter → Rank → Proposal → QA → Approval → Publisher MOCK → Monitor → Report. |
| QA03–QA04 | Đồng hồ giả kiểm tra lịch Việt Nam, lịch tuần trên campaign mới, job quá hạn và trùng tick/UI. Restart SQLite giữ lịch sử và checkpoint, chạy lại dùng cùng job ID. |
| QA05–QA07 | Claim cạnh tranh chỉ cấp một owner. Hết lease, heartbeat, timeout, retry/backoff, giải phóng lock. Hủy lan tới bước phụ thuộc và loại kết quả từ owner bị hủy. |
| QA08 | Hết hạn, thu hồi, phiên bản/hash và DRAFT/PUBLISH riêng. E2E gặp receipt mơ hồ, chờ đối soát rồi tiếp tục. Emergency Stop chặn cả chạy mới và ghi nháp/kết quả mock đang xử lý. |
| QA09 | Vượt ngân sách dừng trước ghi nháp. Retry cùng khoản giữ idempotency. Reviewer kiểm tra độc lập giới hạn ngày liên chiến dịch và tính lại khoản thay đổi. |
| QA10–QA11 | Đếm URL theo nguồn, kiểm tra MOCK, lịch sử receipt cũ, dữ liệu thiếu, so sánh snapshot đúng phạm vi và kỳ. Kiểm tra GSC và GA4 đủ 7/28/90 ngày, số liệu có trọng số, phân nhóm Organic/Referral, JSON sai cấu trúc, số ngoài miền và URL có credential tổng hợp. Probe `logs/phase05_growth_windows_20261129.log`. |
| QA12 | Streamlit AppTest tạo/chạy chiến dịch, trạng thái chờ duyệt và các điều khiển hiện diện. Nút duyệt và bước Publisher dùng Approval Gate hiện hữu. |
| QA13 | Targeted chạy lại guard storage Windows/TOCTOU, URL credential, SSRF, DNS deadline, CSV và approval. Probe SQLite backup vào workspace thử nghiệm riêng phục hồi 11 job, trạng thái chờ duyệt, lịch, budget và toàn bộ event. `integrity_check=ok`, `foreign_key_check` rỗng. `logs/phase05_backup_preflight_20261129.log`. |
| QA14 | Batch giới hạn, một owner/store, retry hữu hạn, cache đề xuất. Ruff và `pip check` đạt. Workflow fixture có 0 USD API và chạy được khi AI tắt. |
| QA15 | **PASS độc lập** cho trusted local/fixture/MOCK. Reviewer chạy module 77 bản chốt **15/15 trong 21,22 giây**, chạy thêm **55/55** trên các module 71/75/76/77 trong lúc phát triển và kiểm tra riêng budget khi retry. |

QA15 phát hiện hai lỗi chính trong lúc phát triển. Lệnh dừng có thể đến giữa check và ghi nháp, và lịch đề xuất tuần thiếu các bước chấm điểm trên chiến dịch mới. Bản nghiệm thu gắn quyền sở hữu vào giao dịch ghi và lập đủ chuỗi công việc tuần. Các ca mới cũng kiểm tra kết quả monitoring đến sau lệnh dừng, receipt MOCK lịch sử và snapshot GA4 sai cấu trúc. Lượt hồi quy đang chạy trước khi chốt đã được dừng khi phát hiện số liệu ngoài miền. Bản chốt chặn dữ liệu này trước khi lưu và dùng lượt hồi quy riêng.

Một lượt thăm dò độc lập thiếu cờ offline nên có khả năng tự nạp cấu hình `.env` qua `core.config`. Lượt này bị loại khỏi bằng chứng. Các lượt được tính dùng guard chặn production/secret paths và kết nối thật. Các giá trị credential dùng trong ca chặn là synthetic.

[Triển khai và cách chạy](PHASE_05_IMPLEMENTATION.md) · [Quyết định nghiệm thu](PHASE_05_GO_NO_GO.md)
