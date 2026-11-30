# Tavily Search trên workstation HTD

## Điều kiện tài khoản

1. Tạo hoặc mở tài khoản Tavily trong console. Chọn gói Researcher miễn phí, giữ Pay-as-you-go tắt và xác nhận còn ít nhất **5 credit miễn phí** trước khi lập manifest và trước khi chạy. Tavily công bố 1.000 credit miễn phí mỗi tháng, không cần thẻ tín dụng cho gói Researcher, và Search `basic` tính 1 credit mỗi lần gọi. Kiểm tra lại hạn mức ngay trên console vì ứng dụng chỉ có xác nhận của người vận hành. [Console](https://app.tavily.com/) · [Bảng giá](https://www.tavily.com/pricing) · [Chi phí theo credit](https://docs.tavily.com/documentation/api-credits)
2. Lưu khóa trong kho bí mật đã duyệt. Cấp `HTD_TAVILY_API_KEY` vào môi trường của tiến trình server local. Với phiên PowerShell riêng, có thể nhập từ clipboard của kho bí mật qua prompt ẩn. Giữ khóa khỏi trình duyệt, lịch sử lệnh, file .env trong repo, manifest, Git và báo cáo.
3. Sau khi kiểm tra console thành công, đặt hai xác nhận bên dưới. Nếu một xác nhận không còn đúng, xóa biến tương ứng và dừng lượt chạy. Giao diện hiện `CONFIGURATION_REQUIRED` khi thiếu khóa hoặc xác nhận.

```powershell
$tavilySecureKey = Read-Host 'Nhập khóa Tavily từ kho bí mật' -AsSecureString
$tavilyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($tavilySecureKey)
try {
    $env:HTD_TAVILY_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tavilyPointer)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tavilyPointer)
    $tavilySecureKey.Dispose()
}
$env:HTD_TAVILY_FREE_QUOTA_CONFIRMED = '1'
$env:HTD_TAVILY_PAYG_DISABLED = '1'
$env:HTD_BACKLINK_DISCOVERY_ENABLED = '0'
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.backlink_discovery_pilot prepare htd-tavily-discovery-01 --provider TAVILY
```

`prepare` chỉ tạo manifest và định danh SQLite local. Dùng ID mới nếu tệp đã tồn tại. Gửi ID, hash, expiry, SQLite identity, định danh khóa đã băm, payload và toàn bộ giới hạn để người duyệt xác nhận đúng scope. Cần phê duyệt mới khi đổi khóa, tham số, quota, SQLite hoặc thời hạn. [Manifest hiện tại](TAVILY_LIVE_APPROVAL.md)

## Mở Dashboard và chạy sau khi có quyền

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m scripts.backlink_discovery_pilot dashboard --tavily
```

Chọn **Backlink Discovery → Khám phá LIVE → Manifest đã lập**. Dashboard ở loopback, mặc định đọc lịch sử. Sau khi nhận phê duyệt tường minh cho bản manifest mới, người vận hành mới bật `HTD_BACKLINK_DISCOVERY_ENABLED=1` trong tiến trình cô lập, ghi `approve <pilot-id> --reviewer <reviewer-id> --hash <approved-hash>`, rồi dùng **Chạy Discovery hoặc xác minh đã duyệt** hoặc lệnh `run <pilot-id>` của cùng CLI. Dùng `stop <pilot-id> --reviewer <reviewer-id> --hash <approved-hash>` để thu hồi. Dừng tiến trình rồi xóa các biến của phiên khi hoàn tất.

`POST https://api.tavily.com/search` gửi JSON và Bearer ở server. Payload cố định dùng Search `basic`, `general`, `language=vi`, tối đa 20 kết quả, trả `usage` và tắt auto-parameters, answer, raw content và images. Không thử khóa bằng một query riêng. [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search)

Ledger giữ trước 1 credit cho mỗi dispatch có thể phát sinh tính phí, với mức trần 5/ngày UTC và 100/tháng UTC trong SQLite Tavily trên workstation. Timeout và phản hồi mơ hồ không giải phóng credit đã dự trù. Cache chỉ dùng trong phạm vi provider và định danh khóa. Nếu lỗi, xem lịch sử query và trạng thái cooldown. Nếu cần đổi provider, lập và duyệt một manifest riêng.
