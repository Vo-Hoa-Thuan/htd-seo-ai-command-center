"""Offline editorial SEO workbench. No API calls, WordPress writes or ranking claims."""
import hashlib
import json

import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup

from core.db import db_manager
from services.gsc_offline_review import compare_gsc_periods
from services.local_media import prepare_webp
from services.content_qa import ContentQAService
from services.seo_ai_workbench import (
    GOOGLE_GUIDANCE,
    analyze_article,
    build_handoff_zip,
    make_ai_revision_brief,
    make_editorial_revision,
    sanitize_html,
)
from ui.theme import inject_theme
from ui.sidebar import render_sidebar
from ui.surfaces import render_hero_command_panel

st.set_page_config(page_title="12. SEO AI Workbench | HTD", page_icon="🧰", layout="wide")
inject_theme()
db_manager.init_db()
render_sidebar(current_page="workbench")

with st.container(border=True):
    render_hero_command_panel(page_title="SEO AI Workbench", section_name="CONTENT")
    st.title("🧰 Bàn làm việc SEO Search + AI (chạy trên máy)")
    st.caption("UPDATE / NEW · kiểm tra HTML có bằng chứng · tối ưu ảnh thật · so sánh trước/sau · xuất ZIP bàn giao. Không gửi WordPress hoặc gọi AI API.")
    st.info("Google không có điểm 'AI SEO' bảo đảm lên AI Overviews. Kết quả ở đây chỉ là kiểm tra biên tập và HTML ngoại tuyến; kiểm tra index/robots/GSC thực tế cần quy trình riêng.")

for key, value in {
    "wb_html": "", "wb_url": "", "wb_keyword": "", "wb_title": "", "wb_description": "",
    "wb_answer": "", "wb_evidence": "", "wb_reviewer": "", "wb_notes": "",
}.items():
    if key not in st.session_state:
        st.session_state[key] = value

with st.expander("1. Nạp bài gốc từ SQLite hoặc file HTML (không lấy dữ liệu mạng)", expanded=True):
    c1, c2 = st.columns(2)
    with c1:
        drafts = db_manager.fetch_all(
            "SELECT id, stt, seo_title, html_content, meta_description, target_existing_url, primary_keyword "
            "FROM article_drafts ORDER BY id DESC LIMIT 200"
        )
        choices = {f"#{d['id']} · STT {d['stt']} · {(d.get('seo_title') or 'Chưa có title')[:68]}": d for d in drafts}
        if choices:
            selection = st.selectbox("Bản thảo đã lưu", list(choices.keys()))
            if st.button("📥 Nạp bản thảo vào Workbench", use_container_width=True):
                selected = choices[selection]
                st.session_state.update({
                    "wb_html": selected.get("html_content") or "",
                    "wb_url": selected.get("target_existing_url") or "",
                    "wb_keyword": selected.get("primary_keyword") or "",
                    "wb_title": selected.get("seo_title") or "",
                    "wb_description": selected.get("meta_description") or "",
                })
                st.rerun()
        else:
            st.caption("Chưa có bản thảo trong database.")
    with c2:
        source_file = st.file_uploader("Hoặc chọn file HTML/TXT gốc", type=["html", "htm", "txt"], key="wb_source_upload")
        if st.button("📄 Nạp file HTML", disabled=source_file is None, use_container_width=True):
            content = source_file.getvalue()
            if len(content) > 4_000_000:
                st.error("HTML vượt quá giới hạn 4MB")
            else:
                try:
                    st.session_state["wb_html"] = content.decode("utf-8-sig")
                    st.rerun()
                except UnicodeDecodeError:
                    st.error("Hãy lưu file dưới dạng UTF-8 rồi tải lại")

left, right = st.columns([5, 5])
with left:
    with st.container(border=True):
        st.subheader("2. Thông tin & HTML gốc")
        mode = st.radio("Loại công việc", ["UPDATE", "NEW"], horizontal=True, key="wb_mode")
        st.text_input("URL đích (giữ nguyên khi UPDATE)", key="wb_url", placeholder="https://htd.net.vn/...")
        st.text_input("Từ khóa/chủ đề chính", key="wb_keyword")
        st.text_input("SEO Title (đề xuất, không tự thay title theme)", key="wb_title")
        st.text_area("Meta Description (đề xuất)", key="wb_description", height=85)
        st.text_area("Nội dung HTML hiện có (có thể chỉnh sửa thủ công)", key="wb_html", height=260)

