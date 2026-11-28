# Ưu tiên ba từ khóa camera và đo AI Overview — 09/11/2026

Mục tiêu được lưu vào SQLite: **camera hành trình; camera hành trình ô tô; camera hành trình cho ô tô**, cùng trang chính `/danh-muc-san-pham/camera-hanh-trinh-o-to/`. Không gán taxonomy thành bài blog hoặc tạo WordPress Post ID giả.

- `services/seo_campaign.py`: lưu/bind mục tiêu, audit trang chính ngoài blog sitemap, đọc GSC và SERP đúng từ khóa; kiểm tra SerpApi Free Plan trước search; tách organic rank, GSC và nguồn AI Overview. Chỉ dùng references thực sự đi kèm SERP. Không theo page_token/URL riêng, không đo AI Mode hoặc giả thứ hạng AI.
- Agent/contract: Plan ưu tiên có bước đánh giá trang chính trước nội dung. Mục tiêu/URL thay đổi thì Plan cũ bị chặn. Scope chỉ đọc SQLite hoặc URL khác do người dùng yêu cầu không tự nhận thêm HTTP. Các audit HTTP giống hệt được gộp khi không có dependency mới, giữ các hàng rào thực sự cần thiết.
- Planner/scheduler: khi campaign ACTIVE, mặc định chỉ chọn và xử lý task camera liên quan trước LIMIT; kế hoạch cache gắn mục tiêu mới. Phạm vi đề tài được chỉ rõ cho tác vụ khác vẫn giữ quyền lập kế hoạch riêng. Policy Agent không tự gửi draft ngoài campaign; đường duyệt thủ công và dữ liệu cũ giữ nguyên.
- Writer: ưu tiên liên kết tới trang chính chỉ khi HTTP, indexability kỹ thuật, canonical và thời hạn bằng chứng phù hợp. Không bịa sitemap membership. QA 01–14, reviewer độc lập, hạn mức và cờ cấm publish giữ nguyên.
- Auditor: sửa lỗi chọn thẻ `<article>` của sản phẩm đầu tiên trên trang WooCommerce, từng khiến trang bị đếm nhầm 24 từ. Dùng nội dung `<main>` cho taxonomy; lượt kiểm tra lại ghi nhận khoảng 2.485 từ và bỏ cảnh báo thin giả. Đây không phải bằng chứng rằng số từ gây ra thứ hạng.
- Đã dừng đúng producer đang viết Android Box ngoài ưu tiên mới khi xác nhận checkpoint chưa có draft và không có CMS SENDING. Giữ checkpoint, log, khoản giữ chỗ token; chỉ giải phóng lease đúng owner sau khi producer dừng. Không xóa bản thảo hoặc hoàn token không rõ usage. App đã mở lại, khôi phục RUNNING/scheduler theo ý định trước đó.

**Bằng chứng thật:** HTTP 200, canonical/indexability phù hợp; GSC URL Inspection báo đã lập chỉ mục. Đo lúc 22:52 (UTC+7) ngày 09/11, organic trả 7/8/7 hàng không có HTD; cả ba query có AI Overview references nhưng chưa thấy HTD. Đó là mẫu phản hồi theo `gl=vn`, `hl=vi`, không phải thứ hạng toàn cầu. Không có WordPress write trong đợt này.

**Plan reviewable đã lưu:** 3 bước đánh giá trang chính → lập lịch sớm theo hạn mức cho STT 66/69 → viết/tối ưu đúng hai bài + QA. Plan do trợ lý chuẩn bị từ bằng chứng và phương án, đánh dấu `CODEX_PREPARED_FOR_REVIEW`; không tạo inference hoặc xác nhận người dùng giả. `approved_at` rỗng, chưa có job thực thi. Mở bằng **SEO Agent → Mở Plan ưu tiên đã chuẩn bị**. Bản sửa taxonomy vẫn cần đề xuất và phê duyệt riêng; workflow này không tự sửa public category.

**Kiểm thử:** full 544/544 PASS, 48 module, 328,43 giây trong giới hạn 360 giây. Sau khi quan sát bản xem trước AI lặp audit, sửa cuối chỉ gộp audit HTTP và chạy lại nhóm ảnh hưởng: contract 26 PASS, Agent UI/consent 33 PASS, Plan execution 20 PASS; 2 AppTest snapshot dữ liệu/Plan thật PASS. Catalog hiện 545 test; không gọi đây là một lần full 545 test. Syntax/import 146 file và migration hai lần trên bản sao 45 bảng PASS.

Chiến lược và giới hạn: [CAMERA_SEO_PRIORITY_PLAN.md](CAMERA_SEO_PRIORITY_PLAN.md). **Mục tiêu top 3/citation chưa đạt; chưa có QA bài mới hoặc delivery WordPress thật mới. NOT READY FOR FULL AUTONOMOUS LIVE**. Không bật billing, Social, cloud hoặc WordPress publish. Khoản $0,05 cũ trong ledger là probe Gemini thất bại đã giữ chỗ từ trước, không phải chứng từ thanh toán; không xóa/đổi thành usage thật.

Các phần dưới là lịch sử trước campaign ưu tiên này.

---

# Khôi phục OAuth và xác minh kết nối thật — 09/11/2026

