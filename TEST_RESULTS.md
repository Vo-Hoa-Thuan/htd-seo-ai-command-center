> **23/11/2026 — bản Windows duyệt/xuất thủ công:** full **1.157/1.157 PASS**, 66 module, 692,37 giây; 0 failure/error/skipped/timeout. Xem [báo cáo hiện hành](docs/OPERATIONS_ACCEPTANCE_2026-11-23.md). Kết quả bên dưới là lịch sử.

# Nền cloud và Agent gửi nháp — 09/11/2026

**Launcher kiểm thử cho người dùng:** thêm `kiem_tra_tool.bat`, chọn 1 để chạy riêng module 42/45/46/47 hoặc 2 để gọi full runner hiện có. Đã chạy chính launcher với `--quick`: **83 PASS** (32 + 20 + 5 + 26), exit 0, DB sản xuất vẫn 30 draft và 0 auto-delivery receipt; mock không gọi API hoặc gửi WordPress. Bằng chứng `logs/user_quick_launcher_check.log`, `logs/user_test_*.xml`. Không lặp lại full regression vì chỉ thêm launcher và allowlist đóng gói.

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Full regression, 47 module, 60 giây/module và 300 giây toàn bộ | **494/494 PASS**, 267,63 giây; 0 failure/error/skipped/timeout | `logs/cloud_agent_full.out.log`, `logs/cloud_agent_test_summary.json`, `logs/regression_test_*.xml` |
| Worker service không cần UI, STOPPED idle, Resume, bounded exit/shutdown | **5 PASS** | `logs/regression_test_46_cloud_worker.xml` |
| Standing draft policy, đủ QA, không fake human approval, NEW draft, UPDATE autosave, không sửa public, pause/revoke/hash/site, timeout/idempotency/shared lease, hạn mức và scheduler | **26 PASS** | `logs/regression_test_47_agent_auto_draft.xml` |
| Luồng duyệt/gửi nháp thủ công cũ | **9 PASS** | `logs/regression_test_33_human_draft_delivery.xml` |
| Agent Plan và Streamlit AppTests, QA/đồng bộ/scheduler cũ | **PASS trong full run** | Các JUnit cùng lượt full |
| Syntax/import | **144 file PASS** | `logs/cloud_agent_static.log` |
| Migration hai lần trên bản sao | **PASS**, bảo toàn dữ liệu cũ, thêm hai bảng rỗng | `logs/cloud_agent_migration.log` |
| Docker Compose cloud và local cấu trúc, không resolve credential | **PASS**, CLI exit 0; không gọi daemon/cloud | `logs/cloud_agent_compose_config.log`, `logs/cloud_agent_local_compose_config.log` |
| Allowlist build/loopback sau siết COPY và port | **PASS kiểm tra liên quan**, không chạy lại full | `logs/cloud_agent_build_inputs_final.log` |
| Policy thực đã bật theo xác nhận người dùng | **DRAFT_ONLY**, chỉ ID > 87; 0 bài cũ đủ điều kiện tự gửi, 0 receipt gửi thật | `logs/cloud_agent_policy_activation.json` |
| SQLite/config bảo toàn, app sau reload | **PASS**, integrity/FK/HTML và `.env` kiểm tra riêng; health `ok` | `logs/cloud_agent_preservation.json`, `logs/cloud_agent_streamlit.err.log` |
| Build/run image Linux, VM, cloud AI, cloud OAuth, tắt PC vẫn chạy | **SKIPPED / BLOCKED_BY_CONFIGURATION**, chưa có máy chủ | `CLOUD_AGENT_BLUEPRINT.md` |
| HTTP Google/Groq/WordPress thật để kiểm thử | **SKIPPED có chủ đích**; test chặn network và dùng DB riêng | `scripts/recovery_verify.py` |

Các lỗi ban đầu của test mới là fixture chưa điền đủ cột NOT NULL (score của qa_layer_results, phase_week/recommended_action của seo_tasks). Đã sửa đúng schema trong tối đa ba lượt sửa fixture; không nới nguồn QA hoặc gate để test xanh. Test full cuối là lượt nghiệm thu nêu trên, không dùng kết quả fail ban đầu làm bằng chứng đạt.

Không tự publish hoặc bật billing. Tự gửi nháp là quyền hẹp mới đã được người dùng xác nhận, không phải bài được người duyệt; receipt/grant tách riêng. Bản thảo cũ không tự xuất. Bài đã gửi vẫn tính vào hạn mức ngày. QA-15 không PASS trước deployment. Mock không phải bằng chứng WP/AI/cloud LIVE hoạt động. **NOT READY FOR FULL CLOUD AUTONOMY / PUBLIC LIVE**.

Các phần sau là lịch sử trước phiên bản gửi nháp tự động.

---