with right:
    with st.container(border=True):
        st.subheader("3. Bổ sung giá trị thật")
        st.text_area(
            "Câu trả lời chuyên môn đã xác minh (KHÔNG yêu cầu AI bịa)",
            key="wb_answer", height=120,
            placeholder="Viết câu trả lời ngắn, nêu rõ trường hợp áp dụng và ngoại lệ...",
        )
        st.text_area(
            "Bằng chứng/giới hạn: mã model, tài liệu, ảnh thực tế, người kiểm tra",
            key="wb_evidence", height=120,
            placeholder="Ví dụ: kiểm tra model X tại xưởng, ngày..., thông số lấy từ tài liệu...",
        )
        st.text_input("Người phụ trách kiểm duyệt", key="wb_reviewer")
        st.text_area("Ghi chú giao cho nhân viên kỹ thuật", key="wb_notes", height=65)

with st.container(border=True):
    st.subheader("4. Ảnh thật: nén WebP và đóng gói offline")
    img1, img2 = st.columns([2, 3])
    with img1:
        image_files = st.file_uploader(
            "Chọn nhiều ảnh thật JPEG / PNG / WebP từ máy", type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True, key="wb_image_upload",
        )
    media_files = {}
    media_items = []
    media_errors = []
    with img2:
        st.caption("Mỗi ảnh phải được nhân viên xác minh đúng model và có quyền sử dụng. Ảnh được nén WebP, KHÔNG tự tạo ảnh sản phẩm giả.")
        for i, f in enumerate(image_files or []):
            st.markdown(f"**Ảnh {i+1}: {f.name}**")
            content_id = hashlib.sha256(f.getvalue()).hexdigest()[:14]
            alt = st.text_input("ALT mô tả đúng ảnh", key=f"wb_alt_{content_id}")
            caption = st.text_input("Chú thích", key=f"wb_caption_{content_id}")
            try:
                item, binary = prepare_webp(f.getvalue(), name=f.name, alt=alt, caption=caption)
                # Duplicate file names are disambiguated with their content hash.
                if item["path"] in media_files:
                    suffix = hashlib.sha256(f.getvalue()).hexdigest()[:8]
                    item["path"] = item["path"].replace(".webp", f"-{suffix}.webp")
                if item["path"] in media_files:
                    raise ValueError("Tệp ảnh bị trùng; hãy đổi tên một trong các ảnh")
                media_files[item["path"]] = binary
                media_items.append(item)
                st.caption(f"{int(item['bytes_before'])//1024} KB → {int(item['bytes_after'])//1024} KB · {item['path']}")
            except ValueError as exc:
                media_errors.append(f"{f.name}: {exc}")
    for error in media_errors:
        st.warning(error)

html_original = st.session_state.get("wb_html", "")
if not html_original.strip():
    st.warning("Hãy nạp file hoặc chọn bản thảo để bắt đầu phân tích.")
    st.stop()

kw = st.session_state["wb_keyword"]
url = st.session_state["wb_url"]
title = st.session_state["wb_title"]
description = st.session_state["wb_description"]
answer = st.session_state["wb_answer"]
evidence = st.session_state["wb_evidence"]

try:
    before = analyze_article(
        html_original, primary_keyword=kw, target_url=url, seo_title=title,
        meta_description=description, mode=mode,
    )
    html_revised = make_editorial_revision(
        html_original, expert_answer=answer, evidence_note=evidence,
        reviewer=st.session_state["wb_reviewer"], images=media_items,
    )
    after = analyze_article(
        html_revised, primary_keyword=kw, target_url=url, seo_title=title,
        meta_description=description, mode=mode, expert_answer=answer, evidence_note=evidence,
    )
except (ValueError, TypeError) as exc:
    st.error(f"Dữ liệu cần điều chỉnh: {exc}")
    st.stop()