- Sửa import `InstalledAppFlow` trong connector Google OAuth. Một URL/state do thư viện tạo, callback 127.0.0.1, thời gian chờ 180 giây. Không tạo URL đăng nhập lần thứ hai bằng thread/shell. Token vẫn mã hóa Fernet; timeout không ghi đè token cũ.
- Sau khi người dùng cấp quyền lại, probe thật xác thực được WordPress, GSC, GA4 và model Groq; Ollama có model local. Bằng chứng cục bộ: `logs/live_readonly_probe.json`. Kiểm tra model không phải kết quả viết bài/phúc khảo QA.
- Đồng bộ incremental LIVE GSC 838 dòng và GA4 164 dòng, khoảng 04–07/11, watermark cùng đến 07/11/2026. Bằng chứng: `logs/live_google_sync.json`. Chỉ lưu số liệu vào SQLite tại máy, không ghi CMS.
- SerpApi Account API xác nhận Free Plan, còn 224/250 lượt tại lúc kiểm tra; chưa dùng search trong bước này. Bằng chứng: `logs/live_serp_account.json`.
- Sửa Plan `INVALID_AGENT_DEPENDENCIES`: tối đa một lượt sửa các cạnh sai bằng Ollama local với schema giới hạn bước trước đó. Không đổi tool, đối tượng, thứ tự hoặc cạnh hợp lệ. Toàn Plan phải qua validation và được đồng ý thực hiện như trước. Không có vòng lặp thử vô hạn hoặc fallback trả phí.
- Backup SQLite/source trước sửa theo `logs/live_readiness_backup_path.txt`; giữ .env, cờ cấm publish, dữ liệu bài viết và các quyền hiện có.
- Kiểm tra thực tế phát hiện thêm `OLLAMA_INCOMPLETE_OUTPUT`: đầu ra trước đây lặp tên/mô tả công cụ, hết 4096 token trước khi hoàn tất JSON. Schema mới chỉ yêu cầu quyết định tool/args/dependency, giới hạn độ dài phần phân tích và phương án; server gắn lại tên/mô tả chính xác. Giữ model, ngân sách và trần 4096 token. Lượt chạy lại hoàn tất trong 76 giây, 3.951 token local. Bằng chứng `logs/live_agent_analysis.json`. Đây mới là phương án hợp lệ về cấu trúc, chưa phải chiến lược được nghiệm thu; chưa duyệt Plan hoặc tạo job thực thi.
- Ba truy vấn SERP Free thật cho đúng nhóm từ khóa trả 7/8/7 hàng organic; không thấy HTD trong những hàng API trả. Không suy diễn thành thứ hạng toàn bộ Google hoặc kết quả AI Search. Bằng chứng `logs/live_serp_goal.json`.
- Đối chiếu website thật: trang chính camera là [danh mục sản phẩm](https://htd.net.vn/danh-muc-san-pham/camera-hanh-trinh-o-to/), chưa có trong danh mục bài blog của Agent. CMS transport hiện hỗ trợ draft/autosave của posts, chưa hỗ trợ bản nháp taxonomy WooCommerce. Không tự thay bằng một bài phụ hoặc sửa danh mục public. Phương án AI còn cần rà soát mục tiêu và bổ sung phạm vi trang này trước khi gọi là Agent SEO tự động đầy đủ.
- Nghiệm thu code: **507/507 PASS**, 47 module, 293,62 giây / 300 giây; 0 FAIL/ERROR/SKIPPED/TIMEOUT. Syntax 144 file và import PASS. Migration hai lần trên bản sao riêng PASS, 45 bảng. SQLite integrity OK, 0 lỗi FK; 117 đề tài, 29 sản phẩm, 856 facts, 30 drafts và 37 versions giữ số lượng; HTML 30 drafts không đổi. Cả hai sổ gửi WordPress vẫn 0 bản ghi.
- Trạng thái: **kết nối và đồng bộ LIVE đã xác minh; NOT READY FOR FULL AUTONOMOUS LIVE**. Chưa chứng minh bài mới đủ QA hoặc gửi nháp thật; không public publish; cloud chưa triển khai.

Các báo cáo bên dưới là lịch sử checkpoint trước đợt sửa này.

---

# SEO Agent — nền cloud và tự gửi nháp theo ủy quyền (09/11/2026)

Người dùng đã chọn: tự gửi WordPress draft khi đủ QA, không publish; Social chưa bật; chỉ dùng miễn phí và báo rõ phần không đáp ứng 24/7. Đây là quyền mới thay cho việc duyệt riêng từng bài trong phạm vi bản thảo tương lai. Không coi yêu cầu này là phép mua cloud hoặc dùng AI trả phí.

Đã thực hiện trên source hiện tại:

- `scripts/automation_worker.py --service --restore`: tiến trình chờ ngay cả khi STOPPED, nhận Resume từ SQLite mà không cần trình duyệt; giữ đường Windows Task Scheduler cũ, SIGTERM và giới hạn run-seconds. Không tự START ALL.
- Dockerfile bỏ seed/init và COPY toàn bộ workspace lúc build, chỉ lấy mã nguồn/cấu hình được chỉ rõ. `.dockerignore` loại secrets/env/data/backups/workbooks. Compose local bind loopback; profile cloud Linux tách web/worker, restart, persistent volume và loopback Ollama trên cùng server. Không deploy container hoặc tạo VM.
- `AgentDraftPolicy` lưu standing authorization DRAFT_ONLY riêng, site/mốc draft/actor; `AgentDraftDelivery` dùng outbox/grant riêng, không gọi approve_draft hoặc tạo APPROVED giả. Chia sẻ cơ chế draft/autosave, lease, chống trùng, kiểm tra parent/baseline và readback với luồng thủ công. Luồng thủ công cũ vẫn bắt buộc duyệt đúng như trước.
- Auto sender chỉ nhận NEW/UPDATE mới sau mốc cấp quyền; kiểm tra đủ evaluation QA 01–14 và phúc khảo cache còn hợp lệ, QA-15 NOT_APPLICABLE, hash và đích trước POST. Không sửa bài public, không publish, không tự lấy bài cũ. Pause/Stop/tắt policy/đổi site/bật cờ publish đều chặn. Timeout đối soát GET tối đa ba lần, không POST lại mù; lease dùng chung hai luồng gửi để tránh bấm trùng.
- Scheduler chỉ thêm hàng gửi nháp khi policy bật, chỉ chạy khi có bản thảo đủ điều kiện; worker dùng handler riêng. DRAFT_DELIVERED vẫn tính vào hạn mức ngày và không bị sinh lại trên dữ liệu cũ.
- UI hiển thị đúng chế độ tự gửi nháp và quyền tắt; launcher mở thẳng SEO Agent. Dashboard cũ được giữ để tra cứu, không tạo dự án mới.

Đã kích hoạt policy theo xác nhận của người dùng: **chỉ draft ID > 87**, 0 bản cũ đủ điều kiện tự gửi, 0 receipt WordPress thực trong lần bàn giao. Không POST lên WordPress để nghiệm thu. `.env` và hai cờ publish giữ nguyên; WP_READ_ONLY_MODE vẫn chặn các đường ghi thông thường, quyền DRAFT_ONLY là ngoại lệ hẹp được công bố rõ, không gọi chế độ đang bật là READ-ONLY tuyệt đối.

**494/494 test PASS trên 47 module, một lượt full 267,63 giây**, trong giới hạn 300 giây và 60 giây/module. Có 5 test worker cloud và 26 test quyền tự gửi nháp; luồng thủ công cũ 9 PASS. Syntax/import 144 file PASS; migration hai lần trên bản sao và kiểm tra Compose cấu trúc PASS. Dockerfile/port sau siết allowlist được kiểm tra lại đúng phần liên quan, không lặp full. Bằng chứng: TEST_RESULTS.md, `logs/cloud_agent_full.out.log`, `logs/cloud_agent_test_summary.json`.

Backup trước sửa: `data/backups/cloud_foundation_before_20261109_140030/`. Migration chỉ thêm `agent_wp_deliveries` và `agent_draft_grants`. Không xóa dữ liệu, nguồn fact, draft hoặc credential. Kiểm tra bảo toàn/SQLite ở `logs/cloud_agent_preservation.json`; policy activation ở `logs/cloud_agent_policy_activation.json`. Nạp lại app khi queue và lease model rảnh, lưu/khôi phục runtime; health `ok`/HTTP 200.

**Chưa hoàn thành toàn bộ Agent theo danh sách mong muốn.** Cloud thực là BLOCKED_BY_CONFIGURATION/NOT_DEPLOYED: chưa có VM miễn phí, model trên server, OAuth/credential và xác thực truy cập cloud. Tạo ảnh AI, keyword/cluster discovery động, chiến dịch 7/14/30 ngày hoàn chỉnh và Google sitemap/index workflow chưa tích hợp đầy đủ; Social OFF theo lựa chọn. Bảng khả năng/giới hạn và nguồn Google/Docker/free tier nằm ở `CLOUD_AGENT_BLUEPRINT.md`. Không cam kết top 3, index, AI citation hoặc 24/7 miễn phí. **NOT READY FOR FULL CLOUD AUTONOMY / PUBLIC LIVE.**

Các phần sau là lịch sử trước quyền gửi nháp mới.

---

# SEO Agent — chọn phương án, lập Plan và chạy công cụ (09/11/2026)

Vấn đề người dùng nêu là thiếu đường thực thi từ phương án sang Plan, không phải thiếu một câu lệnh hướng dẫn. Phiên bản trước chỉ có một danh sách bước đề xuất chung, không có nút chọn phương án; còn yêu cầu phân tích lại sau lập lịch và các câu hỏi xin phép lặp lại làm khóa toàn bộ luồng.

Đã sửa trực tiếp source:

- `request_analysis` lưu giai đoạn PROPOSAL. Giao diện có **Chọn phương án → Lập Plan** trên từng phương án. `request_execution_plan` tạo request giai đoạn EXECUTION_PLAN với snapshot mới, ID/hash phương án nguồn, lựa chọn, mục tiêu gốc và yêu cầu bổ sung. Bấm trùng dùng cùng Plan; không chạy công cụ hoặc kế thừa quyền thực hiện.
- Plan có nút điều chỉnh theo phương án đã chọn; bản sửa có hash/xác nhận riêng. Nút **Duyệt Plan & bắt đầu chạy** mới đưa các bước vào worker. Không thể gọi approve trực tiếp từ proposal. Phương án v2 có thể chuyển sang Plan v3 mà không nhập lại yêu cầu.
- Có thể nối `plan_content → generate_content` cho cùng STT qua dependency thật. Trước duyệt, kiểm tra đủ điều kiện lập lịch/config; trước viết, kiểm tra lại kế hoạch đã xác minh, lịch, đích, bằng chứng, hạn mức và reviewer. Không bỏ HOLD/MERGE/QA. Mục tiêu/phương án/điều chỉnh được truyền đến content planner, đưa vào cache key riêng và lưu chỉ dẫn để writer dùng qua cơ chế autonomous hiện có.
- Task chưa đến lịch/hết hạn mức ngày được lưu `content_wait`, PENDING, thời điểm tiếp tục và deadline tối đa 60 ngày. Không gọi provider hoặc tiêu hao attempts trong lượt chờ. Worker bỏ qua task chưa đến lượt, tiếp tục nhánh độc lập; restart giữ checkpoint. Deadline không kéo dài, checkpoint hỏng/hết hạn NOT_VERIFIED. Pause/Safe Stop/hủy giữ hiệu lực.
- Plan có nhánh thiếu cấu hình vẫn cho phép chạy nhánh độc lập đủ điều kiện; không giả thành công nhánh bị chặn. Chỉ loại câu hỏi xin phép lặp lại trong Plan sau lựa chọn phương án; giữ câu hỏi thiếu đích thật sự. Prompt không coi mục tiêu top 3/Google AI là lý do từ chối mọi công việc SEO.
- Giao diện phân biệt Phương án và Plan trong lịch sử; hiện phương án nguồn, điều chỉnh, công cụ thật, trạng thái, điều kiện và checkpoint. Giảm dòng mô tả công cụ trùng nhau. Không thay UI/module ngoài luồng Agent.

**20 test luồng Plan mới PASS; 463 test trên 45 module hoàn tất PASS** theo kết quả từng module cuối. Lượt tổng duy nhất dừng ở 300,94 giây, có test 14 lệch với launcher mới và module 41 bị timeout; không báo lượt tổng này PASS. Đã cập nhật test 14 kiểm tra đường BAT → PS1 và bind localhost thật, chạy lại riêng 5 test PASS; chỉ chạy tiếp 5 module 41–45 chưa hoàn tất, tất cả PASS. Syntax/import 141 file và migration hai lần trên bản sao PASS. Chi tiết tại `TEST_RESULTS.md`, `logs/agent_plan_test_summary.json`.

Backup trước sửa: `data/backups/agent_plan_before_20261109_115544/`. Không thay schema SQLite. `.env`/model/ngân sách/billing giữ nguyên; số hàng 117 Content Master, 856 facts, 30 drafts, 37 versions, 3 Agent requests, 7 Agent steps và HTML mọi draft không đổi. Integrity OK, FK 0 lỗi. Bằng chứng `logs/agent_plan_preservation.json`, `logs/agent_plan_source_manifest.json`.

Nạp lại app chỉ sau khi xác minh không có task đang chạy/chờ, lưu và khôi phục runtime RUNNING/scheduler=1. Lần mở đầu gặp lỗi socket Windows WinError 64; đã mở lại đúng server rảnh bằng lệnh khởi động hiện có, health `ok`/HTTP 200. Không sửa thư viện/vendor hoặc ngắt tác vụ có lease hợp lệ. Không tự chọn phương án, tạo Plan mới hay thực hiện yêu cầu đang lưu trong DB sản xuất.

Test dùng mock/DB riêng, không gọi Ollama/Google/Groq/SerpApi hoặc WordPress WRITE thật. Mock QA không chứng minh bài thật đã đạt. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false; duyệt Plan không cấp quyền gửi WordPress. Không bảo đảm xếp hạng hoặc thêm chức năng ngoài allowlist. **NOT READY FOR LIVE** khi các bằng chứng QA/deployment thật còn thiếu.

Các phần sau là lịch sử trước phiên bản Plan này.

---

# SEO Agent — sửa công cụ, điều kiện đề tài và phạm vi thực thi (09/11/2026)

**Lỗi đã xác định:** kế hoạch camera hành trình dùng `generate_content` cho cả bước kiểm tra trang/ảnh, chọn 65 đang MERGE_REVIEW, 98/99 đang HOLD và 66/71 chưa đến lịch. Các dependency sau bị chặn đúng; lỗi nằm ở việc Agent đề xuất kế hoạch không đáp ứng điều kiện thực thi, không phải lý do để bỏ QA hoặc ép viết bài.

Đã sửa trực tiếp source:

- `services/agent_contracts.py`: kiểm kê điều kiện từ SQLite; phân biệt HOLD/MERGE_REVIEW/chưa có lịch/chưa đến hạn/thiếu tín hiệu/thiếu URL/hết hạn mức/chờ QA/READY. Không tạo URL giả cho đề tài HOLD thiếu đích. Tên/lý do từng bước do server gắn theo công cụ và đích thật; loại viết trùng, giữ dependency hoặc từ chối nếu gộp sẽ mất rào chắn.
- `services/seo_agent.py`: ngữ cảnh ưu tiên từ khóa liên quan, có trạng thái/ngày đến hạn/hạn mức; schema chỉ đưa vào writer các đề tài READY. `plan_content` bắt buộc chọn tối đa 2 STT đủ điều kiện. Kiểm tra lại trước xác nhận và dispatch; đổi từ khóa/hành động/URL hoặc mất điều kiện thì chặn. Không hứa top 3 hoặc AI Google. Giữ giới hạn công cụ, hash, lease và quyền duyệt WordPress độc lập.
- `services/autonomous_planner.py` / `services/autonomous_seo.py`: lọc ID được duyệt trước LIMIT của ứng viên và việc đến hạn; lịch/cache chỉ trong phạm vi được chọn. Kết quả AI thiếu đề tài đã chọn không được báo SUCCESS. Không tự thay đề tài, không ép lịch về hôm nay hay bỏ HOLD/MERGE/QA. Chuẩn hóa đọc cache URL có/không dấu `/` cuối cho kiểm tra UPDATE nhất quán.
- `pages/01_SEO_Agent.py`: hiển thị điều kiện viết tại lúc phân tích, lý do thiếu trước nút thực hiện và nút **Phân tích lại yêu cầu này**. Kế hoạch hợp đồng cũ chỉ còn là lịch sử; không tự kế thừa xác nhận, không thực thi lại sau nâng cấp. Giữ màu/chữ đã sửa.

Lập lịch chưa phải viết bài: sau khi lưu lịch, phân tích lại để kiểm tra điều kiện viết và xác nhận kế hoạch tương ứng. Đây là giới hạn hiện tại, không báo đã hoàn thành toàn bộ yêu cầu nội dung khi mới lập lịch. Có thể audit URL hiện có và lập lại lịch các đề tài đủ bằng chứng; phần chưa hỗ trợ phải nêu rõ.

Backup SQLite/source trước sửa: `data/backups/agent_contract_before_20261108_154432/`. Đã đối chiếu giữ nguyên số hàng Content Master/product facts/drafts/versions/approval/Agent/delivery và toàn bộ HTML 30 bản thảo; integrity OK, FK 0 lỗi. `.env` khớp hash bảo vệ trước đó. Bằng chứng: `logs/agent_contract_preservation.json`, `logs/agent_contract_data_verification.json`, `logs/agent_contract_current_readiness.json`. Không chỉnh lịch/dữ liệu sản xuất hoặc tự tạo kế hoạch/xác nhận mới trong DB thật. Streamlit mở lại và health HTTP 200 tại localhost:8501.

Kiểm thử mock dùng DB tách biệt, chặn network: **443/443 PASS, 44 module, một lượt full 274,94 giây**, giới hạn 60 giây/module và 300 giây toàn bộ; không failure/error/skipped/timeout. Syntax/import 139 file và migration trên bản sao PASS. Bằng chứng đầy đủ tại `TEST_RESULTS.md`. Lượt test ban đầu có 3 failure: test cấu hình cần chuyển kỳ vọng sang chặn trước consent, fixture viết bài cần đủ điều kiện thực, và hai module AppTest chạy chung bị chia sẻ DB. Đã sửa fixture/kỳ vọng phù hợp hành vi yêu cầu và chạy module riêng; không nới điều kiện source để test xanh.

Giữ `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`. Không gọi API cloud/Ollama thật để nghiệm thu lần này, không tạo/gửi WordPress draft hoặc publish. Mock QA không phải bằng chứng QA bài thật; QA-15 chưa PASS trước deployment. **NOT READY FOR LIVE**. Không đóng gói thêm dữ liệu riêng hoặc credential.

Các phần sau là lịch sử checkpoint trước.

---

# SEO Agent — khắc phục OLLAMA_BUSY bằng hàng chờ bền vững (2026-11-08)

Nguyên nhân thực tế: một tác vụ SEO đang giữ lease Ollama hợp lệ để viết bài; Agent chạy đồng thời và nhận OLLAMA_BUSY trước khi gửi prompt, nhưng chuyển thành lỗi kết thúc. Không phải thiếu credential hoặc model. Không xóa lease hợp lệ, không ngắt bài đang viết. Đợi tác vụ cũ hoàn tất rồi mới nạp lại ứng dụng.

Đã thêm kiểm tra lượt trước khi worker nhận yêu cầu Agent. Khi bận, lưu WAITING_FOR_OLLAMA trong request và checkpoint `ollama_wait` trong job; không gọi metadata/model, không giữ token, không tăng attempts, nhường worker cho tác vụ độc lập. Kiểm tra lại sau 5 giây; khi có lượt dùng đúng yêu cầu/job cũ. Tranh chấp phát sinh sau claim cũng chuyển về PENDING và hoàn lại riêng lượt claim chưa gọi AI. Thời hạn chờ tuyệt đối 30 phút lưu trong SQLite, không kéo dài sau restart. Hết hạn/checkpoint hỏng thì NOT_VERIFIED, không thử vô hạn. Pause/Safe Stop/hủy và fencing owner vẫn giữ hiệu lực.

Connector không còn ghi BUSY thành lỗi kết nối hay xóa lease của tác vụ khác. UI hiển thị **Đang chờ lượt Ollama**, không yêu cầu sửa API key. Với lỗi BUSY lịch sử, có nút đưa đúng yêu cầu vào hàng chờ; chỉ cho phép khi chưa có usage/plan/execution, ghi audit và chống bấm trùng. Timeout/kết quả chưa rõ mức tiêu thụ không được tự gọi lại.

**426 test chức năng PASS trên 43 module**, 0 failure/error/skip trong JUnit sau khi hoàn tất các module và chạy lại phần bị ảnh hưởng bởi lần khóa ID cuối. Lượt hồi quy tổng bị giới hạn 300 giây: 39 module đầu PASS, module 40 chưa chạy xong. Chỉ chạy tiếp 4 module 40–43 với timeout 60 giây/module; tất cả PASS. Sau bổ sung schema ID, chỉ chạy lại module Agent 42 (32 PASS) và queue 43 (17 PASS), không chạy lại toàn bộ. Không báo lượt tổng ban đầu PASS. Có 17 test hàng chờ mới và 1 test schema ID; syntax/import 137 file PASS. Bằng chứng: `logs/agent_busy_test_summary.json`, `logs/agent_busy_full_regression.out.log`, `logs/agent_busy_remaining_test_*.out.log`, `logs/agent_busy_final_test_*.out.log`, `logs/agent_busy_targeted.xml`.

Replay mock trên bản sao dữ liệu thật: giữ nguyên yêu cầu/ngữ cảnh, chờ rồi PLAN_READY, không thay bản thảo/approval và không tạo bước thực thi. Bằng chứng `logs/agent_busy_private_replay.json`. Không sao chép kết quả mock vào DB thật. Backup trước sửa ở `data/backups/agent_busy_before_20261108_150347/`.

Đã khôi phục đúng yêu cầu camera hành trình đang lỗi vào cùng job, không tạo yêu cầu mới. Runtime/scheduler được khôi phục theo trạng thái trước khi nạp lại app; tiến trình cũ chỉ dừng sau khi xác minh không còn job RUNNING. Lượt khôi phục thực tế chỉ được phép gọi Ollama localhost, chặn cloud và không thực thi kế hoạch. Kết quả thật ghi tại `logs/agent_busy_actual_analysis_result.json` khi hoàn tất, không suy diễn PLAN_READY trước kết quả.

Kiểm chứng thật phát hiện thêm model chọn ID ngoài danh mục; validator đã chặn trước khi thực hiện bất kỳ bước nào. Đã khóa enum ID theo đúng `pages`/`topics` của ngữ cảnh, bỏ công cụ cần ID nếu danh mục trống. Không tự đổi sang URL/đề tài khác. Sau sửa schema, chạy thêm đúng một lượt phân tích cho cùng request; job phân tích trước và **3.986 token thực đã dùng** được giữ nguyên, có audit `REANALYZE_AFTER_TARGET_SCHEMA_FIX`. Đây là lượt phân tích bổ sung sau sửa có consumption đã biết, không coi là retry BUSY miễn token. Không kế thừa quyền thực hiện hoặc duyệt WordPress.

**Nghiệm thu thực tế cuối:** yêu cầu camera hành trình đã **PLAN_READY**, job COMPLETED, hash kế hoạch và toàn bộ ID hợp lệ. Có 3 bước đề xuất; **0 bước được thực hiện**, chưa xác nhận kế hoạch, chưa duyệt WordPress. Lượt Ollama cuối ghi nhận 3.737 token, API cost $0. Giữ nguyên một request/ngữ cảnh; lịch sử job trước và consumption không bị xóa. Xem `logs/agent_busy_actual_analysis_result.json` và `logs/agent_busy_delivery_verification.json`. Đã đối chiếu giữ nguyên HTML của 28 bản thảo trước sửa; 2 bản thảo bổ sung do tác vụ có sẵn hoàn tất bình thường. SQLite integrity OK, FK 0 lỗi, .env/cờ read-only giữ nguyên.

Giữ nguyên .env, provider/model, ngân sách, dữ liệu và QA/Approval Gate. Không gửi WordPress hoặc bật WRITE. Không dùng bản sửa hàng chờ để kết luận READY FOR LIVE nếu QA thật còn chờ. Không tạo thêm ZIP trong lần sửa này.

Các phần sau là lịch sử checkpoint trước.

---

# SEO Agent: phân tích vấn đề và thực hiện theo xác nhận — 2026-11-08

**408/408 test PASS**, 42 module, một lượt full regression 254,09 giây; 0 FAIL/ERROR/SKIPPED/TIMEOUT. Module Agent mới: 31 PASS, gồm Streamlit AppTest. Luồng thật bằng Ollama local trên bản sao SQLite: phân tích PLAN_READY sau 33,83 giây, không có step thực thi trước xác nhận; sau xác nhận thử nghiệm, inspect COMPLETED. Cloud API và WordPress WRITE: không gọi. Chi tiết bằng chứng trong `logs/agent_full_regression.out.log`, `logs/regression_test_42_seo_agent.xml`, `logs/agent_local_acceptance_strict.out.log` và `scratch/agent_validation/result.json` (tài liệu nội bộ, không đóng gói dữ liệu riêng).

Thêm **AUTOMATION → SEO Agent** với yêu cầu ngôn ngữ tự nhiên, phân tích tiếng Việt, phương án có giới hạn, kế hoạch từng bước và nút **Thực hiện kế hoạch**. Có phạm vi công cụ theo yêu cầu, yêu cầu bổ sung, lịch sử SQLite và tiến độ tự cập nhật 3 giây. Dùng Ollama local hiện có cho phân tích; không fallback sang cloud trả phí. Agent chỉ gọi các công cụ SEO được hỗ trợ, không thực thi mã/shell hoặc sửa tài khoản.

Quyền thực hiện gắn hash của yêu cầu, ngữ cảnh và kế hoạch. Trước từng bước kiểm tra lại hash, phạm vi, ID/URL, quan hệ phụ thuộc, job binding và lease. Xác nhận hai lần không tạo việc trùng. Phạm vi khóa cả enum công cụ lẫn schema tham số riêng từng công cụ, rồi kiểm tra lại phía Python. Các thử local đầu phát hiện model hỏi thêm hoặc đề xuất ngoài yêu cầu/đưa tham số thừa; không có công cụ nào được thực thi trong các lần đó. Đã thêm phạm vi rõ ràng và schema chặt, lần nghiệm thu local cuối đạt; không coi model free là luôn hiểu đúng. Người dùng vẫn phải xem kế hoạch trước khi thực hiện.

Dùng worker, SQLite queue, heartbeat, Pause/Resume/Safe Stop hiện có. Hủy chỉ dừng bước chưa chạy, không hứa hủy tức thì một HTTP đang gọi. Bước Agent có một lần tự chạy; crash không tự phát lại thao tác có mức tiêu thụ chưa biết. GSC SUCCESS/GA4 FAILED vẫn giữ PARTIAL và chạy nhánh chấm điểm chỉ cần GSC. Viết nội dung chỉ chọn đúng tối đa 2 đề tài được duyệt trong kế hoạch đã lưu/đến hạn, không tự thay đề tài. Giữ toàn bộ QA/Approval Gate. Xác nhận kế hoạch không cấp quyền duyệt/gửi bài WordPress.

Backup trước sửa: `data/backups/agent_before_20261108_140101/` có source ZIP và SQLite nhất quán. Migration chỉ thêm `agent_requests` / `agent_steps`; khởi tạo hai lần trên bản sao, integrity OK, foreign_key_check 0, 41 bảng cũ giữ nguyên mọi hàng ngoài metadata websites. Không thay `.env`, key, model, gói/billing hoặc ngân sách. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. Không sao chép kế hoạch/xác nhận thử nghiệm từ DB riêng vào DB thật.

Các công cụ cloud/GSC/GA4/SERP/QA được kiểm thử bằng mock. Không kiểm thử LIVE API hoặc WP WRITE; các bước này **SKIPPED theo phạm vi**, không phải bằng chứng thành công LIVE. Ollama local vẫn có giới hạn chất lượng/tốc độ; danh mục ngữ cảnh có giới hạn, thiếu ID phải hỏi hoặc báo ngoài khả năng. **NOT READY FOR LIVE** nếu reviewer thật/cấu hình/bằng chứng nghiệm thu LIVE còn thiếu.

Hướng dẫn sử dụng hiện tại ở đầu `WORKFLOW_CURRENT.md`. Checkpoint sạch: `htd-seo-ai-command-center-v5-seo-agent-checkpoint.zip`.

Các phần sau là lịch sử checkpoint trước.

---

# Groq Free: phúc khảo từng phần, checkpoint và tiếp tục QA — 2026-11-07

**376/376 test PASS**, 41 module, một lượt full regression 202,44 giây; 0 FAIL, ERROR, SKIPPED hoặc TIMEOUT. Syntax/import offline 132 file PASS. Source Python khớp manifest sau full run. Test mới module 41: 30 PASS; các test reviewer/repair trước đó giữ nguyên kết quả. Không gọi Groq/Gemini/Google/SerpApi thật để kiểm thử.

## Kết quả và phạm vi

Theo xác nhận người dùng rằng các tài khoản đều Free, đã bật `GROQ_FREE_REVIEW_MODE=true`. Không nâng gói, thêm thẻ, bật billing hoặc đổi provider/model. Ollama vẫn lập kế hoạch/viết; Groq vẫn phúc khảo độc lập. Các cờ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false và WP_ALLOW_DIRECT_PUBLISH=false được giữ nguyên. Không tự tạo WordPress Draft hoặc publish.

Thay đường QA Groq Free gửi toàn bộ evidence quá lớn bằng phúc khảo có phạm vi rõ ràng: toàn bộ HTML gốc được phủ bởi các khoảng ký tự liên tiếp có ngữ cảnh chồng lấn; từng khoảng phải được đối chiếu với đầy đủ facts của từng sản phẩm liên quan. Không bỏ chữ, ảnh/link, comment hoặc thông số. Bảng tham chiếu nén facts không mất trường product/category/name/value/source/sheet/cell. Mỗi request mang hash nội dung, hash evidence/phạm vi và outline toàn bài. PASS toàn bài chỉ được ghép khi mọi ô của ma trận khoảng nội dung × sản phẩm đều có kết quả PASS độc lập hợp lệ; thiếu một phần, hết hạn hoặc sai hash đều chặn proof/duyệt. FAIL có trích dẫn thật có thể chặn sớm; không coi FAIL là PASS hay review đầy đủ.

Tokenizer GPT-OSS chạy offline bằng tiktoken 0.12.0, asset o200k_harmony công khai kèm MIT license và BPE SHA256 được xác minh. Đếm message sau parse và schema, cộng dự phòng framing và completion/reasoning cap 1.024. Client giới hạn 8.000 token/gói, có khoảng dư khi chia ranh giới; không khẳng định quota tài khoản thật chắc chắn bằng con số này. Model ngoài GPT-OSS được chặn nếu chưa có tokenizer phù hợp. Không tự gọi dịch vụ đếm token bên ngoài hoặc tải encoding lúc chạy.

Đã bổ sung cache/checkpoint `qa_review_parts` với hash/model/credential fingerprint/giao thức, attempts, thời điểm retry, expiry và reservation ID. Cache phần tối đa 7 ngày, proof cuối chịu TTL cấu hình và expiry của phần; sửa nội dung/facts/model/key làm đổi binding. Lease Groq Free dùng chung SQLite giới hạn khoảng một request mỗi 65 giây và tiếp tục sau restart. 429 tôn trọng Retry-After/quota ngày, chờ thay vì tiêu hao ba lượt sinh nội dung. Lỗi thực tối đa ba lần/part; 413 không bị tự gửi lại liên tục. Không có vòng lặp sleep vô hạn hoặc scheduler mới trên Streamlit rerun.

Nút **Tiếp tục QA bản thảo đã lưu** trên Automation Center kích hoạt job/lịch tiếp tục QA, không chạy lại đồng bộ hay tạo bài mới. Scheduler kiểm tra mỗi phút, chỉ tiếp tục sau khi được người dùng kích hoạt hoặc khi một lượt QA do người dùng khởi động đã bắt đầu. Pause/Safe Stop vẫn chặn lượt mới. QA lỗi thật có thể dùng cơ chế sửa bản thảo hiện có, giữ version; đã bổ sung giới hạn sửa tối đa ba lần/draft xuyên các lần resume. Job cha chỉ được cập nhật từ kết quả QA thực; chỉ proof hợp lệ mới vào Approval Gate. QA-15 vẫn không PASS trước deployment.

## Ngân sách

Giữ nguyên giới hạn 500.000 token/ngày và mọi dòng reservation lịch sử, gồm 312.897 token QA cũ. Không tự nâng budget hoặc xóa lịch sử để vượt chặn. Lượt mới giữ chỗ theo tokenizer; chỉ usage hợp lệ do provider báo mới giải phóng phần đặt dư. Request mới bị từ chối trước sinh nội dung (401/403/413/429) giải phóng allocation mới và ghi audit; đó không phải xác nhận hóa đơn hay token thực đã xử lý. Timeout/consumption không rõ giữ reservation bảo thủ. QA Free mới không reserve USD; billing thực do gói tài khoản nhà cung cấp quyết định. Ollama vẫn dùng điện/RAM/GPU, SerpApi có quota riêng.

Với dữ liệu hiện tại, #84 có 36 phần và #85 có 30 phần. Tổng 66 phạm vi review khác nhau; không phải viết lại 66 lần. Free quota và budget cũ có thể làm quá trình phải chờ sang ngày khác. Không cam kết đạt QA hoặc xong trong ngày; không bỏ bằng chứng để chạy nhanh hay đổi sang paid.

## Bằng chứng kiểm thử

Module 41 kiểm tra phủ toàn bộ HTML/facts không mất trường; giới hạn request; checkpoint/restart/cache; rate lease; credential/budget/pause; HTTP lỗi, timeout/JSON/hash/quote sai; proof thiếu phần/hỏng; usage mới và lịch sử; giới hạn ba lần; schedule dedup; recovery không viết mới/WP; fake PASS bị chặn; sửa đồng thời không vào duyệt; giới hạn repair xuyên restart; AppTest chỉ kích hoạt sau click. Các nhóm liên quan ban đầu 21/28/32 đều PASS.

Replay riêng trên bản sao SQLite của hai bài, Groq HTTP mock: hoàn tất 66 phần, chạy lại pipeline QA thật và đưa #84/#85 vào Approval Gate PENDING, HTML không đổi, không có WP delivery, SQLite integrity OK. Kết quả PASS này chỉ tồn tại ở bản sao private; **không copy proof/approval mock vào production**. Lần replay đầu phát hiện báo quá lớn tại ranh giới do token hash thay đổi; đã thêm margin, kiểm tra lại gói và replay cuối PASS. Log đầu được giữ nguyên, không sửa thành PASS.

Migration đã kiểm tra hai lần trên bản sao rồi áp dụng additive: tạo qa_review_parts, giữ nguyên từng row nội dung, facts, draft/version, QA, ledger và approval. Backup trước sửa: data/backups/groq_free_before_20261107_162315/, source checkpoint + SQLite và .env cũ lưu nội bộ. .env chỉ thêm/đổi cờ Free mode; credential, writer/model, WP và ngân sách giữ nguyên. App restart khi idle, health localhost 200 ok. Recovery production chưa được arm và chưa gọi reviewer thật trong phiên này; người dùng bấm nút mới để bắt đầu.

**NOT READY FOR LIVE**: software/mock checks PASS, nhưng các phần QA thật cho hai bài vẫn chưa hoàn tất. Không đổi trạng thái cũ thành PASS để bỏ chặn. Hướng dẫn hiện tại ở WORKFLOW_CURRENT.md và README_WINDOWS.md.

Bằng chứng: logs/groq_free_full_regression.out.log, logs/regression_test_*.xml, logs/groq_free_test_summary.json, logs/groq_free_verified_source.json, logs/groq_free_private_replay_final.out.log, logs/groq_free_private_replay.json, logs/groq_free_delivery_verification.json. Checkpoint sạch: htd-seo-ai-command-center-v5-groq-free-qa-checkpoint.zip; loại credential/.env, SQLite/dữ liệu riêng, log, scratch, exports, venv; chỉ thêm tokenizer công khai có hash/license.

Các phần sau là lịch sử checkpoint trước.

---

# Chẩn đoán workflow dừng ở QA và sửa thông báo — 2026-11-07 16:04

Workflow do người dùng kích hoạt đã đồng bộ GSC/GA4, đọc website, kiểm tra kỹ thuật/đối thủ và chấm cơ hội thành công. Ollama lập 25 mục kế hoạch VERIFIED và tạo hai bản thảo: #84 VF3 (2.115 từ), #85 VF5 (1.854 từ). Bước nội dung kết thúc NOT_VERIFIED, không có job đang chạy hoặc bài đủ điều kiện duyệt. Không phải lỗi Gemini 403 cũ.

Chặn thực tế tại QA-14: #84 có independent_review NOT_VERIFIED / HTTP_413; #85 NOT_VERIFIED / BUDGET_EXCEEDED. Gói evidence của #84 chứa 332 facts thuộc 9 sản phẩm, khoảng 133.456 byte JSON (chưa gồm article 19.617 byte); #85 là 352 facts/10 sản phẩm, khoảng 141.864 byte. Theo Groq, HTTP 413 là request body quá lớn: https://console.groq.com/docs/errors . Không suy diễn chính xác quota tài khoản từ bảng quota công khai.

Tại thời điểm đọc, ledger có 312.897 token QA14_RESERVATION, tổng sử dụng/dự phòng 369.711/500.000 token nội bộ; yêu cầu #85 cần giữ chỗ khoảng 162.415 token nên bị chặn. Đây là reservation bảo thủ theo byte, không phải token thực đã được Groq xử lý hoặc hóa đơn. Không tăng budget, không hoàn/ghi đè reservation cũ, không bật billing hoặc đổi model/reviewer.

Đã sửa lỗi hiển thị trong services/workflow_status.py, ui/workflow_visuals.py, ui/workflow_monitor.py: dùng checkpoint/draft QA của đúng job hiện tại để hiển thị **Bản thảo đang chờ QA**, số bài đã lưu và bảng nguyên nhân từng bài trong Chẩn đoán. Không còn mô tả sai là chưa có kế hoạch khi đã lưu draft. Không lẫn blocker job cũ vào job mới, không che tác vụ đang viết, heartbeat stale hoặc trạng thái Pause/Safe Stop. Refresh chỉ đọc, không gọi lại QA hoặc tạo proof/approval.

**60 test liên quan PASS**: module 36: 9; 37: 16; 39: 30; mới 40: 5. Syntax/import offline 128 file PASS. Test mới ban đầu thiếu cột NOT NULL của fixture SQLite, đã sửa đủ theo schema trong giới hạn ba lượt; không đổi constraint hoặc giảm QA. Không chạy lại full regression; baseline hiệu lực trước là 341 test, không gán kết quả cũ thành full regression mới.

Backup source/SQLite: data/backups/qa_status_before_20261107_155948/. SQLite integrity OK, bản thảo, kế hoạch, kết quả QA, ledger và approval giữ nguyên. App restart khi không có job active, health localhost 200 ok. Phiên chẩn đoán này không gọi API Google/Groq/SerpApi/Ollama, không bấm START ALL, không ghi WordPress. WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false.

**BLOCKED ở phúc khảo QA-14 / NOT READY FOR LIVE.** Bản sửa này sửa chẩn đoán/hiển thị, chưa giải quyết gói dữ liệu quá lớn hoặc ngân sách. Cần xử lý đóng gói/chia yêu cầu phúc khảo mà bảo toàn nội dung, evidence và bằng chứng review trước khi có thể duyệt. Không nên START ALL lặp để cố vượt chặn; hai bản thảo đã được lưu.

Bằng chứng: logs/qa_status_36.xml, qa_status_37.xml, qa_status_39.xml, qa_status_40.xml, qa_status_verified_source.json, qa_status_delivery_verification.json. Checkpoint sạch: htd-seo-ai-command-center-v5-qa-status-checkpoint.zip. Phần dưới là lịch sử checkpoint trước.

---

# Tích hợp Ollama local, giữ Gemini dự phòng — 2026-11-07

**Kết quả cuối hiệu lực: 341/341 test PASS**, 39 module. Full regression chạy đúng một lần (249,14 giây): 340 PASS, 1 FAIL do nhãn thông báo Gemini bị đổi thành AI. Đã sửa thông báo theo provider và chạy lại 4 module ảnh hưởng 36–39: 71 PASS; không chạy lại toàn bộ. Bằng chứng raw full run vẫn giữ FAIL, không sửa log thành công giả. Test mới ban đầu có một lỗi mock thay lớp bằng MagicMock làm hỏng isinstance; sửa fixture transport, không giảm điều kiện ứng dụng. 30 test mới cuối đều PASS.

## Thay đổi được nghiệm thu

Writer chọn rõ `WRITER_PROVIDER=ollama|gemini`. Lập kế hoạch, viết và sửa bài dùng Ollama khi được chọn; Gemini key/model/lịch sử lỗi giữ nguyên. Không fallback cloud hoặc tự tải model. Kết nối pin localhost, bỏ proxy môi trường, không redirect; từ chối endpoint ngoài máy và model có metadata remote/cloud trước khi gửi prompt.

Kết quả Ollama mang nhãn LOCAL_OLLAMA, chỉ dùng khi done=true, done_reason=stop, model khớp, nội dung không rỗng và usage hợp lệ. JSON kế hoạch có schema và kiểm tra ID/URL/action/ngày từ nguồn. Rỗng, cắt, timeout, thiếu model/context hoặc ngân sách trả NOT_VERIFIED/BLOCKED; không sinh bài deterministic fallback. Cache có provider/model digest/context/output/phiên xác minh; task giữ ID ổn định. Một lease SQLite giới hạn một request Ollama của tool trên cùng DB. Token reserve nguyên tử và ghi usage thực khi hoàn tất; API cost local bằng 0, lỗi giữ reservation bảo thủ. Groq/SERP vẫn có quota/chi phí riêng; không tuyên bố toàn bộ hệ thống miễn phí vô hạn.

Giữ 15 lớp QA: Groq phúc khảo QA-14; chưa có review thật vẫn PENDING/NOT_VERIFIED; QA-15 không PASS trước deployment. QA fail/rỗng không vào Approval Gate. WordPress không đổi code hay quyền: WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. Chỉ người dùng duyệt mới gửi draft/revision theo quyền đã có.

Connections có nút kiểm tra tạo nội dung Ollama local, chỉ gọi sau click. START ALL nạp lại cấu hình writer; polling chỉ đọc SQLite. Trang AI Writer hiển thị nguyên nhân khi local generation chưa xác minh. Giao diện tiến độ phân biệt lỗi Gemini thuộc lịch sử với writer Ollama đang chọn; không đổi job cũ thành SUCCESS.

## Bằng chứng

Syntax/import offline 127 file PASS; migration chạy init_db hai lần trên bản sao checkpoint, dữ liệu bảo vệ và integrity PASS. START ALL đến Approval Gate có mock Ollama transport và Groq reviewer, cả GA4 thành công và GA4 lỗi một phần đều PASS. Test bao gồm provider switch/cache/model digest, budget, lease, timeout, HTTP/JSON/metadata sai, cloud rejection, nguồn không bị bịa, local HTML thật qua ContentGenerator, không fallback khi lỗi và AppTest chỉ gọi probe sau click. Full giữ các test scheduler/restart, sync/watermark, QA/read-only và Streamlit trước đây.

Chạy Ollama thật chỉ trên localhost: model qwen3:4b-instruct đã cài; câu hỏi SEO ngắn PASS (11,34 giây, 34 prompt + 37 output token). Lập kế hoạch trên bản sao SQLite PASS: 7 mục hợp lệ, 97,84 giây. Không tạo kế hoạch/bài trong production để kiểm thử.

Bài dài local trên SQLite copy: lần đầu TIMEOUT 600,11s, không lưu draft/fallback; sau cấu hình runtime, lần hai **PASS tạo HTML 2.315 từ / 558,07s (9 phút 18 giây)**, giữ 5 ảnh từ snapshot có sẵn. Không tải ảnh từ mạng để kiểm thử. Đây là bằng chứng generation hoàn tất, **chưa phải QA-14 PASS**. Hai lần thử hữu hạn, không vượt giới hạn ba vòng; không sửa/giảm QA để làm bài đạt. Production chỉ chạy probe OK ngắn: **PASS 3,89s**, ghi usage local và trạng thái kết nối, không tạo bài/plan/approval hoặc gọi cloud.

Máy có RTX 3050 Laptop 4 GB VRAM. Đã cấu hình user environment cho Ollama: OLLAMA_FLASH_ATTENTION=1, OLLAMA_KV_CACHE_TYPE=q8_0, OLLAMA_NUM_PARALLEL=1, lưu giá trị cũ tại logs/ollama_runtime_before.json và restart đúng process Ollama khi workflow rảnh. Đây là cấu hình runtime áp dụng toàn bộ model của Ollama, có thể ảnh hưởng nhỏ đến độ chính xác do nén KV; QA không hạ chuẩn. Theo tài liệu chính thức: https://docs.ollama.com/faq#how-can-i-set-the-quantization-type-for-the-kv-cache . Không đổi model weights, không tải model hoặc bật billing.

## Dữ liệu và vận hành

Backup trước sửa: data/backups/ollama_before_20261107_145543/ gồm source checkpoint, SQLite nhất quán và bản .env trước chuyển provider (chỉ lưu nội bộ, không vào ZIP). .env chỉ thêm/đổi 6 giá trị writer/Ollama; credential và mọi cấu hình khác được đối chiếu giữ nguyên. Nội dung, sản phẩm/facts, task, draft/version, workflow, metric/watermark/coverage, plan, approval và WP deliveries khớp backup trước kiểm tra kết nối production. Không đổi schema. Các metadata init_db/lease và bản ghi kiểm tra local được ghi rõ trong delivery verification.

App đã restart khi không có job active, localhost:8501 health 200 ok. Không bấm START ALL để kiểm thử cloud; Google/Groq/SerpApi chỉ mock. Không gửi bài WordPress. Mở Connections để xem writer đang chọn, Automation Center để START ALL và theo dõi công đoạn Bài viết; bài đủ QA sẽ chờ bạn duyệt. Hướng dẫn trong WORKFLOW_CURRENT.md, WORKFLOW_CURRENT.mmd, README_WINDOWS.md.

**NOT READY FOR LIVE**: chưa kiểm chứng một bài hoàn chỉnh qua reviewer Groq thật và toàn workflow thật. Không suy diễn PASS mock thành nội dung đã được phúc khảo hoặc live deployment thành công.

Bằng chứng: logs/ollama_full_regression.out.log, logs/ollama_final_36.xml đến ollama_final_39.xml, logs/ollama_effective_test_results.json, logs/ollama_final_source.json, logs/ollama_local_*smoke.json, logs/ollama_local_article_tuned.json, logs/ollama_delivery_verification.json. Checkpoint sạch: htd-seo-ai-command-center-v5-ollama-local-writer-checkpoint.zip; không chứa credential, .env, SQLite, dữ liệu riêng, log, exports, scratch hoặc venv.

Các phần sau là lịch sử checkpoint trước.

---

# Khắc phục cấu hình và phục hồi Gemini — 2026-11-07

**311/311 test PASS**, 38 module, full regression một lần trong 171,51 giây. 0 FAIL, ERROR, SKIPPED, TIMEOUT. Syntax 124 file và import core/connector/service/UI offline PASS. Manifest source giữ nguyên sau test.

## Lỗi và thay đổi

Bằng chứng API đã có ghi nhận lúc 11:38:25 UTC+7: HTTP 403 / GEMINI_FREE_TIER_UNAVAILABLE. Google từ chối free tier của project; đây không phải lỗi GSC/GA4 hoặc vòng xoay giao diện. Không có bài mới từ lần lập kế hoạch bị chặn.

Sửa phần kiểm tra kết nối trước đây chỉ đọc metadata model: nút **Connections → 4. Gemini → Xác minh quyền tạo nội dung Gemini** nay thực hiện một yêu cầu generateContent ngắn, chỉ khi người dùng bấm. Yêu cầu dùng header xác thực, timeout hữu hạn, lease chống bấm đồng thời, reservation token/chi phí và kiểm tra ngân sách. Không gửi dữ liệu website/GSC/GA4; không tạo bài hay chứng nhận QA. Không coi lỗi, JSON sai, timeout hoặc nội dung rỗng là sẵn sàng. Reservation là giới hạn nội bộ bảo thủ, không phải hóa đơn thực của Google.

Cấu hình GEMINI_API_KEY và GEMINI_MODEL_NAME trong .env được nạp lại khi vào Connections hoặc bấm START ALL, hỗ trợ UTF-8 BOM và tiền tố models/. Model không hợp lệ bị chặn trước khi áp dụng cả key/model. Không nạp lại các cờ WordPress/quyền riêng tư. Test offline không đọc .env thật.

Cache lập kế hoạch gắn với hash nội dung, model, dấu vân tay credential và phiên xác minh thành công. Đổi key/model không mắc cooldown lỗi cũ; xác minh thành công bằng cùng key cho phép thử kế hoạch lại ngay. ID task ổn định, không nhân đôi. Lỗi quyền/credential/model cố định chặn gọi AI lặp và reservation vô ích; cần sửa cấu hình rồi xác minh thật. Giao diện phân biệt cấu hình đã đổi, quyền đã xác minh và workflow cũ chưa chạy lại; không sửa lịch sử job thành SUCCESS.

Đã gắn dấu vân tay không thể hiện key vào bản ghi 403 có sẵn sau khi đối chiếu model và thời điểm .env trước lỗi. Không xóa lỗi, kế hoạch hay dữ liệu. Dấu vân tay chỉ lưu nội bộ SQLite, không vào ZIP.

## Kiểm chứng và bàn giao

16 test mới mock: quyền bị chặn qua cooldown/dữ liệu mới; cache không vượt chặn; đổi key và xác minh cùng key; metadata 200 nhưng generateContent 403; thiếu key/budget, timeout, JSON sai, rỗng; lease; reload BOM, atomic validation, bảo vệ offline; trạng thái UI và gọi API chỉ sau click. Nhóm liên quan ban đầu 41 PASS; module mới cuối 16 PASS. Full 311 PASS bao gồm luồng START ALL, scheduler/restart, partial sync, competitor, QA/approval, WordPress read-only và Streamlit AppTests/recorder cũ. Không có lỗi test cần vòng sửa sau full run.

Backup trước sửa: data/backups/gemini_recovery_before_20261107_114803/. SQLite integrity OK. Nội dung, facts, task/draft/version, workflow, metric/watermark/coverage, plan và biên nhận WP khớp từng row với backup. Không đổi schema/migration. Các cờ vẫn WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false; người dùng duyệt mới được gửi draft/revision theo quyền đã chọn.

Đã restart Streamlit sau khi không có job active; health localhost:8501 trả 200 ok. Không bấm START ALL hoặc dùng API thật để kiểm thử; không đổi .env, provider, billing, quyền WP hoặc publish bài. Log Streamlit còn cảnh báo use_container_width đã có từ trước, không phải lỗi Gemini.

Bằng chứng: logs/gemini_recovery_full_regression.out.log, logs/regression_test_*.xml, logs/gemini_recovery_final.xml, logs/gemini_recovery_verified_source.json, logs/gemini_recovery_delivery_verification.json. Checkpoint sạch: htd-seo-ai-command-center-v5-gemini-recovery-checkpoint.zip, loại .env, credential, SQLite, dữ liệu riêng, log, exports, scratch và venv.

**NOT READY FOR LIVE**: phần mềm phục hồi đã kiểm thử bằng mock; quyền tạo nội dung của project thật vẫn chưa được xác minh thành công. Sau khi sửa quyền/project hoặc key trong .env, mở Connections và bấm nút xác minh mới. Chỉ khi thành công mới START ALL; bài đủ QA 01–14 dừng ở Approval Gate. QA-15 không PASS trước deployment.

Phía dưới là lịch sử các checkpoint trước.

---

# Thiết kế lại Automation Center: ít chữ, dễ đọc — 2026-11-07

**295/295 test PASS**, 37 module, một lượt full regression 161,69 giây; 0 FAIL, ERROR, SKIPPED hoặc TIMEOUT. Syntax 123 file và import core/connector/service/UI offline PASS. Source giữ nguyên sau khi khóa manifest và chạy hồi quy.

## Kết quả giao diện

Thiết kế lại trực tiếp Automation Center theo yêu cầu giảm chữ và tăng độ rõ ràng. Bỏ tiêu đề kép, hai banner mô tả dài và thanh bảy nút ngang. Tiêu đề chính **SEO tự động**, ba điều khiển chính START ALL, Tạm dừng/Tiếp tục và Dừng an toàn; tác vụ ít dùng chuyển vào **Khác**. Quy tắc QA và cách hoạt động vẫn xem được trong phần mở rộng.

Thay sáu thẻ nhiều đoạn mô tả bằng **vòng tiến độ theo số công đoạn**, một ô tác vụ hiện tại, ba số liệu và sáu bước dùng biểu tượng/tên ngắn. Vòng thể hiện số bước đã hoàn tất, không phải phần trăm LLM hoặc xác suất SEO. Giữ vòng xoay cho tác vụ RUNNING có lease còn hiệu lực và dừng khi paused/stale/kết thúc/bị chặn. Lỗi Gemini vẫn được hiển thị rõ bằng câu ngắn; mã lỗi, model và bằng chứng chi tiết giữ trong tab Chẩn đoán.

**Bài chờ duyệt** nằm ngay dưới tiến độ. Trạng thái trống không báo thành công giả: chỉ thông báo chưa có bài mới. Nội dung đầy đủ và nút duyệt/từ chối vẫn ở thẻ bài mở rộng. Nhật ký, chẩn đoán và ngân sách gom vào **Chi tiết và lịch sử** với ba tab; lịch tự động/quy tắc nằm dưới dạng thu gọn. Dữ liệu GSC/GA4 được biểu diễn bằng chỉ báo có tooltip bằng chứng. Thời gian dùng UTC+7.

Với cùng snapshot SQLite, phần bảng chính giảm từ **283 xuống 64 từ**. Cỡ chữ tiêu đề trang 30px, tiêu đề tác vụ 23px; khắc phục CSS cũ ép chữ tiêu đề/span quá nhỏ. CSS chỉ áp dụng trang Automation/component, không đổi theme chung hoặc các trang khác. Bố cục responsive, biểu tượng SVG nội bộ, trạng thái có nhãn chữ; escape nội dung không tin cậy và giữ prefers-reduced-motion.

## Phạm vi và kiểm chứng

Chỉ đổi production `pages/00_Automation_Center.py`, `ui/workflow_visuals.py`, `ui/workflow_monitor.py`. Cập nhật recorder Streamlit với popover và assertion giao diện mới. Không đổi provider Gemini, .env, billing, QA, dependency, retry, lịch, quyền WordPress hoặc backend nội dung. Không gọi API thật và không ghi WordPress để kiểm thử. Vẫn giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false.

Nhóm UI 36/37 cuối: 25 PASS. Recorder 11 chạy riêng: 1 PASS. Nhóm chạy gộp ban đầu có 25 PASS/1 FAIL vì fixture 36 để lại draft QA không hợp lệ trong DB dùng chung trước recorder 11; QA Center đã chặn đúng. Không sửa/giảm QA để che lỗi; dùng runner cách ly theo module như thiết kế, recorder riêng và full regression đều PASS. Không có lỗi ứng dụng nào cần vòng sửa sau full run. Test vòng xoay, read-only khi refresh, nút duyệt chỉ chạy sau click, escape HTML, cache/lỗi Gemini và toàn bộ hồi quy cũ đều PASS.

Đã chạy một **Streamlit preview thật trên localhost:8502**, SQLite sao chép riêng, credential trống, HTTP ngoài bị chặn, worker/scheduler bị vô hiệu hóa. Chụp và xem ảnh bằng Edge headless trên desktop 1600px và mobile 520px qua DevTools localhost; kiểm tra chữ 30px/23px bằng computed style. Preview không chạy workflow hoặc dùng API sản xuất. Ảnh kiểm tra ở `exports/minimal_ui_streamlit_desktop.png` và `exports/minimal_ui_streamlit_mobile.png`. Process preview được đóng sau kiểm tra.

Backup trước sửa: data/backups/minimal_ui_before_20261107_111701/. SQLite integrity OK; các bảng nội dung, sản phẩm, facts, task, draft/version, metric/watermark, kế hoạch và biên nhận WordPress khớp từng row với backup. Source app mới đã restart khi không có task active; localhost health 200 ok, giữ trạng thái điều khiển SQLite.

Checkpoint sạch: `htd-seo-ai-command-center-v5-clean-dashboard-checkpoint.zip`; không chứa .env, credential, SQLite, workbook, dữ liệu riêng, log, ảnh/exports, profile browser, scratch hoặc venv. Bằng chứng: logs/minimal_ui_full_regression.out.log, logs/regression_test_*.xml, logs/minimal_ui_verified_source.json, logs/minimal_ui_copy_density.json, logs/minimal_ui_delivery_verification.json.

Làm mới bằng Ctrl+F5 để xem. Lỗi quyền dùng free tier của project Gemini chưa được thay đổi bởi việc thiết kế giao diện; trạng thái nội dung vẫn phản ánh dữ liệu thật. **NOT READY FOR LIVE** khi bước AI chưa được xác minh. Phần bên dưới là lịch sử checkpoint trước.

---

# Bổ sung vòng xoay khi đang xử lý — 2026-11-07

Theo yêu cầu mới, giữ **Gemini**; người dùng sẽ tự cấu hình lại project. Không đổi provider, key hoặc billing; không gọi API thật để kiểm thử.

Thêm vòng xoay CSS tại trạng thái tổng, khung tác vụ và thẻ công đoạn có worker RUNNING với lease/heartbeat còn hiệu lực. Dừng xoay khi Pause, Safe Stop, hoàn tất, bị chặn hoặc chưa xác nhận worker. Cảnh báo Gemini HTTP 403 giữ biểu tượng đứng yên. Tôn trọng prefers-reduced-motion. Không thay quyết định QA, scheduler hoặc luồng gửi nháp WordPress.

Chỉ đổi production `ui/workflow_visuals.py` và bổ sung 4 ca kiểm thử trạng thái trong module 37. **25 test liên quan PASS** (36/37); sau chỉnh nhãn pause/stale, module 37 chạy lại **16 PASS**. Syntax các file đổi PASS; dữ liệu sáu bảng chính khớp backup, SQLite integrity OK. Không lặp full regression cho thay đổi UI nhỏ; full 291/291 bên dưới là checkpoint trước hiệu ứng này. Backup: data/backups/spinner_before_20261107_111117/.

Giao diện đã restart khi không có task active, health localhost 200 ok. Làm mới bằng Ctrl+F5 để nạp hiệu ứng. Bước AI vẫn NOT_VERIFIED cho tới khi quyền Gemini được cấu hình và có kết quả thực. Checkpoint sạch: htd-seo-ai-command-center-v5-spinner-checkpoint.zip; bằng chứng logs/spinner_related.xml, logs/spinner_final.xml, logs/spinner_delivery_verification.json.

---

Lịch sử checkpoint trước:

# Giao diện tiến độ trực quan và chẩn đoán Gemini — 2026-11-07

**291/291 test PASS**, 37 module, một lượt full regression 168,26 giây; 0 FAIL, ERROR, SKIPPED hoặc TIMEOUT. Mỗi module giới hạn 60 giây, toàn suite 300 giây. Syntax 123 file và import core/connector/service/UI offline PASS. Không sửa production Python sau khi khóa manifest và chạy hồi quy.

## Lỗi thực tế đã xác định

Log ứng dụng ghi lúc **07/11/2026 10:19:26 (UTC+7)**: Gemini trả **HTTP 403**, thông báo project hiện tại không được dùng free tier. Đây là nguyên nhân đã có bằng chứng cho lần gọi Gemini thất bại, không còn suy đoán chung từ AI_OUTPUT_NOT_VERIFIED. Lượt START ALL sau đó dùng lại trạng thái/cooldown chưa xác minh, nên kết thúc nhanh mà chưa lập kế hoạch/viết bài. Không kết luận mọi project/tài khoản Gemini đều mất free tier.

Không thể khắc phục quyền dùng dịch vụ của project bằng cách đổi nhãn PASS hoặc bỏ QA. Không tự bật billing, không đổi provider, không thay key và không gọi lại API thật để kiểm thử. Cần project có quyền sử dụng Gemini trước khi quy trình tạo nội dung có thể tiếp tục. Trạng thái nội dung vẫn NOT_VERIFIED; chưa tạo bài mới hoặc gửi WordPress.

## Giao diện đã thay đổi

- Automation Center dùng bảng **Theo dõi quy trình SEO** gồm 6 thẻ công đoạn, nhãn chữ và màu trạng thái: hoàn tất, đang xử lý, cần cấu hình/lỗi, đang chờ. Bố cục 6 cột trên desktop, tự xuống 3/2 cột khi màn hình hẹp.
- Thông báo lỗi cần xử lý nằm đầu bảng, có nguyên nhân cụ thể, thời điểm ghi nhận và liên kết nội bộ tới Kết nối API. Không hiển thị cảm giác vẫn đang viết khi đã dừng. Số công đoạn hoàn tất chỉ đếm trạng thái COMPLETED; không tạo phần trăm AI ước lượng.
- GSC/GA4, kỳ dữ liệu thành công, heartbeat và token/chi phí dự phòng hiển thị gọn. Mốc thời gian dùng UTC+7. Bảng kỹ thuật được chuyển vào phần chi tiết; thống kê lịch sử và ngân sách cũ giữ trong expander.
- Nhật ký dạng dòng thời gian, tối đa 8 sự kiện mới nhất; thứ tự cùng giây xét thứ tự sự kiện/job để kết thúc xuất hiện trước bắt đầu trong danh sách mới nhất. Chuỗi kỹ thuật STARTED/FINISHED được diễn giải thành tiếng Việt.
- Gộp bảng tiến độ, thống kê và hàng duyệt vào **một fragment tự cập nhật mỗi 3 giây**, giảm các vùng cập nhật chồng nhau. Render/refresh không gọi API, không khởi tạo worker và không gửi WordPress. Nút duyệt vẫn chỉ chạy khi người dùng bấm.

## Chẩn đoán và an toàn dữ liệu

Thêm `core/provider_diagnostics.py`, `ui/workflow_visuals.py`; cập nhật Gemini connector, planner, read model và trang Automation. Connector phân loại free-tier/quyền/credential/quota/model, timeout, output rỗng hoặc chưa hoàn tất. Planner giữ mã lỗi cụ thể và cache/cooldown như trước; lỗi không tạo kế hoạch giả. Một lần sinh nội dung thành công thật mới xóa chẩn đoán tạo nội dung cũ; kiểm tra metadata model không tự xóa lỗi generation.

Chỉ lưu mã lỗi, model, HTTP status, thời điểm/nguồn trong cấu hình integration hiện có; không lưu response body hoặc credential. Đã bổ sung chẩn đoán từ log có sẵn với nguồn RECORDED_APP_LOG, thời điểm gốc 03:19:26 UTC; đây không phải một lần gọi API mới. Không sửa kết quả job lịch sử thành thành công. Chuỗi đưa vào HTML đều escape và che secret; URL bỏ credential/query/fragment. Không thêm bảng hoặc migration.

Backup trước sửa: `data/backups/visual_before_20261107_105231/`. SQLite integrity OK. Các bảng nội dung, sản phẩm, facts, tasks, drafts/versions, workflow, metric/watermark/coverage, kế hoạch và delivery giữ nguyên từng row. Chỉ bổ sung trường last_generation_error cho integration Gemini, giữ nguyên cấu hình khác. Thống kê bảo vệ: 117 chủ đề, 29 sản phẩm, 856 facts, 45 task, 26 draft, 29 version; 27 workflow job, 6.024 metric ngày, 2 watermark, 56 coverage, 1 plan NOT_VERIFIED, 0 human WP delivery.

## Bằng chứng kiểm thử và bàn giao

Nhóm liên quan trước full: 35 PASS; nhóm UI 11/20/34: 25 PASS. Test mới 37 có **12 PASS**: HTTP 403 free tier/quyền, 401/429/404; không gọi lại khi còn cooldown; thành công xóa lỗi mà giữ cấu hình; timeout/output rỗng/chưa hoàn tất không báo LIVE SUCCESS; đúng 6 thẻ và trạng thái thật; escape HTML/URL; refresh trang ba lần chỉ có một bảng và một nhật ký, không gọi HTTP hoặc khởi động worker. Test 36 vẫn bảo vệ hành vi duyệt tường minh, không gửi bài khi refresh. Full 291/291 PASS như trên; không cần vòng sửa lỗi nào trong test.

Đã render và kiểm tra ảnh HTML cục bộ bằng Edge headless trên desktop 1500px và màn hình hẹp 520px. Đây là preview HTML từ trạng thái SQLite thật, không phải kiểm thử API LIVE. Ảnh tại `exports/visual_workflow_desktop.png` và `exports/visual_workflow_mobile.png`; không đưa dữ liệu preview vào ZIP sạch. Streamlit source mới đã restart khi không có job active, giữ runtime SQLite; localhost health 200 ok.

Checkpoint sạch: `htd-seo-ai-command-center-v5-visual-workflow-diagnostics-checkpoint.zip`; loại .env/credential, SQLite, workbook, dữ liệu riêng, log, exports, browser profile và venv. Manifest: logs/visual_verified_source.json. Bằng chứng: logs/visual_full_regression.out.log, logs/regression_test_*.xml, logs/visual_preservation.json và logs/visual_delivery_verification.json. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. Trạng thái **NOT READY FOR LIVE** vì quyền sử dụng Gemini vẫn bị chặn.

Làm mới trình duyệt bằng Ctrl+F5 để xem giao diện mới; không cần START ALL để xem trạng thái. Phần bên dưới là lịch sử checkpoint trước, gồm số test và trạng thái tại từng thời điểm.

---

# Cập nhật theo dõi tiến độ trực tiếp — 2026-11-07

**279/279 test PASS**, 36 module trong một lượt full regression 152,75 giây; 0 FAIL, ERROR, SKIPPED hoặc TIMEOUT. Lệnh `scripts/run_tests.py`, giới hạn 60 giây/module và 300 giây/toàn suite. Source Python khớp manifest đã khóa. Syntax 120 file và import core/connector/service/UI offline PASS. Không gọi thêm API thật hoặc ghi WordPress để kiểm thử.

Theo yêu cầu hiển thị quá trình thực hiện, bổ sung ngay trong **Automation Center**, dưới dãy nút START ALL/PAUSE/RESUME, khung **🔎 Hệ thống đang làm gì?**. Khung tự cập nhật mỗi 3 giây bằng Streamlit fragment, hiển thị công đoạn đang thực hiện, URL hiện tại, checkpoint, heartbeat worker/scheduler, trạng thái và kết quả mới nhất của 6 công đoạn, kỳ dữ liệu GSC/GA4 LIVE đã đồng bộ. Nếu không có job đang chạy, thông báo nói rõ chờ lịch, chờ duyệt hoặc bị dừng ở điều kiện/lỗi nào. Không coi RUNNING đã mất lease là bằng chứng worker còn sống.

Lượt chạy mới ghi tiến độ cho kết nối/tải GSC, GA4, sitemap, đối chiếu keyword, đọc WordPress, audit từng URL, tìm/xác minh đối thủ, chấm cơ hội, kế hoạch Gemini, viết bài, sửa bài và QA-14 độc lập. Chỉ hiển thị số mục/tổng số khi có số đếm thật; chờ API không có phần trăm ước lượng. Mỗi job giữ tối đa 30 sự kiện, màn hình nhật ký hiển thị tối đa 20 sự kiện gần đây trong các job được chọn. Lượt cũ không được tạo log giả. Mốc thời gian dùng UTC+7.

Các ô thống kê, bảng công việc và hàng bài chờ duyệt cũng tự cập nhật mỗi 3 giây. Refresh fragment chỉ đọc SQLite; không khởi tạo worker/scheduler, không gọi AI, không gửi WordPress. Nút duyệt gửi nháp vẫn chỉ gọi dịch vụ khi người dùng bấm. Không đổi chính sách QA, dependency, token budget, retry hay WordPress read-only nền. Các job vẫn dừng ở Approval Gate.

Thêm `core/workflow_progress.py` (context theo worker và checkpoint ràng buộc owner/lease), `services/workflow_status.py` (read model không tác dụng phụ), `ui/workflow_monitor.py` (fragment hiển thị). Nối checkpoint tại orchestrator và các bước nội dung/reviewer có sẵn. Sự cố ghi tiến độ không được coi là quyết định QA hay kết quả job. Dữ liệu hiển thị/log được che credential và loại credential/query/fragment khỏi URL. Dùng các bảng hiện có, không migration hoặc xóa dữ liệu.

**Test mới 36: 9 PASS**: lease/owner, giới hạn log, che secret, read-only, heartbeat và tác vụ stale, NOT_VERIFIED không thành công giả, lưu log khi kết thúc job mà giữ nguyên quyết định, checkpoint URL/audit, kết quả mới nhất/phụ thuộc, AppTest refresh không gọi HTTP/khởi động worker và AppTest nút duyệt không tự gửi khi rerender. Nhóm liên quan trước full run 35 PASS, sau bổ sung test duyệt nhóm 36 đạt 9 PASS. Không sửa lỗi test nào sau lượt full.

Backup source/SQLite trước sửa: `data/backups/progress_before_20261107_102129/`. SQLite integrity OK; toàn bộ row các bảng bảo vệ, workflow_jobs, dữ liệu nguồn/watermark, kế hoạch AI và biên nhận WP khớp backup. Tài liệu sử dụng đã bổ sung trong WORKFLOW_CURRENT.md. Giao diện được khởi động lại khi không có task active, giữ trạng thái điều khiển SQLite; localhost health 200 ok.

**Trạng thái thực tế đọc từ SQLite:** GSC và GA4 đồng bộ SUCCESS; sitemap/đọc WordPress SUCCESS (191 URL/bài), audit dùng 15 checkpoint, chấm 117 cơ hội. Bước lập kế hoạch AI NOT_VERIFIED/AI_OUTPUT_NOT_VERIFIED; chưa có job đang chạy, chưa có bài mới để duyệt. Đây là dữ liệu vận hành do người dùng chạy trước bản sửa giao diện, không phải kết quả gọi API trong quá trình kiểm thử UI. Không sửa lỗi provider hoặc tự retry ngoài phạm vi hiển thị tiến độ. Các lần chạy sau sẽ bổ sung nhật ký chi tiết theo checkpoint.

Checkpoint sạch: `htd-seo-ai-command-center-v5-live-progress-checkpoint.zip`; không chứa .env, credential, SQLite, workbook, dữ liệu riêng, log hoặc venv. Bằng chứng: `logs/progress_full_regression.out.log`, `logs/regression_test_*.xml`, `logs/progress_verified_source.json`, `logs/progress_delivery_verification.json`. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false; chỉ người duyệt mới được gửi draft/autosave theo cấu hình đã chọn. Không tuyên bố READY FOR CONTROLLED LIVE khi bước AI vẫn chưa được xác minh.

---

Phần bên dưới là lịch sử các checkpoint trước; trạng thái runtime/số test cũ phản ánh thời điểm từng lần bàn giao.

# Bổ sung bản vá đồng bộ GSC — 2026-11-07

Người dùng đã kiểm tra và xác thực property `https://htd.net.vn/`, quyền `siteOwner`. Lượt workflow trước vẫn PARTIAL: GA4 SUCCESS, GSC FAILED/ValueError, nên scoring và proposals bị BLOCKED. Không yêu cầu cấp lại OAuth hoặc thay key.

Tái hiện bằng HTTP mock: hai dòng GSC cùng ngày/query, URL khác nhau do tracking hoặc scheme/www, bị `normalize_url` gom về cùng URL. Định danh cũ dùng URL đã chuẩn hóa nên từ chối cả lượt với Duplicate daily identity và chỉ hiển thị ValueError. Bản vá `services/incremental_sync.py` giữ định danh theo URL nguồn, lưu `source_page_url` và vẫn dùng `page_url` chuẩn hóa cho báo cáo. Giữ đủ số liệu, CTR/vị trí tổng hợp theo trọng số, retry thay thế khoảng ngày và không cộng trùng. Dòng nguồn trùng thật vẫn bị từ chối; lỗi không tiến watermark. Không đổi schema, không xóa hoặc sửa dữ liệu thật.

Thêm mã lỗi validation tĩnh để thay ValueError chung cho các lỗi nhận diện được, không đưa exception tùy ý/credential vào kết quả. Các trường hợp thiếu identity, sai ngày, metric không hợp lệ và duplicate có mã lỗi riêng. Ngoại lệ chưa nhận diện vẫn chỉ trả tên loại lỗi.

**Giới hạn bằng chứng:** Log lượt LIVE cũ không lưu chi tiết ValueError và raw response không được lưu, nên chưa thể khẳng định lỗi LIVE đó chính là xung đột URL. Đã tái hiện và sửa được lỗi này bằng mock; lần đồng bộ thật kế tiếp mới xác nhận kết quả hoặc cho mã lỗi cụ thể hơn. Không tự gọi API thật để thử lại, không thay trạng thái thất bại lịch sử thành thành công.

**Kiểm thử bản vá: 59 PASS / 0 FAIL / 0 ERROR / 0 SKIPPED**, 30,97 giây, timeout 60 giây, gồm module 22/24/26/27/31/35. Test mới 35 có 7 ca: hai dạng URL biến thể qua HTTP mock, giữ tổng số liệu và retry; bốn lỗi validation bảo toàn watermark; một lỗi không lộ credential. Trước sửa: 6 FAIL/1 PASS đúng lỗi tái hiện/thiếu mã lỗi; sau một vòng sửa đạt toàn bộ. Syntax 116 file và import core/connector/service/UI offline PASS. Không chạy lại full regression cho bản vá hẹp này; 263/263 bên dưới là bằng chứng checkpoint trước, không phải một lượt full trên bản vá mới.

Backup SQLite/source trước sửa: `data/backups/gsc_sync_before_20261107_101049/`. SQLite integrity OK; các bảng content/products/facts/tasks/drafts/versions và dữ liệu metric/watermark/coverage giữ nguyên từng row so với backup. Khởi động lại source mới tại localhost:8501, giữ trạng thái automation do người dùng đã bật, không tự retry workflow. Làm mới trình duyệt rồi bấm START ALL một lần để tạo lượt mới vì scoring/proposals cũ đã terminal BLOCKED. Không ghi WordPress, không publish.

Checkpoint source mới: `htd-seo-ai-command-center-v5-gsc-sync-fix-checkpoint.zip`, loại credential/SQLite/workbook/log và dữ liệu riêng. Manifest và kiểm tra ZIP trong `logs/gsc_fix_verified_source.json`, `logs/gsc_fix_delivery_verification.json`. Trạng thái nghiệm thu kết nối GSC: **đã xác thực quyền đọc theo kết quả của người dùng; đồng bộ GSC sau bản vá CHƯA XÁC MINH**.

---

Phần bên dưới là lịch sử checkpoint AI tự động trước bản vá này; các trạng thái PAUSED và manifest ở đó phản ánh thời điểm bàn giao trước khi người dùng bấm START ALL.

# AUDIT FIX REPORT — AI tự thực hiện đến Approval Gate

Ngày 2026-11-07. Tiếp tục trực tiếp source hiện có; không tạo dự án mới, không xóa dữ liệu. Theo lựa chọn của người dùng, thao tác duyệt gửi bài sang WordPress **ở dạng nháp để kiểm tra lần cuối**. Không bật publish.

**Kết quả: 263/263 test PASS**, một lượt full regression 34 module, 153,74 giây. API thật chưa kiểm thử: **NOT READY FOR LIVE** theo tiêu chuẩn bằng chứng kết nối. Giao diện đang chạy source mới; automation giữ **PAUSED** cho lần START ALL đầu của người vận hành.

## Hành vi đã hoàn thiện

1. Hệ thống tự chuẩn bị dữ liệu: dùng Content Master và MASTER PRODUCT có sẵn; chỉ nhập workbook nếu bảng trống; tự đối chiếu keyword/URL sau sitemap/audit và đọc metadata/nội dung WP bằng GET. Không tự tạo facts.
2. SerpApi tự tìm URL đối thủ từ kết quả thực, lưu nguồn và thời điểm; không cần người dùng điền từng target. Không có key/kết quả xác minh thì BLOCKED_BY_CONFIGURATION/NOT_VERIFIED. Tối đa 3 keyword/lượt, cache/hạn mức tháng có sẵn, giãn lần khám phá cùng keyword 7 ngày. Audit tự động xử lý nhóm tối đa 3 target gần nhất và ghi rõ phạm vi; không tuyên bố mọi đối thủ đã kiểm tra.
3. Gemini lập kế hoạch trong tập ứng viên có thật, ưu tiên bài cũ có cơ hội, lưu task và ngày thực hiện vào SQLite. Kiểm tra ID/URL/action/ngày/giới hạn bài, không chấp nhận output bịa. Scheduler xử lý việc đến hạn; không cần người dùng tự lập lịch từng bài.
4. Gemini viết và sửa bài từ facts có bằng chứng, plan và quan sát đối thủ đã xác minh. QA 01–13 và Groq độc lập QA-14 vẫn bắt buộc; lỗi được sửa tối đa 3 lần, lưu version và chạy QA lại. Thiếu key/budget/timeout không biến thành PASS. Không đạt thì giữ Blocked/PENDING và chuyển công việc khác. Chủ đề thiếu ảnh/case study/chứng cứ không tự mở khóa.
5. Cache theo dữ liệu/model, fingerprint bài theo URL/signals/facts/nội dung WP, checkpoint/lease và task được dùng lại để giảm gọi AI/trùng task. Mặc định tối đa 3 bài/ngày. Token/chi phí lưu dưới dạng reservation bảo thủ, không gọi là hóa đơn. Giữ không gửi metrics Google thô khi quyền chia sẻ tắt.
6. Approval Center hiển thị nội dung để xem và nút **Duyệt & gửi nháp WP**. NEW tạo draft; UPDATE bài public tạo autosave/revision, không đổi bài public và không tạo bài trùng. Đối chiếu parent với snapshot lúc viết; parent thay đổi thì phương án cũ mất hiệu lực. Autosave khác của người dùng được giữ lại; autosave không ghi RankMath meta vào bài public.
7. Gửi nháp kiểm tra human confirmation, QA/proof hiện hành, nội dung/URL/Post ID/site binding, destination HTTPS, lease và receipt SQLite. Timeout không rõ kết quả chỉ đối soát GET trước retry, không POST lặp mù. Background scheduler/worker không gọi dịch vụ gửi này. Các chốt read-only cũ được giữ nguyên.

## Source và cấu hình

Thêm `services/autonomous_planner.py`, `services/autonomous_seo.py`, `connectors/wordpress_reader.py`, `services/human_wp_delivery.py`. Nối luồng tại `core/orchestrator.py`, `services/content_optimization.py`, `services/content_generator.py`, `services/competitor_monitor.py`; cập nhật ba trang Automation/Connections/60 Day Plan. Không đổi sáu job START ALL hoặc tám lịch có sẵn. GSC thành công/GA4 lỗi tiếp tục nhánh SEO độc lập, giữ PARTIAL.

Ba bảng additive: `autonomous_plan_runs`, `autonomous_plan_items`, `human_wp_deliveries`. Không thay/xóa bảng dữ liệu cũ. SQLite backup và source trước sửa ở `data/backups/autonomy_before_20261107_093438/` (124 file source trước sửa).

Cấu hình máy hiện tại: AUTONOMOUS_MODE=true; AUTONOMOUS_DAILY_ARTICLE_LIMIT=3; AUTONOMOUS_SERP_KEYWORDS_PER_RUN=3; AUTONOMOUS_PLAN_SIZE=32; ALLOW_HUMAN_APPROVED_WP_DRAFTS=true. Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false và WP_ALLOW_DIRECT_PUBLISH=false. Vì người dùng đã chọn gửi nháp sau duyệt, có một đường ghi tường minh trong dịch vụ human delivery; không gọi đây là chế độ cấm mọi ghi WordPress. Các key chỉ giữ ở .env, không đưa vào báo cáo/ZIP.

## Kiểm tra và bàn giao

- Một lượt full regression: 263 PASS / 0 FAIL / 0 ERROR / 0 SKIPPED / 0 TIMEOUT. E2E chế độ mới/cũ 8 PASS; nhóm autonomy mới 40 PASS; toàn suite có 14 AppTests cũ cùng các AppTests bổ sung. Chi tiết trong TEST_RESULTS.md.
- Syntax 115 Python file, import core/connector/service/UI bằng runner offline và pip check PASS. Manifest source khóa sau kiểm thử, không sửa production Python sau full run.
- Migration init hai lần trên bản sao, integrity và bảo toàn dữ liệu PASS. Sáu bảng chính giữ nguyên từng row: 117 chủ đề, 29 sản phẩm, 856 facts, 45 task, 26 draft, 29 version.
- Streamlit source mới health 200 ok tại localhost:8501. Không khởi chạy API thật để kiểm thử; không tạo draft/publish thật. Automation PAUSED.
- Checkpoint sạch: `htd-seo-ai-command-center-v5-autonomous-human-approval-checkpoint.zip`; loại .env, secrets, dữ liệu riêng, SQLite, workbook, log, backup và venv. Kiểm tra CRC, file nguồn và credential thực theo cấu hình; bằng chứng local ở logs/autonomy_delivery_verification.json.

Mở Automation Center → START ALL một lần. Sau đó AI thực hiện theo lịch, bạn vào Approval Center để duyệt hoặc từ chối. START ALL bắt đầu dùng API/quota thật theo cấu hình, không phải một test mock. Máy phải chạy hoặc cấu hình Windows Task Scheduler theo README_WINDOWS.md. Sơ đồ source hiện tại trong WORKFLOW_CURRENT.md và WORKFLOW_CURRENT.mmd.

Tham chiếu hành vi WordPress: [Posts REST API](https://developer.wordpress.org/rest-api/reference/posts/), [Autosaves REST API](https://developer.wordpress.org/rest-api/reference/post-revisions/).
