"""08. WordPress Drafts & Existing URL Update Workflow.
V4 Hardened Interface: Anti-Cannibalization, Unified Diff/Backup Staging, and Strict Publish-Overwrite Protection.
"""
import pandas as pd
import streamlit as st

from connectors.wordpress import WordPressConnector
from core.approvals import approve_draft
from core.db import db_manager
from core.config import settings
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_kpi_card_v2,
    render_empty_state_v2,
    render_action_chip,
    render_qa_scorecard_v2,
)
from services.content_qa import ContentQAService
from ui.surfaces import render_hero_command_panel, render_section_title


st.set_page_config(
    page_title="08. Quản lý WordPress Draft | HTD Command Center",
    page_icon="📝",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="drafts")

# Typed local proposals share the review surface, never WP send controls.
from services.ai_search import approval_queue as ai_approval_queue
ai_pending=ai_approval_queue(db_manager)
if ai_pending:
    with st.expander('AI Search proposals — local review, chưa cấp quyền CMS'):
        st.dataframe(ai_pending,hide_index=True,use_container_width=True)
        try:st.page_link('pages/13_SEO_Growth_Center.py',label='Mở AI Search Approval Status',icon='🔎')
        except Exception:st.markdown('[Mở AI Search Approval Status](/SEO_Growth_Center)')

# Fetch Aggregated Stats
total_drafts = (db_manager.fetch_one("SELECT COUNT(*) AS c FROM article_drafts") or {}).get("c", 0)
live_pushed = (
    db_manager.fetch_one("SELECT COUNT(*) AS c FROM article_drafts WHERE wp_post_id IS NOT NULL") or {}
).get("c", 0)
mock_count = (
    db_manager.fetch_one("SELECT COUNT(*) AS c FROM article_drafts WHERE mock_post_id IS NOT NULL") or {}
).get("c", 0)
pass_qa = (
    db_manager.fetch_one("SELECT COUNT(*) AS c FROM article_drafts WHERE qa_status IN ('PASS', 'WARNING')") or {}
).get("c", 0)

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(page_title="WordPress Drafts", section_name="CONTENT")
    st.title("Duyệt & xuất bài" if settings.manual_review_only else "Kiểm Duyệt & Đóng Gói Bản Thảo WordPress")
    st.caption(
        "Kiểm soát quy trình đẩy bài lên website htd.net.vn ở trạng thái an toàn status=draft. "
        "Tuyệt đối không ghi đè bài đã xuất bản (Published) và bắt buộc vượt qua cổng kiểm duyệt QA."
    )

    # Strict Safeguard Banner inside Hero
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-warning" style="margin-top: 0.75rem;">
            <span>🛡️</span>
            <div>
                <b>Chốt chặn an toàn xuất bản (Publishing Safeguards):</b><br/>
                1. <b>Bảo vệ bài Published:</b> Tuyệt đối không bao giờ ghi đè trực tiếp hay chuyển trạng thái bài đang <code>publish</code> về <code>draft</code>.<br/>
                2. <b>Chống trùng lặp (UPDATE / MERGE_REVIEW):</b> Chặn hành động tạo bài mới độc lập. Bắt buộc dùng luồng <i>Đóng gói cập nhật URL hiện hữu (Backup + Unified Diff)</i>.<br/>
                3. <b>Cổng kiểm duyệt QA:</b> Cần QA đầy đủ, phúc khảo độc lập và xác nhận đúng bản nội dung hiện tại.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Row 2 — Summary KPI Section (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Tổng Quan Hàng Đợi Bản Thảo (Drafts Queue Overview)",
        "Thống kê số lượng bản nháp, trạng thái đẩy WordPress Live và tỷ lệ đạt chuẩn QA",
        badge="WP GATEWAY",
        badge_type="live",
        icon="📊",
    )
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card_v2("Tổng Bản Thảo", f"{total_drafts}", "bản ghi", badge="Hàng đợi", footer_text="Lưu trữ trong SQLite", color="indigo", icon="📑")
    with k2:
        render_kpi_card_v2("Đã Đẩy WP Live", f"{live_pushed}", "drafts", badge="Live Draft", trend="up", footer_text="Status=draft an toàn", color="green", icon="🌐")
    with k3:
        render_kpi_card_v2("Thử Nghiệm Mock", f"{mock_count}", "bản nháp", badge="Local Mock", trend="neutral", footer_text="Môi trường cô lập", color="violet", icon="🧪")
    with k4:
        render_kpi_card_v2("Đạt Chuẩn QA", f"{pass_qa}", "bài viết", badge="QA Gate", trend="up" if pass_qa > 0 else "neutral", footer_text="Sẵn sàng kiểm duyệt", color="emerald", icon="🛡️")

