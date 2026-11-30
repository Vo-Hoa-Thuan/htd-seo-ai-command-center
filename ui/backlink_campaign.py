"""Campaign controls on the existing Backlink Command Center."""
import json
import os
import re
from datetime import datetime, timedelta

import streamlit as st

from connectors.backlink_publish_mock import MOCK_ACCOUNTS
from core.approvals import content_binding_hash
from services.backlink_campaign import CampaignWorkflow
from services.backlink_campaign_queue import LOCAL_TZ, SCHEDULES, STAGES
from services.backlink_editorial import format_proposal
from services.backlink_evidence import CAMERA, safe_csv
from services.backlink_growth import LABELS, CampaignAnalytics
from services.backlink_publication import Operator, PublicationQueue


def _call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except (PermissionError, ValueError, TypeError, KeyError) as exc:
        message = str(exc)
        st.error(message if re.fullmatch(r"[A-Z0-9_]{3,65}", message) else "Không thể hoàn thành thao tác local.")
        return None


def _operator():
    reviewer = (os.getenv("HTD_BACKLINK_MOCK_REVIEWER") == "1"
                and st.get_option("server.address") in {"127.0.0.1", "::1", "localhost"})
    return Operator("local-workstation", "REVIEWER" if reviewer else "EDITOR")


def _campaign_form(workflow, current=None):
    current = current or {}
    config = current.get("config", {})
    editing = bool(current)
    with st.form("backlink_campaign_edit" if editing else "backlink_campaign_new"):
        name = st.text_input("Tên chiến dịch", current.get("name", ""), max_chars=120)
        keyword = st.text_input("Từ khóa chiến dịch", current.get("keyword", ""), max_chars=160, disabled=editing)
        target = st.text_input("URL chiến dịch", current.get("target_url", CAMERA), max_chars=2048, disabled=editing)
        audience = st.text_input("Đối tượng chiến dịch", current.get("audience", "Chủ xe"), max_chars=180)
        rivals = st.text_input("Domain đối thủ, cách nhau dấu phẩy", ", ".join(config.get("competitors", [])), max_chars=500)
        priority = st.number_input("Mức ưu tiên (1 cao nhất)", 1, 5, current.get("priority", 2), 1)
        sources = st.multiselect("Nguồn dùng trong chiến dịch", ["FIXTURE", "LOCAL_CSV"], config.get("sources", ["FIXTURE"]))
        channels = st.multiselect("Kênh nội dung chiến dịch", ["WORDPRESS", "BLOGGER", "OTOSAIGON", "TINHTE"],
                                  config.get("channels", ["WORDPRESS"]))
        budget = st.number_input("Ngân sách token ước tính mỗi tháng", 0, 120000, current.get("budget_tokens", 4000), 100)
        submitted = st.form_submit_button("Cập nhật chiến dịch" if editing else "Tạo chiến dịch")
    if submitted and _call(workflow.create, name, keyword, target, audience=audience, priority=priority,
                           competitors=tuple(x.strip() for x in rivals.split(",") if x.strip()),
                           sources=tuple(sources), channels=tuple(channels), budget_tokens=budget,
                           existing_id=current.get("id")):
        st.rerun()


