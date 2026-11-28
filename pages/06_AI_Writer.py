"""06. AI SEO Content Writer — Chuẩn Doanh Nghiệp HTD Việt Nam (V4).
7-Step Guided Workflow, Split-Screen Editor (Config | Studio), Visual Blog Preview & MASTER PRODUCT Fact-Check.
"""
import pandas as pd
import streamlit as st

from core.db import db_manager
from services.content_generator import ContentGeneratorService
from services.content_qa import ContentQAService
from core.config import settings
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.components import (
    render_workflow_steps,
    render_qa_scorecard_v2,
    render_action_chip,
    render_empty_state_v2,
)
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="06. AI SEO Writer | HTD Command Center",
    page_icon="✍️",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Sidebar
render_sidebar(current_page="writer")

# Workflow 7 Steps Definition
STEPS_7 = [
    "1. Chọn từ khóa",
    "2. Kiểm tra URL",
    "3. Sinh Brief",
    "4. Viết bài AI",
    "5. QA & Facts",
    "6. Preview & Sửa",
    "7. WordPress Draft",
]

# Calculate active step based on state
active_step = 0
if "current_brief" in st.session_state:
    active_step = 2
if "current_draft" in st.session_state:
    active_step = 4
if "current_qa" in st.session_state:
    active_step = 5

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    render_hero_command_panel(
        page_title="AI SEO Writer",
        section_name="CONTENT",
        show_date_selector=False,
    )
    st.title("Trình Biên Tập Nội Dung SEO AI (AI Content Studio)")
    st.caption("Quy trình 7 bước tạo bài viết chuẩn SEO, bám sát MASTER PRODUCT (29 sản phẩm / 829 thông số) & chốt chặn QA")

# Row 2 — Guided Workflow Progress Stepper (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Quy Trình Chuẩn Hóa 7 Bước (Workflow Stepper)",
        "Theo dõi từng công đoạn từ lựa chọn từ khóa đến đẩy bản thảo lên WordPress Drafts",
        badge=f"BƯỚC {active_step+1}/7",
        badge_type="live",
        icon="🔄",
    )
    render_workflow_steps(STEPS_7, active_step)

