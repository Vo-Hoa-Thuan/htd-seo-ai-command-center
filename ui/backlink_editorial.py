"""Backlink Studio and human-controlled outreach/publishing panels."""
import json
import os
import re

import streamlit as st

from connectors.backlink_publish_mock import (
    MOCK_ACCOUNTS,
    BloggerMockOAuth,
    MockOAuthConfig,
)
from services.backlink_editorial import (
    OUTPUT_LENGTHS,
    PLATFORMS,
    STYLES,
    EditorialStudio,
    format_proposal,
)
from services.backlink_evidence import safe_csv
from services.backlink_outreach import OutreachManager
from services.backlink_publication import Operator, PublicationQueue


def _invoke(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except (PermissionError, TypeError, ValueError) as exc:
        code = str(exc)
        st.error(code if re.fullmatch(r"[A-Z0-9_]{3,65}", code) else "Không thể hoàn thành thao tác local.")
        return None


def _content(studio, keyword, target):
    runs = studio.engine.history(keyword, target)
    run_labels = {r["id"]: f"{r['kind']} · {r['label']} · {r['id'][:8]}" for r in runs}
    with st.form("backlink_studio_create"):
        platform = st.selectbox("Nền tảng bản nháp", PLATFORMS)
        kind = st.selectbox("Loại nội dung Backlink", list(STYLES))
        opportunity = st.selectbox("Cơ hội nguồn cho bản nháp", ["", *run_labels],
                                   format_func=lambda key: run_labels.get(key, "Theo keyword và URL đang chọn"))
        product = st.text_input("Mã sản phẩm đã có bằng chứng local", max_chars=60)
        modes = ["FIXTURE", "LOCAL"]
        if os.getenv("HTD_BACKLINK_ENABLE_OLLAMA") == "1":
            modes.append("OLLAMA")
        else:
            st.caption("Ollama đang tắt. Có thể nhập tay và xuất bản nháp.")
        mode = st.selectbox("Cách tạo nội dung", modes)
        length = st.selectbox("Độ dài bản nháp Ollama", tuple(OUTPUT_LENGTHS), index=1,
                              disabled="OLLAMA" not in modes)
        manual = st.text_area("Nội dung nhập tay", max_chars=12000)
        save = st.form_submit_button("Tạo bản nháp Backlink")
    if save:
        draft = _invoke(studio.prepare, platform, kind, keyword, target, opportunity=opportunity, product=product,
                        body=manual if mode == "LOCAL" else None, mode=mode, output_tokens=OUTPUT_LENGTHS[length])
        if draft and (key := _invoke(studio.save, draft)):
            st.session_state.backlink_editorial_last = key
    drafts = studio.drafts()
    if not drafts:
        return {}
    choices = {r["id"]: r for r in drafts}
    newest = st.session_state.get("backlink_editorial_last", drafts[0]["id"])
    selected = st.selectbox("Bản nháp để xem và sửa", list(choices), index=list(choices).index(newest) if newest in choices else 0,
                            format_func=lambda key: f"{choices[key]['payload']['platform']} · {choices[key]['payload']['title']} · {key[:8]}")
    row = choices[selected]
    payload = row["payload"]
    linked = payload.get("outreach_managed") or studio.db.fetch_one(
        "SELECT 1 FROM backlink_outreach_drafts WHERE draft_id=?", (selected,))
    if not linked:
        with st.form(f"backlink_studio_edit_{selected}_{row['revision']}"):
            title = st.text_input("Tiêu đề đã biên tập", payload["title"], max_chars=160)
            body = st.text_area("Nội dung đã biên tập", payload["body"], max_chars=12000)
            anchor = st.text_input("Anchor tự nhiên", payload["anchor"], max_chars=120)
            update = st.form_submit_button("Lưu phiên bản")
        if (update and (title, body, anchor) != (payload["title"], payload["body"], payload["anchor"])
                and _invoke(studio.save, dict(payload, title=title, body=body, anchor=anchor, mode="LOCAL"), selected)):
            st.rerun()
    st.caption(f"{payload['mode']} · QA {row['qa']['status']} · ước tính trần {payload['estimated_tokens']} token")
    st.json(row["qa"], expanded=False)
    if linked:
        st.info("Thư gắn đối tác được xem và xuất trong Outreach Manager.")
    else:
        st.json(format_proposal(payload), expanded=False)
        if not row["qa"]["blockers"] and (preview := _invoke(studio.export_preview, selected)):
            export_name = f"backlink-{payload['platform'].lower()}"
            if "text" in preview:
                text = f"{preview['title']}\n\n{preview['text']}"
                st.code(text, language=None)
                st.download_button("Xuất bản nháp để sao chép", text, export_name + ".txt", "text/plain")
            else:
                st.download_button("Xuất bản nháp để sao chép", json.dumps(preview, ensure_ascii=False, indent=2),
                                   export_name + ".json", "application/json")
    history = studio.db.fetch_all(
        "SELECT revision,fingerprint,created_at FROM backlink_editorial_revisions WHERE draft_id=? ORDER BY revision DESC",
        (selected,),
    )
    st.caption(f"{len(history)} phiên bản")
    return choices


def _outreach(manager, keyword, target, actor):
    with st.form("backlink_public_business"):
        email = st.text_input("Hộp thư doanh nghiệp công khai", max_chars=160)
        source = st.text_input("URL chứng minh hộp thư công khai", max_chars=2048)
        attestation = st.checkbox("Tôi đã kiểm tra hộp thư công khai theo vai trò")
        save = st.form_submit_button("Lưu đối tác local")
    if save and attestation:
        _invoke(manager.contact, email, source)
    records = manager.partners()
    if not records:
        return
    options = {row["id"]: row for row in records}
    key = st.selectbox("Đối tác outreach", list(options), format_func=lambda key: options[key]["email"])
    partner = options[key]
    st.caption(f"LOCAL · {partner['status']}" + (" · OPT_OUT" if partner["suppressed"] else ""))
    if partner["follow_up"]:
        st.caption(f"Ngày đề xuất nhắc lại {partner['follow_up']}")
    if st.button("Xác nhận đã rà soát đối tác"):
        _invoke(manager.change_status, key, "REVIEWED", actor)
    opportunities = {row["id"]: f"{row['kind']} · {row['label']} · {row['id'][:8]}"
                     for row in manager.engine.history(keyword, target)}
    with st.form("backlink_outreach_prepare"):
        purpose = st.selectbox("Mục đích thư", ["OUTREACH", "PARTNERSHIP", "RECOVERY"])
        opportunity = st.selectbox("Cơ hội nguồn cho thư nháp", ["", *opportunities],
                                   format_func=lambda k: opportunities.get(k, "Không gắn dataset"))
        context = st.text_area("Bối cảnh hợp tác công khai", max_chars=350)
        if st.form_submit_button("Tạo thư nháp"):
            _invoke(manager.draft, key, purpose, keyword, target, context=context, opportunity=opportunity)
    options = manager.drafts(key)
    if options:
        choices = {row["id"]: row for row in options}
        selected = st.selectbox("Thư để duyệt", list(choices),
                                format_func=lambda k: f"{choices[k]['status']} · {k[:8]}")
        state = choices[selected]["status"]
        preview = None
        if not partner["suppressed"] and actor.role == "REVIEWER" and state in {"DRAFT_READY", "APPROVED"}:
            preview = _invoke(manager.preview, selected, actor)
        if preview:
            st.json(preview, expanded=True)
            if state == "APPROVED" and (exported := _invoke(manager.preview, selected, actor, export=True)):
                st.download_button("Xuất thư đã duyệt để gửi thủ công", json.dumps(exported, ensure_ascii=False, indent=2),
                                   "backlink-outreach-approved.json", "application/json")
        with st.form(f"backlink_outreach_review_{selected}_{state}"):
            confirmed = st.checkbox("Duyệt nội dung thư cho quy trình thủ công", disabled=not preview)
            receipt = st.text_input("Mã chứng từ gửi thủ công đã có", max_chars=64)
            approve = st.form_submit_button("Duyệt thư local")
            record = st.form_submit_button("Ghi nhận chứng từ thủ công")
        if approve and preview:
            _invoke(manager.approve, selected, actor, confirmed=confirmed, expected_hash=preview["fingerprint"])
        if record:
            _invoke(manager.record_manual_receipt, selected, receipt, actor)
    with st.form("backlink_outreach_followup"):
        followup = st.date_input("Ngày đề xuất nhắc lại")
        stage = st.selectbox("Cập nhật trạng thái đối tác", ["RESPONDED", "DECLINED", "PARTNERSHIP", "CLOSED"])
        follow = st.form_submit_button("Lưu ngày đề xuất")
        update = st.form_submit_button("Cập nhật trạng thái")
    if follow:
        _invoke(manager.schedule_follow_up, key, followup.isoformat(), actor)
    if update:
        _invoke(manager.change_status, key, stage, actor)
    if st.button("Ghi nhận opt-out"):
        _invoke(manager.opt_out, key, actor)
    if records := manager.history(key):
        st.dataframe(records, hide_index=True)


def _publication(queue, choices, actor):
    publishable = {key: row for key, row in choices.items() if row["payload"]["platform"] in ("BLOGGER", "WORDPRESS")}
    if publishable:
        draft = st.selectbox("Bản nháp Blogger/WordPress", list(publishable),
                             format_func=lambda key: f"{publishable[key]['payload']['title']} · {key[:8]}")
        action = st.selectbox("Quyền MOCK cần duyệt", ["DRAFT", "UPDATE", "PUBLISH"])
        post_id = st.text_input("Post ID MOCK đã có (UPDATE/PUBLISH)", max_chars=24) if action != "DRAFT" else ""
        current = publishable[draft]
        platform = current["payload"]["platform"]
        account = "blogger-demo" if platform == "BLOGGER" else "wp-demo"
        destination = MOCK_ACCOUNTS[platform, account]
        st.caption(f"MOCK · {account} · {destination}")
        st.json({"revision": current["revision"], "qa": current["qa"],
                 "content": format_proposal(current["payload"])}, expanded=True)
        # Streamlit resets confirmation after any edit or binding change.
        from core.approvals import content_binding_hash
        choice = content_binding_hash([draft, current["fingerprint"], current["revision"], action, post_id, account, destination])
        with st.form(f"backlink_mock_approval_{choice}"):
            confirmed = st.checkbox("Tôi đã đọc đúng phiên bản và xác nhận thao tác MOCK")
            approve = st.form_submit_button("Duyệt thao tác MOCK")
        if approve:
            identity = _invoke(queue.approve, draft, actor, account, destination, action=action,
                               post_id=post_id, confirmed=confirmed, expected_hash=current["fingerprint"],
                               expected_revision=current["revision"])
            if identity:
                st.success("Đã lưu duyệt MOCK.")
        if saved := queue.approvals(draft):
            choices = {row["id"]: row for row in saved}
            identity = st.selectbox("Hàng đợi duyệt MOCK", list(choices),
                                    format_func=lambda key: f"{choices[key]['action']} · v{choices[key]['revision']} · {key[:8]}"
                                    + (" · REVOKED" if choices[key]["revoked"] else ""))
            if st.button("Xem lại nội dung đã duyệt") and (preview := _invoke(queue.preview, identity, actor)):
                st.json(preview, expanded=False)
            if st.button("Đưa vào hàng đợi MOCK"):
                _invoke(queue.enqueue, identity, actor)
            if st.button("Thu hồi duyệt MOCK"):
                _invoke(queue.revoke, identity, actor)
    if st.button("Dừng khẩn cấp hàng đợi MOCK"):
        _invoke(queue.emergency_stop, True, actor)
    if st.button("Mở lại hàng đợi MOCK"):
        _invoke(queue.emergency_stop, False, actor)
    jobs = queue.history()
    if jobs:
        all_jobs = {row["id"]: row for row in jobs}
        selection = st.selectbox("Lịch sử Publisher MOCK", list(all_jobs),
                                 format_func=lambda k: f"{all_jobs[k]['state']} · {k[:10]}")
        if st.button("Chạy mục đã duyệt (MOCK)") and (result := _invoke(queue.execute, selection, actor)):
            st.json(result)
        if st.button("Đối soát kết quả mơ hồ") and (result := _invoke(queue.reconcile, selection, actor)):
            st.json(result)
        if st.button("Đưa receipt PUBLISHED vào Monitoring") and _invoke(queue.track_published, selection, actor):
            st.info("Đã lưu nguồn MOCK vào lịch theo dõi. External crawl đang bị chặn.")
        st.json(queue.history(), expanded=False)


def _manual_receipts(studio, keyword, target, actor):
    st.caption("Ghi chứng từ bài đã đăng thủ công. Nhãn IMPORTED, backlink chưa xác minh.")
    with st.form("manual-publication-receipt"):
        source = st.text_input("URL bài đã đăng")
        reference = st.text_input("Mã chứng từ", max_chars=64)
        platform = st.selectbox("Nền tảng", (*PLATFORMS[:-1], "OTHER"))
        confirmed = st.checkbox("Tôi đã đối chiếu URL và chứng từ")
        logged = st.form_submit_button("Ghi chứng từ đã rà soát", disabled=actor.role != "REVIEWER")
    if logged:
        created = _invoke(studio.record_publication_receipt, keyword, target, source, reference, platform,
                          actor, confirmed=confirmed)
        if created is not None:
            st.info("Đã lưu chứng từ." if created else "Chứng từ đã có.")
    if rows := studio.publication_receipts(keyword, target):
        st.dataframe(rows, hide_index=True)
        fields = tuple(rows[0])
        st.download_button("Tải CSV chứng từ", safe_csv(rows, fields), "manual-publication-receipts.csv", "text/csv")


def render_backlink_editorial(engine, keyword, target):
    reviewer = (os.getenv("HTD_BACKLINK_MOCK_REVIEWER") == "1"
                and st.get_option("server.address") in {"127.0.0.1", "::1", "localhost"})
    actor = Operator("local-workstation", "REVIEWER" if reviewer else "EDITOR")
    st.subheader("Backlink Content Studio", anchor="backlink-content-studio")
    content, outreach, publish, receipts, providers = st.tabs(["Bản nháp và QA", "Outreach Manager", "Duyệt và Publisher", "Chứng từ thủ công", "Cấu hình"])
    with providers:
        blogger = st.checkbox("Dùng cấu hình Blogger OAuth giả lập", key="backlink_blogger_mock")
        st.write("WORDPRESS · MOCK allowlist publisher.example. htd.net.vn chỉ đọc.")
        st.write("AI · " + ("LOCAL Ollama theo cấu hình HTD" if os.getenv("HTD_BACKLINK_ENABLE_OLLAMA") == "1" else "BLOCKED_BY_CONFIGURATION"))
        st.caption("FIXTURE và nhập tay dùng được ngay. Gửi mail tự động đang tắt.")
        st.button("Tạo bản nháp Blogger LIVE", disabled=True,
                  help="Cần OAuth Blogger, blog được cấp quyền và phê duyệt đúng nội dung, đích.")
        st.caption(f"Quyền workstation local · {actor.role}")
    oauth = BloggerMockOAuth(MockOAuthConfig("blogger-demo", "fixture-client"),
                             "HTD Phase 04 fixture encryption; synthetic data only") if blogger else None
    with content:
        choices = _content(EditorialStudio(engine), keyword, target)
    with outreach:
        _outreach(OutreachManager(engine), keyword, target, actor)
    with receipts:
        manual_reviewer = reviewer or (os.getenv("HTD_BACKLINK_MANUAL_REVIEWER") == "1"
                                       and st.get_option("server.address") in {"127.0.0.1", "::1", "localhost"})
        manual_operator = Operator("local-workstation", "REVIEWER" if manual_reviewer else "EDITOR")
        _manual_receipts(EditorialStudio(engine), keyword, target, manual_operator)
    with publish:
        _publication(PublicationQueue(engine, blogger_oauth=oauth), choices, actor)