def _approval(workflow, campaign):
    marker = {"campaign_id": campaign, "slot": workflow.local_now().date().isoformat()}
    proposal = workflow.checkpoint(marker, "PROPOSAL")
    if not proposal or proposal["platform"] not in {"BLOGGER", "WORDPRESS"}:
        return
    draft = workflow.db.fetch_one("SELECT payload,qa,revision,fingerprint FROM backlink_editorial_drafts WHERE id=?",
                                  (proposal["draft_id"],))
    if not draft:
        return
    platform = proposal["platform"]
    account = "blogger-demo" if platform == "BLOGGER" else "wp-demo"
    site = MOCK_ACCOUNTS[platform, account]
    frame = content_binding_hash([campaign, proposal["draft_id"], draft["revision"], draft["fingerprint"], account, site])
    with st.expander("Duyệt draft MOCK của chiến dịch"):
        st.caption(f"DRAFT · MOCK · {platform} · {account} · {site} · v{draft['revision']}")
        st.json({"preview": format_proposal(json.loads(draft["payload"])), "qa": json.loads(draft["qa"])}, expanded=False)
        with st.form("campaign_mock_review_" + frame):
            checked = st.checkbox("Tôi đã xem nội dung và đích MOCK của chiến dịch")
            submitted = st.form_submit_button("PHÊ DUYỆT")
        if submitted:
            queue = PublicationQueue(workflow.engine)
            if _call(queue.approve, proposal["draft_id"], _operator(), account, site, action="DRAFT",
                     expected_hash=draft["fingerprint"], expected_revision=draft["revision"], confirmed=checked):
                st.success("Đã duyệt tạo draft MOCK. Chọn thao tác riêng trong Publisher.")


def _workflow(workflow, campaign):
    controls = st.columns(4)
    stage = st.selectbox("Phạm vi chạy chiến dịch", ("ALL", *STAGES))
    if controls[0].button("CHẠY CHIẾN DỊCH") and _call(workflow.enqueue, campaign, stage) is not None:
        _call(workflow.run_ready, campaign)
    if controls[1].button("TẠM DỪNG"):
        _call(workflow.control, campaign, "PAUSED")
    if controls[2].button("TIẾP TỤC") and _call(workflow.control, campaign, "ACTIVE"):
        _call(workflow.run_ready, campaign)
    jobs = workflow.jobs(campaign)
    cancellable = {row["id"]: row["stage"] + " · " + row["slot"] for row in jobs
                   if row["state"] in {"QUEUED", "RUNNING", "WAITING", "FAILED"}}
    if cancellable:
        selected = st.selectbox("Tác vụ cần hủy", list(cancellable), format_func=cancellable.get)
        confirm = st.checkbox("Xác nhận hủy tác vụ và các bước phụ thuộc")
        if controls[3].button("HỦY TÁC VỤ", disabled=not confirm):
            _call(workflow.cancel_job, campaign, selected)
            jobs = workflow.jobs(campaign)
    st.caption(f"LOCAL · {workflow.get(campaign)['state']}")
    if jobs:
        st.dataframe([{k: row[k] for k in ("slot", "stage", "state", "attempts", "reason")} for row in jobs], hide_index=True)
    failed = {row["id"]: row["stage"] + " · " + row["slot"] for row in jobs if row["state"] == "FAILED"}
    if failed:
        job = st.selectbox("Tác vụ lỗi", list(failed), format_func=failed.get)
        if st.button("Thử lại tác vụ lỗi"):
            _call(workflow.retry, job)
    _approval(workflow, campaign)


def _schedule(workflow, campaign):
    kind = st.selectbox("Loại lịch Backlink", list(SCHEDULES))
    current = next((row for row in workflow.schedules(campaign) if row["kind"] == kind), {})
    with st.form("backlink_schedule_" + kind):
        hour = st.number_input("Giờ lịch (Asia/Ho_Chi_Minh)", 0, 23, current.get("hour", 8))
        minute = st.number_input("Phút lịch", 0, 59, current.get("minute", 0))
        weekday = st.selectbox("Ngày trong tuần", range(7), index=current.get("weekday", 0),
                               format_func=lambda i: ("Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy", "Chủ nhật")[i])
        on = st.checkbox("Bật lịch cục bộ", value=bool(current.get("enabled")))
        if st.form_submit_button("Lưu lịch Backlink"):
            _call(workflow.configure_schedule, campaign, kind, hour=hour, minute=minute, weekday=weekday, enabled=on)
    if st.button("Xử lý lịch hiện đến hạn"):
        _call(workflow.tick)
        _call(workflow.run_ready)
    if schedules := workflow.schedules(campaign):
        st.dataframe(schedules, hide_index=True)