# Extra check: compare product-model assertions against all locally imported
# MASTER PRODUCT facts. This does not establish that all prose is verified.
try:
    fact_status, fact_message, fact_evidence = ContentQAService(db_manager).verify_product_facts_against_master_db(
        BeautifulSoup(html_revised, "html.parser")
    )
    if fact_status != "PASS":
        is_block = fact_status == "BLOCK"
        after["findings"].append({
            "code": "MASTER_PRODUCT_CONSISTENCY",
            "status": "BLOCK" if is_block else "REVIEW",
            "evidence": fact_evidence[:350],
            "action": fact_message[:400],
        })
        after["blocking" if is_block else "reviewing"] += 1
        if is_block:
            after["status"] = "BLOCK"
    else:
        after["findings"].append({
            "code": "MASTER_PRODUCT_CONSISTENCY",
            "status": "PASS",
            "evidence": fact_evidence[:350],
            "action": "Tiếp tục đối chiếu thủ công các khẳng định ngoài phạm vi quy tắc dữ liệu",
        })
except Exception as exc:
    # Fail closed: cannot label a draft ready when product verification failed.
    after["findings"].append({
        "code": "MASTER_PRODUCT_CHECK_ERROR", "status": "BLOCK",
        "evidence": type(exc).__name__, "action": "Kiểm tra database MASTER PRODUCT và chạy lại",
    })
    after["blocking"] += 1
    after["status"] = "BLOCK"

with st.container(border=True):
    st.subheader("5. Kiểm tra SEO Search + AI — có bằng chứng và việc cần sửa")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Từ (bản mới)", after["word_count"])
    c2.metric("Vấn đề chặn", after["blocking"])
    c3.metric("Cần người duyệt", after["reviewing"])
    c4.metric("Ảnh", after["images"])
    st.caption("Điểm/nhãn ở đây KHÔNG phản ánh xác suất lên Google AI; báo cáo không kiểm thử trang đang index.")
    df = pd.DataFrame(after["findings"])
    if not df.empty:
        st.dataframe(df.rename(columns={"code":"Hạng mục", "status":"Trạng thái", "evidence":"Bằng chứng", "action":"Việc cần sửa"}), use_container_width=True, hide_index=True)
    if after["status"] == "BLOCK":
        st.error("Còn lỗi chặn: chưa nên bàn giao xuất bản. Có thể xuất gói nháp để đội SEO sửa tiếp.")
    else:
        st.warning("Chưa đủ bằng chứng để tự xác nhận 'đạt Google AI'. Cần QA thực tế và xác minh trang đã render/index sau khi cập nhật.")

with st.expander("6. Xem trước nội dung đã sửa và xuất gói bàn giao", expanded=True):
    st.caption("Bản trước/sau giữ lại nội dung đã có; chỉ chèn câu trả lời, bằng chứng và ảnh do bạn cung cấp. Các thẻ script và mã nhúng hoạt động sẽ bị loại khỏi bản xuất an toàn.")
    prev, new = st.tabs(["HTML gốc", "Bản chỉnh sửa an toàn"])
    with prev:
        st.code(html_original[:30000], language="html")
    with new:
        st.components.v1.html(sanitize_html(html_revised), height=410, scrolling=True)
        st.code(html_revised[:30000], language="html")
    if mode == "UPDATE" and not url:
        st.warning("UPDATE chưa có URL đích. Hãy nhập URL thật để đội SEO biết chính xác bài cần sửa.")
    if not st.session_state["wb_reviewer"].strip():
        st.warning("Chưa nhập người phụ trách duyệt nội dung.")
    if media_errors:
        st.error("Còn tệp ảnh chưa hoàn thiện ALT/định dạng. Bản ZIP chỉ chứa ảnh đã xử lý hợp lệ.")
    bundle = build_handoff_zip(
        html_original, html_revised, after, media_files=media_files,
        notes=st.session_state["wb_notes"],
    )
    st.download_button(
        "🧠 Tải prompt AI biên tập bài cũ (không gửi mạng)",
        make_ai_revision_brief(html_original, after, expert_evidence=evidence).encode("utf-8"),
        file_name="HTD_AI_REVISION_BRIEF.md", mime="text/markdown",
        use_container_width=True,
    )
    st.download_button(
        "📦 Tải ZIP bàn giao: original + optimized + diff + QA + ảnh",
        bundle, file_name="HTD_SEO_EDITORIAL_HANDOFF.zip", mime="application/zip",
        use_container_width=True,
    )

