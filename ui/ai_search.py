"""AI Search tabs in Growth Center; only cache/local proposal actions."""
import streamlit as st

from services.ai_search import AISearchGrowth
from services.keyword_intelligence import SCOPES


def render_ai_search(db,scope):
    engine=AISearchGrowth(db)
    st.subheader('AI Search — evidence & đề xuất')
    label=st.selectbox('Nguồn AI Search',['LIVE','MOCK','IMPORTED','DEMO'],key='ai_search_label')
    tabs=st.tabs(['AI Search Overview','AI Overview Observations','Citation Gap','AI Content Opportunities',
                  'AI-Ready Proposals','Evidence & Freshness','Approval Status'])
    with tabs[0]:
        st.caption('LIVE là nhãn nguồn đã lưu; phân tích ở đây chỉ đọc cache. Không gọi SerpApi/Google hoặc tự đo AI Mode.')
        if st.button('Phân tích AI Overview từ cache',key='ai_search_analyze'):
            st.session_state['ai_search_report_'+scope+label]=engine.analyze(scope,label)
        report=st.session_state.get('ai_search_report_'+scope+label)
        observations=engine.observations(scope,label)
        st.write('AI Mode: NOT_SUPPORTED')
        st.write('Observations đã lưu: '+str(len(observations)))
        st.info('Missing AI Overview/citation data giữ UNKNOWN. Organic SERP không chứng minh AI citation; schema và QA không bảo đảm Google trích dẫn.')
    with tabs[1]:
        st.dataframe([{k:o[k] for k in ('query','locale','device','observed_at','data_label','provenance','overview_state','htd_cited','freshness','citation_urls')} for o in observations],hide_index=True,use_container_width=True)
    with tabs[2]:
        if report:st.json(report['citation_gaps'])
        else:st.caption('Chưa phân tích cache trong phiên này. Không suy luận nội dung đối thủ từ URL hoặc thứ hạng.')
    with tabs[3]:
        if report:st.json(report['opportunities'])
        st.caption('Điểm ưu tiên công việc có nguồn và UNKNOWN khi thiếu dữ liệu; không phải AI visibility score.')
    with tabs[4]:
        queries=sorted({o['query'] for o in observations}) or SCOPES[scope]['roots']
        query=st.selectbox('Query cho proposal',queries,key='ai_search_query_'+scope+label)
        if st.button('Tạo proposal tại máy bằng facts VERIFIED',key='ai_search_create'):
            try:st.session_state['ai_search_pending']=engine.create_proposal(scope,query,label)['id'];st.rerun()
            except (ValueError,PermissionError) as exc:st.error(str(exc))
        rows=db.fetch_all('SELECT id,state FROM ai_search_proposals WHERE scope=? AND data_label=? ORDER BY rowid DESC',(scope,label))
        p=None
        if rows:
            ids=[r['id'] for r in rows];key='ai_search_proposal_'+scope+label;pending=st.session_state.pop('ai_search_pending',None)
            if pending in ids:st.session_state[key]=pending
            if st.session_state.get(key) not in ids:st.session_state[key]=ids[0]
            id=st.selectbox('AI proposal đã lưu',ids,key=key,format_func=lambda v:v[:12]+' · '+next(r['state'] for r in rows if r['id']==v))
            p=engine.proposal(id)
            content=st.text_area('Bản nháp HTML tại máy',p['html_content'],height=220,key='ai_search_content_'+id)
            if st.button('Lưu bản chỉnh sửa, cần QA/duyệt lại'):
                try:st.session_state['ai_search_pending']=engine.edit(id,content)['id'];st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
            st.code(p['html_content'],language='html')
            st.json(p['brief']['missing_evidence'])
            if st.button('QA 01–15 & phúc khảo Groq Free'):
                try:engine.run_qa(id);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
            st.json(p['qa'])
    with tabs[5]:
        st.json(observations)
        if report:st.json({'category_context':{k:v for k,v in report['category_context'].items() if k not in ('html','body')},'structured_data':report['schema']})
        st.caption('JSON hợp lệ, điều kiện rich results và xuất hiện thực tế là ba trạng thái riêng. Không thêm JSON-LD hoặc schema trùng plugin.')
    with tabs[6]:
        if p:
            st.write(p['state']);st.caption('Hash: '+p['proposal_hash'])
            actor=st.text_input('Người duyệt AI proposal',key='ai_search_actor')
            consent=st.checkbox('Tôi đã xem nội dung/evidence/hash và chỉ duyệt proposal local; chưa cho phép ghi CMS')
            if st.button('Duyệt proposal local'):
                try:engine.approve(p['id'],actor=actor,proposal_hash=p['proposal_hash'],user_confirmed=consent);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
            st.caption('Hết hạn duyệt: '+str(p['approval_expires_at'] or 'chưa duyệt'))
            if st.button('Chuẩn bị proposal Category — cần QA/duyệt từng trường riêng'):
                try:st.json({'category_proposal_id':engine.category_handoff(p['id'])['id'],'cms_write_authorized':False})
                except (ValueError,PermissionError) as exc:st.error(str(exc))
        st.caption('Không có nút gửi WordPress. Ba scope chưa có taxonomy mapping vẫn chỉ là local proposal; không suy đoán Term ID.')
