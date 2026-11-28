"""Conversational problem analysis followed by explicit, scoped execution."""
from pathlib import Path
import json
import sys
from html import escape

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))

from core.config import settings
from core.db import db_manager
from core.automation_runtime import RuntimeStore
from core.orchestrator import orchestrator
from services.seo_agent import request_analysis, request_execution_plan, approve, cancel, detail, requirements, TOOLS
from services.agent_contracts import deferred_topics
from services.agent_draft_delivery import AgentDraftPolicy
from services.seo_campaign import current as campaign_current, latest_audit as campaign_audit
from ui.theme import inject_theme
from ui.sidebar import render_sidebar

st.set_page_config(page_title='SEO Agent | HTD', page_icon='🤖', layout='wide')
inject_theme()
db_manager.init_db()
render_sidebar(current_page='agent')

st.markdown('''<style>
.agent-hero{padding:16px 20px;border-radius:16px;background:linear-gradient(120deg,#312e81,#4f46e5);margin-bottom:4px}
#htd-seo-agent,#htd-seo-agent h2,#htd-seo-agent h2 span,#htd-seo-agent .agent-flow span{color:#ffffff!important}
#htd-seo-agent h2{margin:0!important;padding:0!important;font-size:24px!important;letter-spacing:-.5px;line-height:1.3!important}
#htd-seo-agent h2 span{font-size:inherit!important;line-height:inherit!important;font-weight:inherit!important}
#htd-seo-agent h2 a{color:#ffffff!important}
#htd-seo-agent p,#htd-seo-agent p span{color:#eef2ff!important;margin:4px 0 0!important;font-size:14px;line-height:1.5!important}
#htd-seo-agent .agent-eyebrow{font-size:11px;letter-spacing:2px;color:#e0e7ff!important;margin-bottom:9px}
.agent-flow{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0 0;font-size:12px}
.agent-flow span{padding:7px 12px;border:1px solid #ffffff50;border-radius:30px;background:#ffffff12}
.agent-option{border:1px solid #d6dfeb;border-radius:14px;padding:18px;min-height:150px;background:#f8faff}
.agent-option strong{font-size:15px;color:#1e293b!important}.agent-option p{font-size:13px;margin:10px 0;color:#475569!important}
.agent-step-head{display:flex;align-items:center;gap:12px;font-size:16px;font-weight:650;margin:0 0 10px}
.agent-number{display:inline-flex;align-items:center;justify-content:center;border-radius:10px;width:32px;height:32px;background:#e0e7ff;color:#3730a3!important;font-size:14px;flex-shrink:0}
.agent-status{font-size:12px;font-weight:500;margin-left:auto;color:#526079!important}
.agent-live{display:inline-block;width:13px;height:13px;border:2px solid #d9d9f4;border-top-color:#5851d8;border-radius:50%;animation:agent-spin 1s linear infinite;margin-right:7px}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) [data-testid="stForm"]{background:#ffffff!important;border-color:#d6dfeb!important;box-shadow:0 4px 18px #26335008}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) [data-testid="stCaptionContainer"],
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) [data-testid="stCaptionContainer"] *,
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) .stCaption,
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) .stCaption *{color:#526079!important}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"]{background:#4f46e5!important;border-color:#4f46e5!important;box-shadow:0 2px 6px #4338ca24}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"],
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"] *{color:#ffffff!important}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"]:hover:not(:disabled){background:#4338ca!important;border-color:#4338ca!important}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"]:focus-visible{outline:3px solid #a5b4fc;outline-offset:3px}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"]:disabled{background:#e2e8f0!important;border-color:#cbd5e1!important;opacity:1!important;box-shadow:none}
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"]:disabled,
[data-testid="stMainBlockContainer"]:has(#htd-seo-agent) button[kind^="primary"]:disabled *{color:#475569!important}
@keyframes agent-spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){.agent-live{animation:none}}
</style>
<div class="agent-hero" id="htd-seo-agent">
<h2>Hỏi SEO Agent</h2>
<p>Nhập yêu cầu bên dưới. AI phân tích, đề xuất rồi thực hiện kế hoạch bạn duyệt.</p></div>''', unsafe_allow_html=True)