with st.container(border=True):
    st.subheader("7. Theo dõi công việc — lưu bản ghi QA vào SQLite")
    job_status = st.selectbox("Trạng thái công việc", ["Backlog", "Doing", "Review", "Done"], index=2)
    st.caption("Chỉ lưu metadata, fingerprint và checklist; không lưu nội dung HTML/ảnh vào bảng công việc. File ZIP do nhân viên tự giữ.")
    approval1 = st.checkbox("Kỹ thuật đã xác minh nội dung, model, thông số và các khẳng định", key="wb_approval_facts")
    approval2 = st.checkbox("Đã kiểm tra ảnh thực tế, bản quyền, ALT và mọi liên kết", key="wb_approval_images")
    approval3 = st.checkbox("Đã xem bản diff/preview, rà soát kỹ thuật SEO và chấp nhận nội dung", key="wb_approval_seo")
    if st.button("💾 Lưu dấu vết phiên kiểm tra vào database", use_container_width=True):
        if job_status == "Done" and (after["blocking"] or media_errors or not st.session_state["wb_reviewer"].strip() or not all([approval1, approval2, approval3])):
            st.error("Không được Done khi còn BLOCK/ảnh lỗi hoặc chưa đủ người duyệt và 3 xác nhận nghiệm thu.")
        elif mode == "UPDATE" and not url:
            st.error("Cần URL của bài đang cập nhật.")
        else:
            db_manager.execute(
                "INSERT INTO seo_review_jobs (target_url,primary_keyword,mode,status,review_summary_json,original_sha256,revised_sha256,reviewer,notes) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    url, kw, mode, job_status, json.dumps(after, ensure_ascii=False),
                    hashlib.sha256(html_original.encode()).hexdigest(),
                    hashlib.sha256(html_revised.encode()).hexdigest(),
                    st.session_state["wb_reviewer"],
                    json.dumps({"editor_notes": st.session_state["wb_notes"], "approvals": {
                        "facts": approval1, "images": approval2, "seo_review": approval3,
                    }}, ensure_ascii=False),
                ),
            )
            st.success("Đã lưu phiên kiểm tra; không thay đổi bài đang xuất bản.")
    saved = db_manager.fetch_all(
        "SELECT id, target_url, primary_keyword, mode, status, reviewer, created_at "
        "FROM seo_review_jobs ORDER BY id DESC LIMIT 25"
    )
    if saved:
        st.dataframe(pd.DataFrame(saved), use_container_width=True, hide_index=True)

with st.expander("8. GSC CSV: so sánh hai kỳ để chọn đúng bài cần sửa"):
    st.caption("Chọn GSC → Search Results → Pages và xuất CSV hai kỳ **bằng nhau, không chồng lấn, cùng bộ lọc**. Không gửi dữ liệu ra ngoài.")
    p_file = st.file_uploader("GSC kỳ trước (CSV)", type="csv", key="wb_previous_gsc")
    n_file = st.file_uploader("GSC kỳ sau (CSV)", type="csv", key="wb_current_gsc")
    agreed = st.checkbox("Tôi đã chọn 2 kỳ có cùng số ngày và bộ lọc, không chồng lấn", key="wb_gsc_verified")
    if p_file and n_file and url and agreed:
        try:
            comparison = compare_gsc_periods(p_file.getvalue(), n_file.getvalue(), target_url=url)
            st.json(comparison)
            st.download_button(
                "📊 Tải báo cáo GSC JSON theo URL", json.dumps(comparison, ensure_ascii=False, indent=2).encode("utf-8"),
                file_name="HTD_GSC_COMPARE_URL.json", mime="application/json",
            )
        except (ValueError, UnicodeDecodeError) as exc:
            st.error(str(exc))
    else:
        st.caption("Chưa có đủ hai file CSV/URL và xác nhận kỳ dữ liệu để so sánh.")

st.caption("Google Search Central: " + " · ".join(GOOGLE_GUIDANCE))
