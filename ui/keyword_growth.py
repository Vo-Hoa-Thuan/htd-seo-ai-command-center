"""Five read-only intelligence tabs within the existing Growth Center."""
import json
from datetime import date

import streamlit as st

from services.keyword_intelligence import KeywordIntelligence,SCOPES


def render_keyword_growth(db):
    scope=st.selectbox('Phạm vi danh mục',list(SCOPES),format_func=lambda u:SCOPES[u]['name'])
    label=st.selectbox('Nhãn nguồn dữ liệu',['LIVE','IMPORTED','MOCK','DEMO'])
    engine=KeywordIntelligence(db)
    tabs=st.tabs(['Keyword Opportunities','Content Clusters','Cannibalization','Internal Link Suggestions','Editorial Roadmap'])
    with tabs[0]:
        st.caption('Dùng đồng bộ GSC/GA4 hiện có. Phân tích dưới đây chỉ đọc cache; không gọi AI/SERP/Google hoặc thay đổi website.')
        suggestions=st.text_area('Keyword gợi ý từ AI để kiểm chứng (mỗi dòng một keyword, tối đa 30)',key='growth_ai_suggestions')
        if st.button('Phân tích dữ liệu đã lưu',key='keyword_analyze'):
            try:engine.build(scope,label,[s.strip() for s in suggestions.splitlines() if s.strip()])
            except (ValueError,PermissionError) as exc:st.error(str(exc))
        report=engine.latest(scope,label)
        if report:
            st.caption('Snapshot: '+report['created_at']+' · '+report['data_label']+' · '+report['rules_version'])
            st.json(report['sources'])
            if report['sources']['gsc']['status']!='CURRENT':st.warning('GSC thiếu/cũ/chưa đủ coverage. Không coi số liệu này là nhu cầu hiện tại; roadmap chỉ ở trạng thái nháp.')
            rows=[]
            for item in report['opportunities']:
                metrics=item['metrics'] or {}
                rows.append({'keyword':item['keyword'],'intent':item['intent'],'nguồn':', '.join(item['sources']),
                    'brand':item['brand_class'],'impressions':metrics.get('impressions'),'clicks':metrics.get('clicks'),
                    'CTR':metrics.get('ctr'),'GSC average position':metrics.get('position'),
                    'dữ liệu mới':item['metrics_fresh'],'điểm ưu tiên':item['priority']['score'],
                    'coverage %':item['priority']['evidence_coverage_percent'],'action':item['action'],'target':item['proposed_target_url']})
            st.dataframe(rows,hide_index=True,use_container_width=True)
            keys=[i['keyword_key'] for i in report['opportunities']]
            if keys:
                chosen=st.selectbox('Bằng chứng và giải thích điểm',keys)
                st.json(next(i for i in report['opportunities'] if i['keyword_key']==chosen))
        else:st.info('Chưa có phân tích cho phạm vi/nhãn này. Không tự sinh số liệu khi mở trang.')
    with tabs[1]:
        if report:st.json({'pillar':report['pillar'],'topics':report['content_clusters']})
        st.caption('Topic biên tập/gợi ý không phải demand đã đo. Giữ riêng topic cần nghiên cứu; không tự tạo bài gần giống URL hiện có.')
    with tabs[2]:
        if report and report['cannibalization']:st.json(report['cannibalization'])
        else:st.info('Chưa có bằng chứng để kết luận cannibalization. Nhiều URL có impression chưa tự chứng minh xung đột.')
        st.caption('Không tự redirect, đổi canonical hoặc hợp nhất bài.')
    with tabs[3]:
        if report:st.dataframe(report['internal_links'],hide_index=True,use_container_width=True)
        st.caption('Đề xuất có source/target/anchor/context/risk và PENDING. HTTP 200 là cache có thời điểm; chưa chèn link lên website.')
    with tabs[4]:
        horizon=st.selectbox('Thời hạn kế hoạch (ngày)',[7,14,30,60,90])
        start=st.date_input('Ngày bắt đầu roadmap',value=date.today())
        if report and st.button('Tạo roadmap nháp',key='keyword_roadmap'):
            try:engine.roadmap(report['run_id'],horizon,start.isoformat())
            except ValueError as exc:st.error(str(exc))
        plans=db.fetch_all('SELECT r.id,r.horizon,r.status FROM keyword_editorial_roadmaps r JOIN keyword_intelligence_runs i ON i.id=r.run_id WHERE i.scope=? AND i.data_label=? ORDER BY r.rowid DESC',(scope,label))
        if plans:
            id=st.selectbox('Roadmap đã lưu',[p['id'] for p in plans],format_func=lambda v:v[:10]+' · '+next(str(p['horizon'])+' ngày · '+p['status'] for p in plans if p['id']==v))
            plan=engine.get_roadmap(id)
            st.caption('Hash: '+plan['plan_hash']+' · '+plan['status'])
            st.dataframe(plan['plan']['tasks'],hide_index=True,use_container_width=True)
            actor=st.text_input('Người xem và duyệt roadmap',key='growth_roadmap_actor')
            consent=st.checkbox('Tôi duyệt đúng roadmap/hash này để lập kế hoạch; chưa cấp quyền chạy hoặc ghi CMS')
            if st.button('Duyệt roadmap để lập kế hoạch'):
                try:engine.approve_roadmap(id,actor=actor,plan_hash=plan['plan_hash'],user_confirmed=consent);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
            st.download_button('Tải roadmap để xem',json.dumps(plan,ensure_ascii=False,indent=2),file_name='editorial-roadmap.json',mime='application/json')
        st.caption('CREATE/UPDATE phải qua QA01–14, reviewer độc lập và quyền CMS riêng. Không tự viết, đăng bài, chèn link hoặc hứa thời gian Top 3.')
    return scope
