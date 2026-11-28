"""Category proposal, QA and manual export in the Agent journey."""
import json
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

import streamlit as st

from core.config import settings
from connectors.woocommerce_categories import TARGETS
from services.category_seo import CategoryGrowth


def render_category_editor(db, scope, request_id):
    if scope not in TARGETS or not settings.manual_review_only:
        st.info('Nhóm này chưa có luồng biên tập danh mục trong Agent.')
        return
    engine = CategoryGrowth(db)
    rows = db.fetch_all('SELECT p.id FROM category_proposals p JOIN category_snapshots s ON s.id=p.snapshot_id WHERE s.url=? ORDER BY p.rowid DESC LIMIT 1', (scope,))
    if not rows:
        if st.button('Chuẩn bị bản đề xuất để tôi duyệt', type='primary', key='guided_category_prepare_' + request_id):
            with st.spinner('Đang xác minh danh mục và đối chiếu thông số...'):
                snapshot = engine.discover(scope)
                if snapshot['status'] != 'VERIFIED':
                    st.error('Chưa xác minh được danh mục WordPress: ' + snapshot.get('reason', 'Chưa rõ nguyên nhân'))
                    return
                if not engine.facts(snapshot)['facts']:
                    st.warning('Thông số đã nhập chưa đối chiếu được với các sản phẩm trên danh mục này. Cần kiểm tra mã và URL sản phẩm.')
                    return
                engine.create(snapshot['id'])
            st.rerun()
        return
    proposal = engine.proposal(rows[0]['id'])
    identity = proposal['id']
    st.write('**Bản đề xuất để biên tập** — trạng thái: ' + proposal['state'])
    st.caption('Bản đề xuất dùng snapshot và thông số đã xác minh. Bạn cần đọc và chỉnh lại trước khi kiểm tra chất lượng.')
    with st.form('guided_category_edit_' + identity):
        values = {c['field']: st.text_area({'description': 'Nội dung danh mục', 'seo_title': 'Tiêu đề SEO',
                                          'meta_description': 'Mô tả SEO', 'canonical': 'URL chuẩn'}.get(c['field'], c['field']),
                                         value=c['proposed'], height=160) for c in proposal['changes']}
        if st.form_submit_button('Lưu bản chỉnh sửa'):
            try:
                engine.edit(identity, values)
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    writable = [c['field'] for c in proposal['changes'] if c['writable']]
    fields = st.multiselect('Các phần trong lần kiểm tra và duyệt này', writable, default=writable, key='guided_fields_' + identity)
    if not writable:
        st.warning('API chưa xác minh được các trường danh mục. Chưa thể kiểm tra và xuất gói đã duyệt.')
        return
    if st.button('Kiểm tra / tiếp tục kiểm tra chất lượng', key='guided_category_qa_' + identity):
        try:
            with st.spinner('Đang kiểm tra chất lượng và phúc khảo nội dung...'):
                engine.run_qa(identity, fields)
            st.rerun()
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
    with st.expander('Xem kết quả kiểm tra chất lượng'):
        st.json(proposal['qa'])
    actor = st.text_input('Tên người duyệt', key='guided_category_actor_' + identity)
    confirmed = st.checkbox('Tôi đã đọc bản sửa và xác nhận các phần đã chọn', key='guided_category_consent_' + identity)
    if st.button('Duyệt và chuẩn bị gói tải xuống', disabled=not confirmed, key='guided_category_approve_' + identity):
        try:
            engine.approve(identity, fields, actor=actor, user_confirmed=confirmed, scope=proposal['scope'])
            payload = engine.deployment_plan(identity, fields)
            bundle = BytesIO()
            with ZipFile(bundle, 'w', ZIP_DEFLATED) as archive:
                for field, content in payload['fields'].items():
                    archive.writestr(field + ('.html' if field == 'description' else '.txt'), content)
                archive.writestr('metadata.json', json.dumps({'target_url': scope, 'target_kind': 'PRODUCT_CATEGORY',
                    'approved_fields': fields, 'cms_write_authorized': False}, ensure_ascii=False, indent=2))
                archive.writestr('HUONG_DAN.txt', 'Sao lưu danh mục hiện tại. Vào WordPress → Sản phẩm → Danh mục, mở đúng URL ' + scope + '. Áp dụng các trường đã duyệt, kiểm tra preview và mobile rồi tự xuất bản. Giữ nguyên URL.')
            st.session_state['guided_category_zip_' + identity] = bundle.getvalue()
            st.session_state['guided_category_zip_binding_' + identity] = (proposal['proposal_hash'], tuple(sorted(fields)))
            st.success('Đã chuẩn bị gói bản sửa để bạn tự cập nhật WordPress.')
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
    binding = (proposal['proposal_hash'], tuple(sorted(fields)))
    if (st.session_state.get('guided_category_zip_' + identity)
            and st.session_state.get('guided_category_zip_binding_' + identity) == binding):
        st.download_button('Tải gói bản sửa đã duyệt', st.session_state['guided_category_zip_' + identity], file_name='htd-category-approved.zip', mime='application/zip')
