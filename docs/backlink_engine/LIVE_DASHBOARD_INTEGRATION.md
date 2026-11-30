# Tích hợp Dashboard đọc ledger pilot

Mở trang **Backlink Discovery → Sổ pilot Backlink**. Bộ chọn chỉ liệt kê hai store quản lý theo tài khoản Windows. Store cũ nằm ở workspace lịch sử theo basename cố định dưới Local Temp, store 02 thuộc `%LOCALAPPDATA%/HTDBacklink/pilots`. Trang chỉ nhận pilot ID trong registry. Khi không mở được bản đọc an toàn, nó báo trạng thái thay vì thử đường dẫn khác.

## Đọc và xuất

- `LocalBacklinkDatabase.read_existing()` kiểm tra identity, NTFS/ACL, pin cha/file và tách khỏi DB ứng dụng. Nó khóa từ chối chia sẻ ghi trong lúc đọc, yêu cầu không có sidecar, rồi mở SQLite với URI `mode=ro&immutable=1` và `query_only`. Nó không gọi constructor bootstrap hay migration. Nếu store đang ghi, thử lại khi store ở trạng thái yên.
- `services/backlink_pilot_dashboard.py` xác nhận hash binding, ánh xạ đúng Camera/Android Box theo URL. Các bảng hiển thị nhãn gốc, HTTP, lỗi, redirect, audit, robots và budget. Không suy ra quyết định robots từ HTTP 200. HTML thiếu thì hiển thị `NOT_COLLECTED`.
- Attempt tính khi ledger đặt chỗ. Dispatch intent là quyền được gửi đã ghi bền vững. HTTP xác nhận khi lần gửi hoàn tất hoặc có status HTTP lịch sử. Intent không xác nhận được vẫn hiển thị riêng. Reserved là cap ban đầu, measured là body lớn hơn giữa wire/decoded được đo. Accounted gồm số đo và dự trù còn giữ. Store cũ thiếu tổng byte đặt chỗ ban đầu; với Camera biết 2.000.000 byte dự trù còn giữ.
- Xuất CSV tóm tắt, ngân sách, HTTP attempt, quan sát trang, audit và liên kết khi có. Các trường qua bộ lọc trước khi xuất, dùng `safe_csv` chống công thức. URL HTML có credential bị loại; query bị bỏ trong evidence link và canonical. Không xuất đường dẫn SQLite hay audit JSON thô. Liên kết ngoài từ trang HTD có nhãn `OUTBOUND_FROM_HTD`.
- HTML `COLLECTED` hiển thị title, H1, canonical, meta/X-Robots, URL nội bộ và liên kết ngoài, anchor và rel. App lưu trường đã lọc, không lưu HTML thô. Tối đa 2.000 dòng link duy nhất mỗi response, có cờ khi cắt danh sách.

## Bằng chứng giao diện

| Kiểm tra | Kết quả |
|---|---|
| AppTest ledger thực đã dừng | `LIVE · FAIL`. Robots 200. Camera `PILOT_HOST_PACING`. Android Box `NOT_ATTEMPTED`. HTML `NOT_COLLECTED`. 5 nút tải CSV được hiển thị. |
| AppTest ledger synthetic | `MOCK`, robots → Camera → Android Box. Xem được HTML, link và provenance. Tệp CSV link thoát công thức và loại URL chứa credential. Mở lại store giữ dữ liệu đã thu. |
| Biên storage | Fake lịch sử giữ nguyên SHA/mtime, query-only ngăn ghi, pin NTFS ngăn mở writer. Kiểm tra chặn store ngoài registry và alias DB ứng dụng. |
| HTML từ pilot LIVE | **NOT_VERIFIED**. Lượt đầu không gửi GET đến trang đích. Store lần thử lại chưa duyệt. |

[Recovery và manifest](LIVE_PILOT_RECOVERY_REPORT.md)
