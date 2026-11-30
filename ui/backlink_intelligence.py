"""Local intelligence and monitoring controls on the existing Backlink page."""
from collections import Counter
from datetime import UTC, datetime
import sqlite3

import streamlit as st

from services.backlink_evidence import MAX_CSV_BYTES, safe_csv
from services.backlink_intelligence import (
    PublicWebsiteSnapshot,
    anchor_options,
    business_contacts,
    rank_opportunities,
    save_anchor_option,
)
from core.config import _test_workspace
from services.backlink_live_discovery import SOURCE_COLUMNS, discovery_workspace, source_monitoring
from services.backlink_monitoring import BacklinkMonitor

_FIELDS = (
    "hostname", "source_url", "target_url", "category", "score", "domain_quality", "relevance",
    "risk", "status", "evidence_label", "confidence", "anchor", "anchor_type", "eligible", "breakdown",
    "evidence_basis",
)


def _summary(rows):
    if rows:
        st.write(dict(Counter(row["status"] for row in rows)))
        st.caption("Tổng trong dataset đang chọn. Điểm HTD dùng bằng chứng trong mẫu.")


def _opportunities(rows):
    if not rows:
        st.info("Chạy Discovery hoặc nhập CSV để xếp hạng theo bộ dữ liệu.")
        return
    columns = st.columns(4)
    domain = columns[0].text_input("Domain cơ hội").strip().casefold()
    category = columns[1].selectbox("Nhóm cơ hội", ["Tất cả", *sorted({r["category"] for r in rows})])
    status = columns[2].selectbox("Trạng thái bằng chứng", ["Tất cả", *sorted({r["status"] for r in rows})])
    risk = columns[3].selectbox("Rủi ro spam", ["Tất cả", *sorted({r["risk"] for r in rows})])
    levels = st.columns(3)
    min_score = levels[0].slider("Điểm HTD tối thiểu", 0, 100, 0)
    min_relevance = levels[1].slider("Liên quan chủ đề tối thiểu", 0, 100, 0)
    confidence = levels[2].selectbox("Độ tin cậy", ["Tất cả", "LOW", "MEDIUM", "HIGH"])
    qualified_only = st.checkbox("Chỉ cơ hội phù hợp", value=True)
    visible = [
        row for row in rows
        if domain in row["hostname"] and (category == "Tất cả" or row["category"] == category)
        and (status == "Tất cả" or row["status"] == status) and (risk == "Tất cả" or row["risk"] == risk)
        and (confidence == "Tất cả" or row["confidence"] == confidence)
        and row["score"] >= min_score and row["relevance"] >= min_relevance
        and (row["eligible"] or not qualified_only)
    ]
    if not visible:
        st.info("Không có cơ hội khớp bộ lọc.")
        return
    st.dataframe([{key: row.get(key) for key in _FIELDS[:-2]} for row in visible], hide_index=True)
    index = st.selectbox(
        "Chi tiết cách tính điểm",
        list(range(len(visible))),
        format_func=lambda i: (
            f"{visible[i]['source_url'] or visible[i]['hostname']} → {visible[i]['target_url'] or 'chưa rõ đích'}"
        ),
    )
    st.json(visible[index]["breakdown"], expanded=True)
    st.json(visible[index]["evidence_basis"], expanded=False)
    st.download_button("Xuất CSV cơ hội HTD", safe_csv(visible, _FIELDS),
                       "htd-backlink-intelligence.csv", "text/csv")


def _finder(engine, keyword, target, rows):
    st.caption("Website Finder xếp nguồn từ CSV, seed thủ công và fixture trong dataset đang chọn.")
    sites = {}
    for row in rows:
        if row["eligible"]:
            sites.setdefault(row["hostname"], row)
    if sites:
        st.dataframe([{
            "domain": row["hostname"], "source_url": row["source_url"], "category": row["category"],
            "relevance": row["relevance"], "status": row["status"], "label": row["evidence_label"],
        } for row in sites.values()], hide_index=True)
    with st.expander("Website profile và liên hệ · HTML công khai đã lưu"):
        with st.form("backlink_public_contacts"):
            url = st.text_input("URL bằng chứng liên hệ", max_chars=2048)
            upload = st.file_uploader("HTML công khai đã lưu", type=["html", "htm"], key="backlink_profile_html")
            submitted = st.form_submit_button("Đọc liên hệ doanh nghiệp")
            add_profile = st.form_submit_button("Lưu metadata vào Discovery")
        if submitted or add_profile:
            if not upload or upload.size > MAX_CSV_BYTES:
                st.error("Chọn tệp HTML tối đa 1 MB.")
            else:
                try:
                    if add_profile:
                        run = engine.discover(keyword, target, PublicWebsiteSnapshot(upload.getvalue(), url))
                        st.session_state.backlink_selected_run = ((keyword, target), run["id"])
                        st.rerun()
                    contacts = business_contacts(upload.getvalue(), url)
                except ValueError:
                    st.error("URL hoặc tệp HTML không hợp lệ.")
                else:
                    if contacts:
                        st.dataframe(contacts, hide_index=True)
                    else:
                        st.info("Không tìm thấy hộp thư theo vai trò hoặc số điện thoại trong mẫu.")


def _competitor(run, rows):
    if not run or (not run["competitor"] and run["kind"] != "GAP"):
        st.info("Chọn dataset đối thủ đã nhập hoặc kết quả Backlink Gap.")
        return
    st.caption(f"{run['competitor']} · {run['provider']} · snapshot {run['snapshot']} · dữ liệu trong mẫu.")
    if run["kind"] == "GAP":
        sample = run["evidence"].get("sample")
        if sample:
            st.json(sample, expanded=True)
        elif run["evidence"].get("reason"):
            st.info(run["evidence"]["reason"])
    _summary(rows)