drafts = db_manager.fetch_all(
    """
    SELECT id, stt, primary_keyword, recommended_action, target_existing_url, seo_title, slug, wp_category,
           word_count, wp_theme_renders_h1, qa_status, approval_status, wp_post_id, mock_post_id, updated_at
    FROM article_drafts
    ORDER BY id DESC
    """
)

# Row 3 — Drafts Queue Table (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Danh Sách Hàng Đợi Bản Thảo (Drafts Queue)",
        "Bảng theo dõi trạng thái biên tập, điểm QA và mã định danh bài viết",
        badge="QUEUE",
        badge_type="snapshot",
        icon="📑",
    )

    if not drafts:
        render_empty_state_v2(
            "Chưa Có Bản Thảo Nào Trong Hàng Đợi",
            "Hãy truy cập mục 06. AI SEO Writer để tạo bài viết chuẩn SEO và đưa vào hàng duyệt.",
            "📝",
        )
    else:
        df_drafts = pd.DataFrame(drafts)
        display_df = df_drafts.rename(
            columns={
                "id": "ID",
                "stt": "STT Master",
                "primary_keyword": "Từ Khóa",
                "recommended_action": "Hành Động",
                "seo_title": "Tiêu Đề SEO",
                "slug": "Slug URL",
                "wp_category": "Chuyên Mục",
                "word_count": "Số Từ",
                "qa_status": "Trạng Thái QA",
                "approval_status": "Duyệt Nhân Sự",
                "wp_post_id": "WP Live ID",
                "mock_post_id": "Mock ID",
                "updated_at": "Cập Nhật",
            }
        )
        st.dataframe(display_df, use_container_width=True)