# SEO Agent — phương án → Plan → thực thi (09/11/2026)

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Kết quả cuối từng module, toàn bộ 45 module | **463 PASS**, 0 failure/error/skipped trong kết quả module hoàn tất | `logs/agent_plan_test_summary.json` |
| Một lượt hồi quy tổng, 60 giây/module và 300 giây toàn bộ | **FAIL/TIMEOUT**, 300,94 giây; test 14 lệch launcher, module 41 chưa xong; 42–45 chưa chạy | `logs/agent_plan_full.out.log` |
| Chạy lại riêng module 14 sau sửa kỳ vọng BAT → PS1/localhost | **5 PASS**; không sửa nguồn launcher/giảm bảo vệ | `logs/agent_plan_14.xml` |
| Chỉ chạy tiếp các module 41–45 chưa hoàn tất | **116 PASS** = 30 + 32 + 17 + 17 + 20; tất cả trong timeout 60 giây/module | `logs/agent_plan_remaining_*.xml` |
| 20 test Plan mới: lựa chọn, điều chỉnh, consent, dependency, chờ và resume | **20 PASS** | `logs/agent_plan_remaining_45.xml` |
| Streamlit AppTest đầy đủ hai giai đoạn | **PASS**: proposal không có nút chạy; chọn → Plan chưa có step; duyệt → một bộ step; rerun không chạy trùng | Module 42, `test_ui_analysis_then_execute_and_rerun_do_not_autorun` |
| E2E mock lập lịch → viết → QA → Approval Gate | **PASS**, không có lần nhập lại/duyệt Plan thứ hai hoặc WordPress delivery | Module 45, `test_plan_schedule_write_qa_runs_without_second_prompt_or_second_consent` |
| Chờ tương lai/giới hạn ngày, restart, nhường worker và tiếp tục khi đến hạn | **PASS**, chưa đến hạn không gọi writer, attempts giữ nguyên, sau hạn đến Approval PENDING | Module 45 |
| Mục tiêu truyền tới content planner, đổi yêu cầu không dùng nhầm cache | **PASS**, không tạo task trùng, không gửi raw Google metrics | Module 45 |
| Syntax/import source cuối, migration hai lần trên bản sao | **141 file PASS**, migration PASS; không đổi schema | `logs/agent_plan_static.log`, `logs/agent_plan_migration.log` |
| Bảo toàn dữ liệu và cấu hình thực | **PASS**: số hàng/HTML 30 drafts giữ nguyên, integrity OK, FK 0 lỗi, `.env` không đổi | `logs/agent_plan_preservation.json` |
| App sau nạp lại | **PASS** health `ok`/HTTP 200, runtime trước đó được khôi phục | `logs/agent_plan_streamlit.err.log`, `logs/agent_plan_restart_state.json`, `logs/agent_plan_server_pid.txt` |
| Gọi AI/Google/HTTP đối thủ/WordPress WRITE thật để nghiệm thu | **SKIPPED có chủ đích**, không tính vào 463 test | Network bị chặn trong test, dùng DB riêng |

Hai lỗi ở fixture test hạn mức mới (thiếu task_id và created_at NOT NULL) đã sửa đúng schema, không nới source; test đó PASS trước hồi quy cuối. Không chạy lại toàn bộ test sau sửa nhỏ. Không báo lượt hồi quy tổng ban đầu là PASS hoặc dùng mock để chứng minh QA/deployment thật.

20 ca mới gồm chọn phương án đúng chỉ số/hash, chống bấm trùng, cấm chạy proposal, không kế thừa consent/hash cũ, giữ câu hỏi thiếu đích và bỏ câu hỏi xin phép lặp, giữ phương án khi điều chỉnh, chuyển phương án v2, nhánh thiếu cấu hình không khóa nhánh độc lập, nối lịch/viết/QA, restart và resume không duyệt lại, hết hạn/checkpoint hỏng dừng, hết lượt ngày không gọi writer, và cache theo mục tiêu.

Giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. Không tự tạo/chạy Plan mới trong DB thật; QA-15 không PASS trước deployment. **NOT READY FOR LIVE** khi các kiểm tra QA thật còn chờ.

Các phần sau là lịch sử trước phiên bản Plan này.

---

# SEO Agent — hợp đồng công cụ và điều kiện nội dung (09/11/2026)

**Bổ sung launcher nhấp đúp:** `run_windows.bat` gọi `scripts/launch_app.ps1`; kiểm tra cú pháp PowerShell PASS, gọi launcher hai lần với `-NoBrowser` đều dùng lại server HTTP 200 đang có. Không dừng tác vụ hoặc gọi SEO/API trong kiểm thử này. Packaging kiểm tra tạm PASS: có cả BAT/PS1, không chứa `.env`/data/secrets; ZIP tạm đã xóa. Nhánh khởi động khi chưa có server chưa thử trực tiếp để giữ tác vụ đang chạy. Không chạy lại full regression cho thay đổi launcher; 443 test dưới đây là bằng chứng của lượt sửa Agent trước đó.

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Một lượt full regression, 44 module; giới hạn 60 giây/module, 300 giây toàn bộ | **443/443 PASS**, 274,94 giây; 0 failure/error/skipped/timeout | `logs/agent_contract_full.out.log`, `logs/agent_contract_test_summary.json`, `logs/regression_test_*.xml` |
| 17 test hợp đồng mới | **17 PASS** trong lượt full | `logs/regression_test_44_agent_contracts.xml` |
| Agent/Streamlit AppTest và hàng chờ Ollama | **32 + 17 PASS** trong lượt full | `logs/regression_test_42_seo_agent.xml`, `logs/regression_test_43_agent_ollama_queue.xml` |
| Planner và chu kỳ xử lý nội dung | **11 + 10 PASS** trong lượt full | `logs/regression_test_31_autonomous_planning.xml`, `logs/regression_test_32_autonomous_cycle.xml` |
| Syntax và import offline source cuối | **139 file PASS** | `logs/agent_contract_static.log`, `logs/agent_contract_source_manifest.json` |
| Migration khởi tạo hai lần trên bản sao riêng; số hàng giữ nguyên | **PASS** | `logs/agent_contract_migration.log` |
| SQLite thật, toàn bộ HTML draft và dữ liệu bảo vệ | **PASS**: integrity OK, FK 0 lỗi; 30/30 HTML giữ nguyên, số hàng bảo vệ không đổi | `logs/agent_contract_preservation.json`, `logs/agent_contract_data_verification.json` |
| Đối chiếu điều kiện camera thật bằng SQLite, chặn network | **PASS kiểm kê**, **chưa đủ điều kiện viết ngay**; không coi là thành công tạo bài | `logs/agent_contract_current_readiness.json` |
| Luồng mock phân tích → consent → inspect → viết đúng STT → QA → Approval Gate | **PASS**, approval PENDING, 0 WordPress delivery; QA mock không phải chứng nhận bài thật | `test_mock_agent_end_to_end_stops_at_approval_not_wordpress` trong module 44 |
| App hiện có tại localhost:8501 | **PASS** health HTTP 200 sau mở lại | `logs/agent_contract_streamlit.err.log`, `logs/agent_contract_server_pid.txt` |
| Gọi Ollama/cloud API thật, audit HTTP thật hoặc WordPress WRITE để kiểm thử | **SKIPPED có chủ đích**, không tính vào 443 test | Chặn network và DB riêng trong `scripts/recovery_verify.py` |