# Batch Automation Panel (1-Click Auto Batch)
with st.expander("⚡ CHẠY TỰ ĐỘNG HÀNG LOẠT (AUTO-BATCH 1-CLICK — KHÔNG CẦN CHỌN TỪNG BÀI)", expanded=False):
    st.info(
        "💡 **Chế độ tự động hóa toàn diện:** Hệ thống sẽ tự động duyệt qua danh sách từ khóa trong Content Master, "
        "tự động sinh Brief, viết bài chuẩn SEO (1.800 - 2.500 từ), kiểm tra thông số kỹ thuật QA và đẩy thẳng lên WordPress làm bản nháp."
    )
    col_b1, col_b2, col_b3 = st.columns([2, 2, 3])
    with col_b1:
        batch_n = st.number_input("Số lượng bài muốn tạo:", min_value=1, max_value=50, value=5, key="batch_count_input")
    with col_b2:
        batch_push_wp = st.checkbox("Tự động đẩy lên WordPress (Draft)", value=False, key="batch_push_wp_chk")
        batch_user_confirm = st.checkbox("⚠️ Xác nhận chạy hàng loạt", value=False, key="batch_confirm_chk")
    with col_b3:
        st.write("")
        st.write("")
        run_batch_btn = st.button("🚀 BẮT ĐẦU CHẠY HÀNG LOẠT", use_container_width=True, key="btn_run_batch", disabled=settings.manual_review_only)

    if run_batch_btn:
        if not batch_user_confirm:
            st.warning("⚠️ Vui lòng tích chọn 'Xác nhận chạy hàng loạt' để kích hoạt chế độ an toàn trước khi đẩy dữ liệu.")
            st.stop()
        import time
        from connectors.wordpress import WordPressConnector
        gen_svc_b = ContentGeneratorService(db_manager)
        qa_svc_b = ContentQAService(db_manager)
        wp_conn_b = WordPressConnector(db_manager)

        pending_kw = db_manager.fetch_all(
            """
            SELECT m.stt, m.primary_keyword, m.wp_category
            FROM content_master m
            LEFT JOIN article_drafts d ON m.stt = d.stt
            WHERE d.id IS NULL
            ORDER BY m.stt ASC
            LIMIT ?
            """,
            (batch_n,)
        )
        if not pending_kw:
            st.warning("Tất cả từ khóa trong hệ thống đều đã có bản thảo!")
        else:
            prog_bar = st.progress(0)
            status_txt = st.empty()
            batch_summary = []
            for b_idx, p_item in enumerate(pending_kw):
                b_stt = p_item["stt"]
                b_kw = p_item["primary_keyword"]
                b_cat = p_item["wp_category"] or "HƯỚNG DẪN"
                status_txt.markdown(f"⏳ **[{b_idx+1}/{len(pending_kw)}]** Đang tạo bài cho STT #{b_stt}: *'{b_kw}'*...")

                try:
                    d_res = gen_svc_b.generate_html_draft(stt=b_stt, omit_h1_for_wp_theme=True)
                    if d_res.get('status')=='NOT_VERIFIED':
                        from services.workflow_status import REASONS
                        st.warning(REASONS.get(d_res.get('reason'),d_res.get('reason','AI chưa tạo được nội dung.')))
                        continue
                    q_res = qa_svc_b.evaluate_html_draft(
                        html_content=d_res["html_content"],
                        wp_category=b_cat,
                        draft_id=d_res["draft_id"],
                        stt=b_stt,
                        wp_theme_renders_h1=True,
                        seo_title=d_res.get("seo_title"),
                    )
                    wp_id = None
                    rec_act = str(d_res.get("recommended_action") or "NEW").upper()
                    if batch_push_wp and q_res.overall_status in ("PASS", "WARNING"):
                        if rec_act in ("MERGE_REVIEW", "UPDATE"):
                            try:
                                stage_res = wp_conn_b.stage_existing_post_update_review(draft_id=d_res["draft_id"], actor="Auto_Batch", user_confirmed=True)
                                wp_id = f"Staged (Backup Diff)"
                            except Exception as stage_err:
                                wp_id = "Chờ duyệt URL chính (UPDATE Guard)"
                        else:
                            wp_res = wp_conn_b.push_or_update_draft(draft_id=d_res["draft_id"], actor="Auto_Batch", user_confirmed=True, mock_mode=False)
                            wp_id = wp_res.get("wp_post_id")

                    batch_summary.append({
                        "STT": b_stt,
                        "Từ khóa": b_kw,
                        "Số từ": d_res.get("word_count", 0),
                        "QA": q_res.overall_status,
                        "WordPress ID": f"#{wp_id}" if wp_id else "Chưa đẩy",
                        "Link sửa": f"https://htd.net.vn/wp-admin/post.php?post={wp_id}&action=edit" if wp_id else "N/A"
                    })
                except Exception as exc:
                    batch_summary.append({
                        "STT": b_stt,
                        "Từ khóa": b_kw,
                        "Số từ": 0,
                        "QA": "ERROR",
                        "WordPress ID": "Lỗi",
                        "Link sửa": str(exc)[:80]
                    })
                prog_bar.progress((b_idx + 1) / len(pending_kw))
                time.sleep(0.5)

            status_txt.success(f"🎉 Hoàn thành xử lý hàng loạt {len(pending_kw)} bài viết!")
            st.dataframe(pd.DataFrame(batch_summary), use_container_width=True)

# Row 3 — Two-Column Professional Layout: Left (Configuration & Evidence) | Right (Studio & Previews)
col_cfg, col_studio = st.columns([4, 6])

