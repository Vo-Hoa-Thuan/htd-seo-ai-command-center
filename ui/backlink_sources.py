"""Multi-source evidence in the existing Backlink Discovery page."""
from datetime import datetime, timedelta, timezone

import streamlit as st

from connectors.backlink_sources import ATTRIBUTION, PROVIDERS, overpass_query
from services.backlink_evidence import ANDROID, CAMERA
from services.backlink_multi_source import (
    COMPETITOR_PROVIDERS,
    PAGE_SIZE,
    QUERY_PROVIDERS,
    MultiSourceDiscovery,
    discovery_queries,
    evidence_csv,
    summarize,
    verification_proposal,
)

_CAMPAIGNS = {CAMERA: "camera hành trình ô tô", ANDROID: "android box ô tô"}
_FILTERS = {
    "Tất cả": None,
    "Kết quả tìm kiếm": "SEARCH_RESULT",
    "Nhắc đến HTD": "BRAND_MENTION",
    "Blog ô tô": "AUTOMOTIVE_BLOG",
    "Bài cộng tác biên tập": "GUEST_POST",
    "Trang tài nguyên": "RESOURCE_PAGE",
    "Gara": "GARAGE",
    "Đại lý": "DEALER",
    "Đối tác": "PARTNER",
    "Chờ xác minh": "UNVERIFIED",
    "Đã xác minh": "VERIFIED_BACKLINK",
}


def _import(service, keyword, target, rivals):
    choices = {key: provider for key, provider in PROVIDERS.items() if provider.import_format}
    key = st.selectbox("Nguồn nhập", tuple(choices), format_func=lambda k: choices[k].title, key="ms_provider")
    provider = choices[key]
    st.caption(provider.requirements)
    with st.form("ms_import"):
        file = st.file_uploader("File bằng chứng", type=[provider.import_format], max_upload_size=1, key=f"ms_upload_{key}")
        competitor = st.selectbox("Phạm vi file", ("", *rivals),
                                  format_func=lambda item: item or "Chiến dịch HTD",
                                  disabled=key not in COMPETITOR_PROVIDERS)
        observed = st.text_input("Ngày quan sát trong báo cáo (YYYY-MM-DD, nếu có)")
        dataset = st.text_input("Tên báo cáo hoặc release nguồn", help="Common Crawl yêu cầu tên release.")
        query = st.text_input("Truy vấn đã dùng", disabled=key not in QUERY_PROVIDERS)
        submitted = st.form_submit_button("Nhập bằng chứng")
    if submitted:
        if file is None:
            st.warning("Chọn file bằng chứng trước khi nhập.")
            return
        try:
            result = service.ingest(
                keyword, target, key, file.getvalue(),
                competitor=competitor if key in COMPETITOR_PROVIDERS else "",
                dataset=dataset, query=query if key in QUERY_PROVIDERS else "", observed_on=observed or None,
            )
        except (ValueError, PermissionError) as exc:
            error = str(exc)
            st.error(f"Không thể nhập file ({error if error.isascii() and error.replace('_', '').isalnum() and error.isupper() else 'INVALID_INPUT'}).")
        else:
            status = "Đã lưu" if result["created"] else "Đã có batch này"
            st.success(f"{status} · {result['accepted']} bằng chứng · {result['rejected']} dòng bị loại")
            if result["errors"]:
                st.dataframe(result["errors"], hide_index=True)


def _propose(rows, all_evidence):
    eligible = {}
    blocked = {row["source_url"] for row in all_evidence if row["classification"] == "BLOCKED"}
    for row in rows:
        if row["source_url"] in blocked or row["classification"] not in {"OBSERVED_BACKLINK", "UNVERIFIED", "POTENTIAL_LINK_SOURCE", "SEARCH_RESULT"}:
            continue
        if row["source_url"].startswith("https://"):
            eligible[row["source_url"]] = row
    with st.expander("Xem trước batch xác minh nguồn"):
        st.caption("Chọn tối đa 10 URL nguồn. Bản xem trước chưa gắn SQLite và chưa cấp quyền gửi request.")
        choices = st.multiselect("Trang nguồn", tuple(eligible)[:200], max_selections=10)
        if st.button("Tạo phạm vi xem trước", disabled=not choices):
            expiry = int((datetime.now(timezone.utc) + timedelta(hours=2)).timestamp())
            try:
                plan, review_hash = verification_proposal(
                    [(source, eligible[source].get("target_url") or st.session_state.ms_target) for source in choices],
                    pilot_id="htd-inbound-source-review", expires=expiry,
                )
            except ValueError:
                st.error("Một URL không đạt điều kiện exact allowlist. Hãy kiểm tra lại URL nguồn.")
            else:
                st.json({"plan": plan.binding(), "review_hash": review_hash, "status": "APPROVAL_REQUIRED"})