17 ca mới bao phủ HOLD/MERGE, ngày tương lai, schema không cho writer chọn đề tài chưa READY, nhãn bước khớp công cụ/URL, viết trùng và dependency không bị mất, thay ngày/đích/hành động sau phân tích, tổng hạn mức, consent hợp đồng cũ, planning đúng STT, không bỏ sót STT khi LIMIT, thiếu mục trong kế hoạch AI không báo SUCCESS, relevance không chọn bài Android do trùng một từ, không tạo URL giả cho HOLD và dừng ở Approval Gate.

Lượt liên quan ban đầu **3 FAIL / 46 PASS** không được tính là nghiệm thu: cập nhật kỳ vọng chặn cấu hình trước consent, bổ sung fixture đủ điều kiện viết và chạy AppTest theo module riêng để tránh chia sẻ global DB. Sau đó kiểm thử liên quan đạt và chỉ chạy một lượt full cuối nêu trên. Không dùng log cũ/đầu ra mock để báo thao tác thật đã thành công.

`.env` giữ nguyên theo SHA256 của bản bảo vệ trước; vẫn `WP_READ_ONLY_MODE=true`, `ALLOW_AUTOPUBLISH=false`, `WP_ALLOW_DIRECT_PUBLISH=false`. Không chuyển xác nhận từ kế hoạch cũ, không sửa lịch/HOLD trong DB thật, không có kế hoạch mới hoặc bài mới được tự thực hiện. QA-15 chưa PASS trước deployment; **NOT READY FOR LIVE** cho tới khi các điều kiện thực tế bắt buộc có đủ bằng chứng.

Các phần sau là lịch sử checkpoint trước.

---

# SEO Agent OLLAMA_BUSY — kiểm thử 2026-11-08

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Các test chức năng trên 43 module, gồm kiểm tra lại phần bị ảnh hưởng cuối | **426 PASS**, 0 failure/error/skip trong kết quả module hoàn tất | `logs/agent_busy_test_summary.json`, `logs/regression_test_*.xml` |
| Lượt hồi quy tổng, timeout 300 giây | **TIMEOUT**, 39 module đầu PASS; không báo PASS cho lượt này | `logs/agent_busy_full_regression.out.log` |
| Chạy tiếp chỉ 4 module chưa hoàn tất: 40/41/42/43, tối đa 60 giây mỗi module | **83 PASS**: 5 + 30 + 31 + 17 | `logs/agent_busy_remaining_test_*.out.log` |
| 17 test BUSY mới, lượt liên quan trước hồi quy | **17 PASS**, 12,41 giây | `logs/agent_busy_targeted.xml` |
| Sau khóa enum ID URL/đề tài: chỉ chạy lại Agent 42 và queue 43 | **32 + 17 PASS**; công cụ không có danh mục ID không được xuất vào schema | `logs/agent_busy_final_test_42_seo_agent.out.log`, `logs/agent_busy_final_test_43_agent_ollama_queue.out.log` |
| Syntax/import offline, source manifest | **137 file PASS**, source khớp manifest | `logs/agent_busy_verified_source.json` |
| Yêu cầu cũ trên bản sao, mock HTTP | **PASS**: chờ → PLAN_READY; giữ request/context/drafts/approval; không tạo bước thực thi | `logs/agent_busy_private_replay.json` |
| Gọi API cloud/WordPress WRITE để kiểm thử | **SKIPPED có chủ đích** | Mock regression; script khôi phục chỉ cho phép Ollama localhost |

Test mới bao phủ: không gọi model/metadata hoặc giữ token khi bận; không tiêu tốn attempts; nhường nhánh độc lập; release thì cùng job tiếp tục một lần; race sau claim; không ghi BUSY thành lỗi kết nối; không xóa lease chủ khác; backoff/deadline qua restart; hết 30 phút thì dừng; hủy/Pause/Safe Stop; checkpoint hỏng; khôi phục lỗi BUSY lịch sử có audit/idempotency; chặn gọi lại khi consumption chưa rõ; không ghi đè yêu cầu đã hủy hoặc job lease owner mới; AppTest hàng chờ không hiển thị lỗi cấu hình.

Request thật đang lỗi được đưa lại cùng job sau khi tác vụ viết cũ hoàn tất. Đây là lượt phân tích Ollama người dùng đã yêu cầu, không phải thực hiện kế hoạch. Trạng thái thực tế ghi trong `logs/agent_busy_actual_analysis_result.json`; không dùng replay mock làm kết quả thực tế. Giữ toàn bộ QA và quyền duyệt WordPress riêng.

Lượt phân tích thực đầu sau BUSY bị chặn vì ID ngoài ngữ cảnh. Đã bổ sung enum chỉ chứa ID thật và chạy thêm một lượt phân tích có audit, cùng request/ngữ cảnh, giữ nguyên job lịch sử và 3.986 token đã dùng. Không báo kế hoạch hợp lệ cho đầu ra bị chặn, không hoàn token hoặc tự chạy bước SEO từ kết quả đó.