# Reserve the first area for input; campaign details and history render below it.
request_area = st.container()
context_area = st.container()

state = RuntimeStore(db_manager).state() or {}
running = state.get('mode') == 'RUNNING'
if settings.manual_review_only:
    with request_area:
        status_col, start_col = st.columns([3, 1], vertical_alignment='center')
        with status_col:
            st.caption('Phiên đã bật · Bạn có thể gửi yêu cầu.' if running else 'Phiên đang dừng · Bấm Bắt đầu phiên Agent để gửi yêu cầu.')
        with start_col:
            if not running and st.button('Bắt đầu phiên Agent', key='start_manual_agent', type='primary', use_container_width=True):
                if RuntimeStore(db_manager).emergency_active():
                    st.error('Đang dừng khẩn cấp. Mở Automation Center và xác nhận Tiếp tục trước.'); st.stop()
                RuntimeStore(db_manager).set_state('RUNNING', False)
                st.rerun()
auto_drafts = AgentDraftPolicy(db_manager).enabled()
campaign = campaign_current(db_manager)
if campaign:
    with context_area.container(border=True):
        st.markdown('### Mục tiêu SEO ưu tiên')
        st.write(' · '.join(campaign['keywords']))
        st.markdown('Trang chính: [' + campaign['primary_url'] + '](' + campaign['primary_url'] + ')')
        st.caption('Đo riêng Top 3 tự nhiên và trích dẫn trong Google AI. Kiểm tra trang chính trước nội dung hỗ trợ; không cam kết thứ hạng.')
        prepared = db_manager.fetch_one("SELECT request_id FROM agent_requests WHERE status IN ('PLAN_READY','APPROVED') AND json_extract(context_json,'$.plan_origin')='CODEX_PREPARED_FOR_REVIEW' AND json_extract(context_json,'$.campaign.campaign_id')=? ORDER BY created_at DESC LIMIT 1", (campaign['campaign_id'],))
        if prepared and st.button('Mở Plan ưu tiên đã chuẩn bị', type='primary'):
            st.session_state['agent_selected_request'] = prepared['request_id']
            st.session_state['agent_new_request'] = prepared['request_id']
            st.rerun()
        if st.button('Phân tích mục tiêu ưu tiên', type='primary', disabled=not running or settings.writer_provider != 'ollama'):
            try:
                rid = request_analysis(db_manager, 'Ưu tiên SEO cho ' + '; '.join(campaign['keywords'])
                    + '. Trang chính: ' + campaign['primary_url']
                    + '. Mục tiêu top 3 tự nhiên và được Google AI trích dẫn. Đánh giá trang chính, đối thủ và khoảng trống trước; lập Plan sửa trang chính và nội dung hỗ trợ. Không thay mục tiêu bằng bài phụ, không tự sửa danh mục public hoặc hứa thứ hạng.')
                st.session_state['agent_selected_request'] = rid
                st.session_state['agent_new_request'] = rid
                orchestrator.start_worker(restore_only=True)
                st.rerun()
            except ValueError as exc: st.error(str(exc))
        measured = campaign_audit(db_manager, campaign)
        if measured:
            with st.expander('Bằng chứng và đo lường mục tiêu'):
                st.caption('Kiểm tra lúc ' + measured['checked_at'] + ' · ' + measured['status'] + ' là trạng thái thu thập bằng chứng.')
                landing = measured.get('landing', {})
                st.write('Trang chính: HTTP ' + str(landing.get('http_status', 'chưa rõ')) + ' · ' + landing.get('technical_indexability', 'Chưa xác minh'))
                st.dataframe([{'Từ khóa': k['keyword'],
                    'SERP tự nhiên': ('Chưa xác minh' if k['organic_serp']['status'] != 'VERIFIED' else
                        ', '.join(str(r['position']) for r in k['organic_serp']['htd_rows']) if k['organic_serp']['htd_rows'] else
                        'Chưa thấy trong ' + str(k['organic_serp']['returned_rows']) + ' hàng trả về'),
                    'GSC vị trí TB 28 ngày': k['gsc']['average_position'],
                    'AI Overview': {'CITED':'Có trích dẫn HTD','NOT_CITED_IN_OBSERVED_OVERVIEW':'Không thấy HTD trong trích dẫn trả về'}.get(k['ai_search_citation']['status'],
                        'Không có AI Overview trong lượt đo' if k['ai_search_citation'].get('overview_status') == 'NOT_PRESENT_IN_RESPONSE' else 'Chưa xác minh')} for k in measured['keywords']], hide_index=True)
                st.caption('AI Overview: chỉ các nguồn được trả trong lượt đo. Thứ tự nguồn trích dẫn không phải thứ hạng; chưa đo AI Mode. Nếu cần request AI riêng, giữ Chưa xác minh.')
                if campaign['primary_kind'] == 'PRODUCT_CATEGORY':
                    st.info('Danh mục sản phẩm: mới kiểm tra và đề xuất; không gửi bản nháp bài blog để giả thành sửa danh mục.')
