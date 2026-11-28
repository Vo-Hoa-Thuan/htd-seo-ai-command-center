# Category SEO Growth Engine — P2-CATEGORY-001

Trên Command Center, mở **SEO Growth Center**. Trang hỗ trợ đúng hai URL danh mục camera hành trình và Android Box. Chỉ nút **Đọc taxonomy & tạo snapshot** mới đọc WordPress; mở trang không bật worker hoặc scheduler.

1. Xác minh `product_cat`, Term ID, slug và URL bằng REST discovery. Thiếu quyền, cấu hình hoặc mapping chính xác sẽ lưu `NOT_VERIFIED`, không suy đoán ID. `OPTIONS` và capability quyết định từng trường có thể ghi; Rank Math không được REST expose thì chỉ đề xuất.
2. Audit snapshot và dữ liệu đã lưu. HTTP/HTML là bằng chứng tại thời điểm snapshot, không phải kiểm tra Google index. Audit không gọi Google/SERP. Cache có thời điểm, nhãn nguồn và trạng thái cũ; dữ liệu thiếu giữ `UNKNOWN`. Intent/impact là ước lượng theo quy tắc, không bảo đảm top 3 hoặc AI citation.
3. Tạo đề xuất `RULE_BASED_DRAFT` từ facts `VERIFIED` có nguồn và sản phẩm thực sự được liên kết trong HTML danh mục. Không gọi writer hoặc bịa giá/bảo hành/tính năng. Nội dung mô tả cũ được giữ nguyên làm tiền tố. Heading, FAQ, link sản phẩm và gợi ý schema/video đều có thể xem trước; schema/video chưa được ghi lên web.
4. Chỉnh nội dung, xem original/proposed, lý do, evidence, risk và hash theo trường. Lưu chỉnh sửa tạo proposal mới, thu hồi duyệt bản cũ và giữ lịch sử. Bản quy tắc ngắn có thể bị QA thin-content chặn; cần biên tập đủ chất lượng, không tự nới QA để đạt PASS.
5. Chọn chính xác tổ hợp trường, chạy toàn bộ QA hiện có. QA14 dùng reviewer độc lập theo cấu hình; thiếu credential/quota/coverage hoặc proof hợp lệ thì không mở duyệt. QA15 trước deployment là `NOT_APPLICABLE`. QA context/cache gắn cả Term ID, snapshot, evidence, metadata và phạm vi hành động. Không sử dụng approval bài blog để duyệt danh mục.
6. Duyệt cần actor và xác nhận rõ; từng field gắn value hash, proposal hash, Term ID, snapshot hash, scope và thời hạn. QA cho một tổ hợp trường không cho phép gửi tổ hợp khác. Nút **Chuẩn bị payload đã duyệt** chỉ tạo gói để xem/tải, chưa gửi LIVE.

## Deployment trong task này

**Ghi LIVE bị khóa cứng**, kể cả có approval hoặc sửa cờ read-only. Không thêm biến môi trường để mở ghi. Mặc định giao diện không có nút gửi public. Transport WordPress dùng chung và các luồng draft/autosave hiện tại vẫn giữ policy cũ.

Mock adapter kiểm tra schema/capability, snapshot/hash và strong ETag `If-Match`; ghi có lease và ledger trước POST. Kết quả cần đọc lại đúng Term ID, slug, parent, trường đã duyệt và các trường còn nguyên mới tạo receipt `VERIFIED/MOCK`. Receipt mock luôn có `live_status=NOT_VERIFIED`.

Timeout/crash/response không rõ sau admission gửi thành `NEEDS_RECONCILIATION`, không tự POST lại. Đối soát chỉ đọc; mismatch giữ chặn. Receipt verified được trả lại idempotently, không gửi trùng. Preflight lỗi được lưu FAILED; không biến thành thành công bằng đối soát khi chưa gửi.

Rollback chỉ được tạo từ receipt đã verified, dùng before/after snapshot đúng binding. Rollback là proposal mới với QA/reviewer và approval `ROLLBACK` riêng; approval DEPLOY không có tác dụng. Không thay đổi theme, template, CSS, parent, slug, tên danh mục hoặc trạng thái publish.

## Giới hạn nghiệm thu

Task chỉ nghiệm thu bằng HTTP/AI mock và SQLite riêng. Chưa xác minh Term ID thật, quyền tài khoản, REST exposure của Rank Math, plugin/template render SEO hoặc khả năng atomic `If-Match` trên server thật. Endpoint không hỗ trợ conditional update không được coi là chống ghi đè an toàn. Chưa nghiệm thu thay đổi public, Google index/ranking/AI citation hoặc hiệu quả kinh doanh.

Bốn bảng category là migration cộng thêm trong source. Không chạy migration vào SQLite production trong task. Source/.env/dữ liệu gốc được giữ bằng backup và SHA-256; test wrapper chặn network thật, không chạy scheduler production hoặc gửi nội dung production cho AI.

## Bằng chứng task

68/68 test category mới PASS; reviewer/WordPress targeted có 175 PASS. Migration hai lần trên bản sao PASS. Tổng kết quả cuối theo 52 module là 693 PASS, gồm 16 Streamlit AppTests. Lượt full đầu chạm giới hạn 480 giây sau 51 module PASS; module cuối được chạy riêng trọn vẹn 44,87 giây. Đây không phải một lượt full duy nhất PASS.

Chi tiết và SHA-256: `logs/p2_category_001_results.json`, `docs/ai_context/progress.json`, `docs/ai_context/module_manifest.json`, `docs/ai_context/test_baseline.json`. LIVE mapping, public deployment và hiệu quả SEO vẫn `NOT_VERIFIED`.
