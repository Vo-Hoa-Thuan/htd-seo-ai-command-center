"""
12. Advanced 15-Layer QA Center — HTD SEO AI Command Center.
Displays:
- All 15 integrated QA layers with real-time status badges (PASS / WARNING / FAIL / BLOCKED / NOT_VERIFIED)
- Grouped by typology: Deterministic (0 Token), AI Editorial, Independent Review, Post-Deployment
- Filterable issues table by severity (BLOCKER, HIGH, MEDIUM, LOW) with exact evidence & remediation
- Targeted auto-fix button with visual HTML diff
- Token cost and latency telemetry
- Human-in-the-loop approval gate transition
"""
import streamlit as st
import pandas as pd
import json

from core.db import db_manager
from core.config import settings
import hashlib
from core.schemas import QALayerStatus, QASeverity
from services.qa_pipeline import qa_pipeline
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="12. QA Center (15 Layers) | HTD Command Center",
    page_icon="🛡️",
    layout="wide",
)

inject_theme()
db_manager.init_db()
render_sidebar(current_page="qa")

# 1. Hero Command Panel
with st.container(border=True):
    render_hero_command_panel(
        page_title="15-Layer QA Center",
        section_name="QUALITY ASSURANCE",
        show_date_selector=False,
    )
    st.title("🛡️ Trung Tâm Kiểm Định Chất Lượng 15 Lớp (Advanced 15-Layer QA)")
    st.caption("Kiểm định đa tầng tự động: Dữ liệu, On-Page, Sự thật sản phẩm, Chống trùng lặp, An toàn mã độc và Sẵn sàng AI Search")

# 2. Draft Selector & Execution Toolbar
drafts = db_manager.fetch_all(
    "SELECT id, primary_keyword, slug, qa_status, approval_status, target_existing_url FROM article_drafts ORDER BY id DESC"
)

if not drafts:
    st.info("Hiện tại chưa có bản thảo nào trong cơ sở dữ liệu. Vui lòng vào trang 06. AI SEO Writer để tạo bài viết trước.")
    st.stop()

col_sel1, col_sel2, col_sel3 = st.columns([3, 1, 1])
with col_sel1:
    draft_options = {f"#{d['id']} — {d['primary_keyword']} ({d['slug']})": d["id"] for d in drafts}
    selected_label = st.selectbox("Chọn bản thảo cần kiểm định chất lượng:", list(draft_options.keys()))
    selected_draft_id = draft_options[selected_label]

with col_sel2:
    force_refresh = st.checkbox("Bắt buộc chạy mới (Bỏ qua Cache)", value=False)

with col_sel3:
    st.write("")
    run_qa_btn = st.button("🚀 Chạy Kiểm Định 15 Lớp", use_container_width=True, type="primary")

# Fetch full draft details
current_draft = db_manager.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (selected_draft_id,))
if not current_draft:
    st.error("Không tìm thấy thông tin bản thảo đã chọn.")
    st.stop()

# Auto-run if requested or load latest from session/DB
session_key = f"qa15_report_{selected_draft_id}"

if settings.manual_review_only:
    from ui.manual_review import render_review_controls
    render_review_controls(db_manager, selected_draft_id)
    if run_qa_btn:
        from services.draft_review import request_review
        from core.orchestrator import orchestrator
        try:
            request_review(db_manager, selected_draft_id, orchestrator)
            st.info('QA đang chạy nền cho đúng bài này. Groq Free giữ checkpoint và tự chờ lượt; tải lại trang để xem kết quả.')
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
if run_qa_btn and not settings.manual_review_only:
    with st.spinner('Đang kiểm định bản thảo đã chọn...'):
        report = qa_pipeline.evaluate_15_layers(
            html_content=current_draft.get('html_content') or '', primary_keyword=current_draft.get('primary_keyword') or '',
            target_url=current_draft.get('target_existing_url') or f"https://htd.net.vn/{current_draft.get('slug')}/",
            search_intent=current_draft.get('search_intent') or 'Commercial Investigation', stt=current_draft.get('stt'),
            draft_id=selected_draft_id, wp_theme_renders_h1=bool(current_draft.get('wp_theme_renders_h1')), force_refresh=force_refresh)
else:
    digest = hashlib.sha256((current_draft.get('html_content') or '').encode()).hexdigest()
    stored = db_manager.fetch_one('SELECT id,evaluated_at FROM qa_evaluations WHERE draft_id=? AND content_hash=? ORDER BY id DESC LIMIT 1', (selected_draft_id, digest))
    if not stored:
        st.info('Chưa có báo cáo đầy đủ cho nội dung hiện tại. Bấm chạy QA khi muốn bắt đầu; mở trang không tự gọi AI.')
        st.stop()
    report = qa_pipeline._hydrate_cached_report(stored['id'], digest)
    st.caption('Báo cáo đã lưu lúc ' + str(stored['evaluated_at']) + '. Cổng xuất bài sẽ kiểm tra lại hiệu lực QA và phúc khảo.')

