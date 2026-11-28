"""Category snapshots and field approvals. Viewing this page never starts work."""
import json
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

import streamlit as st

from connectors.woocommerce_categories import TARGETS
from core.db import db_manager
from core.config import settings
from services.category_seo import CategoryGrowth
from ui.sidebar import render_sidebar
from ui.theme import inject_theme
from ui.keyword_growth import render_keyword_growth
from ui.ai_search import render_ai_search
from ui.distribution import render_distribution
from ui.growth_measurement import render_growth_measurement

st.set_page_config(page_title='SEO Growth Center | HTD',page_icon='🌱',layout='wide')
inject_theme()
db_manager.init_db()
render_sidebar(current_page='category-growth')
st.title('SEO Growth Center')
st.caption('Danh mục WooCommerce · snapshot → đề xuất → QA → duyệt từng trường. Chưa bật ghi LIVE.')
engine=CategoryGrowth(db_manager)
url=render_keyword_growth(db_manager)
render_ai_search(db_manager,url)
render_distribution(db_manager,url)
render_growth_measurement(db_manager,url)
st.subheader('Category SEO — snapshot & duyệt từng trường')
if url not in TARGETS:
    st.info('Phạm vi này có keyword/cluster/roadmap. Taxonomy adapter P2 giữ nguyên hai danh mục ban đầu; chưa mở rộng quyền đọc/ghi danh mục.')
    st.stop()
if st.button('Đọc taxonomy & tạo snapshot'):
    result=engine.discover(url)
    if result['status']!='VERIFIED':st.warning('Chưa xác minh mapping: '+result.get('reason','UNKNOWN'))
s=engine.latest(url)
if not s:
    st.info('Chưa có snapshot. Chỉ bấm đọc khi muốn kiểm tra API; mở trang không tự gọi WordPress.')
    st.stop()
tabs=st.tabs(['Category Overview','Audit Findings','SEO Opportunities','Proposal Editor',
              'Before/After Preview','QA Status','Approval Queue','Deployment History'])
with tabs[0]:
    st.json({k:s.get(k) for k in ('url','term_id','slug','parent','status','data_mode','live_status','snapshot_hash','captured_at')})
    st.caption('Term ID lấy từ REST discovery, không suy đoán. MOCK không phải kết nối LIVE đạt.')
    if s['status']!='VERIFIED':st.warning(s.get('reason','NOT_VERIFIED'))
    else:
        st.json(s['profile'])
        if st.button('Tạo đề xuất tại máy'):
            try:st.session_state['category_pending_id']=engine.create(s['id'])['id'];st.rerun()
            except (ValueError,PermissionError) as exc:st.error(str(exc))
with tabs[1]:
    if st.button('Phân tích snapshot và dữ liệu đã lưu'):
        st.session_state['category_audit_'+str(s['id'])]=engine.audit(s['id'])
    audit=st.session_state.get('category_audit_'+str(s['id']))
    if audit:st.json(audit)
    else:st.info('Chưa chạy audit snapshot này. GSC/SERP chỉ đọc cache; không tự tạo số liệu.')
with tabs[2]:
    if audit:
        for item in audit.get('opportunities',[]):st.write('• '+item)
    st.caption('Cơ hội là đề xuất. Thứ hạng, citation AI và Core Web Vitals thiếu bằng chứng sẽ giữ UNKNOWN.')
rows=db_manager.fetch_all('SELECT p.id,p.state FROM category_proposals p JOIN category_snapshots s ON s.id=p.snapshot_id WHERE s.url=? ORDER BY p.created_at DESC,p.rowid DESC',(url,))
if not rows:st.stop()
ids=[r['id'] for r in rows];pending=st.session_state.pop('category_pending_id',None)
if pending in ids:st.session_state['category_proposal_id']=pending
if st.session_state.get('category_proposal_id') not in ids:st.session_state['category_proposal_id']=ids[0]
id=st.selectbox('Đề xuất đã lưu',ids,key='category_proposal_id',format_func=lambda x:x[:12]+' · '+next(r['state'] for r in rows if r['id']==x))
p=engine.proposal(id)
with tabs[3]:
    st.write('Trạng thái: '+p['state']+' · Phạm vi: '+p['scope'])
    values={c['field']:st.text_area(c['field'],c['proposed'],height=150,key='category_'+id+c['field']) for c in p['changes']}
    st.json(p['recommendations'])
    if st.button('Lưu bản chỉnh sửa mới (hủy duyệt bản cũ)'):
        try:st.session_state['category_pending_id']=engine.edit(id,values)['id'];st.rerun()
        except (ValueError,PermissionError) as exc:st.error(str(exc))
