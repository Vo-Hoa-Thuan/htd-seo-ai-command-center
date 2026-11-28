# P6 — Production readiness matrix

Các trạng thái dưới đây phân biệt code local với vận hành thật. Full mới: 962/962 PASS; 56 modules; 606.72 seconds; 0 failures/errors/skips/timeouts; one complete run. Không subsystem nào được gán VERIFIED_LIVE_READ_ONLY từ kết quả mock; external write mặc định NO-GO.

| Subsystem | Inventory/local evidence | LIVE read-only | External write | Approval safety | Operational readiness / blocker | Go/No-Go |
|---|---|---|---|---|---|---|
| Keyword Intelligence | VERIFIED_LOCAL; test53 | NOT_VERIFIED | NOT_VERIFIED | Planning consent ≠ execution | Production tables missing; Google/SERP fresh evidence chưa xác minh | GO local; NO-GO production |
| Content Cluster / roadmap | VERIFIED_LOCAL; test53 | NOT_VERIFIED | NOT_VERIFIED | Link/task proposals pending | Không tự sửa redirect/canonical/approved roadmap | GO proposal only |
| Category Growth | VERIFIED_LOCAL; test52, hai scopes | NOT_VERIFIED Term IDs/meta | BLOCKED: LIVE hard-disabled | Field/hash/TTL/scope + QA14 | Schema missing; CAS/capability/runtime LIVE chưa nghiệm thu | NO-GO deployment |
| AI Search | VERIFIED_LOCAL; test54 | NOT_VERIFIED | NOT_VERIFIED | Local proposal consent only | Schema missing; AI Mode NOT_SUPPORTED, citation không bảo đảm | GO local; NO-GO claims LIVE |
| Organic Distribution | VERIFIED_LOCAL; test55 | NOT_VERIFIED, defaults NOT_CONNECTED | BLOCKED: no live publisher | Per channel/account/hash/URL/slot/expiry | Schema missing; cần official adapters/OAuth/rights/consent | NO-GO publishing |
| Growth Measurement | VERIFIED_LOCAL; test56 | NOT_VERIFIED | NOT_VERIFIED | Measurement-only; no deployment grant | Schema missing; LIVE receipt unsupported; no causal evidence | GO descriptive local |
| Content Writer | VERIFIED_LOCAL; tests08/39/42/24 | NOT_VERIFIED actual inference | NOT_VERIFIED | Native QA required after generation | Mock writer output không xác nhận chất lượng/claims của bài thật | NO-GO production content acceptance |
| QA14 / Independent Reviewer | VERIFIED_LOCAL; tests21/41/50 | NOT_VERIFIED real full review | N/A | Complete proof/hash/rules/model/TTL; partial blocks | Credential/quota/content acceptance chưa làm mới | GO local protocol |
| Approval Center | VERIFIED_LOCAL; tests19/44/45/52 | NOT_VERIFIED UI process | NOT_VERIFIED | Expired/hash/scope fail closed; no consent transfer | App health chưa kết nối; không cấp approval production | NO-GO production execution |
| WP draft/autosave transport | VERIFIED_LOCAL; tests33/47 + P6 E2E | NOT_VERIFIED | NOT_VERIFIED | Explicit human or existing narrow policy + QA; no publish | Chưa có receipt thật; actual wp capability/meta/readback unknown | NO-GO external write |
| Worker/Scheduler | VERIFIED_LOCAL; tests23/46/51 | NOT_VERIFIED runtime health | NOT_VERIFIED | Lease/emergency/pause/recovery preserve gates | Chưa khởi động production; DB RUNNING không HEALTHY proof | NO-GO unattended production |
| GSC | VERIFIED_LOCAL; tests06/22/35 | NOT_VERIFIED | N/A | Read only; no send-to-AI grant | Chưa xác minh property/new data; cache web/ALL/ALL | NO-GO LIVE until Stage A |
| GA4 | VERIFIED_LOCAL; tests06/22/55/56 | NOT_VERIFIED | N/A | Sources/property/labels separated | Full attribution acquisition chưa tích hợp; key-event/timezone config unknown | NO-GO measurement LIVE claims |
| SerpApi | VERIFIED_LOCAL; tests29/48/54 | NOT_VERIFIED quota/account | N/A | No calls without quota/budget authorization | Local cap ≠ provider quota; AI Mode unsupported | NO-GO calls until quota verified |
| SQLite | VERIFIED_LOCAL integrity read-only `ok`, FK 0; migration/restore fixtures | N/A | NOT_VERIFIED production migration | Backup/restore no deletion | 16 required tables missing in current DB | BLOCKED operationally |
| Streamlit | VERIFIED_LOCAL; page/AppTests + 36-tab Growth | NOT_VERIFIED live localhost UI | N/A | Viewing does not start worker | Local health not connected; opening app may migrate DB | NO-GO production start |
| Docker / packaging | VERIFIED_LOCAL static guard; tests46/49 | NOT_VERIFIED daemon unavailable | N/A | Legacy/context exclusions fail closed | Actual build/image NOT_VERIFIED | NO-GO container release |
| Secrets / backup / recovery | VERIFIED_LOCAL encrypted fixtures, private backup/restore | NOT_VERIFIED operational drill | N/A | No secret values in evidence scan | Production restore/key recovery/access controls need separate rehearsal | NO-GO operational acceptance |

Operational blockers là BLOCKED cho rollout, không phải lỗi test local. Không biến NOT_VERIFIED thành PASS chỉ vì có credential/config. Không có Stage C–F authorization trong P6.