# 3. KPI Summary Bar
kpi1, kpi2, kpi3, kpi4, kpi5 = st.columns(5)
with kpi1:
    status_color = "#10B981" if report.overall_status == QALayerStatus.READY_FOR_APPROVAL else ("#EF4444" if report.overall_status == QALayerStatus.BLOCKED else "#F59E0B")
    st.metric(
        "Trạng thái tổng thể",
        report.overall_status,
        delta="Sẵn sàng duyệt" if report.can_deploy_or_approve else "Bị chặn / Cần sửa",
    )
with kpi2:
    st.metric("Điểm chất lượng (0-100)", f"{report.composite_score}/100")
with kpi3:
    st.metric("Số lỗi BLOCKER", report.blocker_count, delta=None if report.blocker_count == 0 else "-KHẨN CẤP")
with kpi4:
    st.metric("Lỗi HIGH / MEDIUM", f"{report.high_count} High / {report.medium_count} Med")
with kpi5:
    cache_tag = " (Từ Cache)" if report.from_cache else ""
    st.metric("Thời gian kiểm tra", f"{report.execution_time_ms:.1f} ms{cache_tag}")

if report.blocker_count > 0:
    st.error(
        f"🚨 **CHẶN PHÊ DUYỆT (BLOCKER GATE):** Phát hiện {report.blocker_count} lỗi nghiêm trọng thuộc nhóm BLOCKER. "
        "Hệ thống tự động khóa quyền phê duyệt và không cho phép đẩy bài viết lên WordPress cho đến khi khắc phục triệt để."
    )
elif report.can_deploy_or_approve:
    st.success("✅ **ĐẠT TIÊU CHUẨN:** Toàn bộ 15 lớp kiểm định đã hoàn tất mà không có lỗi BLOCKER. Bản thảo đủ điều kiện chuyển giao sang Cổng phê duyệt.")

# 4. Detailed 15-Layer Matrix
render_section_title(
    "Ma Trận 15 Tầng Kiểm Định (15-Layer Inspection Matrix)",
    "Chi tiết kết quả từng lớp: Kỹ thuật, Sự thật sản phẩm, Trùng lặp, Ngôn ngữ, AI Search và Bảo mật",
    badge=f"{report.passed_layers_count}/15 LỚP ĐẠT",
    badge_type="live" if report.passed_layers_count == 15 else "warning",
    icon="📋",
)

tab_matrix, tab_issues, tab_remediation, tab_preview = st.tabs([
    "📊 Ma Trận 15 Lớp",
    f"⚠️ Danh Sách Lỗi ({len(report.all_issues)})",
    "🛠️ Sửa Nhanh Mục Tiêu (Targeted Remediation)",
    "👁️ Xem Trước Nội Dung HTML",
])

with tab_matrix:
    layer_groups = {
        "⚙️ NHÓM 1: KIỂM ĐỊNH XÁC ĐỊNH & KỸ THUẬT (DETERMINISTIC — 0 TOKENS)": [
            "DATA_INTEGRITY", "TECHNICAL_SEO", "INDEXABILITY_ARCH", "PRODUCT_FACTS",
            "DUPLICATE_CANNIBALIZATION", "MEDIA_STRUCTURED_DATA", "UX_MOBILE_A11Y",
            "SECURITY_WP_SAFETY", "POST_DEPLOYMENT",
        ],
        "🧠 NHÓM 2: BIÊN TẬP & TỐI ƯU TÌM KIẾM AI (AI EDITORIAL)": [
            "SEARCH_INTENT", "VIETNAMESE_LANG", "CONTENT_HELPFULNESS",
            "AI_SEARCH_SEMANTIC", "CONVERSION_COMMERCIAL",
        ],
        "⚖️ NHÓM 3: PHÚC KHẢO ĐỘC LẬP & TỔNG HỢP (INDEPENDENT REVIEW)": [
            "INDEPENDENT_REVIEW",
        ],
    }

    for group_name, l_ids in layer_groups.items():
        st.subheader(group_name)
        cols = st.columns(3)
        for idx, lid in enumerate(l_ids):
            lres = report.layers.get(lid)
            if not lres:
                continue
            with cols[idx % 3]:
                with st.container(border=True):
                    badge_icon = "✅" if lres.status == QALayerStatus.PASS else ("⚠️" if lres.status == QALayerStatus.WARNING else "🛑")
                    st.markdown(f"**{badge_icon} Lớp {lres.layer_num:02d}. {lres.layer_name}**")
                    st.caption(f"Loại: `{lres.layer_type}` | Điểm: **{lres.score}/100** ({lres.checks_passed}/{lres.total_checks} tiêu chí)")
                    st.markdown(f"Trạng thái: `{lres.status}`")
                    if lres.issues:
                        st.markdown(f"<span style='color: #EF4444; font-weight: bold;'>{len(lres.issues)} Lỗi phát hiện</span>", unsafe_allow_html=True)
                    if lres.warnings:
                        st.markdown(f"<span style='color: #F59E0B;'>{len(lres.warnings)} Cảnh báo</span>", unsafe_allow_html=True)

