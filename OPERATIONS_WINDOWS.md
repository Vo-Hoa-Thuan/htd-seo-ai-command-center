# Vận hành HTD SEO trên Windows — duyệt và tự đăng bài

Cập nhật 23/11/2026. Luồng chính: **mục tiêu → phương án → duyệt Plan → AI thực hiện → QA đầy đủ → người duyệt → tải gói → tự cập nhật WordPress**.

Dữ liệu vận hành đã được làm mới ngày 23/11/2026: chưa có số liệu SEO, Content Master, thông tin sản phẩm, bản thảo hoặc lịch sử Agent. Cấu hình/API key được giữ nguyên. Các file nguồn cũ được tách khỏi `sample_data`; nút nhập bộ nguồn chỉ bật khi có đủ file mới. Dữ liệu cũ nằm riêng tại `_reset_archive/20261123_fresh_start/` để phục hồi khi cần, không tự nạp vào ứng dụng.

## Mở và kiểm tra phần mềm

- Nhấp `kiem_tra_van_hanh.bat` để kiểm tra cấu hình và database tại máy. `ready_to_open=true` chỉ có nghĩa đủ điều kiện mở bản chạy cục bộ, chưa xác nhận API, chất lượng bài hoặc kết quả SEO.
- Nhấp `run_windows.bat`. App mở tại `http://127.0.0.1:8501/SEO_Agent`. Giữ Ollama chạy với model hiện có; không tự đổi sang dịch vụ trả phí.
- Trong SEO Agent, bấm **Bắt đầu phiên Agent** nếu phiên đang dừng. Bước này không tạo chiến dịch toàn website hoặc bật scheduler.
- Đóng tab trình duyệt không dừng tiến trình Streamlit. Dùng **Automation Center → Dừng an toàn** để ngừng nhận công việc mới. Máy ngủ/tắt sẽ làm gián đoạn tác vụ local; đây chưa phải hệ thống cloud 24/7.

## Làm mới dữ liệu trước khi lập kế hoạch

Vào **Kết nối API**, kiểm tra GSC/GA4 khi cần và chủ động đồng bộ dữ liệu. Nếu OAuth hết hạn, cấp quyền lại bằng nút trên trang. Không sửa hoặc nạp lại database để chữa lỗi OAuth.

Sidebar ghi nguồn và ngày dữ liệu đã lưu. `LIVE · dữ liệu lưu` là nguồn của lần đồng bộ, không có nghĩa đã kiểm tra kết nối trong lần mở trang này. GSC và GA4 phải đúng property của HTD. Không trộn số liệu DEMO/MOCK với LIVE.

## Chạy một công việc có phạm vi

Ví dụ yêu cầu cho SEO Agent:

> Kiểm tra và đề xuất tối ưu trang https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/. Giữ trang danh mục này làm trang chính cho nhóm camera hành trình. Kiểm tra dữ liệu, trang hiện hữu và đối thủ trước khi đề xuất bài hỗ trợ. Không tạo bài mới trùng intent hoặc tự đổi URL. Tôi sẽ duyệt và tự đăng nội dung.

1. Bấm **Phân tích & đề xuất**, xem bằng chứng và phương án.
2. Chọn phương án để lập Plan; xem URL, đề tài, thứ tự và điều kiện từng bước.
3. Bấm **Duyệt Plan & bắt đầu chạy** khi đúng phạm vi. Duyệt Plan là cho thực hiện các bước đó, chưa duyệt nội dung bài.
4. Theo dõi Automation Center. Thiếu URL/Post ID, chưa tới lịch, hết hạn mức hoặc chưa xác minh bằng chứng thì xử lý nguyên nhân; không đổi HOLD/MERGE thành NEW để vượt chặn.

**START ALL** chạy chuỗi rộng gồm đồng bộ, crawl, audit, chấm cơ hội và nội dung. Chỉ dùng khi muốn chạy cả chuỗi. Phiên Agent thông thường không cần START ALL.

## Hoàn thiện bản thảo và QA