**Lượt thực cuối PASS:** cùng yêu cầu camera hành trình đã PLAN_READY/COMPLETED, 3 bước đề xuất, hash/ID đều hợp lệ; 0 bước được thực hiện và chưa xác nhận kế hoạch. Ollama local dùng 3.737 token, API cost $0; không gọi cloud hoặc ghi WordPress từ phân tích. Bằng chứng `logs/agent_busy_actual_analysis_result.json`. Đây chỉ là nghiệm thu phân tích/lượt chờ, không phải bằng chứng các bước SEO hay QA bài đã hoàn tất.

Các phần sau là lịch sử checkpoint trước.

---

# SEO Agent — kết quả kiểm thử 2026-11-08

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Full regression, 42 module, timeout 60 giây/module và 300 giây toàn bộ | **408/408 PASS**, 254,09 giây, 0 lỗi/skip/timeout | `logs/agent_full_regression.out.log`, `logs/regression_test_*.xml` |
| Agent mới: phân tích chưa chạy tool, hash/consent, double-click, phạm vi/schema, URL/ID, lỗi AI, crash/restart, dependency, nội dung và AppTest | **31 PASS** | `logs/regression_test_42_seo_agent.xml` |
| Test liên quan Agent/partial sync/autonomous planner trước full run | **51 PASS** | `logs/agent_related.xml` |
| Ollama thật, DB riêng, scope inspect | **PASS**: PLAN_READY 33,83 giây; 0 step trước xác nhận; inspect COMPLETED sau xác nhận thử nghiệm | `logs/agent_local_acceptance_strict.out.log`, `scratch/agent_validation/result.json` |
| Hai lần migration trên bản sao | **PASS**, integrity OK, 0 FK lỗi; 41 bảng cũ giữ nguyên hàng ngoài websites metadata | `logs/agent_migration.json` |
| Syntax/import offline | **PASS**, 135 file Python | `python scripts/recovery_verify.py --timeout 60 -- --static` |
| Google/Groq/Gemini/SerpApi thật và WordPress WRITE | **SKIPPED có chủ đích** | Toàn bộ cloud HTTP bị chặn trong nghiệm thu local; regression dùng mock |

Lệnh hồi quy: `.venv\Scripts\python.exe scripts/run_tests.py`. Lệnh riêng Agent: `.venv\Scripts\python.exe scripts/recovery_verify.py --timeout 60 -- -q tests/test_42_seo_agent.py -p no:cacheprovider`.

Các lỗi được tìm trong phát triển được giữ trong log: fixture test ban đầu thiếu normalized_url; AppTest link trang cần đường dẫn route; model local có thể hỏi thừa/đề xuất sai phạm vi hoặc tham số. Fixture/link đã sửa; schema đầu ra khóa từng công cụ và tham số trong phạm vi người dùng chọn, Python xác minh lại. Không có công cụ cloud hoặc ghi WP chạy từ các đầu ra không đạt. Full run cuối trên module Agent dùng schema cuối, 31 PASS. Không tự gọi lặp cả bộ test sau mỗi sửa nhỏ.

Xác nhận kế hoạch là quyền chạy các bước SEO, **không là duyệt bài WordPress**. QA 01–14 và cổng duyệt giữ nguyên, QA-15 không PASS trước deployment. Chưa dùng kết quả mock để tuyên bố READY FOR LIVE.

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

# Ollama local — kết quả kiểm thử 2026-11-07

- **PASS: 341 test hiệu lực cuối**, 39 module, 0 FAIL/ERROR/SKIPPED sau thay kết quả các module chạy lại.
- Full regression duy nhất: **340 PASS, 1 FAIL**, 249,14 giây. Assertion cũ đòi thông báo Gemini; đã sửa thông báo theo provider. Raw log vẫn giữ FAIL.
- Chạy lại phạm vi ảnh hưởng: module 36: 9 PASS; 37: 16 PASS; 38: 16 PASS; 39: 30 PASS. Tổng 71 PASS; không cộng trùng thành tổng test mới.
- 30 test mới: HTTP mock local, provider selection, cache model digest, lease, token/cost, dữ liệu sai/rỗng/cắt, thiếu model, cloud rejection, timeout, cấu hình atomic/offline, local HTML và không fallback, AppTest, START ALL với Groq mock và GA4 partial.
- Syntax/import: **PASS 127 file**. Migration copy: **PASS** hai lần init_db, integrity và protected row counts không đổi.
- Ollama thật: câu hỏi ngắn **PASS 11,34s**; lập kế hoạch trên SQLite copy **PASS 7 mục / 97,84s**.
- Bài dài local trên SQLite copy: lần đầu TIMEOUT 600,11s, không lưu draft/fallback; sau cấu hình runtime, lần hai **PASS tạo HTML 2.315 từ / 558,07s (9 phút 18 giây)**, giữ 5 ảnh từ snapshot có sẵn. Không tải ảnh từ mạng để kiểm thử. Đây là bằng chứng generation hoàn tất, **chưa phải QA-14 PASS**. Hai lần thử hữu hạn, không vượt giới hạn ba vòng; không sửa/giảm QA để làm bài đạt. Production chỉ chạy probe OK ngắn: **PASS 3,89s**, ghi usage local và trạng thái kết nối, không tạo bài/plan/approval hoặc gọi cloud.
- Cloud Google/Groq/SerpApi thật: **NOT_RUN**. WordPress write/publish: **NOT_RUN**. Không mở thanh toán.
- Readiness: **NOT READY FOR LIVE**; chưa có bằng chứng một bài qua Groq thật và workflow thật.