with col_cfg:
    with st.container(border=True):
        render_section_title(
            "Cấu Hình & Hồ Sơ Dữ Liệu",
            "Chọn đề tài từ Content Master & chuẩn bị hồ sơ bằng chứng ca thực tế",
            icon="⚙️",
        )

        # Step 1: Keyword Selection
        master_list = db_manager.fetch_all(
            """
            SELECT m.stt, m.primary_keyword, m.wp_category, m.seo_cluster, m.priority, m.search_intent,
                   km.recommended_action, km.primary_matched_url
            FROM content_master m
            LEFT JOIN keyword_url_matches km ON m.stt = km.stt
            ORDER BY m.stt ASC
            """
        )
        if not master_list:
            st.info("Chưa có Content Master. Vui lòng nhập dữ liệu trước khi chọn đề tài.")
            st.stop()
        options_map = {
            f"STT #{r['stt']:03d} | [{r['recommended_action'] or 'NEW'}] {r['primary_keyword']} ({r['wp_category']} • {r['priority']})": r
            for r in master_list
        }
        selected_label = st.selectbox(
            "STEP 1 — Chọn đề tài từ Content Master:",
            list(options_map.keys()),
            index=0,
        )
        selected_row = options_map[selected_label]
        selected_stt = int(selected_row["stt"])
        selected_cat = selected_row["wp_category"]
        selected_action = selected_row.get("recommended_action") or "NEW"
        matched_url = selected_row.get("primary_matched_url") or "Chưa có URL trùng (Tạo bài mới)"

        # Step 2: Existing URL Inspection Summary
        st.markdown(
            f"""
            <div style="background: #F2F7FF; border: 1.5px solid #BFDBFE; border-top: 3.5px solid #2563EB; border-radius: 14px; padding: 1.1rem 1.25rem; margin: 0.85rem 0; font-size: 0.825rem; line-height: 1.75; color: #0F172A; box-shadow: 0 1px 3px rgba(37, 99, 235, 0.06);">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.35rem;">
                    <span style="font-weight: 800; font-size: 0.875rem; color: #1D4ED8;">THÔNG TIN ĐỀ TÀI & URL ĐÍCH</span>
                    {render_action_chip(selected_action)}
                </div>
                <div><b>Từ khóa chính:</b> <code style="color: #1D4ED8; font-weight: 700; font-size: 0.875rem;">{selected_row['primary_keyword']}</code></div>
                <div><b>Chuyên mục:</b> {selected_cat} • <b>Cụm:</b> {selected_row.get('seo_cluster')}</div>
                <div><b>Search Intent:</b> <i>{selected_row.get('search_intent')}</i></div>
                <div style="margin-top: 0.35rem; border-top: 1px dashed #BFDBFE; padding-top: 0.35rem;">
                    <b>URL đối chiếu:</b> <a href="{matched_url}" target="_blank" style="color: #2563EB; font-size: 0.8rem; font-weight: 600;">{matched_url}</a>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Step 2b: Structured Evidence Dossier for HOLD Archetypes
        structured_evidence = None

        if selected_cat == "NHẬT KÝ LẮP ĐẶT":
            st.markdown("**Hồ Sơ Bằng Chứng Ca Lắp Đặt Thực Tế (Mở Khóa HOLD):**")
            st.caption("Chỉ mở khóa bài viết khi URL ảnh trả về HTTP 200 image/* và có chữ ký xác nhận của nhân sự HTD.")
            car_var = st.text_input("Dòng xe & đời xe thực tế (`car_model_variant`):", value="")
            prod_codes = [p["product_code"] for p in db_manager.fetch_all("SELECT product_code FROM products ORDER BY id ASC")]
            inst_prod = st.selectbox("Mã thiết bị HTD đã lắp (`installed_product_code`):", [""] + prod_codes)
            inst_date = st.text_input("Ngày lắp đặt (`YYYY-MM-DD`):", value="")
            workshop = st.text_input("Kỹ thuật viên / Đại lý thực hiện (`technician_or_workshop`):", value="")
            staff_verifier = st.text_input("Nhân sự HTD duyệt hồ sơ (`verified_by_staff`):", value="")
            img_urls_raw = st.text_input("URL ảnh thật trên `https://htd.net.vn/...`:", value="")
            inst_notes = st.text_area("Ghi chú nghiệm thu thực tế (tối thiểu 30 ký tự):", value="", height=70)
            ev_confirmed = st.checkbox("Xác nhận đã kiểm tra hồ sơ lắp đặt & ảnh thực tế (`evidence_confirmed`)", value=False)

            if any([car_var, inst_prod, inst_date, workshop, staff_verifier, img_urls_raw, inst_notes]):
                structured_evidence = {
                    "car_model_variant": car_var,
                    "installed_product_code": inst_prod,
                    "installation_date": inst_date,
                    "technician_or_workshop": workshop,
                    "verified_by_staff": staff_verifier,
                    "evidence_confirmed": ev_confirmed,
                    "real_image_urls": [u.strip() for u in img_urls_raw.split(",") if u.strip()],
                    "installation_notes": inst_notes,
                }

        elif selected_cat == "SỰ KIỆN":
            st.markdown("**Hồ Sơ Bằng Chứng Sự Kiện Thực Tế (Mở Khóa HOLD):**")
            ev_name = st.text_input("Tên sự kiện chính thức (`event_name`):", value="")
            ev_date = st.text_input("Ngày tổ chức (`YYYY-MM-DD`):", value="")
            ev_loc = st.text_input("Địa điểm tổ chức (`event_location`):", value="")
            ev_src = st.text_input("URL thông cáo / Nguồn xác minh (`official_source_or_url`):", value="")
            staff_verifier = st.text_input("Nhân sự HTD xác nhận hồ sơ (`verified_by_staff`):", value="")
            ev_imgs_raw = st.text_input("URL ảnh sự kiện thật trên `https://htd.net.vn/...`:", value="")
            ev_sum = st.text_area("Tóm tắt hoạt động thực tế (tối thiểu 30 ký tự):", value="", height=70)
            ev_confirmed = st.checkbox("Xác nhận hồ sơ và ảnh sự kiện thực tế (`evidence_confirmed`)", value=False)

            if any([ev_name, ev_date, ev_loc, ev_src, staff_verifier, ev_imgs_raw, ev_sum]):
                structured_evidence = {
                    "event_name": ev_name,
                    "event_date": ev_date,
                    "event_location": ev_loc,
                    "official_source_or_url": ev_src,
                    "verified_by_staff": staff_verifier,
                    "evidence_confirmed": ev_confirmed,
                    "real_image_urls": [u.strip() for u in ev_imgs_raw.split(",") if u.strip()],
                    "event_summary": ev_sum,
                }

        # Theme H1 Option
        omit_h1 = st.checkbox(
            "WordPress Theme tự sinh H1 (`omit_h1_for_wp_theme=True` — ẩn <h1> trong bài để tránh trùng với Theme Astra)",
            value=True,
        )

        # Action Buttons
        st.markdown("---")
        writer_svc = ContentGeneratorService(db_manager)
        qa_svc = ContentQAService(db_manager)

        btn_brief = st.button("📋 Bước 1: Sinh SEO Brief & Evidence Pack", use_container_width=True)
        if btn_brief:
            brief = writer_svc.generate_seo_brief(stt=selected_stt, case_or_event_evidence=structured_evidence)
            st.session_state["current_brief"] = brief
            st.success(f"Đã tạo SEO Brief #{brief['brief_id']} (Action: {brief['recommended_action']})")

        btn_draft = st.button("🚀 Bước 2: Sinh Bản Thảo HTML & Chạy QA", use_container_width=True, type="primary")
        if btn_draft:
            draft = writer_svc.generate_html_draft(
                stt=selected_stt,
                case_or_event_evidence=structured_evidence,
                omit_h1_for_wp_theme=omit_h1,
            )
            if draft.get('status')=='NOT_VERIFIED':
                from services.workflow_status import REASONS
                st.warning(REASONS.get(draft.get('reason'),draft.get('reason','AI chưa tạo được nội dung.')))
                st.stop()
            qa_rep = qa_svc.evaluate_html_draft(
                html_content=draft["html_content"],
                wp_category=selected_cat,
                draft_id=draft["draft_id"],
                stt=selected_stt,
                wp_theme_renders_h1=omit_h1,
                seo_title=draft.get("seo_title"),
            )
            st.session_state["current_draft"] = draft
            st.session_state["current_qa"] = qa_rep
            st.success(f"Đã tạo bản thảo #{draft['draft_id']}! Kết quả QA: {qa_rep.overall_status}")

with col_studio:
    with st.container(border=True):
        render_section_title(
            "Không Gian Biên Tập & Xem Trước (Studio)",
            "Xem trước bài viết, kiểm tra mã HTML Gutenberg và thẩm định phiếu QA 7 chốt chặn",
            icon="📝",
        )

        if "current_draft" in st.session_state:
            d = st.session_state["current_draft"]
            qa = st.session_state.get("current_qa")
            if settings.manual_review_only:
                st.info("QA tại Writer là kiểm tra sơ bộ. Chạy QA đầy đủ rồi duyệt và tải gói tại Duyệt & xuất bài.")
                from ui.manual_review import render_review_controls
                render_review_controls(db_manager, d["draft_id"])
            b = st.session_state.get("current_brief")

            # Studio Tabs
            tab_view, tab_code, tab_meta, tab_facts, tab_qa = st.tabs([
                "👁️ Preview Trực Quan",
                "💻 Mã HTML Sạch",
                "📑 SEO Metadata",
                "🔍 Dữ Liệu Sản Phẩm",
                "🛡️ Báo Cáo QA",
            ])

            with tab_view:
                st.caption(f"Trực quan hóa bài viết như hiển thị trên blog https://htd.net.vn/ ({d.get('word_count', 0)} từ):")
                st.markdown(
                    f"""
                    <div class="htd-article-preview">
                        {d['html_content']}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            with tab_code:
                st.caption("Mã HTML thuần WordPress Gutenberg Classic (không chứa script độc hại):")
                edited_html = st.text_area(
                    "Nội dung HTML:",
                    value=d["html_content"],
                    height=450,
                    label_visibility="collapsed",
                )
                col_sv, col_ex = st.columns(2)
                with col_sv:
                    if st.button("💾 Lưu Bản Chỉnh Sửa & Chạy Lại QA", use_container_width=True):
                        new_qa = qa_svc.evaluate_html_draft(
                            edited_html,
                            wp_category=selected_cat,
                            draft_id=d["draft_id"],
                            stt=selected_stt,
                            wp_theme_renders_h1=bool(d.get("wp_theme_renders_h1", omit_h1)),
                            seo_title=d.get("seo_title"),
                        )
                        db_manager.execute(
                            "UPDATE article_drafts SET html_content = ?, qa_status = ? WHERE id = ?",
                            (edited_html, new_qa.overall_status, d["draft_id"]),
                        )
                        d["html_content"] = edited_html
                        st.session_state["current_draft"] = d
                        st.session_state["current_qa"] = new_qa
                        st.success(f"Đã lưu bản thảo #{d['draft_id']} (QA: {new_qa.overall_status})")
                        st.rerun()
                with col_ex:
                    st.download_button(
                        "📥 Tải bản làm việc HTML (chưa nghiệm thu)",
                        data=edited_html.encode("utf-8"),
                        file_name=f"htd_stt_{d['stt']:03d}_{d.get('slug', 'draft')}.html",
                        mime="text/html",
                        use_container_width=True,
                    )

            with tab_meta:
                st.markdown(f"**SEO Title:** `{d.get('seo_title')}`")
                st.markdown(f"**Slug:** `{d.get('slug')}`")
                st.markdown(f"**Target URL:** `{d.get('target_existing_url') or 'Bài mới hoàn toàn'}`")
                if b:
                    st.markdown(f"**Dàn ý H1/H2:** {b.get('outline')}")
                    st.markdown(f"**Độ dài mục tiêu:** {b.get('word_count_target')} từ")

            with tab_facts:
                st.caption("Các thông số đối chiếu từ MASTER PRODUCT:")
                if b and b.get("product_facts_used"):
                    st.dataframe(pd.DataFrame(b["product_facts_used"]), use_container_width=True)
                else:
                    st.info("Không có thông số cụ thể nào trích dẫn cho đề tài này.")

            with tab_qa:
                if qa:
                    render_qa_scorecard_v2(qa)
                else:
                    st.info("Chưa chạy đánh giá QA cho bản thảo này.")

        elif "current_brief" in st.session_state:
            b = st.session_state["current_brief"]
            st.markdown(
                f"""
                <div class="htd-banner-v2 htd-banner-info">
                    <span>📋</span>
                    <div><b>SEO Brief #{b['brief_id']} đã sẵn sàng:</b> Bấm 'Bước 2: Sinh Bản Thảo HTML' ở cột bên trái để bắt đầu tạo nội dung.</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(f"**Từ khóa chính:** `{b['primary_keyword']}` | **Hành động:** `{b['recommended_action']}`")
            st.markdown(f"**Dàn ý bài viết:** {b['outline']}")
            if b.get("product_facts_used"):
                st.markdown("**Thông số sản phẩm sẽ sử dụng:**")
                st.dataframe(pd.DataFrame(b["product_facts_used"]), use_container_width=True)
        else:
            render_empty_state_v2(
                icon="✍️",
                title="Chưa Khởi Tạo Bản Thảo Nào",
                description="Hãy chọn một đề tài từ Content Master ở cột bên trái và bấm 'Bước 1: Sinh SEO Brief' hoặc 'Bước 2: Sinh Bản Thảo HTML' để bắt đầu quy trình biên tập.",
            )
