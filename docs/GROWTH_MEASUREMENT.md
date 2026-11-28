# P5-GROWTH-001 — Growth Measurement & Experiments

Phạm vi local/cache/mock cho năm danh mục; camera và Android được ưu tiên khi cùng điều kiện. Không có API call, LLM, public write, traffic generation hoặc scheduler execution trong engine này.

## Dùng trên Growth Center

Tám tab mới: Growth Dashboard, Baseline Comparison, SEO Experiments, Traffic Trends, Conversion Overview, Growth Recommendations, Evidence & Confidence và Approval Queue. Chọn scope ở Growth Center, nhãn dữ liệu, landing, cluster và kỳ quá khứ; bấm lưu baseline từ cache. Tạo hai baseline trước/sau cùng số ngày, không chồng lấn, cùng property/landing/cluster/nhãn/phân đoạn rồi so sánh. UI chỉ hiển thị dữ liệu cùng nhãn.

GSC cache hiện chỉ hỗ trợ `web / device ALL / country ALL`; yêu cầu mobile/country/image bị từ chối, không suy ra segment. Chỉ cộng các query rows đã được GSC trả, không coi là tổng property (ẩn danh/giới hạn dữ liệu GSC có thể làm thiếu). Click và impression cộng riêng, CTR và average position tính trọng số đúng impressions. Không cộng clicks với GA4 sessions. GA4 là landing/session attribution, không phải query attribution.

Reuse IncrementalSync coverage/upsert cho GSC, KeywordIntelligence aggregate, DistributionAttribution P4 cho GA4. GA4 cần report đủ dimensions/date/source/medium/campaign/content/channel; organic-only cache cũ không được giả làm full attribution. Snapshot mới nhất thay từng ngày; kỳ thiếu giữ UNKNOWN, không điền 0. Ngày zero của report đầy đủ có thể là 0. Có thể lọc UTM campaign qua service `baseline(..., campaign=...)`. UI attribution chi tiết/campaign đã có trong Distribution; baseline UI mới tập trung landing và cluster.

Freshness dựa timestamp lưu coverage/report, tối đa 7 ngày, không phải tự kiểm tra lại tài khoản Google. Historical window vẫn dùng được nếu bằng chứng được thu thập gần đây. Baseline bất biến theo SHA-256, cùng input/evidence không tạo bản trùng; nguồn thay đổi tạo snapshot mới. Label LIVE/MOCK/IMPORTED/DEMO không được trộn. Daily boundaries theo property; chưa xác minh timezone giữa GSC và GA4 nên không suy ra quan hệ theo giờ hoặc nhân quả giữa hai nguồn.

## Phát hiện và đề xuất

Minimum 100 impressions cho **mỗi** kỳ để đưa tín hiệu SEO; mẫu 1–5 impressions giữ LOW và HOLD/INVESTIGATE. Delta luôn là số mô tả; thay đổi từ 0 không tạo relative percentage vô hạn. Position thấp hơn là cải thiện, không phải rank SERP tức thời. CTR dưới 2% là heuristic, chưa có benchmark theo intent/device. Content decay risk cần baseline ít nhất 10 clicks và giảm hơn 30%; mất hết clicks thành landing traffic loss. GA4 thay đổi nguồn cần ít nhất một kỳ 30 sessions; key events bằng 0 với 30 sessions chỉ là cơ hội điều tra, chưa phải lỗi tracking hay tỷ lệ chuyển đổi lý tưởng.

Actions UPDATE/EXPAND/LINK/CONSOLIDATE/INVESTIGATE/HOLD có evidence, lý do, priority, giả thuyết tác động, risk, dependency và approval PENDING. Đây là đầu vào xem xét roadmap, không sửa roadmap/plan đã duyệt, không tạo job. CONSOLIDATE không tự redirect/canonical. Keyword cannibalization dùng snapshot còn mới đúng scope/label; category snapshot chỉ tham chiếu, không gọi WordPress. AI observations dùng evidence của AI Search đúng kỳ; cited/not cited/unknown giữ nguyên, AI Mode NOT_SUPPORTED. Không gán GA4 conversions cho AI Overview.

## Experiment

Tám loại: title, meta, category intro, FAQ, internal link, content update, video placement, structured data. Lưu hypothesis, proposed change, target, baseline/hash, dates, approval reference, receipt và outcome/confounders/confidence. DRAFT → APPROVED (measurement only) → MEASURING → MEASURED. Không gọi trước/sau là A/B test. Confidence chỉ LOW hoặc DESCRIPTIVE_ONLY; không p-value, causal lift hay cam kết lên hạng.

Consent phép đo theo actor/hash/expiry không cho phép triển khai thay đổi. Public deployment vẫn cần pipeline QA01–14 và approval độc lập của engine hiện có. Chưa có receipt thì không MEASURING hoặc outcome. Trong task này chỉ `attach_mock_receipt` nhận mock readback, đúng target/experiment/start date, verified MOCK, có deployment approval reference; không nhận client LIVE. Receipt có hash chống thay đổi nhầm. Bản đã gắn không đọc lại; đánh giá lại cùng evidence không tạo comparison trùng.

**Giới hạn LIVE:** chưa tích hợp xác minh deployment receipt LIVE vào experiment; UI giữ chờ thay vì cho người dùng tự nhập chữ “deployed” để bỏ gate. Chưa có controlled experiment hoặc attribution AI conversion. Không có measured performance thật từ lượt phát triển này. Muốn nghiệm thu thực tế cần nguồn Google đầy đủ/còn mới, timezone/config hợp lệ và readback deployment riêng.

## An toàn, kiểm thử và rollback

Ba bảng additive: growth_baselines, growth_experiments, growth_comparisons. Không insert draft/legacy approval/job/schedule hoặc gọi transport CMS. Bản development chỉ chạy offline wrapper, fixture và DB riêng; .env, SQLite production và các policy hiện có giữ nguyên.

Backup trước task: `data/backups/p5_growth_001_20261113`. Chỉ rollback source liên quan, không xóa baseline/experiment/approval/receipt/outcome lịch sử. Bằng chứng: `logs/p5_growth_001_results.json`; không dùng số test PASS làm kết quả tăng traffic.