with tabs[4]:
    for c in p['changes']:
        st.subheader(c['field']+(' · chỉ khuyến nghị' if not c['writable'] else ''))
        before,after=st.columns(2)
        before.code(c['original'] or '(chưa được API cung cấp)',language='html')
        after.code(c['proposed'],language='html')
        st.caption(c['reason']+' '+c['expected_seo_impact'])
        st.json({k:c[k] for k in ('supporting_evidence','risk','content_hash','approval_status')})
with tabs[5]:
    fields=st.multiselect('Các trường trong lần QA/duyệt này',[c['field'] for c in p['changes'] if c['writable']],key='category_fields_'+id)
    st.caption('Thay đổi tập trường cần QA và phúc khảo lại đúng tổ hợp. QA15 trước deployment là NOT_APPLICABLE.')
    if st.button('Chạy QA 01–15 & reviewer theo cấu hình'):
        try:engine.run_qa(id,fields);st.rerun()
        except (ValueError,PermissionError) as exc:st.error(str(exc))
    st.json(p['qa'])
with tabs[6]:
    actor=st.text_input('Người duyệt',key='category_actor')
    confirmed=st.checkbox('Tôi đã xem diff và chỉ duyệt các trường được chọn, đúng danh mục/phạm vi này')
    if st.button('Duyệt trường đã chọn (hết hạn sau 1 giờ)'):
        try:engine.approve(id,fields,actor=actor,user_confirmed=confirmed,scope=p['scope']);st.rerun()
        except (ValueError,PermissionError) as exc:st.error(str(exc))
    if st.button('Từ chối đề xuất'):
        try:engine.reject(id,actor=actor);st.rerun()
        except (ValueError,PermissionError) as exc:st.error(str(exc))
    st.dataframe(db_manager.fetch_all('SELECT actor,term_id,field,scope,expires_at,status FROM category_approvals WHERE proposal_id=?',(id,)),hide_index=True)
    if st.button('Chuẩn bị gói cập nhật danh mục' if settings.manual_review_only else 'Chuẩn bị payload đã duyệt — không gửi LIVE'):
        try:
            plan=engine.deployment_plan(id,fields)
            if settings.manual_review_only:
                bundle = BytesIO()
                with ZipFile(bundle, 'w', ZIP_DEFLATED) as archive:
                    for field, content in plan['fields'].items():
                        archive.writestr(field + ('.html' if field == 'description' else '.txt'), content)
                    archive.writestr('metadata.json', json.dumps({'target_url': url, 'target_kind': 'PRODUCT_CATEGORY', 'approved_fields': fields, 'cms_write_authorized': False, 'post_deployment_verified': False}, ensure_ascii=False, indent=2))
                    archive.writestr('HUONG_DAN.md', 'Sao lưu danh mục trước khi sửa. Vào WordPress → Sản phẩm → Danh mục, mở đúng URL ' + url + '. Chỉ áp dụng các trường đã duyệt trong gói; không tạo bài blog hoặc đổi slug. Kiểm tra preview/mobile, ảnh, canonical và nội dung render trước khi tự xuất bản. Chưa xác minh trang sau xuất bản.')
                st.download_button('Tải gói danh mục để tự cập nhật', bundle.getvalue(), file_name='htd-category-approved.zip', mime='application/zip')
            else:
                st.json(plan)
                st.download_button('Tải payload để kiểm tra',json.dumps(plan,ensure_ascii=False,indent=2),file_name='category-approved-plan.json',mime='application/json')
        except (ValueError,PermissionError) as exc:st.error(str(exc))
    if engine.adapter.mode=='MOCK' and st.button('Thực hiện deployment MOCK'):
        try:st.json(engine.deploy(id,fields))
        except (ValueError,PermissionError) as exc:st.error(str(exc))
with tabs[7]:
    st.json(json.loads(p['history_json']))
    receipts=db_manager.fetch_all('SELECT id,status,scope,data_mode,created_at,error FROM category_deployments WHERE proposal_id=?',(id,))
    st.dataframe(receipts,hide_index=True)
    for receipt in receipts:
        if receipt['status']=='NEEDS_RECONCILIATION' and st.button('Đọc lại để đối soát '+receipt['id'][:10],key='reconcile_'+receipt['id']):
            try:st.json(engine.reconcile(receipt['id']))
            except Exception:st.warning('Chưa đối soát được. Không gửi lại; kiểm tra kết nối và đọc lại sau.')
        if receipt['status']=='VERIFIED' and st.button('Tạo đề xuất rollback, cần QA/duyệt riêng',key='rollback_'+receipt['id']):
            try:st.session_state['category_pending_id']=engine.rollback(receipt['id'])['id'];st.rerun()
            except (ValueError,PermissionError) as exc:st.error(str(exc))
