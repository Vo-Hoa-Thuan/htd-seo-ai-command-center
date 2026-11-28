"""Local distribution workspace. No connect, publish, send or traffic calls."""
import json
from datetime import date,timedelta

import streamlit as st

from connectors.distribution import CHANNELS
from connectors.woocommerce_categories import digest
from core.config import settings
from services.distribution import DistributionEngine,DistributionAttribution,build_utm
from services.keyword_intelligence import scope_for


def render_distribution(db,scope):
    engine=DistributionEngine(db)
    st.subheader('Phân phối nội dung & đo lường')
    tabs=st.tabs(['Distribution Overview','Channel Connections','Content Repurposing','Campaign Calendar',
                  'Approval Queue','UTM Builder','Traffic Attribution','Publishing Receipts'])
    with tabs[0]:
        st.caption('Chỉ bản nháp/lịch local. Chưa có publisher LIVE; không tạo phiên truy cập, click, email hoặc tương tác.')
        st.info('CONNECTED/MOCK là kết quả kiểm thử, không phải kết nối thật. Kênh chưa xác minh chỉ dùng bản nháp đăng thủ công.')
        st.dataframe([{'kênh':r['name'],'status':r['status'],'account':r['account'],'mode':r['data_mode']} for r in engine.connections.overview()],hide_index=True)
    with tabs[1]:
        st.json(engine.connections.overview())
        st.caption('Cần official API/OAuth, đúng account/page, quyền publish và tài sản/consent tương ứng. Không nhập token vào nội dung; lưu credential bằng secrets mã hóa khi triển khai adapter chính thức.')
    with tabs[2]:
        label=st.selectbox('Nhãn chiến dịch',['LIVE','MOCK','IMPORTED','DEMO'],key='distribution_label')
        sources=[r['normalized_url'] for r in db.fetch_all('SELECT normalized_url,title FROM crawled_pages WHERE http_status=200 ORDER BY normalized_url') if scope_for(r['title']+' '+r['normalized_url'].replace('-',' '))==scope]
        source=st.selectbox('Bài/landing nguồn đã cache',sources or ['Chưa có nguồn được xác minh'],key='distribution_source_'+scope)
        channels=st.multiselect('Kênh cần bản nháp',list(CHANNELS),default=list(CHANNELS),format_func=lambda c:CHANNELS[c]['name'],key='distribution_channels_'+scope)
        accounts={}
        with st.expander('Account/page dự kiến cho từng bản nháp'):
            st.caption('Nhập ID hoặc mã nội bộ, chỉ chữ/số/gạch dưới/gạch ngang. Đây là đích duyệt thủ công, không xác nhận OAuth hoặc quyền đăng.')
            for channel in channels:
                value=st.text_input(CHANNELS[channel]['name']+' — account/page ID',key='distribution_account_'+scope+channel)
                if value.strip():accounts[channel]=value.strip()
        horizon=st.selectbox('Lịch phân phối (ngày)',[7,14,30],key='distribution_horizon')
        start=st.date_input('Ngày bắt đầu phân phối',value=date.today()+timedelta(days=1),key='distribution_start')
        if st.button('Tạo chiến dịch và bản nháp local'):
            try:
                if not sources:raise ValueError('FRESH_CACHED_SOURCE_AND_LANDING_REQUIRED')
                engine.create_campaign(scope,source,channels=channels,horizon=horizon,start_date=start.isoformat(),data_label=label,accounts=accounts)
            except (ValueError,PermissionError) as exc:st.error(str(exc))
        campaigns=db.fetch_all('SELECT id,horizon,start_date FROM distribution_campaigns WHERE scope=? AND data_label=? ORDER BY rowid DESC',(scope,label))
        campaign=None;p=None
        if campaigns:
            cid=st.selectbox('Chiến dịch đã lưu',[c['id'] for c in campaigns],key='distribution_campaign_'+scope+label,format_func=lambda v:v[:12])
            campaign=engine.campaign(cid);ids=[i['id'] for i in campaign['items']]
            if ids:
                id=st.selectbox('Bản chuyển thể',[i['id'] for i in campaign['items']],key='distribution_item_'+cid,format_func=lambda v:next(i['channel']+' · '+i['state'] for i in campaign['items'] if i['id']==v))
                p=engine.item(id);st.code(json.dumps(p['payload'],ensure_ascii=False,indent=2),language='json')
                st.json(p['metadata'])
                st.download_button('Tải bản nháp — chưa phải quyền đăng',json.dumps(engine.export_draft(id),ensure_ascii=False,indent=2),file_name='distribution-draft.json',mime='application/json')
                if st.button('QA nguồn + bản chuyển thể, phúc khảo Groq Free'):
                    try:engine.run_qa(id);st.rerun()
                    except (ValueError,PermissionError) as exc:st.error(str(exc))
                st.json(p['qa'])
    with tabs[3]:
        if campaign:st.dataframe(campaign['calendar'],hide_index=True)
        st.caption('Các slot là đề xuất, chưa nằm trong production scheduler. Plan approval không phải quyền đăng từng bản.')
    with tabs[4]:
        if p:
            st.write(p['state']);st.caption('Channel/account: '+p['channel']+' / '+str(p['account'] or 'chưa cấu hình'))
            st.caption('Giờ UTC: '+p['scheduled_at']+' · Binding: '+digest(engine._binding(p)))
            actor=st.text_input('Người duyệt bản phân phối',key='distribution_actor')
            ttl=st.number_input('Approval có hiệu lực (giờ, phải bao phủ slot đăng)',min_value=1,max_value=720,value=24,key='distribution_expiry')
            consent=st.checkbox('Tôi duyệt đúng channel/account/hash/URL/giờ này chỉ để chuẩn bị đăng thủ công; chưa cấp quyền API LIVE')
            if st.button('Duyệt bản chuẩn bị đăng thủ công'):
                try:engine.approve(p['id'],actor=actor,binding_hash=digest(engine._binding(p)),user_confirmed=consent,ttl_seconds=int(ttl)*3600);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
            if st.button('Xếp lịch local đã được duyệt'):
                try:engine.schedule(p['id']);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
            if st.button('Từ chối bản phân phối'):
                try:engine.reject(p['id'],actor);st.rerun()
                except (ValueError,PermissionError) as exc:st.error(str(exc))
        st.caption('Account/quyền/consent/video thiếu phải giữ chờ. Không có nút publish, email send hoặc tự đăng nhóm.')
    with tabs[5]:
        c=st.selectbox('Kênh UTM',list(CHANNELS),key='distribution_utm_channel')
        st.code(build_utm(scope,c,digest([scope,'manual_utm_draft']),digest([scope,c,'draft'])))
        st.caption('UTM dùng vocabulary kênh và hash opaque, không tên/email/số điện thoại. Link không được tự mở để tạo traffic.')
    with tabs[6]:
        traffic_label=st.selectbox('Nhãn dữ liệu GA4 attribution',['LIVE','IMPORTED','MOCK'],key='distribution_traffic_label')
        end=st.date_input('Kết thúc kỳ attribution',value=date.today()-timedelta(days=1),key='distribution_traffic_end')
        days=st.selectbox('Số ngày attribution',[7,14,30],key='distribution_traffic_days')
        if not settings.ga4_property_id:st.warning('Chưa có GA4_PROPERTY_ID. Không giả lập số đo LIVE.')
        else:
            report=DistributionAttribution(db).report(settings.ga4_property_id,(end-timedelta(days=days-1)).isoformat(),end.isoformat(),data_label=traffic_label)
            st.json({k:v for k,v in report.items() if k!='rows'})
            st.dataframe(report['rows'],hide_index=True)
        st.caption('Social/video/referral/email/direct/paid được tách khỏi Google organic search. Chỉ report session-scoped; không chứng minh tăng trưởng do phân phối. Organic-only cache cũ thiếu campaign dimensions sẽ không bị gán thành UTM traffic.')
    with tabs[7]:
        rows=db.fetch_all('SELECT r.id,r.status,r.data_mode,r.external_id,r.error,r.updated_at FROM distribution_receipts r JOIN distribution_items i ON i.id=r.item_id JOIN distribution_campaigns c ON c.id=i.campaign_id WHERE c.scope=? ORDER BY r.rowid DESC',(scope,))
        st.dataframe(rows,hide_index=True)
        st.caption('Receipt MOCK không phải bài đã đăng thật. NEEDS_RECONCILIATION phải đối soát kết quả; không retry mù. Chưa có adapter đọc/ghi LIVE trong task này.')