Giới hạn runner: 60 giây/module, tổng 300 giây. Probe/generation local có timeout hữu hạn; cấu hình hiện tại 600 giây/request. Backup và chi tiết thay đổi xem AUDIT_FIX_REPORT.md. Log/JUnit/manifest được giữ nguyên trong logs; ZIP không chứa log hoặc dữ liệu riêng.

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

| Module | PASS | FAIL/ERROR | SKIPPED |
| --- | ---: | ---: | ---: |
| test_01_import_master.py | 1 | 0 | 0 |
| test_02_import_products.py | 1 | 0 | 0 |
| test_03_import_sitemap.py | 1 | 0 | 0 |
| test_04_crawler_auditor.py | 1 | 0 | 0 |
| test_05_content_matcher.py | 1 | 0 | 0 |
| test_06_gsc_ga4_connectors.py | 1 | 0 | 0 |
| test_07_opportunity_scorer.py | 1 | 0 | 0 |
| test_08_writer_and_qa.py | 1 | 0 | 0 |
| test_09_wordpress_workflow.py | 1 | 0 | 0 |
| test_10_full_e2e_flow.py | 1 | 0 | 0 |
| test_11_streamlit_smoke.py | 1 | 0 | 0 |
| test_12_live_api_http_mock.py | 3 | 0 | 0 |
| test_13_v3_regression_suite.py | 3 | 0 | 0 |
| test_14_v4_audit_fixes.py | 5 | 0 | 0 |
| test_15_automation_and_qa_pipeline.py | 5 | 0 | 0 |
| test_16_advanced_15_layer_qa.py | 11 | 0 | 0 |
| test_17_v5_stabilization.py | 9 | 0 | 0 |
| test_18_production_e2e_regression.py | 10 | 0 | 0 |
| test_19_recovery_safety.py | 38 | 0 | 0 |
| test_20_real_streamlit_smoke.py | 14 | 0 | 0 |
| test_21_independent_reviewer.py | 13 | 0 | 0 |
| test_22_incremental_watermarks.py | 14 | 0 | 0 |
| test_23_scheduler_restart.py | 8 | 0 | 0 |
| test_24_final_mock_workflow.py | 8 | 0 | 0 |
| test_25_competitor_evidence.py | 14 | 0 | 0 |
| test_26_daily_optimization.py | 9 | 0 | 0 |
| test_27_partial_sync_dependencies.py | 10 | 0 | 0 |
| test_28_groq_reviewer.py | 17 | 0 | 0 |
| test_29_serpapi_integration.py | 19 | 0 | 0 |
| test_30_provider_ui_and_secrets.py | 2 | 0 | 0 |
| test_31_autonomous_planning.py | 11 | 0 | 0 |
| test_32_autonomous_cycle.py | 10 | 0 | 0 |
| test_33_human_draft_delivery.py | 9 | 0 | 0 |
| test_34_autonomous_inputs_ui.py | 10 | 0 | 0 |
| test_35_gsc_source_identity.py | 7 | 0 | 0 |
| test_36_workflow_progress.py | 9 | 0 | 0 |
| test_37_visual_monitor_diagnostics.py | 16 | 0 | 0 |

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

| Module | PASS | FAIL/ERROR | SKIPPED |
| --- | ---: | ---: | ---: |
| test_01_import_master.py | 1 | 0 | 0 |
| test_02_import_products.py | 1 | 0 | 0 |
| test_03_import_sitemap.py | 1 | 0 | 0 |
| test_04_crawler_auditor.py | 1 | 0 | 0 |
| test_05_content_matcher.py | 1 | 0 | 0 |
| test_06_gsc_ga4_connectors.py | 1 | 0 | 0 |
| test_07_opportunity_scorer.py | 1 | 0 | 0 |
| test_08_writer_and_qa.py | 1 | 0 | 0 |
| test_09_wordpress_workflow.py | 1 | 0 | 0 |
| test_10_full_e2e_flow.py | 1 | 0 | 0 |
| test_11_streamlit_smoke.py | 1 | 0 | 0 |
| test_12_live_api_http_mock.py | 3 | 0 | 0 |
| test_13_v3_regression_suite.py | 3 | 0 | 0 |
| test_14_v4_audit_fixes.py | 5 | 0 | 0 |
| test_15_automation_and_qa_pipeline.py | 5 | 0 | 0 |
| test_16_advanced_15_layer_qa.py | 11 | 0 | 0 |
| test_17_v5_stabilization.py | 9 | 0 | 0 |
| test_18_production_e2e_regression.py | 10 | 0 | 0 |
| test_19_recovery_safety.py | 38 | 0 | 0 |
| test_20_real_streamlit_smoke.py | 14 | 0 | 0 |
| test_21_independent_reviewer.py | 13 | 0 | 0 |
| test_22_incremental_watermarks.py | 14 | 0 | 0 |
| test_23_scheduler_restart.py | 8 | 0 | 0 |
| test_24_final_mock_workflow.py | 8 | 0 | 0 |
| test_25_competitor_evidence.py | 14 | 0 | 0 |
| test_26_daily_optimization.py | 9 | 0 | 0 |
| test_27_partial_sync_dependencies.py | 10 | 0 | 0 |
| test_28_groq_reviewer.py | 17 | 0 | 0 |
| test_29_serpapi_integration.py | 19 | 0 | 0 |
| test_30_provider_ui_and_secrets.py | 2 | 0 | 0 |
| test_31_autonomous_planning.py | 11 | 0 | 0 |
| test_32_autonomous_cycle.py | 10 | 0 | 0 |
| test_33_human_draft_delivery.py | 9 | 0 | 0 |
| test_34_autonomous_inputs_ui.py | 10 | 0 | 0 |
| test_35_gsc_source_identity.py | 7 | 0 | 0 |
| test_36_workflow_progress.py | 9 | 0 | 0 |
| test_37_visual_monitor_diagnostics.py | 12 | 0 | 0 |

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


