"""Explicit local analysis after a completed Google sync; viewing never runs it."""
import pandas as pd
import streamlit as st

from services.keyword_intelligence import KeywordIntelligence, SCOPES


def render_report_details(db, report, opportunities, request_id):
    """Readable details in the current page; no navigation or analysis calls."""
    with st.container(border=True):
        st.subheader('Chi tiết từ khóa và việc cần làm')
        if not opportunities:
            st.info('Báo cáo chưa có từ khóa để xem chi tiết.')
            return
        names = [item['keyword'] for item in opportunities]
        main_name = SCOPES[report['pillar']]['name'].lower()
        default = next((i for i, name in enumerate(names) if name.lower() == main_name), 0)
        selected = st.selectbox('Từ khóa cần xem chi tiết', names, index=default, key='keyword_detail_' + request_id)
        item = next(item for item in opportunities if item['keyword'] == selected)
        metrics = item['metrics']
        if metrics:
            position = metrics.get('position')
            st.write(f"**Số liệu đã ghi nhận:** {metrics['clicks']} click · {metrics['impressions']} lượt hiển thị · "
                     + ('vị trí GSC trung bình ' + format(position, '.1f') if position is not None else 'chưa có vị trí trung bình') + '.')
            if metrics['impressions'] < 20:
                st.info('Mẫu dưới 20 lượt hiển thị còn nhỏ. Cần theo dõi thêm trước khi kết luận về thứ hạng.')
        else:
            st.info('Chưa có số liệu GSC cho từ khóa này trong dữ liệu báo cáo. Không coi phần thiếu là số 0.')
        st.write('**URL có số liệu GSC:**')
        if item['ranking_urls']:
            for url in item['ranking_urls']:
                st.write(url)
        else:
            st.write('Chưa ghi nhận trong báo cáo này.')
        if item['proposed_target_url']:
            st.write('**URL cần kiểm tra để tối ưu:**', item['proposed_target_url'])
        st.write('**Việc cần làm tiếp theo:**')
        tasks = []
        if not db.fetch_one('SELECT 1 FROM sitemap_urls WHERE is_active=1 LIMIT 1'):
            tasks.append('Đọc sitemap hiện tại để kiểm kê các trang cùng chủ đề và tránh tạo nội dung trùng.')
        tasks.append('Rà soát trang đích theo nhu cầu tìm kiếm; xác nhận đúng URL cần tối ưu trước khi sửa nội dung.')
        if not db.fetch_one('SELECT 1 FROM product_facts LIMIT 1'):
            tasks.append('Bổ sung thông số, giá và bảo hành đã xác minh trước khi soạn nội dung sản phẩm.')
        tasks.append('Chuẩn bị bản sửa cho URL đã chọn, kiểm tra chất lượng rồi duyệt trước khi áp dụng lên website.')
        tasks.append('Đo thứ hạng tự nhiên và trích dẫn Google AI riêng; báo cáo GSC này chưa xác minh hai mục tiêu đó.')
        for number, task in enumerate(tasks, 1):
            st.write(f'{number}. {task}')
        st.caption('Đây là các việc cần xem xét; mở chi tiết không tự tạo bài hoặc thực thi kế hoạch.')


def render_after_google_sync(db, row, context):
    scope = context.get('keyword_scope')
    if (row['status'] != 'COMPLETED' or scope not in SCOPES
            or {step['tool'] for step in row['plan']['steps']} != {'sync_google'}):
        return
    st.success('Đã đồng bộ Google. Bước tiếp theo: xem báo cáo từ khóa ' + SCOPES[scope]['name'] + '.')
    st.caption('Dùng dữ liệu đã lưu tại máy; thao tác này không gọi Google/AI hoặc tạo nội dung WordPress.')
    engine = KeywordIntelligence(db)
    feedback_key = 'keyword_report_feedback_' + row['request_id']
    if st.button('Phân tích từ khóa từ dữ liệu đã đồng bộ', type='primary', key='continue_keyword_report_' + row['request_id']):
        try:
            with st.spinner('Đang lập báo cáo từ dữ liệu đã lưu...'):
                built = engine.build(scope, 'LIVE')
            message = f"Đã phân tích xong: {len(built['opportunities'])} dòng. Kết quả hiển thị ngay bên dưới."
            if built.get('from_cache'):
                message += ' Dữ liệu không đổi nên dùng lại báo cáo đã lưu.'
            st.session_state[feedback_key] = message
        except (ValueError, PermissionError) as exc:
            st.session_state.pop(feedback_key, None)
            st.error(str(exc))
    if st.session_state.get(feedback_key):
        st.success(st.session_state[feedback_key])
    report = engine.latest(scope, 'LIVE')
    if not report:
        return
    st.subheader('Báo cáo từ khóa sau đồng bộ')
    source = report['sources']['gsc']
    if source['status'] != 'CURRENT':
        st.warning('GSC chưa đủ dữ liệu theo ngày đúng property hoặc dữ liệu đã cũ. Chưa coi báo cáo này là phân tích hiện trạng đầy đủ.')
    st.caption('Kỳ GSC: ' + str(source.get('start', 'chưa có')) + ' → ' + str(source.get('end', 'chưa có'))
               + '. Vị trí là trung bình GSC, không phải thứ hạng tức thời hoặc trích dẫn Google AI.')
    roots = set(SCOPES[scope]['roots'])
    opportunities = sorted(report['opportunities'], key=lambda item: (
        item['keyword'] not in roots, -(item['priority']['score'] or 0), item['keyword']))
    table = pd.DataFrame([{
        'Từ khóa': item['keyword'], 'Click': (item['metrics'] or {}).get('clicks'),
        'Hiển thị': (item['metrics'] or {}).get('impressions'),
        'Vị trí GSC TB': (item['metrics'] or {}).get('position'),
        'URL có dữ liệu GSC': ', '.join(item['ranking_urls']),
        'Hành động đề xuất': item['action'], 'URL cần xem xét': item['proposed_target_url'],
    } for item in opportunities])
    st.dataframe(table, hide_index=True, use_container_width=True)
    st.caption('Ô trống nghĩa là chưa có số liệu cho từ khóa đó. Dòng có ít lượt hiển thị chưa đủ để kết luận đã gần Top 3. Hành động và URL đề xuất cần kiểm tra trước khi sửa hoặc tạo bài.')
    st.download_button('Tải bảng phân tích từ khóa', table.to_csv(index=False).encode('utf-8-sig'),
                       file_name='htd-keyword-analysis.csv', mime='text/csv', key='keyword_report_export_' + row['request_id'])
    details_key = 'keyword_report_details_' + row['request_id']
    if st.button('Xem báo cáo chi tiết và kế hoạch SEO', key='open_keyword_details_' + row['request_id']):
        st.session_state[details_key] = True
    if st.session_state.get(details_key):
        render_report_details(db, report, opportunities, row['request_id'])
        st.page_link('pages/13_SEO_Growth_Center.py', label='Mở SEO Growth Center để lập kế hoạch theo ngày', icon='🌱')