- **UPDATE:** giữ URL và đúng intent của trang đang có. **NEW:** kiểm tra chưa có trang phù hợp. **MERGE_REVIEW:** xem xét trùng nội dung trước. **HOLD:** bổ sung tư liệu thật, đặc biệt nhật ký lắp đặt và sự kiện.
- Thông số, giá và bảo hành phải đối chiếu MASTER PRODUCT và xác nhận của HTD; nội dung trên website không tự thay thế bằng chứng cho mọi model.
- Chỉ dùng ảnh thật do người phụ trách cung cấp hoặc ảnh đã lưu từ đúng trang. Tool không tự điền URL ảnh đoán sẵn để vượt kiểm tra.
- QA tại AI Writer là kiểm tra sơ bộ. Vào **Duyệt & xuất bài**, chọn bài và bấm **Chạy / tiếp tục QA đầy đủ cho bài này**.
- Worker kiểm tra bài đã lưu, không viết bài mới. Groq Free chia phần và giữ checkpoint; phần đang chờ có thể mất thời gian vì quota. Giữ app và máy hoạt động. Một yêu cầu tiếp tục tối đa 24 giờ; lỗi cấu hình hoặc hết thời hạn cần xử lý rồi yêu cầu lại, không được coi là PASS.
- Mở QA Center chỉ xem báo cáo đã lưu. QA14 cần phúc khảo độc lập toàn bài; QA15 trước xuất bản là NOT_APPLICABLE. Chưa đủ proof thì không được tải gói đã nghiệm thu.
- Nếu chỉnh HTML/title/URL sau duyệt, phải kiểm tra lại và duyệt lại. Không dùng báo cáo PASS lịch sử để chứng nhận bản mới.

## Duyệt và tự đăng bài blog

Trong **Duyệt & xuất bài**:

1. Xem bản thảo, metadata, ảnh, liên kết và báo cáo QA.
2. Nhập tên người duyệt, xác nhận đã kiểm tra, bấm **Duyệt bài để tải gói xuất bản**.
3. Tải ZIP gồm `optimized.html`, `metadata.json`, `qa_summary.json`, hướng dẫn và manifest checksum. Nếu có, gói thêm bản diff và phiên bản đã lưu; phiên bản trong tool không mặc nhiên là backup trang live.
4. Tự vào WordPress, sao lưu trang cũ, áp dụng đúng nội dung và metadata. UPDATE không tạo bài mới thay thế URL đang có.
5. Kiểm tra ảnh, link, title/H1, canonical, robots, schema và giao diện mobile trước khi tự xuất bản.

Duyệt tại máy chỉ hoàn tất chuẩn bị nội dung. Tool không đánh dấu rằng website đã được cập nhật hoặc Google đã index.

## Cập nhật trang danh mục sản phẩm

Trang camera và Android Box là **WooCommerce product category**, không phải bài blog.

Vào **SEO Growth Center**, chọn đúng danh mục → đọc taxonomy/snapshot khi muốn kiểm tra API → tạo đề xuất → xem before/after → chọn trường → QA → duyệt trường. Khi đủ bằng chứng và QA, bấm **Chuẩn bị gói cập nhật danh mục** rồi tải gói để tự áp dụng tại **WordPress → Sản phẩm → Danh mục**.

Không có Term ID/snapshot đã xác minh hoặc không đủ QA thì giữ trạng thái bị chặn. Không suy Term ID từ slug. Hiện adapter danh mục hỗ trợ hai nhóm camera và Android Box; các nhóm khác có phân tích keyword/cache, chưa có cùng luồng taxonomy. Mọi ghi danh mục LIVE qua tool vẫn bị khóa.

## Sau khi tự xuất bản

Ghi lại URL, ngày áp dụng và người thực hiện. Kiểm tra trang render/HTTP, indexability và URL Inspection trong GSC; theo dõi clicks, impressions, CTR và chuyển đổi trên các kỳ tương đương. Điểm nội bộ, average position và AI Overview cache không chứng minh thứ hạng tức thời, tăng trưởng do thay đổi này hoặc cam kết Top 3.

## Kiểm thử và khôi phục

- `kiem_tra_tool.bat`: kiểm thử phần mềm bằng DB tạm và HTTP mock, chặn truy cập DB/credential production. Kiểm thử không nghiệm thu API hoặc bài thật.
- `kiem_tra_van_hanh.bat`: chỉ đọc cấu hình/schema/integrity, không migration và không gọi API.
- Bản sao trước sửa nằm trong `data/backups/operations_20261123_before/`. Có cấu hình và dữ liệu riêng, không chia sẻ thư mục này công khai.
- Không chạy `seed_real_data.py` trên database đang dùng. Không thay production bằng một checkpoint cũ để chữa lỗi ứng dụng.
- Nếu cần khôi phục, dừng tác vụ và xác minh đúng database/backup trước; không chép đè khi worker còn hoạt động. Bản sao này không đóng các finding cách ly hệ điều hành trong hồ sơ migration lịch sử.