| Module | PASS | FAIL/ERROR | SKIPPED |
| --- | ---: | ---: | ---: |
| test_01_import_master.py | 1 | 0 | 0 |
| test_02_import_products.py | 1 | 0 | 0 |
| test_03_import_sitemap.py | 1 | 0 | 0 |
| test_04_crawler_auditor.py | 1 | 0 | 0 |
| test_05_content_matcher.py | 1 | 0 | 0 |
| test_06_gsc_ga4_connectors.py | 1 | 0 | 0 |
| test_07_opportunity_scorer.py | 1 | 0 | 0 |
| test_08_writer_and_qa.py | 1 | 0 | 0 |
| test_09_wordpress_workflow.py | 1 | 0 | 0 |
| test_10_full_e2e_flow.py | 1 | 0 | 0 |
| test_11_streamlit_smoke.py | 1 | 0 | 0 |
| test_12_live_api_http_mock.py | 3 | 0 | 0 |
| test_13_v3_regression_suite.py | 3 | 0 | 0 |
| test_14_v4_audit_fixes.py | 5 | 0 | 0 |
| test_15_automation_and_qa_pipeline.py | 5 | 0 | 0 |
| test_16_advanced_15_layer_qa.py | 11 | 0 | 0 |
| test_17_v5_stabilization.py | 9 | 0 | 0 |
| test_18_production_e2e_regression.py | 10 | 0 | 0 |
| test_19_recovery_safety.py | 38 | 0 | 0 |
| test_20_real_streamlit_smoke.py | 14 | 0 | 0 |
| test_21_independent_reviewer.py | 13 | 0 | 0 |
| test_22_incremental_watermarks.py | 14 | 0 | 0 |
| test_23_scheduler_restart.py | 8 | 0 | 0 |
| test_24_final_mock_workflow.py | 8 | 0 | 0 |
| test_25_competitor_evidence.py | 14 | 0 | 0 |
| test_26_daily_optimization.py | 9 | 0 | 0 |
| test_27_partial_sync_dependencies.py | 10 | 0 | 0 |
| test_28_groq_reviewer.py | 17 | 0 | 0 |
| test_29_serpapi_integration.py | 19 | 0 | 0 |
| test_30_provider_ui_and_secrets.py | 2 | 0 | 0 |
| test_31_autonomous_planning.py | 11 | 0 | 0 |
| test_32_autonomous_cycle.py | 10 | 0 | 0 |
| test_33_human_draft_delivery.py | 9 | 0 | 0 |
| test_34_autonomous_inputs_ui.py | 10 | 0 | 0 |
| test_35_gsc_source_identity.py | 7 | 0 | 0 |
| test_36_workflow_progress.py | 9 | 0 | 0 |

---

Lịch sử kiểm thử trước cập nhật tiến độ:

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

# TEST RESULTS — AI tự thực hiện, người dùng duyệt gửi nháp

Ngày 2026-11-07, Asia/Bangkok. **263 PASS / 0 FAIL / 0 ERROR / 0 SKIPPED / 0 TIMEOUT** trong lượt full regression duy nhất của thay đổi này. 34 module, 153,74 giây, exit 0.

Lệnh: `.venv\Scripts\python.exe scripts/run_tests.py`. Giới hạn 60 giây/module, 300 giây/toàn suite. Runner dùng DB tạm, bỏ credential thật, chặn DNS/socket và đặt chế độ cũ cho regression; test autonomy bật chế độ mới tường minh. Các giao tiếp ngoài hệ thống dùng mock. Không gọi Google, Gemini, Groq, SerpApi hoặc WordPress thật để kiểm thử.

- Test 24: 8 PASS — START ALL → sync → sitemap → audit → scoring → lập kế hoạch/viết/QA → Approval Gate. Chạy cả chế độ cũ/mới, Gemini/Groq reviewer, GA4 thành công/thất bại; không ghi WordPress trước duyệt.
- Test 31: 11 PASS — plan hợp lệ/cache/ngày đến hạn, từ chối ID/URL/action/ngày bịa, thiếu key/budget/paused/fallback và dữ liệu mới không nhân đôi task.
- Test 32: 10 PASS — việc đến hạn, URL NEW xác nhận vắng mặt, điều kiện UPDATE, hạn mức ngày, QA lỗi, sửa có version/QA lại, dừng tối đa 3 lần hoặc trước vượt budget, không sửa bài đã duyệt.
- Test 33: 9 PASS — duyệt tường minh, policy tắt, QA stale, slug trùng, timeout/đối soát/không POST lặp, autosave giữ parent public, bảo vệ bài gốc thay đổi hoặc autosave khác.
- Test 34: 10 PASS — đọc WordPress GET-only/upsert, lỗi HTTP/ID/pagination không commit nửa chừng, tìm đối thủ từ kết quả SERP thật giả lập, thiếu key/không bằng chứng không bịa target, 3 AppTests chế độ mới không tự chạy việc/ghi WP khi render.
- Test 20: 14 Streamlit AppTests toàn bộ ứng dụng PASS; test 30 kiểm tra nút API và che credential PASS. Test scheduler restart/double-start/crash/lease/stale/shutdown và các chốt QA/WordPress cũ đều PASS.

