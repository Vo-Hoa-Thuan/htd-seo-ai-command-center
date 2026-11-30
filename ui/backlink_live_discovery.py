"""Live discovery and verified-source evidence in the existing Streamlit page."""
import os
from pathlib import Path
from time import time
import sqlite3

import streamlit as st

from core.config import _test_workspace
from connectors.backlink_live_provider import tavily_key
from core.backlink_discovery_scope import DiscoveryPlan, ENDPOINTS, provider_endpoint
from core.backlink_pilot import PilotLedger
from services.backlink_evidence import ANDROID, CAMERA, safe_csv
from services.backlink_live_discovery import (
    discovery_csv, discovery_exports, discovery_provider_state, discovery_query_history, discovery_snapshot,
    SOURCE_COLUMNS, campaign_worklist, discovery_workspace, expanded_queries, source_observations, tavily_workspace,
)
from scripts.backlink_discovery_pilot import approval_status, execute_manifest, load_manifest
from services.backlink_multi_source import verification_proposal
from services.searxng_deployment import deployment_readiness


@st.cache_data(ttl=20, show_spinner=False)
def _deployment(endpoint):
    return deployment_readiness(endpoint)


def _health():
    local = os.getenv("HTD_SEARXNG_ENDPOINT", "")
    try:
        provider_endpoint("SEARXNG", local)
    except ValueError:
        local_status = "CONFIGURATION_REQUIRED"
        local = ""
    else:
        local_status = "CONFIGURED_OFFLINE"
    details = {}
    if local and _test_workspace is None:
        try:
            details = _deployment(local)
            local_status = details["provider"]
        except (OSError, ValueError, KeyError):
            local_status = "BLOCKED"
    tavily_status = "CONFIGURATION_REQUIRED"
    try:
        tavily_key()
        if os.getenv("HTD_TAVILY_FREE_QUOTA_CONFIRMED") == "1" and os.getenv("HTD_TAVILY_PAYG_DISABLED") == "1":
            tavily_status = "READY"
    except PermissionError:
        pass
    if _test_workspace is None:
        try:
            tavily_status = discovery_provider_state(tavily_workspace(), "TAVILY") or tavily_status
            local_status = discovery_provider_state(discovery_workspace(), "SEARXNG") or local_status
        except (OSError, ValueError, sqlite3.Error):
            pass
    providers = (
        {"provider": "Tavily", "endpoint": ENDPOINTS["TAVILY"], "trạng thái": tavily_status},
        {"provider": "SearXNG", "endpoint": local, "trạng thái": local_status},
        {"provider": "Overpass", "endpoint": ENDPOINTS["OSM"],
         "trạng thái": "CONFIGURED_OFFLINE" if os.getenv("HTD_OVERPASS_ENABLED") == "1" else "DISABLED"},
        {"provider": "Brave", "endpoint": ENDPOINTS["BRAVE"], "trạng thái":
         "APPROVAL_REQUIRED" if os.getenv("HTD_BRAVE_BILLING_AUTHORIZED") == "1" else "BLOCKED_BILLING"},
    )

    return providers, details