if auto_drafts:
    context_area.info('Chế độ Agent: bản thảo mới đủ QA 01–14 sẽ tự gửi nháp WordPress theo quyền đã bật. Không publish; UPDATE chỉ lưu autosave/revision. Bài cũ không tự gửi hồi tố.')
if not running and not settings.manual_review_only:
    with request_area:
        st.warning('Phiên đang dừng. Bật worker để gửi yêu cầu; thao tác này cũng tiếp tục các tác vụ khác đang chờ.')
        if st.button('Bật / tiếp tục worker', icon=':material/play_arrow:'):
            orchestrator.resume_all()
            orchestrator.start_worker(restore_only=True)
            st.rerun()

if settings.writer_provider != 'ollama':
    request_area.warning('Chọn Ollama local trong Kết nối API để gửi yêu cầu cho Agent.')
    request_area.markdown('[🔌 Mở cấu hình AI](/Connections)')

history = db_manager.fetch_all('SELECT request_id,user_request,context_json,created_at FROM agent_requests ORDER BY created_at DESC,rowid DESC LIMIT 30')
selected = None
if history:
    from services.workflow_status import local_time
    labels = {r['request_id']: local_time(r['created_at']) + ' · ' + ('Plan · ' + json.loads(r['context_json']).get('selected_option', {}).get('label', '')[:40] + ' · ' if json.loads(r['context_json']).get('phase') == 'EXECUTION_PLAN' else 'Phương án · ') + r['user_request'][:65] for r in history}
    current = st.session_state.get('agent_selected_request', history[0]['request_id'])
    if current not in labels: current = history[0]['request_id']
    pending_selection = st.session_state.pop('agent_new_request', None)
    if pending_selection in labels: st.session_state['agent_history'] = pending_selection
    selected = context_area.selectbox('Cuộc trao đổi đã lưu', list(labels), index=list(labels).index(current), format_func=lambda rid: labels[rid], key='agent_history')

with request_area.form('agent_request_form', clear_on_submit=True):
    text = st.text_area('Bạn muốn AI giải quyết việc gì?', placeholder='Ví dụ: Kiểm tra dữ liệu hiện có và đề xuất các bước tối ưu trang camera hành trình của HTD.', height=140, max_chars=2000)
    submitted = st.form_submit_button('Phân tích & đề xuất', type='primary', icon=':material/auto_awesome:', use_container_width=True, disabled=not running or settings.writer_provider != 'ollama')
    with st.expander('Tùy chọn: phạm vi và yêu cầu bổ sung'):
        scope = st.selectbox('Phạm vi cho phép đề xuất', ['AI đề xuất công cụ SEO phù hợp', 'Chỉ phân tích dữ liệu tại máy', 'Chỉ kiểm tra và đồng bộ, không tạo nội dung'])
        followup = st.checkbox('Đây là yêu cầu bổ sung cho cuộc trao đổi đang chọn', value=False, disabled=not bool(selected))
    st.caption('AI đề xuất trước → Bạn duyệt kế hoạch → AI thực hiện → Bạn duyệt và xuất bài.' if settings.manual_review_only else 'Ollama local phân tích · Chưa chạy công cụ SEO · Chưa viết bài hoặc gửi WordPress')
    if submitted:
        try:
            allowed = (['inspect'] if scope == 'Chỉ phân tích dữ liệu tại máy' else ['inspect', 'analyze_keywords', 'sync_google', 'sync_sitemap', 'audit_pages', 'audit_campaign', 'competitor_audit', 'score_opportunities'] if scope == 'Chỉ kiểm tra và đồng bộ, không tạo nội dung' else None)
            rid = request_analysis(db_manager, text, selected if followup else None, allowed_tools=allowed)
            st.session_state['agent_selected_request'] = rid
            st.session_state['agent_new_request'] = rid
            orchestrator.start_worker(restore_only=True)
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