Trước full run: nhóm 31–33 từng có 3 lỗi, gồm SQL dùng sai conflict key ở NEW và fixture reviewer MagicMock thiếu job_id chuỗi. Sửa một vòng và 28 PASS; bổ sung test giới hạn sửa/budget rồi nhóm 32 đạt 10 PASS. Nhóm E2E ban đầu 4 lỗi do fixture WP thiếu title/slug bắt buộc; sửa fixture một vòng và cả 8 PASS. Không lỗi nào vượt 3 vòng sửa. Không chạy lại toàn suite sau sửa nhỏ.

Syntax 115 file Python và import core/connector/service/UI qua runner offline PASS, `pip check` PASS. Manifest `logs/autonomy_verified_source.json` khớp source cuối. Migration init hai lần trên bản sao PASS, giữ nguyên 37 bảng hiện có ngoài websites/sqlite_sequence; chỉ thêm 3 bảng autonomy/delivery. SQLite thật integrity ok. Nội dung sáu bảng bảo vệ khớp backup từng row: Content Master 117, products 29, facts 856, tasks 45, drafts 26, versions 29.

Streamlit khởi động lại source mới tại `http://127.0.0.1:8501`, health `200 ok`. Automation **PAUSED**. Cấu hình AI tự động và gửi draft sau người duyệt đã bật; worker nền giữ WP_READ_ONLY_MODE=true, ALLOW_AUTOPUBLISH=false, WP_ALLOW_DIRECT_PUBLISH=false. Đây là ngoại lệ gửi nháp do con người chọn, không phải cho phép worker tự ghi WordPress.

**LIVE provider/WordPress integration: SKIPPED**, không gán PASS từ mock. Không tạo WordPress draft thật hoặc publish. **NOT READY FOR LIVE** theo tiêu chuẩn nghiệm thu yêu cầu bằng chứng kết nối thật; source đã sẵn sàng cho người vận hành bấm START ALL để bắt đầu xác minh/vận hành có kiểm soát.

## Kết quả từng module của lượt full run

| Module | PASS | FAIL/ERROR | SKIPPED | Giây pytest |
| --- | ---: | ---: | ---: | ---: |
| test_01_import_master.py | 1 | 0 | 0 | 1.412 |
| test_02_import_products.py | 1 | 0 | 0 | 1.811 |
| test_03_import_sitemap.py | 1 | 0 | 0 | 0.395 |
| test_04_crawler_auditor.py | 1 | 0 | 0 | 0.639 |
| test_05_content_matcher.py | 1 | 0 | 0 | 1.008 |
| test_06_gsc_ga4_connectors.py | 1 | 0 | 0 | 0.496 |
| test_07_opportunity_scorer.py | 1 | 0 | 0 | 0.544 |
| test_08_writer_and_qa.py | 1 | 0 | 0 | 2.993 |
| test_09_wordpress_workflow.py | 1 | 0 | 0 | 3.511 |
| test_10_full_e2e_flow.py | 1 | 0 | 0 | 3.133 |
| test_11_streamlit_smoke.py | 1 | 0 | 0 | 4.374 |
| test_12_live_api_http_mock.py | 3 | 0 | 0 | 2.743 |
| test_13_v3_regression_suite.py | 3 | 0 | 0 | 5.264 |
| test_14_v4_audit_fixes.py | 5 | 0 | 0 | 6.241 |
| test_15_automation_and_qa_pipeline.py | 5 | 0 | 0 | 1.737 |
| test_16_advanced_15_layer_qa.py | 11 | 0 | 0 | 0.818 |
| test_17_v5_stabilization.py | 9 | 0 | 0 | 1.764 |
| test_18_production_e2e_regression.py | 10 | 0 | 0 | 1.109 |
| test_19_recovery_safety.py | 38 | 0 | 0 | 10.954 |
| test_20_real_streamlit_smoke.py | 14 | 0 | 0 | 6.669 |
| test_21_independent_reviewer.py | 13 | 0 | 0 | 3.498 |
| test_22_incremental_watermarks.py | 14 | 0 | 0 | 5.401 |
| test_23_scheduler_restart.py | 8 | 0 | 0 | 2.527 |
| test_24_final_mock_workflow.py | 8 | 0 | 0 | 14.788 |
| test_25_competitor_evidence.py | 14 | 0 | 0 | 3.763 |
| test_26_daily_optimization.py | 9 | 0 | 0 | 3.729 |
| test_27_partial_sync_dependencies.py | 10 | 0 | 0 | 3.202 |
| test_28_groq_reviewer.py | 17 | 0 | 0 | 4.835 |
| test_29_serpapi_integration.py | 19 | 0 | 0 | 5.234 |
| test_30_provider_ui_and_secrets.py | 2 | 0 | 0 | 3.286 |
| test_31_autonomous_planning.py | 11 | 0 | 0 | 5.467 |
| test_32_autonomous_cycle.py | 10 | 0 | 0 | 4.277 |
| test_33_human_draft_delivery.py | 9 | 0 | 0 | 3.368 |
| test_34_autonomous_inputs_ui.py | 10 | 0 | 0 | 5.480 |

Bằng chứng: `logs/recovery_regression.log`, `logs/autonomy_full_regression.out.log`, `logs/regression_test_*.xml`, `logs/autonomy_migration.json`, `logs/autonomy_delivery_verification.json`. Log không nằm trong ZIP sạch.
# Campaign camera — kiểm thử và baseline thật (09/11/2026)

**Full regression: 544/544 PASS**, 48 module, 328,43 giây; 0 FAIL/ERROR/SKIPPED/TIMEOUT. Do thêm nhóm campaign và AI references, giới hạn hữu hạn tăng từ 300 lên 360 giây toàn bộ; giữ 60 giây/module. Không đổi ngân sách AI để làm test đạt. Bằng chứng `logs/camera_campaign_full.out.log`, `logs/regression_*.xml`.

