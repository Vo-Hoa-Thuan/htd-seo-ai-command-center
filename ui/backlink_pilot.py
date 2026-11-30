"""Read and export the isolated pilot ledger from the existing Backlink page."""

import sqlite3

import streamlit as st

from services.backlink_pilot_dashboard import available_pilots, pilot_csv, read_pilot


def render_backlink_pilot():
    st.subheader("Sổ pilot Backlink")
    pilots = available_pilots()
    if not pilots:
        st.caption("Chưa có store pilot đã chuẩn bị trên workstation này.")
        return
    pilot_id = st.selectbox("Pilot", pilots, key="backlink_pilot_store")
    try:
        model = read_pilot(pilot_id)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        st.warning("Không đọc được ledger pilot đã xác minh. Thử lại sau khi store ngừng ghi.")
        return
    summary = model["summary"]
    if "budget" not in model:
        st.info(summary["approval"])
        return
    st.caption(f"{summary['label']} · {summary['execution']} · {summary['approval']}")
    brief, http, audit, links = st.tabs(["Tổng quan", "Quan sát HTTP và HTML", "Audit", "Liên kết"])
    with brief:
        st.json(summary, expanded=False)
        st.dataframe(model["targets"], hide_index=True)
        st.json(model["budget"], expanded=False)
        st.caption("Attempt tính khi đặt chỗ. Dispatch intent đánh dấu quyền gửi. HTTP xác nhận dựa trên "
                   "lần gửi hoàn tất hoặc status HTTP lịch sử.")
        st.caption("Measured là body đã đo. Accounted gồm số đo và dự trù giữ lại. "
                   "Store cũ có thể thiếu byte đặt chỗ ban đầu.")
        for section, name in (("summary", "Tóm tắt pilot"), ("budget", "Ngân sách")):
            st.download_button(f"Tải CSV {name}", pilot_csv(model, section),
                               f"{pilot_id}-{section}.csv", "text/csv")
    with http:
        st.dataframe(model["attempts"], hide_index=True)
        if model["pages"]:
            st.dataframe(model["pages"], hide_index=True)
        if all(page["html_status"] == "NOT_COLLECTED" for page in model["targets"]):
            st.info("HTML · NOT_COLLECTED")
        st.download_button("Tải CSV HTTP", pilot_csv(model, "attempts"), f"{pilot_id}-http.csv", "text/csv")
        st.download_button("Tải CSV quan sát trang", pilot_csv(model, "pages"), f"{pilot_id}-pages.csv", "text/csv")
    with audit:
        st.dataframe(model["audit"], hide_index=True)
        st.download_button("Tải CSV audit", pilot_csv(model, "audit"), f"{pilot_id}-audit.csv", "text/csv")
    with links:
        if model["links"]:
            st.dataframe(model["links"], hide_index=True)
            st.download_button("Tải CSV liên kết", pilot_csv(model, "links"), f"{pilot_id}-links.csv", "text/csv")
        else:
            st.info("Liên kết · NOT_COLLECTED" if all(page["html_status"] == "NOT_COLLECTED" for page in model["targets"])
                    else "Chưa quan sát được liên kết trong HTML đã thu.")
