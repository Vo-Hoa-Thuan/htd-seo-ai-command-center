# Báo cáo nghiệm thu vận hành ngày 30/11/2026

## Tavily LIVE và khả năng phục hồi

Query 1 trả HTTP 200 và 20 URL duy nhất trên 17 miền đăng ký, điểm HTD 44–66. Qua hai phiên Chrome, cả sáu CSV khớp SHA-256 và SQLite giữ nguyên audit, provenance và ngân sách. 2 attempt, 1 POST, Tavily báo 1 credit, ledger giữ 2. 12.789 byte đo thật, 1.012.789 byte tính budget. Tổng 5,8953 s. Chi phí **0 USD theo gói miễn phí được xác nhận**. [Biên nhận thực thi](TAVILY_LIVE_DISCOVERY_REPORT.md)

Query 2 có DNS và thử kết nối, thiếu HTTP status, `sent_tick` và body. HTTPS dùng kết nối mới với `Connection: close`, sau đó đóng theo vòng đời connector. `conn.connect()` bao gồm TCP và TLS trong cùng nhánh xử lý `OSError`/`HTTPException`. Bằng chứng xác định lỗi **trước POST**, chưa xác định tầng hoặc nguyên nhân gốc. Không tái hiện bằng request ngoài. Query 1 giữ nguyên kết quả và ba query chưa thử được đưa vào manifest mới. Query 2 giữ trạng thái lỗi. [Phạm vi chờ duyệt](FINAL_OPERATIONAL_RELEASE.md#truy-vấn-tavily-còn-lại--manifest-mới-chờ-phê-duyệt)

## Bằng chứng theo môi trường

| Hạng mục | Mức | Bằng chứng |
|---|---|---|
| Stage B | LOCAL/MOCK | Hash, expiry và SQLite thực xác minh read-only. Kiểm thử HTML tổng hợp lưu match, cơ hội và robots denied. Lịch sử cũ giữ nguyên. 0 request nguồn. |
| Monitoring | LOCAL/MOCK | Đọc Stage B độc lập với ticker fixture. `LOST` chỉ suy ra từ cặp có href LIVE trước đó và HTML LIVE đầy đủ sau đó. Chưa có chu kỳ monitoring LIVE. |
| Ollama | LOOPBACK THỰC | `qwen3:4b-instruct`. Khi thiếu dữ kiện, trả tiếng Việt và QA `MISSING_VERIFIED_PRODUCT_EVIDENCE`. Canary facts tổng hợp trả lời đúng hai ý, QA PASS và chặn thông số 120 FPS thêm thử. Xác minh cache, duplicate, Token usage 136 và 159, chi phí 0 USD. |
| Blogger | MOCK | Luồng OAuth fixture, duyệt hash/đích, idempotency, reconciliation, revoke, emergency stop và xuất thủ công. Thiếu OAuth/authorized blog cho draft thật. |
| Scheduler | LOCAL | CLI tick trên SQLite tạm xử lý 1 job. Mở lại giữ SUCCEEDED. Emergency stop xử lý 0 job, backup/restore giữ trạng thái dừng và đạt kiểm tra integrity/FK. Không tạo Windows task hay bật crawler lặp. |
| Git và production | LOCAL | Preflight theo allowlist file, SQLite pilot và thư mục lịch sử riêng. Index rỗng. |

## Kiểm thử và review

- Hồi quy cuối chạy **1.430 ca trên 82 module** trong 390.85 giây. Lượt song song có **1.429 PASS và 1 timeout AppTest 3 giây** ở module V1.0 số 80. Chạy lại riêng module 80 trên cùng source đạt **14/14**, xác minh cả **1.430 ca** qua hai bằng chứng. Giữ đủ **1.429 ca baseline** và **258 SHA-256 đầu vào**, không error, skip hoặc xfail. Giữ log timeout gốc cùng JUnit chạy lại. Lượt hồi quy sớm hơn được dừng khi review phát hiện hai lỗi Stage B để sửa.
- QA độc lập **39/39** cho editorial, publisher và scheduler local/MOCK trước thay đổi cuối. Rà soát sau sửa **5/5** cho Stage B, Tavily và Dashboard. Ca Stage B cuối kiểm tra match, cơ hội, chặn robots, remote restriction và soft-404. Link mất chỉ được ghi từ quan sát đủ điều kiện.
- Smoke Dashboard đọc ledger Tavily thật, báo hoàn tất một phần, khóa chạy lại pilot, worklist 20 dòng, preset Android Box và Stage B giữ chốt chờ duyệt. `pip check` đạt. Giữ hết file fixture và case baseline.
- Bằng chứng local tại `logs/final_operational_release_20261130/`. `final-regression/evidence_manifest.json` có JUnit/hash. `approval-preflight.json`, `dashboard-operational.json`, `scheduler-safe-local.json` và hai báo cáo Ollama ghi các kiểm tra thực. Log và SQLite loại khỏi Git.

[CSV ứng viên và bằng chứng thực](TAVILY_LIVE_DISCOVERY_REPORT.md#dữ-liệu-và-dashboard) · [GO/NO-GO](MANAGEMENT_REPORT_20261130.md)
