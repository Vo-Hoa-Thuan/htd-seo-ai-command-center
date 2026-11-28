"""Local measurement UI; no execution, API or background scheduling."""
import json
from datetime import date,timedelta,datetime,timezone
import streamlit as st
from services.growth_measurement import GrowthMeasurement,KINDS


def render_growth_measurement(db,scope):
    engine=GrowthMeasurement(db)
    st.subheader('Đo lường tăng trưởng & thử nghiệm SEO')
    tabs=st.tabs(['Growth Dashboard','Baseline Comparison','SEO Experiments','Traffic Trends','Conversion Overview',
                  'Growth Recommendations','Evidence & Confidence','Approval Queue'])
    with tabs[0]:
        st.caption('Chỉ đo cache/local. Trước/sau là quan sát, không phải A/B test hoặc bằng chứng nhân quả. Camera và Android được ưu tiên.')
        label=st.selectbox('Nguồn dữ liệu Growth',['LIVE','MOCK','IMPORTED','DEMO'],key='growth_label')
        landing=st.text_input('Landing cần đo',value=scope,key='growth_landing_'+scope)
        cluster=st.text_input('Cụm keyword (lọc GSC; GA4 chỉ theo landing)',key='growth_cluster')
        start=st.date_input('Bắt đầu baseline',value=date.today()-timedelta(days=28),key='growth_start')
        end=st.date_input('Kết thúc baseline',value=date.today()-timedelta(days=1),key='growth_end')
        st.caption('GSC: web / device ALL / country ALL; cache hiện chưa có phân đoạn khác. Không cộng clicks với sessions.')
        if st.button('Lưu baseline từ cache'):
            try:engine.baseline(scope,start.isoformat(),end.isoformat(),landing=landing,cluster=cluster,label=label);st.success('Đã lưu baseline; xem trạng thái nguồn trước khi so sánh.')
            except (ValueError,PermissionError) as exc:st.error(str(exc))
    rows=db.fetch_all('SELECT id,payload_json FROM growth_baselines WHERE scope=? ORDER BY rowid DESC',(scope,))
    rows=[r for r in rows if json.loads(r['payload_json'])['label']==label]
    ids=[r['id'] for r in rows];comparison=None;experiment=None
    with tabs[1]:
        if len(ids)>=2:
            before=st.selectbox('Baseline trước',ids,index=1,key='growth_before',format_func=lambda x:x[:12])
            after=st.selectbox('Baseline sau',ids,key='growth_after',format_func=lambda x:x[:12])
            confounders=st.text_area('Yếu tố gây nhiễu, mỗi dòng một yếu tố',key='growth_confounders')
            if st.button('So sánh và tạo đề xuất local'):
                try:engine.compare(before,after,[x for x in confounders.splitlines() if x.strip()])
                except ValueError as exc:st.error(str(exc))
        else:st.info('Cần hai kỳ cùng phạm vi, không chồng lấn, cùng số ngày.')
        reports=db.fetch_all('SELECT c.report_json FROM growth_comparisons c JOIN growth_baselines b ON b.id=c.after_id WHERE b.scope=? ORDER BY c.rowid DESC',(scope,))
        for r in reports:
            candidate=json.loads(r['report_json'])
            if candidate['after_id'] in ids:comparison=candidate;break
        if comparison:st.json(comparison['trends'])
    with tabs[2]:
        st.caption('Approval này chỉ cho phép đo; triển khai public cần QA/approval riêng. Receipt LIVE chưa tích hợp.')
        if ids:
            baseline=st.selectbox('Baseline thử nghiệm',ids,key='growth_experiment_baseline',format_func=lambda x:x[:12])
            kind=st.selectbox('Loại thử nghiệm',KINDS,key='growth_kind')
            hypothesis=st.text_area('Giả thuyết',key='growth_hypothesis');change=st.text_area('Thay đổi đề xuất',key='growth_change')
            a=st.date_input('Bắt đầu kỳ đo',value=date.today(),key='growth_exp_start');b=st.date_input('Kết thúc kỳ đo',value=date.today()+timedelta(days=27),key='growth_exp_end')
            if st.button('Tạo experiment DRAFT'):
                try:engine.create_experiment(baseline,kind,hypothesis,change,a.isoformat(),b.isoformat())
                except ValueError as exc:st.error(str(exc))
        experiments=db.fetch_all('SELECT e.id FROM growth_experiments e JOIN growth_baselines b ON b.id=e.baseline_id WHERE b.scope=? ORDER BY e.rowid DESC',(scope,))
        experiments=[r for r in experiments if engine.get_baseline(engine.experiment(r['id'])['baseline_id'])['label']==label]
        if experiments:
            selected=st.selectbox('Experiment đã lưu',[r['id'] for r in experiments],key='growth_experiment',format_func=lambda x:x[:12])
            experiment=engine.experiment(selected);st.json(experiment)
            if ids:
                measured=st.selectbox('Baseline kết quả',ids,key='growth_measured',format_func=lambda x:x[:12])
                if st.button('Đánh giá kỳ đo đã có receipt'):
                    try:engine.evaluate(selected,measured);st.rerun()
                    except (ValueError,PermissionError) as exc:st.error(str(exc))
    with tabs[3]:
        if comparison:st.json(comparison['traffic_trends'])
        st.caption('Nguồn/campaign lấy từ GA4 session report P4, không suy từ GSC hoặc organic-only cache cũ.')
    with tabs[4]:
        if comparison:st.json({k:v['after'].get('key_events') for k,v in comparison['traffic_trends'].items()})
        st.caption('Key events chưa cấu hình là UNKNOWN. Không gán conversion cho AI Overview hoặc từng query.')
    with tabs[5]:
        if comparison:
            for item in comparison['recommendations']:st.json(item)
        st.caption('UPDATE/EXPAND/LINK/CONSOLIDATE/INVESTIGATE/HOLD là đề xuất, chưa tạo job hoặc thay roadmap đã duyệt.')
    with tabs[6]:
        if ids:st.json(engine.get_baseline(ids[0]))
        if comparison:st.json({k:comparison[k] for k in ('design','confidence','warnings','causal_claim','ai_observations','ai_mode','ai_conversion_attribution')})
    with tabs[7]:
        if experiment:
            actor=st.text_input('Người duyệt phép đo',key='growth_actor')
            confirmed=st.checkbox('Tôi duyệt phép đo này, không cấp quyền triển khai website',key='growth_confirm')
            if st.button('Duyệt phép đo local (24 giờ)'):
                try:engine.approve(experiment['id'],actor,(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),confirmed);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
        st.caption('Không có nút publish/redirect/canonical hoặc chạy scheduler. Experiment chưa có receipt không thể kết luận outcome.')
