"""A single operator journey; technical records stay optional."""
import json
import uuid
from pathlib import Path

import streamlit as st

from services.guided_seo import latest, request_audit
from services.keyword_intelligence import KeywordIntelligence, SCOPES


def _import_products(db, uploaded):
    if uploaded is None:
        raise ValueError('Hãy chọn file thông số sản phẩm trước.')
    payload = uploaded.getvalue()
    if not payload or len(payload) > 15 * 1024 * 1024:
        raise ValueError('File Excel cần có dữ liệu và nhỏ hơn 15 MB.')
    folder = Path(db.db_path).resolve().parent / 'uploads' / uuid.uuid4().hex
    folder.mkdir(parents=True)
    path = folder / 'MASTER_PRODUCT.xlsx'
    path.write_bytes(payload)
    from services.import_excel import ExcelImportService
    importer = ExcelImportService(db)
    parsed = importer._parse_product_workbook_cached(path)
    if not parsed['parsed_products'] or not parsed['parsed_facts']:
        raise ValueError('Chưa đọc được thông số. Hãy dùng file Excel MASTER PRODUCT đang quản lý tại HTD.')
    return importer.import_product_master_workbook(path)


def render_guided_seo(db, row, context, worker):
    scope = context['keyword_scope']
    st.subheader('Tối ưu SEO: ' + SCOPES[scope]['name'])
    st.caption('1. Lấy dữ liệu  →  2. Kiểm tra website  →  3. Chuẩn bị bản sửa  →  4. Bạn duyệt và xuất')
    st.write('**Trang chính:**', scope)
    job = latest(db, row['request_id'])
    if not job:
        st.success('Dữ liệu Google đã có. Agent sẽ tự đọc sitemap, kiểm tra trang chính và lập việc cần sửa.')
        if st.button('Tiếp tục kiểm tra website và lập việc cần sửa', type='primary', key='guided_start_' + row['request_id']):
            try:
                request_audit(db, row['request_id'])
                worker.start_worker(restore_only=True)
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
        st.caption('Các bước này chỉ đọc dữ liệu và website. Nội dung sẽ được duyệt riêng trước khi bạn tự đăng.')
        return
    result = job['result']
    if job['status'] in ('PENDING', 'QUEUED', 'RUNNING', 'PAUSED'):
        progress = result.get('live_progress', {})
        st.info(progress.get('message') or 'Agent đang chuẩn bị kiểm tra website...')
        st.progress(min(.99, progress.get('completed', 0) / 4), text='Tiến độ tự cập nhật; không cần bấm lại.')
        return
    if not result.get('roadmap_id'):
        st.error('Chưa hoàn thành việc kiểm tra. ' + (job.get('error') or result.get('reason') or 'Cần chạy lại bước này.'))
        if st.button('Thử kiểm tra lại', key='guided_retry_' + row['request_id']):
            request_audit(db, row['request_id'], retry=True)
            worker.start_worker(restore_only=True)
            st.rerun()
        return
    for stage in result['stages']:
        st.write(('✓ ' if stage['status'] == 'DONE' else '• ') + stage['message'])
    landing = result.get('landing', {})
    issues = landing.get('issues') or []
    if issues:
        st.write('**Điểm cần sửa trên trang chính:**')
        st.dataframe([{'Vấn đề': i.get('description') or i.get('issue_code'),
                       'Hướng sửa': i.get('recommended_fix')} for i in issues], hide_index=True, use_container_width=True)
    intelligence = KeywordIntelligence(db)
    roadmap = intelligence.get_roadmap(result['roadmap_id'])
    st.write('**Danh sách việc đã chuẩn bị:**')
    names = {'AUDIT': 'Kiểm tra', 'UPDATE': 'Chuẩn bị bản sửa', 'CREATE': 'Xem xét bài mới', 'LINK': 'Xem xét liên kết'}
    st.dataframe([{'Việc': names.get(t['action'], t['action']),
                   'Chủ đề': t.get('keyword') or t['keyword_cluster'], 'URL': t.get('target_url'),
                   'Ngày dự kiến': t.get('due_date')} for t in roadmap['plan']['tasks']], hide_index=True, use_container_width=True)
    st.caption('Đây là kế hoạch nháp. Chưa viết bài, chưa sửa website và chưa xác minh Top 3 hoặc trích dẫn Google AI.')
    facts = db.fetch_one("SELECT COUNT(*) AS n FROM product_facts WHERE verification_status='VERIFIED'")['n']
    blockers = [m for m in result['missing_inputs'] if m['code'] != 'PRODUCT_FACTS']
    for missing in blockers:
        st.warning(missing['message'])
    if not facts:
        st.warning('Cần bạn bổ sung một đầu vào: file thông số sản phẩm hiện tại để chuẩn bị nội dung chính xác.')
        uploaded = st.file_uploader('Thông số sản phẩm HTD — Excel MASTER PRODUCT', type=['xlsx'], key='guided_products_' + row['request_id'])
        if st.button('Nhập thông số sản phẩm', disabled=uploaded is None, key='guided_import_' + row['request_id']):
            try:
                _import_products(db, uploaded)
                st.rerun()
            except Exception as exc:
                st.error(str(exc) if isinstance(exc, ValueError) else 'Chưa đọc được file Excel: ' + type(exc).__name__)
    else:
        st.success('Đã có thông số sản phẩm. Có thể chuẩn bị bản đề xuất để biên tập và kiểm tra chất lượng.')
        from ui.guided_category import render_category_editor
        render_category_editor(db, scope, row['request_id'])
    with st.expander('Xem số liệu từ khóa và nhật ký kiểm tra'):
        report = intelligence.latest(scope, 'LIVE')
        if report:
            st.dataframe([{'Từ khóa': r['keyword'], 'Click': (r['metrics'] or {}).get('clicks'),
                           'Hiển thị': (r['metrics'] or {}).get('impressions'), 'Vị trí GSC TB': (r['metrics'] or {}).get('position')}
                          for r in report['opportunities']], hide_index=True)
        st.json(result)
        st.download_button('Tải kế hoạch để xem', json.dumps(roadmap, ensure_ascii=False, indent=2), file_name='htd-seo-plan.json')
        if st.button('Kiểm tra lại website', key='guided_refresh_' + row['request_id']):
            request_audit(db, row['request_id'], retry=True)
            worker.start_worker(restore_only=True)
            st.rerun()