with tab_issues:
    if not report.all_issues:
        st.success("🎉 Xuất sắc! Không phát hiện lỗi kỹ thuật hoặc sự thật nào trên bản thảo này.")
    else:
        st.write(f"Tổng số lỗi phát hiện: **{len(report.all_issues)}**")
        issue_rows = []
        for iss in report.all_issues:
            issue_rows.append({
                "Mức độ": iss.severity,
                "Tầng QA": iss.layer_id,
                "Mã lỗi": iss.error_code,
                "Mô tả": iss.message,
                "Bằng chứng": iss.evidence,
                "Gợi ý sửa": iss.remediation,
                "Vị trí": iss.location,
            })
        df_issues = pd.DataFrame(issue_rows)
        st.dataframe(df_issues, use_container_width=True)

with tab_remediation:
    st.subheader("Sửa Chữa Mục Tiêu Theo Từng Lỗi (Targeted Remediation)")
    st.info("Hệ thống chỉ sửa chính xác phần bị lỗi, tuyệt đối không tự ý viết lại toàn bộ bài viết để giữ trọn vẹn văn phong ban đầu.")

    fixable_issues = [i for i in report.all_issues if any(k in i.error_code for k in ["ALT", "PLACEHOLDER", "TAGS", "FAQ", "CTA", "WARRANTY"])]
    if not fixable_issues:
        st.write("Không có lỗi nào cần sửa nhanh tự động hoặc bài viết đã đạt chuẩn.")
    else:
        for idx, fix_iss in enumerate(fixable_issues):
            with st.container(border=True):
                st.markdown(f"**Lỗi: `{fix_iss.error_code}` ({fix_iss.severity})**")
                st.write(fix_iss.message)
                st.caption(f"Phương án xử lý: {fix_iss.remediation}")
                if st.button(f"⚡ Sửa lỗi '{fix_iss.error_code}' ngay", key=f"fix_btn_{idx}"):
                    old_html = current_draft.get("html_content") or ""
                    new_html, ok = qa_pipeline.apply_targeted_remediation(
                        old_html,
                        fix_iss.error_code,
                        primary_keyword=current_draft.get("primary_keyword") or "",
                    )
                    if ok:
                        db_manager.execute(
                            "UPDATE article_drafts SET html_content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                            (new_html, selected_draft_id),
                        )
                        st.success(f"Đã khắc phục xong lỗi '{fix_iss.error_code}'!")
                        if session_key in st.session_state:
                            del st.session_state[session_key]
                        st.rerun()

with tab_preview:
    st.subheader("Xem Trước Nội Dung Bài Viết")
    with st.expander("Mã nguồn HTML chi tiết"):
        st.code(current_draft.get("html_content") or "", language="html")
    st.markdown("---")
    st.components.v1.html(current_draft.get("html_content") or "", height=600, scrolling=True)

# 5. Human Approval Gate Transfer
st.write("")
st.write("")
with st.container(border=True):
    col_ap1, col_ap2 = st.columns([3, 1])
    with col_ap1:
        st.markdown("### 🚪 Cổng Phê Duyệt Người Dùng (Human Approval Gate)")
        st.caption("Chuyển bài viết đã qua kiểm định sang hàng đợi chờ Quản trị viên duyệt xuất bản lên WordPress.")
    with col_ap2:
        st.write("")
        from services.agent_draft_delivery import validate_full_qa
        try:
            validate_full_qa(db_manager, current_draft)
            can_approve = True
        except (ValueError, PermissionError):
            can_approve = False
        approve_btn = st.button(
            "📤 Chuyển sang Cổng Phê Duyệt",
            disabled=not can_approve,
            use_container_width=True,
            type="primary" if can_approve else "secondary",
        )

    if approve_btn:
        validate_full_qa(db_manager, db_manager.fetch_one("SELECT * FROM article_drafts WHERE id=?", (selected_draft_id,)))
        # Check if already in queue
        existing_queue = db_manager.fetch_one(
            "SELECT id FROM approval_queue WHERE draft_id = ? AND status = 'PENDING'",
            (selected_draft_id,),
        )
        if existing_queue:
            st.info("Bản thảo này đã có trong hàng đợi phê duyệt.")
        else:
            db_manager.execute(
                """
                INSERT INTO approval_queue (draft_id, status, requested_by, notes)
                VALUES (?, 'PENDING', '15_layer_qa', ?)
                """,
                (selected_draft_id, f"15-Layer QA Passed: {report.composite_score}/100"),
            )
            db_manager.execute(
                "UPDATE article_drafts SET approval_status = 'PENDING_APPROVAL' WHERE id = ?",
                (selected_draft_id,),
            )
            st.success("Đã chuyển bản thảo vào Hàng đợi Phê duyệt thành công!")
            st.rerun()