def _growth(workflow, campaign):
    analytics = CampaignAnalytics(workflow.engine)
    report = analytics.report(campaign)
    st.json(report, expanded=False)
    st.download_button("XUẤT BÁO CÁO", safe_csv([report], tuple(report)), "htd-backlink-growth.csv", "text/csv")
    today = workflow.local_now().date()
    with st.form("backlink_growth_local_snapshot"):
        provider = st.selectbox("Nguồn snapshot tăng trưởng", ["GSC", "GA4"])
        label = st.selectbox("Provenance snapshot", sorted(LABELS))
        start = st.date_input("Bắt đầu kỳ snapshot", today - timedelta(days=7))
        end = st.date_input("Kết thúc kỳ snapshot", today - timedelta(days=1))
        file = st.file_uploader("Snapshot JSON đã lưu", type=["json"])
        confirmed = st.checkbox("Snapshot đã đủ kỳ và tôi có quyền sử dụng")
        if st.form_submit_button("Lưu snapshot tăng trưởng") and file and file.size <= 1_000_000:
            data = _call(json.loads, file.getvalue())
            if isinstance(data, dict):
                _call(analytics.import_snapshot, campaign, provider, start.isoformat(), end.isoformat(),
                      data, label=label, authorized=confirmed)
    snapshots = {row["id"]: f"{row['source']} · {row['label']} · {row['start']}–{row['end']} · {row['id'][:6]}"
                 for row in analytics.snapshots(campaign)}
    if snapshots:
        label = st.selectbox("Nhãn xu hướng 7/28/90 ngày", sorted(LABELS))
        st.json(analytics.trends(campaign, label=label), expanded=False)
    if len(snapshots) >= 2:
        before = st.selectbox("Baseline trước chiến dịch", list(snapshots), format_func=snapshots.get, index=1)
        after = st.selectbox("Snapshot sau chiến dịch", list(snapshots), format_func=snapshots.get)
        if st.button("So sánh hai kỳ snapshot") and (comparison := _call(analytics.compare, before, after)):
            st.json(comparison, expanded=False)


def render_backlink_campaigns(engine):
    workflow = CampaignWorkflow(engine)
    st.subheader("Chiến dịch Backlink")
    if st.button("Tạo hai chiến dịch HTD mặc định"):
        _call(workflow.seed_defaults)
    campaigns = {row["id"]: row for row in workflow.campaigns()}
    if not campaigns:
        _campaign_form(workflow)
        return
    campaign = st.selectbox("Chiến dịch đang chọn", list(campaigns),
                            format_func=lambda key: f"{campaigns[key]['name']} · P{campaigns[key]['priority']}")
    overview, tasks, scheduling, growth, history, security = st.tabs([
        "Tổng quan chiến dịch", "Điều hành", "Lịch tự động", "Báo cáo tăng trưởng", "Nhật ký", "Cấu hình và an toàn",
    ])
    with overview:
        st.caption(campaigns[campaign]["target_url"])
        with st.expander("Sửa chiến dịch đang chọn"):
            _campaign_form(workflow, campaigns[campaign])
        with st.expander("Thêm chiến dịch"):
            _campaign_form(workflow)
    with tasks:
        _workflow(workflow, campaign)
    with scheduling:
        _schedule(workflow, campaign)
    with growth:
        _growth(workflow, campaign)
    with history:
        events = workflow.events(campaign)
        for row in events:
            row["at"] = datetime.fromtimestamp(row["at"], LOCAL_TZ).isoformat()
        if events:
            st.dataframe(events, hide_index=True)
    with security:
        st.caption("FIXTURE / MOCK · LIVE BLOCKED · GSC/GA4 snapshot local")
        st.write(workflow.usage(campaign))
        st.caption("Budget theo tháng · Token ước tính · USD thực chi từ automation 0")
        actor = _operator()
        if st.button("EMERGENCY STOP"):
            _call(workflow.emergency_stop, True, actor)
        if st.button("Mở lại scheduler Backlink"):
            _call(workflow.emergency_stop, False, actor)
        st.write("STOPPED" if workflow.stopped() else "LOCAL READY")
