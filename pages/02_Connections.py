"""02. Kết nối dữ liệu (Connections & Live API Center).
Unified enterprise integration hub for Google OAuth Desktop, GSC, GA4, WordPress, and Gemini AI.
"""
import pandas as pd
import streamlit as st

from connectors.ga4 import GA4Connector
from connectors.gemini_llm import GeminiLLMConnector
from connectors.google_oauth import GoogleOAuthDesktopManager
from connectors.gsc import GSCConnector
from connectors.groq_llm import GroqReviewerConnector
from connectors.serpapi import SerpApiConnector
from services.competitor_monitor import CompetitorIntelligenceService
from connectors.wordpress import WordPressConnector
from core.config import settings,reload_writer_settings
from connectors.ollama_llm import OllamaLLMConnector, OllamaError
from services.writer_provider import writer_label
from core.db import db_manager
from core.normalization import get_rolling_date_range
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.surfaces import render_hero_command_panel, render_section_title

st.set_page_config(
    page_title="02. Kết nối API | HTD Command Center",
    page_icon="🔌",
    layout="wide",
)

inject_theme()
db_manager.init_db()

# Enterprise Sidebar
render_sidebar(current_page="connections")

# Row 1 — Hero Command Panel (Level 3 Elevated Surface)
with st.container(border=True):
    window_choice = render_hero_command_panel(
        page_title="Kết nối API",
        section_name="SYSTEM",
        show_date_selector=True,
    )
    st.title("Trung Tâm Kết Nối API & Quản Trị Tích Hợp")
    st.caption("Quản lý chứng thực an toàn OAuth2 Desktop, mã hóa Fernet 32-byte và đồng bộ dữ liệu")

    # Security Guarantee Banner inside Hero
    st.markdown(
        """
        <div class="htd-banner-v2 htd-banner-info" style="margin-top: 0.75rem;">
            <span>🔒</span>
            <div>
                <b>Bảo mật cấp doanh nghiệp:</b> Mọi token OAuth và mật khẩu ứng dụng đều được mã hóa đối xứng Fernet 32-byte cục bộ.
                Kết nối Google là Read-Only (chỉ đọc), WordPress mặc định ở chế độ DRAFT-ONLY và cấm ghi đè bài đã xuất bản.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Rolling Date Range Info
    rolling_start, rolling_end = get_rolling_date_range(days=int(window_choice))
    st.markdown(
        f"""
        <div style="background: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 8px; padding: 0.6rem 0.85rem; margin-top: 0.75rem; font-size: 0.8rem; color: #334155;">
            Khoảng ngày phân tích tự động bù độ trễ 2 ngày của Google: <b><code>{rolling_start}</code></b> → <b><code>{rolling_end}</code></b> (Chu kỳ {window_choice} ngày)
        </div>
        """,
        unsafe_allow_html=True,
    )

# 4 Integration Cards in 2 Columns
c_left, c_right = st.columns(2)

with c_left:
    # 1. Google Search Console
    with st.container(border=True):
        render_section_title(
            "1. Google Search Console (GSC Read-Only)",
            "Truy xuất chỉ số clicks, impressions, ctr và vị trí trung bình",
            badge="GSC",
            badge_type="live",
            icon="🔍",
        )
        gsc = GSCConnector(db_manager)
        st.markdown(
            f"""
            <div style="background: #F2F7FF; border: 1.5px solid #BFDBFE; border-top: 3.5px solid #2563EB; border-radius: 14px; padding: 1.1rem 1.25rem; margin-bottom: 0.85rem; font-size: 0.825rem; line-height: 1.75; color: #0F172A; box-shadow: 0 1px 3px rgba(37, 99, 235, 0.06);">
                <div><b>Property mục tiêu:</b> <code style="color: #1D4ED8;">{settings.gsc_site_url}</code></div>
                <div><b>Khóa mã hóa Fernet:</b> <span class="htd-badge {'htd-badge-live' if settings.has_custom_secret_key() else 'htd-badge-error'}">{'ĐÃ CẤU HÌNH' if settings.has_custom_secret_key() else 'CHƯA CẤU HÌNH'}</span></div>
                <div><b>Token file:</b> <code>{settings.google_oauth_token_file}</code></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        cg1, cg2, cg3 = st.columns(3)
        with cg1:
            if st.button("🔑 Cấp quyền OAuth", use_container_width=True):
                try:
                    oauth_mgr = GoogleOAuthDesktopManager()
                    res_oauth = oauth_mgr.run_desktop_oauth_flow()
                    st.success(f"Đã lưu token tại: {res_oauth['token_file']}")
                except Exception as exc:
                    st.error(f"Lỗi: {exc}")
        with cg2:
            if st.button("📡 Kiểm tra GSC", use_container_width=True):
                ok_gsc, lbl_gsc, msg_gsc = gsc.test_connection()
                if ok_gsc:
                    st.success(f"[{lbl_gsc}] {msg_gsc}")
                else:
                    st.warning(f"[{lbl_gsc}] {msg_gsc}")
        with cg3:
            if st.button(f"📥 Đồng bộ ({window_choice}d)", use_container_width=True):
                res_sync = gsc.sync_incremental(days=int(window_choice))
                if res_sync.get("status") == "SUCCESS":
                    st.success(f"[{res_sync.get('data_label')}] Đã tải {res_sync.get('rows_processed', 0)} dòng.")
                else:
                    st.error(res_sync.get("message") or res_sync.get("reason") or "Lỗi đồng bộ GSC")

    # 2. Google Analytics 4
    with st.container(border=True):
        render_section_title(
            "2. Google Analytics 4 (GA4 Data API)",
            "Đối soát phiên người dùng thực tế và các sự kiện chuyển đổi",
            badge="GA4",
            badge_type="live",
            icon="📊",
        )
        ga4 = GA4Connector(db_manager)
        st.markdown(
            f"""
            <div style="background: #EEF2FF; border: 1.5px solid #C7D2FE; border-top: 3.5px solid #4F46E5; border-radius: 14px; padding: 1.1rem 1.25rem; margin-bottom: 0.85rem; font-size: 0.825rem; line-height: 1.75; color: #0F172A; box-shadow: 0 1px 3px rgba(79, 70, 229, 0.06);">
                <div><b>Property ID:</b> <code>{settings.ga4_property_id or '(Chưa cấu hình)'}</code></div>
                <div><b>Múi giờ:</b> <code>{settings.ga4_timezone}</code></div>
                <div><b>Key Events:</b> <code>{', '.join(settings.ga4_key_events)}</code></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        ca1, ca2 = st.columns(2)
        with ca1:
            if st.button("📡 Kiểm tra GA4", use_container_width=True):
                ok_ga4, lbl_ga4, msg_ga4 = ga4.test_connection()
                if ok_ga4:
                    st.success(f"[{lbl_ga4}] {msg_ga4}")
                else:
                    st.warning(f"[{lbl_ga4}] {msg_ga4}")
        with ca2:
            if st.button(f"📥 Đồng bộ GA4 ({window_choice}d)", use_container_width=True):
                res_ga4 = ga4.sync_incremental(days=int(window_choice))
                if res_ga4.get("status") == "SUCCESS":
                    st.success(f"[{res_ga4.get('data_label')}] Đã tải {res_ga4.get('rows_processed', 0)} trang đích.")
                else:
                    st.error(res_ga4.get("message") or res_ga4.get("reason") or "Lỗi đồng bộ GA4")

with c_right:
    # 3. WordPress REST API
    with st.container(border=True):
        render_section_title(
            "3. WordPress REST API (Draft-Only)",
            "Đẩy bài viết an toàn tuyệt đối với status=draft và khóa ghi đè bài publish",
            badge="DRAFT-ONLY",
            badge_type="error",
            icon="🌐",
        )
        wp = WordPressConnector(db_manager)
        st.markdown(
            f"""
            <div style="background: #F0FDFA; border: 1.5px solid #99F6E4; border-top: 3.5px solid #0D9488; border-radius: 14px; padding: 1.1rem 1.25rem; margin-bottom: 0.85rem; font-size: 0.825rem; line-height: 1.75; color: #0F172A; box-shadow: 0 1px 3px rgba(13, 148, 136, 0.06);">
                <div><b>Endpoint:</b> <code>{settings.wp_base_url}/wp-json/wp/v2/</code></div>
                <div><b>Tài khoản:</b> <code>{settings.wp_username or '(Chưa cấu hình)'}</code></div>
                <div><b>Mật khẩu ứng dụng:</b> <code>{settings.mask_secret(settings.wp_app_password)}</code></div>
                <div><b>Trạng thái:</b> <span class="htd-badge htd-badge-error">DRAFT-ONLY (KHÓA PUBLISH)</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if st.button("📡 Kiểm tra WordPress REST API", use_container_width=True):
            ok_wp, msg_wp = wp.test_connection()
            if ok_wp:
                st.success(msg_wp)
            else:
                st.warning(msg_wp)

    # 4. Gemini AI Engine
    with st.container(border=True):
        render_section_title(
            "4. Gemini AI Engine (Brief & Writer)",
            "Mô hình ngôn ngữ lớn xử lý dàn ý và biên tập bài viết chuẩn SEO",
            badge="GEMINI AI",
            badge_type="snapshot",
            icon="✨",
        )
        try:reload_writer_settings()
        except ValueError as exc:
            st.error(str(exc));st.stop()
        gemini = GeminiLLMConnector(db_manager)
        st.markdown(
            f"""
            <div style="background: #F7F3FF; border: 1.5px solid #DDD6FE; border-top: 3.5px solid #7C3AED; border-radius: 14px; padding: 1.1rem 1.25rem; margin-bottom: 0.85rem; font-size: 0.825rem; line-height: 1.75; color: #0F172A; box-shadow: 0 1px 3px rgba(124, 58, 237, 0.06);">
                <div><b>Mô hình:</b> <code>{settings.gemini_model_name}</code></div>
                <div><b>API Key:</b> <code>{settings.mask_secret(settings.gemini_api_key)}</code></div>
                <div><b>Chính sách dữ liệu:</b> <code>GSC/GA4 sang AI: {'BẬT' if settings.allow_send_gsc_ga4_to_ai else 'TẮT (AN TOÀN)'}</code></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.caption("Xác minh bằng một yêu cầu tạo nội dung ngắn; có dùng quota và được giới hạn ngân sách.")
        if st.button("📡 Xác minh quyền tạo nội dung Gemini", use_container_width=True):
            ok_ai, msg_ai = gemini.test_connection()
            if ok_ai:
                st.success(msg_ai)
            else:
                st.warning(msg_ai)

with st.container(border=True):
    render_section_title("Ollama local — Lập kế hoạch & viết bài", "Chạy model trên máy; không tự chuyển sang API cloud", icon="🖥️")
    st.write(f"Writer đang chọn: **{writer_label()}**")
    st.write(f"Model local: `{settings.ollama_model_name}`")
    st.caption("Chọn trong .env: WRITER_PROVIDER=ollama hoặc gemini. Giữ nguyên Gemini key để dùng lại sau. Ollama local không có phí API; Groq/SerpApi có quota riêng.")
    if st.button("🖥️ Kiểm tra tạo nội dung Ollama local", use_container_width=True):
        with st.spinner("Đang kiểm tra model local; lần đầu có thể cần nạp model vào RAM..."):
            try:
                ok_local, msg_local = OllamaLLMConnector(db_manager).test_connection()
            except OllamaError as exc:
                ok_local, msg_local = False, str(exc)
        if ok_local:st.success(msg_local)
        else:
            from services.workflow_status import REASONS
            st.warning(REASONS.get(msg_local,msg_local))

# Explicit operator actions only: rendering these cards never calls an external API.
with st.container(border=True):
    render_section_title("5. Groq — Reviewer QA-14", "Phúc khảo độc lập; Gemini tiếp tục viết nội dung", badge="GROQ", badge_type="snapshot", icon="🧠")
    reviewer_model = (settings.qa_reviewer_model if settings.qa_reviewer_provider=='groq' else '') or settings.groq_model_name
    st.write(f"Reviewer đang chọn: **{settings.qa_reviewer_provider}**. Groq model: `{reviewer_model}`")
    st.caption("GROQ_API_KEY: " + ("Đã cấu hình" if settings.groq_api_key else "Chưa cấu hình") + ". Key chỉ lưu trong .env; QA_REVIEWER_PROVIDER=groq để sử dụng.")
    if st.button("📡 Kiểm tra Groq", use_container_width=True):
        ok_groq,msg_groq=GroqReviewerConnector(model=reviewer_model).test_connection()
        if ok_groq:st.success(msg_groq)
        else:st.warning(msg_groq)
    st.caption("Kiểm tra kết nối chỉ đọc danh sách model; không tạo review. QA-14 chỉ đạt khi có kết quả phúc khảo thực, đúng nội dung và bằng chứng. Lỗi/quota/timeout giữ NOT_VERIFIED.")
    st.caption("Token/chi phí trong ledger gồm dự phòng bảo thủ, không phải hóa đơn Groq; kiểm tra usage thực tại tài khoản nhà cung cấp.")

with st.container(border=True):
    render_section_title("6. Đối thủ & SerpApi", "Cấu hình keyword, URL HTD và URL đối thủ để kiểm tra bằng chứng Google SERP", badge="SERPAPI", badge_type="snapshot", icon="🔎")
    if settings.autonomous_mode:
        st.info("Đang bật tự vận hành: hệ thống tự tìm thêm URL đối thủ từ kết quả SERP thật theo hạn mức. Bảng dưới là tùy chỉnh; bạn không bắt buộc nhập từng URL.")
    serp=SerpApiConnector(db_manager)
    competitor=CompetitorIntelligenceService(db_manager)
    config=competitor.configuration()
    st.caption("SERPAPI_API_KEY: " + ("Đã cấu hình" if settings.serpapi_api_key else "Chưa cấu hình") + f". Nguồn đang chọn: {config.get('serp_source',{}).get('provider','Chưa cấu hình')}. Quốc gia: {settings.serpapi_gl}; ngôn ngữ: {settings.serpapi_hl}.")
    usage=serp.usage()
    st.write(f"SerpApi search đã giữ chỗ trong tháng UTC: **{usage['requests_reserved_this_month']} / {usage['local_monthly_limit']}**. Cache: **{settings.serpapi_cache_ttl_hours} giờ**.")
    st.caption("Giới hạn cục bộ đếm cả lần lỗi/timeout, không phải quota hay hóa đơn thực của SerpApi. Quota tài khoản lấy bằng nút kiểm tra bên dưới.")
    if st.button("📡 Kiểm tra SerpApi & quota", use_container_width=True):
        result=serp.test_connection()
        if result['status']=='SUCCESS':
            st.success("LIVE: Account API trả kết quả hợp lệ; chưa kiểm tra keyword/đối thủ.")
            st.json(result['quota'])
        else:st.warning(result['reason'])
    targets=config.get('targets',[])
    if not isinstance(targets,list):targets=[]
    columns=['keyword','htd_url','competitor_url']
    frame=pd.DataFrame([t for t in targets if isinstance(t,dict)],columns=columns).fillna('')
    with st.form('competitor_targets_config'):
        edited=st.data_editor(frame,num_rows='dynamic',hide_index=True,use_container_width=True,key='competitor_targets_editor',
                              column_config={'keyword':'Từ khóa','htd_url':'URL HTD','competitor_url':'URL đối thủ'})
        save_targets=st.form_submit_button("💾 Lưu keyword & URL đối thủ")
    if save_targets:
        try:
            total=competitor.save_targets(edited.fillna('').to_dict('records'))
            st.success(f"Đã lưu {total} target. Chưa gọi SerpApi; audit chạy khi bạn kích hoạt workflow.")
        except ValueError as exc:st.error(str(exc))
    st.caption("Mỗi dòng là một keyword + cặp URL HTTPS. Không nhập key vào bảng. Để trống sẽ giữ BLOCKED_BY_CONFIGURATION; không tự suy đoán URL hoặc thứ hạng. START ALL chỉ tạo đề xuất và dừng ở Approval Gate.")

# Row 3 — Re-seed Data Section (Level 3 Section Container)
with st.container(border=True):
    render_section_title(
        "Nhập bộ dữ liệu nguồn của HTD",
        "Chỉ nhập các file nguồn đã được kiểm tra; không tự khôi phục dữ liệu cũ",
        badge="DATA RESTORE",
        badge_type="snapshot",
        icon="🔄",
    )
    st.markdown(
        """
        <div style="background: #FFF7ED; border: 1.5px solid #FED7AA; border-top: 3.5px solid #D97706; border-radius: 14px; padding: 1.1rem 1.25rem; margin-bottom: 1rem; font-size: 0.875rem; line-height: 1.75; color: #0F172A; box-shadow: 0 1px 3px rgba(217, 119, 6, 0.06);">
            <div>• <b>Content Master:</b> <code>sample_data/HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx</code></div>
            <div>• <b>Master Product:</b> <code>sample_data/MASTER_PRODUCT.xlsx</code></div>
            <div>• <b>Sitemap Snapshot:</b> <code>sample_data/sitemap_snapshot.md</code></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    source_files = [settings.sample_data_dir / name for name in (
        "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx", "MASTER_PRODUCT.xlsx", "sitemap_snapshot.md")]
    missing_sources = [path.name for path in source_files if not path.is_file()]
    if missing_sources:
        st.info("Chưa có đủ file nguồn để nhập. Dữ liệu cũ không được tự nạp lại. File còn thiếu: " + ", ".join(missing_sources))
    if st.button("🔄 Nhập Bộ Dữ Liệu Nguồn Đã Kiểm Tra", use_container_width=True, disabled=bool(missing_sources)):
        excel_svc = ExcelImportService(db_manager)
        sitemap_svc = SitemapMarkdownImporter(db_manager)
        m_res = excel_svc.import_content_master_workbook(settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx")
        p_res = excel_svc.import_product_master_workbook(settings.sample_data_dir / "MASTER_PRODUCT.xlsx")
        s_res = sitemap_svc.import_markdown_snapshot(settings.sample_data_dir / "sitemap_snapshot.md")
        st.success(f"Nạp thành công: {m_res['total_master_rows']} đề tài | {p_res['products_imported']} SP | {s_res['unique_urls_imported']} URLs.")