def render_live_discovery():
    st.subheader("Tìm nguồn LIVE", anchor="kham-pha-live")
    with st.expander("Khám phá LIVE và xác minh nguồn"):
        root = (_test_workspace / "discovery") if _test_workspace is not None else discovery_workspace()
        health, details = _health()
        st.table(health)
        if details:
            st.table([{
                "Docker Engine": details["docker"],
                "Container SearXNG": details["container"],
                "JSON API": details["json_api"],
                "Engine tìm kiếm": ", ".join(details.get("engines", [])),
                "CPU": details.get("cpu_usage", "Chưa có mẫu"),
                "RAM": details.get("memory_usage", "Chưa có mẫu"),
                "PID": details.get("pids", "Chưa có mẫu"),
            }])
        target = st.selectbox("Chiến dịch khám phá LIVE", (CAMERA, ANDROID),
                              format_func=lambda url: "Camera hành trình ô tô" if url == CAMERA else "Android Box ô tô")
        model = st.text_input("Mẫu xe (tuỳ chọn)", max_chars=36)
        competitor = st.text_input("Domain đối thủ (tuỳ chọn)", max_chars=150)
        try:
            st.table(expanded_queries(target, competitor=competitor, model=model))
        except ValueError:
            st.warning("Domain đối thủ không hợp lệ.")
        secondary = (_test_workspace / "discovery-tavily") if _test_workspace is not None else tavily_workspace()
        locations = {p.stem: location for location in (root, secondary)
                     for p in sorted(Path(location).glob("*.json"))[:100] if p.is_file()}
        pilot_id = st.selectbox("Manifest đã lập", ("", *locations))
        root = locations.get(pilot_id, root)
        scope = None
        runtime = (os.getenv("HTD_BACKLINK_PILOT_ISOLATED") == "1"
                   and os.getenv("HTD_BACKLINK_DISCOVERY_ENABLED") == "1")
        if not runtime:
            st.caption("Chế độ đọc. Dùng tiến trình Dashboard cô lập để chạy manifest đã được phê duyệt.")
        if not pilot_id:
            st.caption("Chưa chọn manifest. Cần scope và hash gắn với SQLite được phê duyệt trước.")
        selected = False
        history = []
        source_rows = []
        snapshot = {}
        if pilot_id:
            try:
                entry, bound, scope = load_manifest(root, pilot_id)
                status = approval_status(root, entry, bound)
                st.caption(f"Phê duyệt Stage A/B · {status}")
                st.json(entry, expanded=False)
                selected = status == "APPROVED"
                if isinstance(scope, DiscoveryPlan):
                    snapshot = discovery_snapshot(root, pilot_id)
                    history = discovery_query_history(root, scope)
                    batch = next((row for row in snapshot["history"] if row["id"] == pilot_id), None)
                    if batch:
                        selected = False
                        completed = sum(row["status"] in {"SUCCESS", "EMPTY", "CACHED"} for row in history)
                        if batch["status"] == "COMPLETE" and completed == len(history):
                            status_label = "Hoàn tất toàn bộ"
                        elif completed:
                            status_label = "Hoàn tất một phần"
                        else:
                            status_label = "Đang chạy" if batch["status"] == "RUNNING" else "Chưa có query hoàn tất"
                        st.info(f"{status_label} · {completed}/{len(history)} query. "
                                "Muốn tiếp tục cần manifest mới cho đúng truy vấn còn lại.")
                else:
                    source_rows = source_observations(root, pilot_id=pilot_id)
                    if len(source_rows) == len(scope["pairs"]):
                        selected = False
                        st.info("Đã ghi nhận toàn bộ nguồn theo manifest.")
                if getattr(scope, "credential_id", "") == "PENDING":
                    st.info("Tavily: bản nháp chưa gắn khóa và chưa thể cấp quyền chạy.")
                    selected = False
            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                selected = False
                st.warning("Manifest không hợp lệ.")
        if st.button("Chạy Discovery hoặc xác minh đã duyệt", disabled=not selected or not runtime):
            try:
                result = execute_manifest(root, pilot_id, PilotLedger(root))
            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                st.error("BLOCKED · kiểm tra cấu hình, hash phê duyệt, hạn và ngân sách.")
            else:
                st.session_state["backlink_last_live_result"] = (pilot_id, result)
                st.rerun()
        if (last := st.session_state.get("backlink_last_live_result")) and last[0] == pilot_id:
            st.json(last[1], expanded=False)
        if not (root / "data/backlink_local/backlinks.sqlite3").is_file():
            st.caption("Chưa có lịch sử provider trên workstation.")
            return
        try:
            snapshot = snapshot or discovery_snapshot(root, pilot_id)
            if snapshot["history"]:
                st.dataframe(snapshot["history"], hide_index=True)
            if isinstance(scope, DiscoveryPlan):
                st.dataframe(history, hide_index=True)
                st.caption(f"Quota pilot: {scope.limits.requests} request, {scope.credit_limit} credit đã duyệt tối đa.")
                exports_snapshot = discovery_snapshot(root, pilot_id, limit=200)
                for offset in range(200, exports_snapshot["count"], 200):
                    exports_snapshot["rows"].extend(discovery_snapshot(root, pilot_id, offset=offset, limit=200)["rows"])
                exports = discovery_exports(exports_snapshot, scope, history)
                names = {"summary": "Tổng quan", "queries": "Lịch sử query", "candidates": "Ứng viên",
                         "domains": "Domain duy nhất", "errors": "Lỗi provider", "budget": "Ngân sách"}
                for key, label in names.items():
                    st.download_button(f"Tải CSV {label}", exports[key], f"{pilot_id}-{key}.csv",
                                       "text/csv", key=f"live_{pilot_id}_{key}")
            if snapshot["count"]:
                st.caption(f"{snapshot['count']} ứng viên và {snapshot['domains']} domain duy nhất.")
                page = st.number_input("Trang ứng viên", min_value=1,
                                       max_value=(snapshot["count"] + 49) // 50, step=1)
                offset = (page - 1) * 50
                if offset:
                    snapshot = discovery_snapshot(root, pilot_id, offset=offset)
                rows = snapshot["rows"]
                rows = sorted(rows, key=lambda row: (-row["score"], row["source_url"]))
                st.dataframe(rows, hide_index=True)
                choices = tuple(row["source_url"] for row in rows if row["source_url"])
                selection = st.multiselect("Chọn nguồn cần xác minh", choices, max_selections=10)
                if st.button("Xem phạm vi xác minh", disabled=not selection):
                    try:
                        proposed, review_hash = verification_proposal(
                            [(url, scope.campaign) for url in selection],
                            pilot_id="htd-source-review", expires=int(time()) + 7200)
                    except ValueError:
                        st.warning("Một URL chưa đạt điều kiện xác minh HTTPS.")
                    else:
                        st.json({"plan": proposed.binding(), "review_hash": review_hash,
                                 "status": "APPROVAL_REQUIRED · PREVIEW"}, expanded=False)
            if isinstance(scope, DiscoveryPlan) and st.checkbox("Gộp URL từ các lượt của chiến dịch"):
                worklist = campaign_worklist(root, scope.campaign)
                if worklist:
                    st.dataframe(worklist, hide_index=True)
                    st.download_button("Tải CSV worklist gộp", safe_csv(worklist, tuple(worklist[0])),
                                       "backlink-campaign-worklist.csv", "text/csv")
                else:
                    st.caption("Chưa có URL LIVE trong sổ provider này.")
            if source_rows:
                st.dataframe(source_rows, hide_index=True)
                st.download_button("Tải CSV quan sát nguồn", safe_csv(source_rows, SOURCE_COLUMNS),
                                   f"{pilot_id}-observations.csv", "text/csv")
            if snapshot["verified"]:
                st.dataframe(snapshot["verified"], hide_index=True)
                st.download_button("Tải CSV backlink xác minh", discovery_csv(snapshot["verified"]),
                                   "verified-backlinks.csv")
        except (OSError, ValueError, sqlite3.Error, KeyError):
            st.warning("Sổ discovery đang ghi hoặc không đọc được. Kiểm tra lại sau.")