def _anchors(engine, keyword, target, rows):
    if rows:
        st.write(dict(Counter(row["anchor_type"] for row in rows)))
    with st.form("backlink_anchor_option"):
        wording = st.text_input("Anchor biên tập đề xuất", max_chars=120)
        if st.form_submit_button("Lưu gợi ý anchor"):
            try:
                save_anchor_option(engine, keyword, target, wording)
            except ValueError:
                st.info("Nhập cách gọi thương hiệu hoặc mô tả tự nhiên cho URL đích.")
    options = anchor_options(engine, keyword, target)
    if options:
        st.dataframe(options, hide_index=True)


def _monitoring(monitor, target):
    location = (_test_workspace / "discovery") if _test_workspace is not None else discovery_workspace()
    try:
        live = source_monitoring(location, target)
    except (OSError, ValueError, sqlite3.Error):
        st.warning("Chưa đọc được sổ quan sát LIVE.")
        live = []
    if live:
        st.caption("Quan sát LIVE đã duyệt · Lịch kiểm tra ngoài tiếp theo cần phê duyệt mới.")
        st.dataframe(live, hide_index=True)
        st.download_button("Tải CSV lịch sử nguồn LIVE", safe_csv(live, (*SOURCE_COLUMNS, "monitoring_status", "next_check")),
                           "live-source-history.csv", "text/csv")
    st.caption("Kiểm tra bằng HTTP fixture. Tín hiệu indexability chỉ mô tả kỹ thuật của trang trong mẫu.")
    with st.form("backlink_monitor_schedule"):
        source = st.text_input("URL nguồn cần theo dõi", max_chars=2048)
        hours = st.number_input("Chu kỳ kiểm tra (giờ)", min_value=1, max_value=168, value=24, step=1)
        submitted = st.form_submit_button("Lưu lịch theo dõi")
    if submitted:
        try:
            monitor.register(source, target, int(hours) * 3600)
        except ValueError:
            st.error("Nhập URL nguồn ngoài HTD hợp lệ.")
        else:
            st.success("Đã lưu lịch theo dõi trong Backlink store.")
    if st.button("Chạy các lịch đến hạn (MOCK)"):
        st.success(f"Hoàn thành {len(monitor.run_due())} lượt MOCK/BLOCKED.")
    entries = monitor.entries()
    if not entries:
        return
    for row in entries:
        row["next_check_utc"] = datetime.fromtimestamp(row["next_due"], UTC).isoformat()
    columns = ("source_url", "target_url", "status", "first_seen", "last_seen", "next_check_utc")
    st.dataframe([{key: row[key] for key in columns} for row in entries], hide_index=True)
    labels = {row["id"]: f"{row['source_url']} → {row['target_url']} · {row['id'][:8]}" for row in entries}
    selected = st.selectbox("Lịch sử nguồn theo dõi", list(labels), format_func=labels.get)
    checks = monitor.history(selected)
    if checks:
        st.json(checks, expanded=False)
    lost = [row for row in entries if row["status"] == "LOST"]
    if lost:
        st.subheader("Lost backlinks trong mẫu")
        st.dataframe([{"source_url": row["source_url"], "target_url": row["target_url"],
                       "last_seen": row["last_seen"], "recovery": row["evidence"].get("recovery"),
                       "alternatives": row["evidence"].get("alternatives", [])}
                      for row in lost], hide_index=True)


def render_backlink_intelligence(engine, keyword, target):
    monitor = BacklinkMonitor(engine)
    runs = engine.history(keyword, target)
    selected = st.session_state.get("backlink_selected_run")
    preferred = selected[1] if selected and selected[0] == (keyword, target) else None
    ids = [r["id"] for r in runs]
    st.subheader("Backlink Intelligence", anchor="backlink-intelligence")
    st.caption(f"{'LOCAL' if engine.storage_mode == 'LOCAL_PERSISTENT' else 'FIXTURE'} · Lịch crawl LIVE cần phê duyệt riêng")
    run = None
    rows = []
    if ids:
        labels = {r["id"]: f"{r['kind']} · {r['label']} · {r['snapshot']} · {r['id'][:8]}" for r in runs}
        run_id = st.selectbox("Dataset Intelligence theo keyword", ids, index=ids.index(preferred) if preferred in ids else 0,
                              format_func=labels.get)
        run = engine.run(run_id)
        rows = rank_opportunities(engine, run_id, monitor.entries())
    overview, finder, competitor, ranking, anchors, monitoring, providers = st.tabs([
        "Tổng quan", "Website Finder", "Đối thủ", "Cơ hội và rủi ro", "Anchor", "Monitoring", "Nguồn dữ liệu",
    ])
    with overview:
        _summary(rows)
    with finder:
        _finder(engine, keyword, target, rows)
    with competitor:
        _competitor(run, rows)
    with ranking:
        _opportunities(rows)
    with anchors:
        _anchors(engine, keyword, target, rows)
    with monitoring:
        _monitoring(monitor, target)
    with providers:
        st.write("LOCAL · GSC Links CSV, CSV đối thủ, seed thủ công và HTML doanh nghiệp đã lưu.")
        st.write("FIXTURE / MOCK · Dataset và HTTP thử nghiệm.")
        st.write("BLOCKED · Live crawl, Common Crawl, SearXNG, search API và backlink API.")
