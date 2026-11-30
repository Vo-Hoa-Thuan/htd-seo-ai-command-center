"""Streamlit controls for the local Discovery and Gap workflow."""
from datetime import date

import streamlit as st

from connectors.backlink_providers import (
    FIXTURE_COMPETITOR,
    CSVBacklinkProvider,
    DisabledBacklinkAPI,
    FixtureBacklinks,
    FixtureSearch,
    ManualSearch,
)
from services.backlink_evidence import (
    ANDROID,
    CAMERA,
    CATEGORIES,
    MAX_CSV_BYTES,
    PRIORITY_KEYWORDS,
    htd_target,
    keyword_key,
    safe_csv,
    suggested_target,
)

EXPORT_FIELDS = (
    "hostname", "source_url", "target_url", "anchor", "rel", "category", "context", "automotive_signal",
    "verification", "verification_label", "label", "provider", "snapshot", "collected_at", "observed_at",
    "suggested_target", "coverage", "fetch_status", "fetch_reason", "fetch_url", "mock_evidence", "claim_variants",
)


def _select_run(label, entries):
    options = {row["id"]: f"{row['label']} · {row['provider']} · {row['snapshot']} · {row['id'][:8]}"
               for row in entries if row["status"] == "READY"}
    return st.selectbox(label, ["", *options], format_func=lambda k: options.get(k, "Chưa chọn"))


def _suggest_campaign(keyword, target):
    st.session_state["backlink_workflow_keyword"] = keyword
    st.session_state["backlink_workflow_target"] = target