def render_multi_source(engine):
    st.subheader("Nguồn dữ liệu và cơ hội Backlink")
    target = st.selectbox("Chiến dịch đối chiếu", tuple(_CAMPAIGNS), format_func=lambda value: _CAMPAIGNS[value].title(),
                          key="ms_target")
    keyword = _CAMPAIGNS[target]
    service = MultiSourceDiscovery(engine)
    rivals = [r["hostname"] for r in engine.competitors(keyword)]
    setup, queries, evidence, gap, recovery = st.tabs(
        ["Nguồn và nhập dữ liệu", "Truy vấn khám phá", "Cơ hội và bằng chứng", "Khoảng trống đối thủ", "Link hỏng và khôi phục"])
    with setup:
        st.table([source.health() for source in PROVIDERS.values()])
        st.caption("Quota đang mở: 0 request. SEARCH/Overpass LIVE cần phạm vi và phê duyệt riêng.")
        _import(service, keyword, target, rivals)
        st.caption(ATTRIBUTION)
    with queries:
        verified_context = st.text_input("Sản phẩm hoặc nội dung HTD đã xác nhận (tùy chọn)", max_chars=120)
        st.table(discovery_queries(target, verified_context=verified_context))
        with st.expander("Mẫu Overpass cho một vùng nhỏ"):
            st.caption("Ví dụ giới hạn một phần TP.HCM. Chỉ dựng truy vấn để rà soát.")
            st.code(overpass_query(10.72, 106.61, 10.87, 106.78), language="text")
            st.caption(ATTRIBUTION)
    with evidence:
        selected = st.selectbox("Loại cơ hội", tuple(_FILTERS))
        tag = _FILTERS[selected]
        rows = service.evidence(keyword, target)
        matching = [r for r in rows if not tag or (
            (tag == "UNVERIFIED" and r["verification"] == "UNVERIFIED" and r["kind"] != "BUSINESS_OPPORTUNITY"
             and r["classification"] != "BLOCKED")
            or tag in {r["classification"],r["kind"]} or tag in r["signals"])]
        counts, _ = summarize(rows)
        st.caption(f"{counts['opportunities']} cơ hội · {counts['domains']} domain · {counts['evidence']} bằng chứng")
        page_count = max(1, (len(matching)+PAGE_SIZE-1)//PAGE_SIZE)
        page = st.selectbox("Trang bằng chứng", tuple(range(1, page_count+1)))
        if matching:
            st.dataframe(matching[(page - 1) * PAGE_SIZE:page * PAGE_SIZE], hide_index=True)
            with st.expander("Gộp cơ hội trùng URL"):
                grouped_counts = summarize(matching)[0] if tag else counts
                grouped_pages = max(1, (grouped_counts["opportunities"] + PAGE_SIZE - 1) // PAGE_SIZE)
                group_page = st.selectbox("Trang cơ hội đã gộp", tuple(range(1, grouped_pages + 1)))
                _, grouped = summarize(matching, offset=(group_page - 1) * PAGE_SIZE)
                st.dataframe(grouped, hide_index=True)
        else:
            st.caption("Chưa có bằng chứng cho bộ lọc này.")
        if tag == "VERIFIED_BACKLINK":
            st.info("Chưa có bằng chứng xác minh LIVE đủ điều kiện trong module này.")
        st.download_button("Tải CSV bằng chứng đa nguồn", evidence_csv(matching), "backlink-evidence.csv",
                           mime="text/csv", disabled=not matching)
        _propose(matching, rows)
    with gap:
        if rivals:
            rival = st.selectbox("Chọn đối thủ đã đăng ký", rivals)
            gap_rows = service.gap(keyword, target, rival)
            if gap_rows:
                st.dataframe(gap_rows, hide_index=True)
            else:
                st.caption("Chưa có khoảng trống từ các mẫu có thể so sánh.")
        st.caption("Khoảng trống dựa trên các mẫu cùng provider. Đăng ký đối thủ ở phần Backlink Discovery phía trên.")
    with recovery:
        st.caption("Bằng chứng từ monitor hiện tại mang nhãn MOCK. HTTP 404/410 là ứng viên link hỏng; LOST cần lịch sử từng thấy link.")
        recovery_rows = service.recovery(target)
        if recovery_rows:
            st.dataframe(recovery_rows, hide_index=True)
        else:
            st.caption("Chưa có quan sát monitor trong chiến dịch.")
