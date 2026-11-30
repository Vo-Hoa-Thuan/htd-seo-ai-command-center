# Phase 02.3 — Khắc phục TOCTOU Windows

## Nguyên nhân và thiết kế

QA15-05 nằm giữa lần kiểm tra đường dẫn cuối và lệnh mở file của SQLite. Handle `CreateFileW` với quyền truy cập bằng 0 chỉ dùng metadata. Thao tác đổi tên thật tại điểm đó đã thành công trên bản trước. Sau khi SQLite mở file, chính handle của SQLite có thể làm test cũ đạt mà chưa kiểm tra được khoảng thời gian này. [Win32 CreateFileW](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew)

| Lựa chọn | Quyết định |
|---|---|
| A · Managed storage root | Dùng `data/backlink_local/backlinks.sqlite3`. DACL giới hạn quyền truy cập thư mục SQLite cho tài khoản chạy app, Administrators và SYSTEM. Mọi sidecar nằm trong thư mục này. |
| B · Win32 handle | Giữ handle đọc dữ liệu cho file và các thư mục cha. Cho chia sẻ đọc/ghi, không chia sẻ xóa. Kiểm tra reparse, số hardlink và identity từ handle. Giữ handle đến khi SQLite đóng giao dịch và kết nối. |
| C · Worker có tài khoản riêng | Giúp cách ly tiến trình có cùng quyền với app trong mô hình hiện tại. Cần provision thêm danh tính và thay đổi cách triển khai. Hoãn ngoài phạm vi QA15-05. |
| D · Fail closed | LOCAL_PERSISTENT yêu cầu ổ NTFS cố định và guard hoạt động. Thiếu điều kiện trả `STORAGE_ISOLATION_BLOCKED`. Chế độ fixture vẫn có thể được chọn rõ ràng nếu môi trường cho phép. |

A và B dùng Win32 qua `ctypes` và VFS `win32` mặc định của SQLite. Bootstrap dùng `OPEN_ALWAYS` để tạo/giữ một handle nếu file chưa tồn tại, không truncate file đã lưu. Khi cần cập nhật DACL thư mục cũ, handle `MAXIMUM_ALLOWED` cho phép gọi `SetSecurityInfo` mà không lan ACL tới con có sẵn. Mỗi file SQLite được xét riêng sau guard xung đột. Sidecar giữ cơ chế vòng đời SQLite để WAL và journal có thể được dọn đúng cách. [Win32 FileIdInfo](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getfileinformationbyhandleex) · [Win32 SetSecurityInfo](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setsecurityinfo) · [SQLite VFS](https://www.sqlite.org/vfs.html) · [SQLite temporary files](https://www.sqlite.org/tempfiles.html)

Lượt regression đầu phát hiện journal vừa được SQLite gỡ có thể bị nhận nhầm là alias. Guard chuẩn hóa thư mục cha của sidecar và đọc metadata leaf tại chỗ. Handle của sidecar không còn link chỉ được coi là vắng mặt khi Windows báo đang xóa. Alias đang tồn tại vẫn bị chặn trước SQLite hoặc sửa DACL. [Win32 FILE_STANDARD_INFO](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_standard_info)

## Phạm vi bảo vệ

- Handle chặn đổi tên/thay thế thông thường trên các điểm đã thử, kể cả trước khi SQLite có handle riêng. DACL bảo vệ namespace của sidecar khỏi tài khoản không được cấp quyền. Khởi tạo trên volume hoặc ACL chưa xác minh bị từ chối trước khi SQLite mở file.
- Tiến trình cùng SID có quyền ghi, Administrators, SYSTEM, thao tác đặc quyền, truy cập trực tiếp volume và handle ghi đã được cấp từ trước lúc siết DACL nằm ngoài cam kết cách ly. Thử bằng tài khoản ứng dụng hiện tại. Kiểm tra bằng token Windows khác và native file symlink còn chưa xác minh. Junction dùng filesystem thật. Các nền tảng khác bị từ chối khi yêu cầu LOCAL_PERSISTENT.
- Đường dẫn, dữ liệu và schema LOCAL_PERSISTENT hiện có được giữ nguyên. Một thư mục hoặc file cũ có thể được cập nhật DACL trong bootstrap đã qua guard. Nếu không xác minh được owner/DACL, người dùng nhận trạng thái bị chặn và có thể mở fixture ở chế độ riêng.

## File thay đổi

- `core/backlink_win32.py` cung cấp handle, identity và DACL Win32. `core/backlink_storage.py` áp dụng guard vào bootstrap và kết nối LOCAL_PERSISTENT.
- `core/backlink_schema.py` và `services/backlink_discovery.py` giữ handle khi mở và migrate SQLite fixture Windows. `pages/14_Backlink_Discovery.py` hiển thị trạng thái cách ly bị chặn. `tests/test_74_backlink_toctou.py` bổ sung kiểm thử.

Reviewer riêng xác nhận **QA15-05 VERIFIED_FIXED** trong phạm vi rename/replace thông thường trên local NTFS. Sau sửa vòng đời journal, reviewer chạy lại 14 ca đạt, bao gồm probe TOCTOU, alias và import đồng thời gốc. Kết quả này phục vụ vòng nghiệm thu QA15 tổng thể.

**QA15: PENDING_INDEPENDENT_RECHECK · LIVE_EXTERNAL_CRAWL: NOT_APPROVED · PRODUCTION_WRITE: NO_GO.**

[Bằng chứng kiểm thử](PHASE_02_3_TEST_REPORT.md) · [Quyết định Go/No-Go](PHASE_02_GO_NO_GO.md)
