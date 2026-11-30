"""Backlink Discovery in the existing HTD Streamlit navigation."""
import os
import sqlite3

import streamlit as st

from core.backlink_storage import LocalBacklinkDatabase
from services.backlink_discovery import BacklinkDiscovery
from ui.backlink_campaign import render_backlink_campaigns
from ui.backlink_discovery import render_backlink_discovery
from ui.backlink_editorial import render_backlink_editorial
from ui.backlink_intelligence import render_backlink_intelligence
from ui.backlink_live_discovery import render_live_discovery
from ui.backlink_pilot import render_backlink_pilot
from ui.backlink_sources import render_multi_source
from ui.sidebar import render_sidebar
from ui.theme import inject_theme

st.set_page_config(page_title="Backlink Discovery | HTD", page_icon="🔎", layout="wide")
inject_theme()
render_sidebar(current_page="backlink-discovery", show_runtime=False)
try:
    if "backlink_discovery_session" not in st.session_state:
        local_db = LocalBacklinkDatabase() if os.getenv("HTD_BACKLINK_LOCAL_PERSISTENT") == "1" else None
        st.session_state.backlink_discovery_session = BacklinkDiscovery(local_db=local_db)
    engine = st.session_state.backlink_discovery_session
    render_backlink_discovery(engine)
    if scope := st.session_state.backlink_intelligence_scope:
        render_backlink_intelligence(engine, *scope)
        render_backlink_editorial(engine, *scope)
    render_backlink_campaigns(engine)
    render_backlink_pilot()
    render_multi_source(engine)
    render_live_discovery()
except PermissionError:
    st.error("STORAGE_ISOLATION_BLOCKED · Đã chặn SQLite Backlink vì chưa xác minh được cách ly.")
    st.stop()
except (OSError, ValueError, sqlite3.Error):
    st.error("Không mở được SQLite local của Backlink. Kiểm tra thư mục và phiên bản schema.")
    st.stop()