LABELS = {'PLAN_READY': 'Chờ bạn cho thực hiện', 'QUEUED': 'Đang chờ worker', 'ANALYZING': 'AI đang phân tích',
          'WAITING_FOR_OLLAMA': 'Đang chờ lượt Ollama',
          'RUNNING': 'Đang thực hiện', 'COMPLETED': 'Đã hoàn tất', 'PARTIAL': 'Hoàn tất một phần',
          'NOT_VERIFIED': 'Chưa xác minh', 'APPROVAL_PENDING': 'Bài đang chờ duyệt', 'CANCELLED': 'Đã dừng các bước tiếp theo',
          'PENDING': 'Chờ xử lý', 'PAUSED': 'Tạm dừng', 'BLOCKED': 'Bị chặn', 'FAILED': 'Có lỗi', 'SKIPPED': 'Đã bỏ qua'}


@st.fragment(run_every='3s')
def conversation(rid):
    row = detail(db_manager, rid)
    if not row: return
    with st.chat_message('user'):
        st.write(row['user_request'])
    with st.chat_message('assistant', avatar='🤖'):
        context = json.loads(row['context_json'])
        if (row['status'] == 'COMPLETED' and context.get('keyword_scope')
                and {s['tool'] for s in row['plan'].get('steps', [])} == {'sync_google'}):
            from ui.guided_seo import render_guided_seo
            render_guided_seo(db_manager, row, context, orchestrator)
            with st.expander('Nhật ký đồng bộ đã hoàn tất'):
                for step in row['steps']:
                    st.json(json.loads(step.get('result_json') or '{}'))
            return
        phase = json.loads(row['context_json']).get('phase')
        st.caption(('Plan đã sẵn sàng để duyệt' if phase == 'EXECUTION_PLAN' else 'Chọn phương án để lập Plan') if row['status'] == 'PLAN_READY' else LABELS.get(row['status'], row['status']))
        usage = row['usage_today']
        st.caption(f'Toàn hệ thống hôm nay (UTC): {usage["tokens"]:,} / {settings.daily_token_budget:,} token · Sổ theo dõi: ${usage["cost_usd"]:.4f}. Gồm khoản giữ chỗ, không phải hóa đơn nhà cung cấp.')
        if row['status'] in ('QUEUED', 'ANALYZING', 'RUNNING'):
            st.markdown('<span class="agent-live"></span>Worker đang xử lý hoặc chờ đến lượt; tiến độ cập nhật mỗi 3 giây.', unsafe_allow_html=True)
        if row['status'] == 'WAITING_FOR_OLLAMA':
            st.info('Ollama đang xử lý tác vụ khác. Yêu cầu của bạn đã vào hàng chờ và sẽ tự tiếp tục khi có lượt. Không cần gửi lại.')
            from services.workflow_status import local_time
            st.caption('Chờ tối đa đến ' + local_time(row['ollama_wait'].get('deadline')) + ' (UTC+7). Bạn có thể dừng các bước tiếp theo bất cứ lúc nào.')
        elif row['error'] == 'OLLAMA_BUSY':
            st.warning('Yêu cầu trước chưa chạy vì Ollama đang bận. Có thể đưa lại yêu cầu này vào hàng chờ mà không cần nhập lại.')
            if st.button('Đưa yêu cầu vào hàng chờ', key='queue_busy_' + rid, disabled=(RuntimeStore(db_manager).state() or {}).get('mode') != 'RUNNING'):
                from services.agent_wait import retry_busy
                retry_busy(db_manager, rid)
                orchestrator.start_worker(restore_only=True)
                st.rerun()
        elif row['error'] == 'OLLAMA_WAIT_TIMEOUT':
            st.warning('Đã hết 30 phút chờ lượt Ollama; chưa gọi AI cho yêu cầu này. Kiểm tra tác vụ đang chạy rồi gửi lại khi cần.')
        elif row['error']:
            st.error('Chưa có kết quả phân tích hợp lệ: ' + row['error'])
            st.caption('Không tự thử lại hoặc dùng AI trả phí. Kiểm tra Kết nối API rồi gửi lại yêu cầu.')
        plan = row['plan']
        context = json.loads(row['context_json'])
        is_execution_plan = context.get('phase') == 'EXECUTION_PLAN'
        if row['contract_current'] and context.get('sources'):
            with st.expander('Dữ liệu thực tế dùng cho lần phân tích này'):
                st.dataframe([{'Nguồn': s['source'], 'Nhãn': s.get('data_label') or 'Chưa có',
                    'Số dòng đã lưu': s.get('record_count', 0), 'Từ ngày': s.get('range_start'),
                    'Đến ngày': s.get('through_date'),
                    'Loại dữ liệu': 'Theo ngày, đúng property' if s.get('basis') == 'SCOPED_DAILY' else
                        'Tổng hợp kỳ; chưa xác minh property' if s.get('basis') == 'PERIOD_AGGREGATE' else 'Chưa có'}
                    for s in context['sources']], hide_index=True)
                st.caption('Số dòng là lượng bản ghi đã lưu, không phải lượt truy cập hay số từ khóa. Thiếu sitemap không có nghĩa thiếu dữ liệu Google.')
        needs_reanalysis = (plan and not row['contract_current']) or (row['contract_current'] and row['status'] in ('NOT_VERIFIED', 'FAILED', 'PARTIAL', 'PLAN_READY'))
        if needs_reanalysis:
            if plan and not row['contract_current']:
                st.warning('Đây là phương án/kế hoạch phiên bản cũ. Có thể chọn phương án bên dưới để lập Plan mới với điều kiện hiện tại; quyền thực hiện cũ không được chuyển sang Plan mới.')
            if st.button('Phân tích lại yêu cầu này', key='reanalyze_contract_' + rid, disabled=(RuntimeStore(db_manager).state() or {}).get('mode') != 'RUNNING'):
                explicit = context.get('explicit_tool_scope', not {'plan_content', 'generate_content'} <= set(context['tools']))
                new_id = request_analysis(db_manager, row['user_request'], allowed_tools=list(context['tools']) if explicit else None)
                st.session_state['agent_selected_request'] = new_id
                st.session_state['agent_new_request'] = new_id
                orchestrator.start_worker(restore_only=True)
                st.rerun()
        if plan:
            st.markdown('#### Plan thực thi' if is_execution_plan else '#### Phân tích & phương án')
            if is_execution_plan:
                if context.get('plan_origin') == 'CODEX_PREPARED_FOR_REVIEW':
                    st.caption('Plan do trợ lý chuẩn bị từ mục tiêu và bằng chứng đã kiểm tra. Trạng thái duyệt và thực thi được ghi riêng bên dưới.')
                st.info('Phương án đã chọn: ' + context['selected_option']['label'] + ('. Đã duyệt thực hiện; xem kết quả từng bước bên dưới.' if row['approved_at'] else '. Plan này chưa chạy cho tới khi bạn bấm duyệt.'))
                if context.get('proposal_id') and row['status'] in ('PLAN_READY', 'NOT_VERIFIED', 'FAILED', 'PARTIAL'):
                    with st.expander('Điều chỉnh Plan trước khi chạy'):
                        adjustment = st.text_area('Yêu cầu điều chỉnh Plan', value=context.get('clarification', ''), key='adjust_plan_' + rid, max_chars=2000, placeholder='Ví dụ: kiểm tra trang hiện có trước, ưu tiên UPDATE và giữ tối đa 2 đề tài.')
                        if st.button('Cập nhật Plan theo phương án đã chọn', key='revise_plan_' + rid, disabled=not running or adjustment.strip() == context.get('clarification', '').strip()):
                            try:
                                new_id = request_execution_plan(db_manager, context['proposal_id'], context['proposal_hash'], context['option_index'], adjustment)
                                st.session_state['agent_selected_request'] = new_id
                                st.session_state['agent_new_request'] = new_id
                                orchestrator.start_worker(restore_only=True)
                                st.rerun()
                            except ValueError as exc: st.error(str(exc))
            if is_execution_plan and row['status'] == 'COMPLETED':
                with st.expander('Nhận định khi lập Plan — trước khi thực hiện'):
                    st.write(plan['analysis'])
            else:
                st.write(plan['analysis'])
            clarification = ''
            if not is_execution_plan:
                clarification = st.text_input('Bổ sung cho phương án (nếu cần)', key='plan_clarification_' + rid, max_chars=2000, placeholder='Có thể để trống; không cần nhập lại yêu cầu ban đầu.')
            display_options = plan['options'] if not is_execution_plan else []
            option_columns = st.columns(len(display_options)) if display_options else []
            for option_index, (col, option) in enumerate(zip(option_columns, display_options)):
                with col:
                    st.markdown(f'<div class="agent-option"><strong>{escape(option["label"])}</strong><p>{escape(option["benefit"])}</p><p>Điều kiện / giới hạn: {escape(option["limitations"])}</p></div>', unsafe_allow_html=True)
                    if not is_execution_plan and st.button('Chọn phương án → Lập Plan', key=f'choose_option_{rid}_{option_index}', type='primary', disabled=not running):
                        try:
                            new_id = request_execution_plan(db_manager, rid, row['plan_hash'], option_index, clarification)
                            st.session_state['agent_selected_request'] = new_id
                            st.session_state['agent_new_request'] = new_id
                            orchestrator.start_worker(restore_only=True)
                            st.rerun()
                        except ValueError as exc: st.error(str(exc))
            if not is_execution_plan:
                st.caption('Chọn phương án để tạo Plan riêng. Sau QA, Agent tự gửi nháp theo quyền đang bật.' if auto_drafts else 'Chọn phương án để tạo Plan riêng. Duyệt Plan mới cho phép chạy công cụ; duyệt bài WordPress là bước riêng.')
            if plan['questions']:
                st.warning(('Thông tin bắt buộc cần bổ sung: ' if is_execution_plan else 'AI gợi ý làm rõ; bạn có thể chọn phương án và bổ sung ở ô trên: ') + ' · '.join(plan['questions']))
            st.markdown('#### Công việc trong Plan' if is_execution_plan else '#### Xem trước các công việc')
            live = {s['step_number']: s for s in row['steps']}
            context = json.loads(row['context_json'])
            if row['contract_current'] and context['topics']:
                from services.agent_contracts import explain
                with st.expander('Điều kiện viết bài tại lúc phân tích'):
                    st.dataframe([{'Đề tài': r['primary_keyword'], 'Hành động': r['action'], 'Lịch': r.get('due_date') or 'Chưa có', 'Điều kiện': explain(r)} for r in context['topics']], hide_index=True, use_container_width=True)
                    st.caption('Plan có thể nối lập lịch → viết → QA bằng dependency. Kiểm tra lại điều kiện trước từng bước; chờ lịch/hạn mức được lưu và tự tiếp tục, không tự bỏ HOLD hoặc QA.')
            pages = {r['id']: r['url'] for r in context['pages']}
            topics = {r['stt']: r['primary_keyword'] for r in context['topics']}
            for n, step in enumerate(plan['steps'], 1):
                job = live.get(n, {})
                status = LABELS.get(job.get('status'), 'Chưa được cho thực hiện')
                with st.container(border=True):
                    st.markdown(f'<div class="agent-step-head"><span class="agent-number">{n:02}</span>{escape(step["title"])}<span class="agent-status">{escape(status)}</span></div>', unsafe_allow_html=True)
                    st.write(step['reason'])
                    st.caption('Công cụ: ' + TOOLS[step['tool']][0])
                    deferred = step['tool'] == 'generate_content' and set(step['args']['ids']) <= deferred_topics(plan, n)
                    missing = requirements(db_manager, step['tool'], step['args'], context, defer=deferred) if row['contract_current'] else ['Plan mới sẽ kiểm tra lại điều kiện.']
                    if missing: st.warning('Điều kiện còn thiếu: ' + ' · '.join(missing))
                    elif deferred: st.caption('Viết/QA sẽ tự tiếp tục sau bước lập lịch cùng đề tài; chỉ chạy khi đã đến hạn và đủ bằng chứng.')
                    if step['tool'] in ('audit_pages', 'generate_content', 'plan_content'):
                        refs = pages if step['tool'] == 'audit_pages' else topics
                        for identity in step['args'].get('ids', []): st.write('↳ ' + str(refs.get(identity, identity)))
                    if step['tool'] == 'sync_google': st.caption(f'Phạm vi: {step["args"]["days"]} ngày, property đã cấu hình.')
                    if step['depends_on']: st.caption('Chờ kết quả bước: ' + ', '.join(map(str, step['depends_on'])))
                    if job.get('error'): st.error(job['error'])
                    result = json.loads(job.get('result_json') or '{}')
                    progress = result.get('live_progress') or {}
                    if progress.get('message'): st.info(progress['message'])
                    if result.get('reason'): st.warning(str(result['reason']))
                    if result.get('content_wait'):
                        st.info('Đang chờ lịch/hạn mức tới ' + result['content_wait']['resume_after'] + '; Plan được giữ trong SQLite và sẽ tự tiếp tục.')
                    if result.get('results'):
                        st.dataframe(result['results'], hide_index=True, use_container_width=True)
                    if result:
                        with st.expander('Bằng chứng và kết quả chi tiết'):
                            st.json(result)
            mode = (RuntimeStore(db_manager).state() or {}).get('mode')
            if row['status'] == 'PLAN_READY' and is_execution_plan:
                available = any(not requirements(db_manager, s['tool'], s['args'], context, defer=s['tool'] == 'generate_content' and set(s['args']['ids']) <= deferred_topics(plan, number)) for number, s in enumerate(plan['steps'], 1) if s['tool'] != 'unsupported')
                allowed = row['contract_current'] and not plan['questions'] and available and mode == 'RUNNING'
                st.info('Bấm thực hiện chỉ cho phép các bước trên. Bài mới phải đủ QA 01–14 trước khi Agent tự gửi nháp WordPress; không publish.' if auto_drafts else 'Bấm thực hiện chỉ cho phép các bước trên. Bài viết phải qua QA 01–14 và được duyệt riêng trước khi gửi bản nháp WordPress.')
                if st.button('Duyệt Plan & bắt đầu chạy', type='primary', icon=':material/play_arrow:', disabled=not allowed, key='execute_' + rid):
                    try:
                        approve(db_manager, rid, row['plan_hash'])
                        orchestrator.start_worker(restore_only=True)
                        st.rerun()
                    except ValueError as exc: st.error(str(exc))
            if row['status'] not in ('CANCELLED', 'COMPLETED', 'NOT_VERIFIED', 'FAILED', 'PARTIAL', 'APPROVAL_PENDING'):
                if st.button('Dừng các bước tiếp theo', key='cancel_' + rid, help='Bước đang gọi API có thể cần hoàn tất; không nhận bước tiếp theo.'):
                    cancel(db_manager, rid); st.rerun()
            if row['steps']:
                completed = sum(s['status'] == 'COMPLETED' for s in row['steps'])
                st.progress(completed / len(row['steps']), text=f'{completed}/{len(row["steps"])} bước hoàn tất')
            from ui.agent_next_steps import render_after_google_sync
            render_after_google_sync(db_manager, row, context)
        st.markdown('[⚡ Mở tiến độ tổng và hàng bài chờ duyệt](/Automation_Center)')


if selected:
    conversation(selected)
else:
    st.info('Bắt đầu bằng một yêu cầu cụ thể. AI sẽ phân tích và trình kế hoạch để bạn xem trước.')

with st.expander('Agent hiện làm được những gì?'):
    for tool, (label, scope) in TOOLS.items():
        if tool != 'unsupported': st.write(f'**{label}** — {scope}')
    st.caption('Không có công cụ sửa mã nguồn, thanh toán, thay đổi tài khoản hoặc ghi WordPress trong Agent. Lịch sử và checkpoint lưu tại SQLite; tải lại trang không tự tạo yêu cầu mới.')