# Row 4 — Detail Audit & Execution (Level 3 Section Container)
if drafts:
    with st.container(border=True):
        render_section_title(
            "Kiểm Duyệt Chi Tiết & Thực Thi Đẩy Bản Nháp",
            "Chọn bản thảo cụ thể để xem chi tiết, sao lưu và gửi WordPress",
            badge="OPERATIONS",
            badge_type="live",
            icon="⚡",
        )

        st.markdown('<div class="htd-toolbar-panel">', unsafe_allow_html=True)
        draft_opts = {
            (
                f"Draft #{d['id']:03d} | STT {d['stt']} | [{d['recommended_action']}] {d['primary_keyword']} "
                f"[QA: {d['qa_status']} | Live ID: {d['wp_post_id'] or 'Chưa đẩy'} | Mock ID: {d['mock_post_id'] or 'Không'}]"
            ): d["id"]
            for d in drafts
        }
        sel_label = st.selectbox("Chọn bản thảo cần xử lý:", list(draft_opts.keys()))
        sel_id = draft_opts[sel_label]
        st.markdown('</div>', unsafe_allow_html=True)

        detail = db_manager.fetch_one("SELECT * FROM article_drafts WHERE id = ?", (sel_id,))
        if detail:
            rec_act = str(detail.get("recommended_action") or "NEW").upper()

            st.markdown(
                f"""
                <div style="background: #EEF2FF; border: 1.5px solid #C7D2FE; border-top: 3.5px solid #4F46E5; border-radius: 14px; padding: 1.25rem 1.4rem; margin-bottom: 1.25rem; font-size: 0.875rem; line-height: 1.8; color: #0F172A; box-shadow: 0 1px 3px rgba(79, 70, 229, 0.06);">
                    <div style="font-size: 1.125rem; font-weight: 800; color: #1E1B4B; margin-bottom: 0.45rem;">
                        {detail['seo_title']}
                    </div>
                    <div style="display: flex; flex-wrap: wrap; gap: 1.25rem; color: #334155; font-weight: 600;">
                        <div><b>Slug:</b> <code style="color: #4338CA;">{detail['slug']}</code></div>
                        <div><b>Chuyên mục:</b> {detail['wp_category']}</div>
                        <div><b>Hành động:</b> {render_action_chip(rec_act)}</div>
                        <div><b>Trạng thái QA:</b> <b style="color: #0F172A;">{detail['qa_status']}</b></div>
                        <div><b>Số từ:</b> {detail.get('word_count', 0)} từ</div>
                    </div>
                    <div style="margin-top: 0.45rem; color: #334155; font-weight: 600;">
                        <b>URL hiện hữu cần tối ưu:</b> <code style="color: #4338CA;">{detail.get('target_existing_url') or 'Bài mới hoàn toàn (ACTION: NEW)'}</code>
                    </div>
                    <div style="color: #475569; font-weight: 600;">
                        <b>WordPress Post IDs:</b> Live WP ID: <code style="color: #0F172A;">{detail['wp_post_id'] or 'Chưa đẩy Live'}</code> | Local Mock ID: <code>{detail['mock_post_id'] or 'Không'}</code>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            col_c1, col_c2 = st.columns([2, 1])
            with col_c1:
                confirm_box = st.checkbox(
                    "Tôi đã kiểm tra kỹ nội dung bài viết, bảng thông số kỹ thuật và xác nhận duyệt thao tác",
                    value=False,
                )
            with col_c2:
                operator_name = st.text_input("Họ tên nhân sự duyệt:", value="SEO_Team_HTD")

            # Show Live Draft Link if already pushed to WordPress
            if detail.get("wp_post_id"):
                st.markdown(
                    f"""
                    <div style="background: #ECFDF5; border: 1.5px solid #6EE7B7; border-radius: 12px; padding: 1rem 1.25rem; margin-bottom: 1.25rem;">
                        <div style="font-weight: 800; color: #065F46; font-size: 1.05rem;">
                            Bài có liên kết WordPress (Post ID: #{detail['wp_post_id']})
                        </div>
                        <div style="margin-top: 0.35rem; color: #047857; font-size: 0.9rem;">
                            Trạng thái WordPress hiện tại chưa được xác minh trong lượt xem này.
                        </div>
                        <div style="margin-top: 0.75rem;">
                            <a href="https://htd.net.vn/wp-admin/post.php?post={detail['wp_post_id']}&action=edit" target="_blank" style="display: inline-block; background: #059669; color: white; padding: 0.5rem 1.2rem; border-radius: 8px; font-weight: 700; text-decoration: none; box-shadow: 0 2px 4px rgba(5,150,105,0.2);">
                                👉 Bấm vào đây để mở & kiểm tra bản nháp trên WP-Admin
                            </a>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            if settings.manual_review_only:
                from services.manual_export import ManualExportService
                handoff = ManualExportService(db_manager)
                from ui.manual_review import render_review_controls
                render_review_controls(db_manager, sel_id)
                st.info('Duyệt đúng nội dung đang xem rồi tải gói bài. UPDATE giữ nguyên URL; danh mục sản phẩm được sửa tại Sản phẩm → Danh mục.')
                if st.button('Duyệt bài để tải gói xuất bản', key=f'local_approve_{sel_id}', disabled=not confirm_box):
                    try:
                        handoff.approve(sel_id, actor=operator_name, user_confirmed=confirm_box)
                        st.success('Đã duyệt tại máy. Chưa gửi hoặc xuất bản lên website.')
                        st.rerun()
                    except (ValueError, PermissionError) as exc:
                        st.error(str(exc))
                try:
                    package = handoff.package(sel_id)
                except (ValueError, PermissionError) as exc:
                    st.warning('Chưa thể tải gói xuất bản: ' + str(exc))
                else:
                    st.download_button('Tải gói HTML + metadata + QA', data=package, file_name=f'htd-bai-{sel_id}.zip', mime='application/zip', key=f'local_download_{sel_id}')
            else:
                # Branch for UPDATE or MERGE_REVIEW
                if rec_act in ("UPDATE", "MERGE_REVIEW"):
                    st.markdown("#### 📦 Quy Trình Cập Nhật URL Hiện Hữu (Chống Trùng Lặp)")
                    st.info(
                        "💡 **Lưu ý an toàn cho bài viết hiện hữu (`ACTION: UPDATE`):**\n"
                        "- Bấm **`🚀 Đẩy Thành Bản Nháp Mới Trên WordPress`**: Phần mềm sẽ tạo một bài nháp (draft) độc lập trên WP-Admin để bạn vào xem và kiểm tra trực tiếp mà không ảnh hưởng tới bài đang chạy thật.\n"
                        "- Bấm **`📦 Đóng Gói Sao Lưu & Xem Bảng So Sánh Diff`**: Hệ thống sẽ sao lưu nội dung cũ từ web và chuẩn bị bảng so sánh đối chiếu bên dưới."
                    )

                    col_stage, col_push_draft = st.columns(2)
                    with col_stage:
                        if st.button("📦 Đóng Gói Sao Lưu & Xem Bảng So Sánh Diff", use_container_width=True):
                            wp_conn = WordPressConnector(db_manager)
                            try:
                                stage_res = wp_conn.stage_existing_post_update_review(
                                    draft_id=sel_id,
                                    actor=operator_name,
                                    user_confirmed=confirm_box,
                                    target_existing_url=detail.get("target_existing_url"),
                                )
                                st.success(
                                    f"Đã đóng gói thành công! URL đích: {stage_res['target_existing_url']} • "
                                    f"Đã lưu bản sao lưu nội dung cũ & tính toán Unified Diff an toàn."
                                )
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Từ chối đóng gói: {exc}")

                    with col_push_draft:
                        btn_label = "🚀 Cập nhật bản nháp WP đã liên kết (cần Post ID)"
                        if st.button(btn_label, use_container_width=True):
                            wp_conn = WordPressConnector(db_manager)
                            try:
                                approve_draft(db_manager, sel_id, actor=operator_name, user_confirmed=confirm_box)
                                res_live = wp_conn.push_or_update_draft(
                                    draft_id=sel_id,
                                    actor=operator_name,
                                    user_confirmed=confirm_box,
                                    mock_mode=False,
                                )
                                st.success(
                                    f"🎉 ĐÃ ĐẨY LÊN WORDPRESS THÀNH CÔNG! Post ID: #{res_live['wp_post_id']} (trạng thái: draft)."
                                )
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Không thể đẩy: {exc}")

                    with st.expander("⚙️ Tùy chọn nâng cao: Ghi đè vào một ID bản nháp WordPress cụ thể"):
                        custom_target_id = st.text_input(
                            "Nhập ID bản nháp đích trên WP (chỉ điền nếu bạn muốn ghi đè vào bài nháp cụ thể):",
                            value="",
                            key=f"custom_target_{sel_id}",
                        )
                        if st.button("Cập nhật ghi đè vào ID này", key=f"btn_custom_{sel_id}"):
                            if not custom_target_id.strip().isdigit():
                                st.warning("Vui lòng nhập một số ID hợp lệ!")
                            else:
                                wp_conn = WordPressConnector(db_manager)
                                try:
                                    approve_draft(db_manager, sel_id, actor=operator_name, user_confirmed=confirm_box, post_id=int(custom_target_id.strip()))
                                    upd_res = wp_conn.update_existing_linked_draft(
                                        draft_id=sel_id,
                                        target_wp_post_id=int(custom_target_id.strip()),
                                        actor=operator_name,
                                        user_confirmed=confirm_box,
                                        mock_mode=False,
                                    )
                                    st.success(f"Đã cập nhật bản nháp WP ID #{upd_res['wp_post_id']}.")
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"Không thể cập nhật: {exc}")

                # Branch for NEW content
                else:
                    st.markdown("#### 🚀 Quy Trình Tạo Mới Bản Nháp (ACTION: NEW)")
                    col_mock, col_live = st.columns(2)
                    with col_mock:
                        if st.button("🧪 Thử Nghiệm Tạo Bản Nháp Ảo (Local Mock Mode)", use_container_width=True):
                            wp_conn = WordPressConnector(db_manager)
                            try:
                                approve_draft(db_manager, sel_id, actor=operator_name, user_confirmed=confirm_box, mock_mode=True)
                                res_mock = wp_conn.push_or_update_draft(
                                    draft_id=sel_id,
                                    actor=operator_name,
                                    user_confirmed=confirm_box,
                                    mock_mode=True,
                                )
                                st.success(f"Đã tạo bản nháp mô phỏng Local Mock ID #{res_mock['mock_post_id']}.")
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Lỗi Mock: {exc}")

                    with col_live:
                        if st.button("🚀 Đẩy Bản Thảo Lên WordPress Thật (status=draft)", use_container_width=True):
                            wp_conn = WordPressConnector(db_manager)
                            try:
                                approve_draft(db_manager, sel_id, actor=operator_name, user_confirmed=confirm_box)
                                res_live = wp_conn.push_or_update_draft(
                                    draft_id=sel_id,
                                    actor=operator_name,
                                    user_confirmed=confirm_box,
                                    mock_mode=False,
                                )
                                st.success(f"Đã đẩy thành công lên WordPress! Post ID: #{res_live['wp_post_id']}.")
                                st.rerun()
                            except Exception as exc:
                                st.error(f"Từ chối đẩy Live: {exc}")

            # --- PREVIEW & EXPORT TABS ---
            st.markdown("<hr style='margin: 1.5rem 0;'>", unsafe_allow_html=True)
            tab_preview, tab_export, tab_diff, tab_qa = st.tabs([
                "👁️ Xem Trước Bài Viết",
                "📋 Sao Chép Mã HTML & Thẻ SEO",
                "🔄 Bảng So Sánh Diff",
                "🛡️ Báo Cáo Kiểm Định QA"
            ])

            with tab_preview:
                st.markdown(f"### {detail['seo_title']}")
                st.markdown(f"> **Mô tả meta:** {detail['meta_description']}")
                st.markdown("---")
                st.markdown(detail.get("html_content") or "*(Chưa có nội dung)*", unsafe_allow_html=True)

            with tab_export:
                st.caption('Đây là bản nội dung đang xem; việc hiển thị HTML không chứng nhận bài đã đủ QA. Dùng gói xuất bản sau khi duyệt ở phía trên.')
                st.markdown("##### 📌 Thông Tin Thẻ Meta (Dán vào RankMath / Yoast SEO trên WordPress):")
                st.text_input("Tiêu đề SEO (Title Tag):", value=detail.get("seo_title") or "", key=f"exp_title_{sel_id}")
                st.text_input("Đường dẫn (Slug URL):", value=detail.get("slug") or "", key=f"exp_slug_{sel_id}")
                st.text_area("Thẻ mô tả (Meta Description):", value=detail.get("meta_description") or "", key=f"exp_desc_{sel_id}", height=80)
                st.text_input("Chuyên mục WordPress:", value=detail.get("wp_category") or "", key=f"exp_cat_{sel_id}")
                st.text_input("Từ khóa chính (Focus Keyword):", value=detail.get("primary_keyword") or "", key=f"exp_kw_{sel_id}")

                st.markdown("##### 📄 Toàn Bộ Mã HTML Sạch Của Bài Viết (Copy dán vào Block HTML trên WordPress):")
                st.text_area(
                    "Mã HTML chuẩn semantic:",
                    value=detail.get("html_content") or "",
                    height=350,
                    key=f"exp_html_{sel_id}"
                )

                if detail.get("suggested_schema"):
                    st.markdown("##### 🧩 Cấu Trúc Schema JSON-LD (FAQ / Article Schema):")
                    st.code(detail["suggested_schema"], language="json")

            with tab_diff:
                diff_content = detail.get("staged_update_diff")
                if diff_content:
                    st.info("Bảng so sánh thay đổi Unified Diff giữa nội dung hiện tại trên web và bản thảo mới:")
                    st.code(diff_content, language="diff")
                else:
                    st.write("Chưa có bảng Diff. Hãy bấm nút `📦 Đóng Gói Bản Cập Nhật (Backup + Unified Diff)` ở trên để sinh bảng so sánh.")

            with tab_qa:
                import json

                c_qa_head, c_qa_btn = st.columns([3, 1])
                with c_qa_head:
                    st.markdown("##### 🛡️ Báo Cáo Kiểm Định Chất Lượng Nội Dung (5 Verification Pillars)")
                    st.caption("Đánh giá toàn diện: Dữ liệu MASTER PRODUCT, Thuật ngữ ô tô, Giọng từ Anti-Fluff, Câu từ Mobile và Media hình ảnh.")
                with c_qa_btn:
                    if not settings.manual_review_only and st.button("🔄 Chạy Lại Kiểm Định", key=f"btn_rerun_qa_{sel_id}", use_container_width=True):
                        qa_svc = ContentQAService(db_manager)
                        new_rep = qa_svc.evaluate_html_draft(
                            html_content=detail.get("html_content") or "",
                            wp_category=detail.get("wp_category") or "HƯỚNG DẪN",
                            draft_id=sel_id,
                            stt=detail.get("stt"),
                            wp_theme_renders_h1=bool(detail.get("wp_theme_renders_h1")),
                            seo_title=detail.get("seo_title"),
                            search_intent=detail.get("search_intent"),
                        )
                        st.success(f"Đã hoàn thành kiểm định! Điểm chất lượng CQI: {new_rep.quality_score}/100 [{new_rep.overall_status}]")
                        st.rerun()

                qa_raw = detail.get("qa_report_json")
                if qa_raw:
                    try:
                        qa_obj = json.loads(qa_raw)
                        render_qa_scorecard_v2(qa_obj)
                    except Exception as err:
                        st.error(f"Lỗi hiển thị báo cáo QA: {err}")
                        st.code(qa_raw, language="json")
                else:
                    st.info("Chưa có báo cáo QA cho bản nháp này. Hãy bấm nút **'🔄 Chạy Lại Kiểm Định'** ở góc phải để phân tích ngay.")