Sau full suite, thử Ollama thật lộ bản xem trước lặp audit HTTP. Sửa gộp đúng audit HTTP với cùng scope/barrier (giữ inspect và barrier mới), rồi kiểm tra lại **26 contract + 33 Agent + 20 Plan execution PASS**. Catalog hiện có **545 test**; chưa chạy lại toàn bộ sau chỉnh sửa cuối này. Hai AppTest bổ sung dùng snapshot số liệu/Plan thật trong DB tạm đều PASS, không gọi mạng và không cấp approval thật. Bằng chứng `logs/camera_campaign_final_44.xml`, `_42.xml`, `_45.xml`, `logs/camera_campaign_live_ui.xml`.

- Nhóm mới 28 test campaign: đích chính ngoài blog sitemap, bind/hash, scope độc lập, source PARTIAL/MOCK/API lỗi, Free Plan, pause/cancel, dependency, ngân sách không lặp plan, due/candidates lọc trước LIMIT, link chỉ tới landing vừa xác minh, không tự gửi draft khác nhóm, UI và citation tách organic rank.
- SerpApi 28 test: thêm parser references, nguồn/URL lỗi hoặc chứa credential bị loại, không lưu page_token/URL provider có key, nâng cache legacy một lần, giữ cache organic khi hết quota nâng AI.
- Các lỗi trong quá trình sửa được sửa và xác nhận lại: thiếu import normalize_url trong nhánh link mới; bản gộp đầu tiên quá rộng với inspect. Không che FAIL hoặc dùng mock PASS thay nghiệm thu website.
- Syntax/import 146 file PASS; migration hai lần trên bản sao riêng PASS, 45 bảng.

**LIVE READ-ONLY:** primary HTTP 200, indexability kỹ thuật phù hợp, GSC báo đã lập chỉ mục. Count đúng khoảng 2.485 từ thay cho cảnh báo 24 từ giả. Ba SERP organic trả 7/8/7 hàng không có HTD; ba AI Overview có references nhưng chưa thấy HTD. Không đo AI Mode, không bảo đảm vị trí ngoài mẫu. Không ghi WordPress thật; 30 drafts/37 versions cũ giữ nguyên nội dung.

Plan 3 bước hiện `PLAN_READY` từ trợ lý, chưa được người dùng duyệt, chưa có job thực thi hoặc review bài mới thật. Mục tiêu xếp hạng/citation chưa đạt. Xem `CAMERA_SEO_PRIORITY_PLAN.md`; giữ **NOT READY FOR FULL AUTONOMOUS LIVE**.

Các phần sau là lịch sử checkpoint trước campaign.

---

# OAuth, Plan và kết nối thực tế — 09/11/2026

**Full regression: 507/507 PASS, 47 module, 293,62 giây.** Timeout 60 giây/module, 300 giây toàn bộ; 0 FAIL, ERROR, SKIPPED hoặc TIMEOUT. Chỉ chạy full regression một lần sau các sửa cuối. Test offline chặn mạng thật, dùng SQLite tạm và mock provider; không ghi WordPress thật. Bằng chứng: `logs/live_readiness_test_summary.json`, `logs/live_readiness_full.out.log`, `logs/regression_*.xml`.

Test mới: OAuth import đúng, browser/callback dùng một state, mã hóa token, timeout giữ token cũ, thiếu file client không mở browser và thao tác nút OAuth bằng Streamlit AppTest; dependency repair giới hạn một lượt, không sửa tool/đích/cạnh hợp lệ, không bỏ hàng rào lập lịch; output compact khôi phục mô tả do server quản lý mà giữ trần 4096 token. Syntax 144 file/import PASS; hai lần migration trên bản sao riêng PASS.

Kiểm tra vận hành thật, tách khỏi regression:

| Kiểm tra | Kết quả và giới hạn |
| --- | --- |
| Google OAuth/GSC/GA4 | PASS sau khi người dùng cấp quyền lại; quyền chỉ đọc |
| Đồng bộ LIVE incremental | PASS: GSC 838 dòng, GA4 164 dòng, 04–07/11; watermark 07/11/2026 |
| WordPress xác thực | PASS GET users/me; chưa thử quyền ghi/delivery thật |
| Groq model | PASS GET models; chưa phải review QA thật mới |
| Ollama | Lượt đầu NOT_VERIFIED do hết output; sau sửa compact, phân tích hoàn tất 76 giây, 3.951 token local |
| Chất lượng phương án/Plan | CHƯA NGHIỆM THU; phương án chỉ qua validation cấu trúc, chưa được duyệt thực thi |
| SerpApi | Free Plan đã xác minh; 3 search thật trả 7/8/7 hàng, không có HTD trong các hàng trả; không chứng minh AI citation/thứ hạng ngoài mẫu |
| QA bài mới → WordPress thật | NOT_VERIFIED: chưa tạo/gửi bài mới trong đợt này; cả hai sổ delivery 0 |
| Cloud 24/7 | NOT_DEPLOYED |
| Bảo toàn SQLite | PASS integrity/FK, số lượng dữ liệu được bảo vệ và HTML drafts không đổi |

Trạng thái vẫn **NOT READY FOR FULL AUTONOMOUS LIVE**. Không đồng nhất mock PASS hoặc kết nối API thành công với hoàn thành mục tiêu SEO. Tham chiếu `AUDIT_FIX_REPORT.md` về giới hạn trang danh mục camera WooCommerce.

Các phần dưới là lịch sử checkpoint trước đợt này.

---