def render_backlink_discovery(engine):
    st.title("Backlink Discovery")
    st.subheader("Chọn chiến dịch")
    campaigns = st.columns(2)
    campaigns[0].button("Camera hành trình ô tô", on_click=_suggest_campaign,
                        args=("camera hành trình ô tô", CAMERA))
    campaigns[1].button("Android Box ô tô", on_click=_suggest_campaign, args=("android box ô tô", ANDROID))
    st.markdown("[Chọn nguồn LIVE và xác minh](#kham-pha-live) · [Tạo nội dung và duyệt](#backlink-content-studio) · "
                "[Xuất bản nháp](#backlink-content-studio) · [Theo dõi kết quả](#backlink-intelligence)")
    st.session_state.backlink_intelligence_scope = None
    storage = ("SQLite local · giữ sau khi khởi động lại" if engine.storage_mode == "LOCAL_PERSISTENT"
               else "SQLite tạm · chỉ trong phiên")
    st.caption(f"{engine.storage_mode} · {storage}. LIVE external crawl và Backlink API · BLOCKED.")
    with st.expander("Keyword ưu tiên"):
        st.write(" · ".join(PRIORITY_KEYWORDS))
    cols = st.columns(2)
    keyword = cols[0].text_input("Keyword", PRIORITY_KEYWORDS[0], max_chars=160, key="backlink_workflow_keyword")
    chosen = cols[1].selectbox("URL SEO mục tiêu", ["Gợi ý theo keyword", CAMERA, ANDROID, "URL HTD khác"],
                              key="backlink_workflow_target")
    try:
        if chosen == "URL HTD khác":
            target = htd_target(st.text_input("URL HTD", max_chars=2048))
        else:
            target = suggested_target(keyword) if chosen == "Gợi ý theo keyword" else chosen
    except ValueError:
        st.info("Nhập URL HTTPS thuộc htd.net.vn để chọn trang đích.")
        return
    if not target:
        st.info("Chọn trang đích HTD phù hợp với keyword này.")
        return
    st.caption(f"Trang đích: {target}")
    if not keyword_key(keyword):
        st.info("Nhập keyword để lưu đối thủ và dữ liệu.")
        return
    scope = (keyword_key(keyword), target)
    st.session_state.backlink_intelligence_scope = scope

    with st.form("backlink_competitor"):
        competitor_input = st.text_input("Đối thủ theo keyword", max_chars=2048)
        if st.form_submit_button("Lưu đối thủ"):
            try:
                st.success(f"Đã lưu {engine.add_competitor(keyword, competitor_input)}.")
            except ValueError:
                st.error("Nhập hostname hoặc URL hợp lệ của đối thủ.")

    st.subheader("Chọn nguồn tìm kiếm")
    provider = st.selectbox("Data provider", ["Danh sách thủ công", "Fixture", "CSV backlink", "GSC Links export", "Backlink API"])
    selected = None
    if provider == "Danh sách thủ công":
        entries = st.text_area("URL hoặc hostname, mỗi dòng một mục", max_chars=16000,
                               placeholder="https://garage.example/guide | gara ô tô")
        selected = ManualSearch(entries.splitlines())
    elif provider == "Fixture":
        selected = FixtureSearch()
    elif provider == "Backlink API":
        selected = DisabledBacklinkAPI()
        st.info("BLOCKED · API trả phí đang tắt.")
    else:
        upload = st.file_uploader("Import CSV backlink", type="csv")
        if upload and upload.size <= MAX_CSV_BYTES:
            selected = CSVBacklinkProvider(upload.getvalue(), gsc=provider == "GSC Links export")
        elif upload:
            st.error("Tệp vượt quá 1.000.000 byte.")

    contenders = engine.competitors(keyword)
    if any(not row["scope_url"] for row in contenders):
        st.warning("URL đối thủ đã lưu bị ẩn vì không an toàn. Hãy bỏ đăng ký và nhập URL sạch.")
    hosts = [row["hostname"] for row in contenders]
    if provider in {"CSV backlink", "GSC Links export"}:
        import_owner = st.selectbox("Dataset thuộc về", ["HTD", *hosts])
        snapshot = st.date_input("Ngày snapshot", date.today())

    if st.button("Chạy Discovery", disabled=selected is None, type="primary"):
        try:
            if provider in {"Danh sách thủ công", "Fixture"}:
                run = engine.discover(keyword, target, selected)
            elif provider == "Backlink API":
                run = engine.import_backlinks(keyword, target, selected)
            else:
                run = engine.import_backlinks(keyword, target, selected,
                    competitor="" if import_owner == "HTD" else import_owner, snapshot=snapshot.isoformat())
            st.session_state.backlink_selected_run = (scope, run["id"])
        except ValueError:
            st.error("Dữ liệu không hợp lệ. Kiểm tra URL, cột nguồn và định dạng UTF-8 của CSV.")

    if provider == "Fixture" and st.button("Tạo hai dataset fixture để thử gap"):
        rival = engine.add_competitor(keyword, FIXTURE_COMPETITOR)
        fixture = FixtureBacklinks()
        snapshot = engine.now().date().isoformat()
        engine.import_backlinks(keyword, target, fixture, snapshot=snapshot)
        engine.import_backlinks(keyword, target, fixture, competitor=rival, snapshot=snapshot)
        hosts = [row["hostname"] for row in engine.competitors(keyword)]
        st.success("Đã tạo hai dataset FIXTURE.")

    st.subheader("Backlink Gap")
    rival = st.selectbox("Đối thủ phân tích", ["", *hosts], format_func=lambda k: k or "Chưa chọn")
    if rival and st.button("Bỏ đối thủ khỏi keyword"):
        engine.remove_competitor(keyword, rival)
        st.rerun()
    left, right = st.columns(2)
    with left:
        own = _select_run("Dataset HTD", engine.imports(keyword, target))
    with right:
        peer = _select_run("Dataset đối thủ", engine.imports(keyword, target, competitor=rival) if rival else [])
    if st.button("Chạy Backlink Gap"):
        run = engine.gap(keyword, target, rival, own, peer)
        st.session_state.backlink_selected_run = (scope, run["id"])

    saved = st.session_state.get("backlink_selected_run")
    if engine.storage_mode == "LOCAL_PERSISTENT":
        history = engine.history(keyword, target)
        if history:
            labels = {row["id"]: f"{row['kind']} · {row['label']} · {row['snapshot']} · {row['id'][:8]}"
                      for row in history}
            selected_run = st.selectbox("Kết quả đã lưu", list(labels), format_func=labels.get)
            if st.button("Mở kết quả đã lưu"):
                saved = st.session_state.backlink_selected_run = (scope, selected_run)
            if not saved or saved[0] != scope:
                saved = (scope, history[0]["id"])
    if not saved or saved[0] != scope:
        st.info("Chạy Discovery, nhập CSV hoặc chọn hai dataset để xem kết quả.")
        return
    run = engine.run(saved[1])
    if run is None:
        return
    st.subheader("Cơ hội backlink")
    st.caption(f"{run['label']} · {run['provider']} · {run['status']} · snapshot {run['snapshot'] or '—'}")
    evidence = run["evidence"]
    if run["kind"] == "GAP":
        if evidence["reason"]:
            st.warning(f"DATA_NOT_AVAILABLE · {evidence['reason']}")
        else:
            st.caption("OBSERVED_SAMPLE · Chênh lệch giữa hai mẫu theo hostname. Cơ hội cần xác minh.")
            sample = evidence["sample"]
            st.caption(f"{sample['htd_pairs']} cặp URL HTD · {sample['competitor_pairs']} cặp URL đối thủ")
    else:
        st.caption(f"{evidence['accepted']} mục · {evidence['duplicates']} trùng · {evidence['error_count']} lỗi")
        if evidence["errors"]:
            st.dataframe(evidence["errors"], hide_index=True)
        if run["label"] == "FIXTURE" and not run["competitor"] and st.button("Xác minh HTTP mock"):
            result = engine.verify_fixture(run["id"])
            st.success(f"MOCK · {result['checked']} kiểm tra mới · {result['cached']} từ cache")

    domain = st.text_input("Lọc domain", max_chars=253).strip().lower()
    category = st.selectbox("Loại nguồn", ["Tất cả", *CATEGORIES])
    automotive_only = st.checkbox("Chỉ nguồn có dấu hiệu liên quan ô tô")
    rows = [row for row in engine.opportunities(run["id"])
            if domain in row["hostname"] and (category == "Tất cả" or row["category"] == category)
            and (not automotive_only or row["automotive_signal"])]
    if run.get("legacy_urls_hidden") or any(row.get("legacy_urls_hidden") for row in rows):
        st.warning("URL cũ không an toàn đã bị ẩn. Dùng bản sao SQLite local để dọn dữ liệu trước khi chia sẻ.")
    if not rows:
        st.info("Không có cơ hội trong phạm vi hiện tại.")
        return
    st.dataframe(rows, hide_index=True)
    st.download_button("Export CSV", data=safe_csv(rows, EXPORT_FIELDS),
                       file_name="htd-backlink-opportunities.csv", mime="text/csv")
