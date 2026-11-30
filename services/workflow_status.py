"""Read-only status for the operator; no APIs, worker startup or synthetic progress."""
from datetime import datetime,timedelta,timezone
import json
from core.db import utc_now_iso
from core.workflow_progress import safe_text,safe_url
from core.config import settings
from core.provider_diagnostics import GEMINI_ERROR_CODES,gemini_fingerprint
from connectors.ollama_llm import OLLAMA_ERRORS, local_endpoint, OllamaError

JOB_NAMES={
    'guided_seo_audit':'Kiểm tra website và chuẩn bị tối ưu SEO',
    'gsc_ga4_sync':'1. Đồng bộ GSC / GA4',
    'sitemap_crawl':'2. Đọc sitemap và WordPress',
    'technical_audit':'3. Kiểm tra kỹ thuật URL',
    'competitor_audit':'4. Kiểm tra đối thủ',
    'opportunity_scoring':'5. Chấm cơ hội SEO',
    'content_optimization_proposals':'6. AI lập kế hoạch, viết bài và QA',
}
STATUS_NAMES={'RUNNING':'Đang xử lý','PENDING':'Đang chờ','QUEUED':'Đang chờ','PAUSED':'Tạm dừng','COMPLETED':'Hoàn thành','PARTIAL':'Thành công một phần','FAILED':'Lỗi','BLOCKED':'Bị chặn','NOT_VERIFIED':'Chưa xác minh','SKIPPED':'Bỏ qua lượt này','APPROVAL_PENDING':'Chờ bạn duyệt','CANCELLED':'Đã hủy'}
REASONS={
    'AI_OUTPUT_NOT_VERIFIED':'Gemini chưa trả kết quả AI hợp lệ; chưa có kế hoạch được xác minh.',
    'OLLAMA_NOT_RUNNING':'Chưa kết nối được Ollama trên máy. Mở Ollama rồi thử lại.',
    'OLLAMA_TIMEOUT':'Ollama chưa hoàn tất trong thời gian cho phép; chưa có kết quả hợp lệ.',
    'OLLAMA_MODEL_NOT_INSTALLED':'Không tìm thấy model đã chọn trong Ollama local.',
    'OLLAMA_REMOTE_MODEL_BLOCKED':'Model cloud bị chặn. Writer Ollama chỉ dùng model local.',
    'OLLAMA_INVALID_CONFIGURATION':'Kiểm tra WRITER_PROVIDER và OLLAMA_* trong .env; chỉ dùng localhost.',
    'OLLAMA_CONTEXT_LIMIT':'Bằng chứng vượt cửa sổ ngữ cảnh Ollama; chưa gửi prompt, không tự cắt dữ liệu.',
    'OLLAMA_INVALID_RESPONSE':'Ollama trả kết quả không hợp lệ; chưa lưu bài hoặc chuyển duyệt.',
    'OLLAMA_EMPTY_OUTPUT':'Ollama chưa trả nội dung để xác minh.',
    'OLLAMA_INCOMPLETE_OUTPUT':'Ollama trả nội dung chưa hoàn tất; chưa lưu bài hoặc chuyển duyệt.',
    'OLLAMA_HTTP_ERROR':'API Ollama local trả lỗi; kiểm tra Connections.',
    'OLLAMA_BUSY':'Ollama đang xử lý một yêu cầu khác; chưa gọi trùng model.',
    'MISSING_GEMINI_CREDENTIAL':'Chưa cấu hình GEMINI_API_KEY.',
    'BUDGET_EXCEEDED':'Đã chạm giới hạn token hoặc chi phí; chưa gọi AI tiếp.',
    'SERP_SOURCE_NOT_VERIFIED':'Chưa xác minh đủ nguồn SERP hoặc URL đối thủ trong nhóm.',
    'COMPETITOR_PAGES_NOT_VERIFIED':'Chưa đọc và xác minh được trang đối thủ.',
    'NO_CONFIGURED_COMPETITOR_URLS':'Chưa có URL đối thủ được cấu hình hoặc khám phá.',
    'DUE_URL_PRECONDITIONS_NOT_VERIFIED':'Việc đến hạn chưa đủ bằng chứng URL / Post ID WordPress.',
    'NO_DUE_TASK_OR_DAILY_LIMIT':'Chưa có việc đến hạn hoặc đã đạt giới hạn bài hôm nay.',
    'NO_ELIGIBLE_EVIDENCED_CANDIDATES':'Chưa có ứng viên đủ dữ liệu và bằng chứng để xử lý.',
    'DUPLICATE_DAILY_IDENTITY':'Dữ liệu nguồn bị trùng định danh; chưa cập nhật watermark.',
    'NO_DAYS_DUE':'Chưa có ngày dữ liệu mới cần đồng bộ.',
    'AUTOMATION_NOT_RUNNING':'Automation đang tạm dừng hoặc đã dừng.',
    'GEMINI_FREE_TIER_UNAVAILABLE':'Project Gemini hiện tại không được dùng free tier (HTTP 403); chưa thể lập kế hoạch hoặc viết bài.',
    'GEMINI_PERMISSION_DENIED':'Google từ chối quyền gọi Gemini (HTTP 403). Cần kiểm tra quyền sử dụng API của project.',
    'GEMINI_INVALID_CREDENTIAL':'Gemini từ chối credential; kiểm tra GEMINI_API_KEY.',
    'GEMINI_RATE_LIMITED':'Gemini đang giới hạn quota hoặc tần suất gọi; chưa có kết quả AI được xác minh.',
    'GEMINI_MODEL_UNAVAILABLE':'Model Gemini được cấu hình chưa truy cập được; kiểm tra model và project.',
    'GEMINI_TIMEOUT':'Gemini không phản hồi trong thời gian cho phép.',
    'GEMINI_CONNECTION_ERROR':'Không kết nối được tới Gemini.',
    'GEMINI_EMPTY_OUTPUT':'Gemini chưa trả nội dung để xác minh.',
    'GEMINI_INCOMPLETE_OUTPUT':'Kết quả Gemini chưa hoàn tất; không dùng làm kế hoạch hoặc bài đã đạt QA.',
}


def obj(value):
    try:
        result=json.loads(value or '{}')
        return result if isinstance(result,dict) else {}
    except (ValueError,TypeError):return {}


def local_time(value):
    if not value:return 'Chưa có'
    try:
        stamp=datetime.fromisoformat(str(value).replace(' UTC','+00:00'))
        if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone(timedelta(hours=7))).strftime('%d/%m %H:%M:%S')
    except ValueError:return 'Chưa xác định'


def detail(job,jobs):
    result=obj(job.get('result_json'));state=job['status']
    progress=result.get('live_progress') or {}
    if state=='RUNNING':
        return safe_text(progress.get('message') or 'Đang thực hiện; chờ kết quả hoặc checkpoint tiếp theo.')
    if state in ('PENDING','QUEUED'):
        try:deps=json.loads(job.get('dependencies_json') or '[]')
        except (ValueError,TypeError):deps=[]
        waiting=[jobs.get(d,{}).get('job_type',d) for d in deps if jobs.get(d,{}).get('status')!='COMPLETED']
        return 'Chờ bước trước: '+', '.join(JOB_NAMES.get(d,d) for d in waiting) if waiting else 'Chờ worker nhận tác vụ.'
    planning=result.get('planning') if isinstance(result.get('planning'),dict) else {}
    reason=safe_text(result.get('reason') or planning.get('reason') or job.get('error') or '')
    if reason=='AI_OUTPUT_NOT_VERIFIED' and settings.writer_provider=='ollama':
        return 'Ollama chưa trả kết quả AI hợp lệ; chưa có kế hoạch được xác minh.'
    if reason:return safe_text(REASONS.get(reason,reason))
    if result.get('source_statuses'):
        return '; '.join(k.upper()+': '+STATUS_NAMES.get(v,v) for k,v in result['source_statuses'].items())
    if state=='COMPLETED':
        if job['job_type']=='sitemap_crawl':
            wp=result.get('autonomous_preparation',{}).get('wordpress_read_only',{})
            return f"Sitemap: {result.get('urls_synced',0)} URL; đọc WordPress: {wp.get('rows_processed',0)} bài ({wp.get('status','chưa báo cáo')})."
        if job['job_type'].startswith('technical_audit'):
            return f"Đã kiểm tra {result.get('urls_audited',0)}, dùng checkpoint {result.get('previously_cached',0)} / {result.get('total_urls',0)} URL; lỗi: {result.get('errors',0)}."
        if job['job_type']=='opportunity_scoring':return f"Đã chấm {result.get('opportunities_scored',0)} cơ hội SEO."
    if state=='APPROVAL_PENDING':return 'Bài đã qua QA 01–14, dừng chờ bạn duyệt; chưa gửi WordPress.'
    return safe_text(result.get('message') or STATUS_NAMES.get(state,state))


def qa_waiting(db, job):
    """Explain saved drafts at the current job's QA gate, without re-running QA."""
    if not job:
        return {}
    rows=db.fetch_all("SELECT r.draft_id,r.status,r.error,d.primary_keyword,d.qa_report_json FROM content_optimization_runs r JOIN article_drafts d ON d.id=r.draft_id WHERE r.job_id=?",(job['job_id'],))
    reasons={'HTTP_413':'Gói dữ liệu phúc khảo vượt giới hạn API.',
             'BUDGET_EXCEEDED':'Không đủ ngân sách token/chi phí nội bộ cho lượt phúc khảo.',
             'MISSING_CREDENTIAL':'Thiếu credential của reviewer.',
             'HTTP_429':'Reviewer đang giới hạn quota hoặc tần suất gọi.',
             'QA14_PARTS_PENDING':'Đang phúc khảo từng phần; chưa đủ kết quả để duyệt.',
             'QA14_RATE_WAIT':'Đang chờ hạn mức Groq Free, chưa gọi lại API.',
             'QA14_RETRY_WAIT':'Đang chờ thời điểm thử lại phúc khảo.',
             'QA14_RETRY_LIMIT':'Đã đạt giới hạn ba lần thử; cần kiểm tra lỗi reviewer.',
             'QA14_SINGLE_SCOPE_TOO_LARGE':'Một phạm vi vẫn quá lớn cho Groq Free; chưa gửi API.'}
    pending=[]
    for row in rows:
        if row['status']!='QA_PENDING':continue
        report=obj(row.get('qa_report_json'));review=report.get('independent_review') or {}
        if not isinstance(review,dict):review={}
        reason=safe_text(review.get('reason') or row.get('error') or 'QA_NOT_VERIFIED')
        pending.append({'draft_id':row['draft_id'],'keyword':safe_text(row['primary_keyword']),
                        'reason':reason,'message':reasons.get(reason,'QA chưa được xác minh; chưa thể duyệt.'),
                        'completed_parts':review.get('completed_parts',0),'total_parts':review.get('total_parts',0),
                        'next_retry_at':review.get('next_retry_at','')})
    if not pending:return {}
    return {'drafts_saved':len({r['draft_id'] for r in rows}),'pending':len(pending),'items':pending}


def workflow_snapshot(db):
    # Include running jobs outside START ALL (e.g. a scheduled full audit).
    jobs=db.fetch_all("SELECT j.*,l.expires_at AS lease_expires,l.heartbeat_at FROM workflow_jobs j LEFT JOIN automation_leases l ON l.resource='job:'||j.job_id WHERE j.id IN (SELECT MAX(id) FROM workflow_jobs GROUP BY job_type) OR j.status IN ('RUNNING','PENDING','QUEUED','PAUSED') ORDER BY j.id DESC")
    by_id={j['job_id']:j for j in jobs}
    # Resolve older dependencies too; never infer a completed prerequisite.
    for job in list(jobs):
        try:deps=json.loads(job.get('dependencies_json') or '[]')
        except (ValueError,TypeError):deps=[]
        for dep in deps:
            if dep not in by_id:
                found=db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?',(dep,))
                if found:by_id[dep]=found
    latest={}
    for job in jobs:latest.setdefault(job['job_type'],job)
    rows=[];events=[];stages=[];now=utc_now_iso()
    for kind,name in JOB_NAMES.items():
        job=latest.get(kind)
        if kind=='guided_seo_audit' and not job:
            continue
        if not job:
            rows.append({'Công đoạn':name,'Trạng thái':'Chưa chạy','Đang làm / Kết quả':'Chưa có lượt thực hiện.','URL đang xử lý':'','Cập nhật (UTC+7)':'Chưa có'})
            stages.append({'kind':kind,'status':'NEW','name':name,'detail':'Chưa có lượt thực hiện.','at':'Chưa có','target':''})
            continue
        result=obj(job['result_json']);p=result.get('live_progress') or {}
        rows.append({'Công đoạn':name,'Trạng thái':STATUS_NAMES.get(job['status'],job['status']),'Đang làm / Kết quả':detail(job,by_id),'URL đang xử lý':safe_url(p.get('target')) if job['status']=='RUNNING' else '', 'Cập nhật (UTC+7)':local_time(job['updated_at'])})
        stages.append({'kind':kind,'status':job['status'],'name':name,'detail':detail(job,by_id),'at':local_time(job['updated_at']),'target':safe_url(p.get('target')) if job['status']=='RUNNING' else ''})
    running=[j for j in jobs if j['status']=='RUNNING']
    for j in running:
        if j['job_type']=='qa_review_pending':j['display_kind']='content_optimization_proposals'
    pending=[j for j in jobs if j['status'] in ('PENDING','QUEUED')]
    control=db.fetch_one('SELECT mode,scheduler_enabled FROM automation_runtime WHERE id=1') or {}
    mode=control.get('mode','STOPPED')
    severity='info'
    if mode=='STOPPED':headline='Hệ thống đã Safe Stop, không nhận việc mới.'
    elif mode=='PAUSED':headline='Hệ thống đang tạm dừng; tác vụ đã bắt đầu có thể đang hoàn tất bước hiện tại.'
    elif running:
        headline='Đang làm: '+'; '.join(JOB_NAMES.get(j['job_type'],j['job_type'])+' — '+detail(j,by_id) for j in running)
    elif pending:headline=f'Có {len(pending)} tác vụ đang chờ worker hoặc bước phụ thuộc.'
    else:
        proposal=latest.get('content_optimization_proposals')
        if proposal and proposal['status'] in ('FAILED','BLOCKED','NOT_VERIFIED','PARTIAL'):
            headline='Hiện không có tác vụ đang chạy. Bước nội dung chưa tiếp tục: '+detail(proposal,by_id);severity='warning'
        elif proposal and proposal['status']=='APPROVAL_PENDING':headline='AI đã chuẩn bị xong đề xuất; đang chờ bạn duyệt.'
        else:headline='Hiện không có tác vụ đang chạy; hệ thống chờ lịch kế tiếp hoặc START ALL.'
    stale=[j for j in running if not j.get('lease_expires') or j['lease_expires']<=now]
    review_worker=next((j for j in running if j['job_type']=='qa_review_pending' and j not in stale),None)
    if review_worker and stages[-1]['status'] not in ('RUNNING','PENDING','QUEUED'):
        stages[-1]=dict(stages[-1],status='RUNNING',detail=detail(review_worker,by_id))
        rows[-1]['Trạng thái']='Đang phúc khảo';rows[-1]['Đang làm / Kết quả']=stages[-1]['detail']
    for job in jobs:
        result=obj(job['result_json'])
        for index,event in enumerate(result.get('progress_events',[]) if isinstance(result.get('progress_events'),list) else []):
            if isinstance(event,dict):events.append({'Thời gian (UTC+7)':local_time(event.get('at')),'Công đoạn':JOB_NAMES.get(job['job_type'],job['job_type']),'Hoạt động':safe_text(event.get('message')),'URL':safe_url(event.get('target')),'stage':safe_text(event.get('stage')),'_order':(str(event.get('at','')),job['id'],index)})
    events.sort(key=lambda e:e.pop('_order'),reverse=True)
    sources=db.fetch_all("SELECT source,range_start,through_date,last_success_at FROM sync_watermarks WHERE data_label='LIVE' ORDER BY source,last_success_at DESC")
    scheduler=db.fetch_one("SELECT heartbeat_at,expires_at FROM automation_leases WHERE resource='scheduler'") or {}
    provider_issue={}
    config=obj((db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='gemini_llm_api'") or {}).get('config_json'))
    diagnostic=config.get('last_generation_error')
    fingerprint=gemini_fingerprint(settings.gemini_model_name,settings.gemini_api_key)
    proposal=latest.get('content_optimization_proposals') or {}
    reason=obj(proposal.get('result_json')).get('reason')
    failure=settings.writer_provider=='gemini' and proposal.get('status') in ('NOT_VERIFIED','FAILED','BLOCKED','PARTIAL') and reason in (GEMINI_ERROR_CODES|{'AI_OUTPUT_NOT_VERIFIED'})
    matches=isinstance(diagnostic,dict) and diagnostic.get('model')==settings.gemini_model_name and diagnostic.get('credential_fingerprint',fingerprint)==fingerprint
    recovery=''
    if matches and diagnostic.get('code') in GEMINI_ERROR_CODES and failure:
        code=diagnostic['code']
        provider_issue={'code':code,'message':REASONS.get(code,'Gemini chưa cung cấp kết quả hợp lệ.'),'http_status':diagnostic.get('http_status',0),'observed':local_time(diagnostic.get('observed_at')),'source':diagnostic.get('source',''),'model':settings.gemini_model_name}
        stages[-1]['detail']=provider_issue['message']
        if not running and not pending and mode=='RUNNING':
            headline='Hiện không có tác vụ đang chạy. '+provider_issue['message'];severity='warning'
    elif failure:
        verification=config.get('generation_verification') or {}
        if isinstance(verification,dict) and verification.get('credential_fingerprint')==fingerprint:
            recovery='VERIFIED'
            stages[-1]['detail']='Đã xác minh quyền tạo nội dung cho cấu hình hiện tại. Bấm START ALL để chạy lại kế hoạch.'
        elif isinstance(diagnostic,dict) and diagnostic.get('credential_fingerprint') and not matches:
            recovery='CONFIG_CHANGED'
            stages[-1]['detail']='Cấu hình Gemini đã đổi; lỗi cũ không còn đại diện cho key hiện tại. Cần xác minh quyền tạo nội dung.'
        if recovery and not running and not pending and mode=='RUNNING':headline=stages[-1]['detail']
    if settings.writer_provider=='ollama':
        local_config=obj((db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='ollama_llm_api'") or {}).get('config_json'))
        try:expected_endpoint=local_endpoint(settings.ollama_base_url)
        except OllamaError:expected_endpoint=''
        current=local_config.get('model')==settings.ollama_model_name and local_config.get('endpoint')==expected_endpoint
        code=local_config.get('last_error') if current else ''
        if code in OLLAMA_ERRORS:
            provider_issue={'code':code,'message':REASONS.get(code,code),'http_status':0,'observed':local_time(local_config.get('observed_at')),'source':'LOCAL_OLLAMA','model':settings.ollama_model_name}
            if not running and not pending:stages[-1]['detail']=provider_issue['message']
        elif reason in GEMINI_ERROR_CODES and proposal.get('status') in ('NOT_VERIFIED','FAILED','BLOCKED','PARTIAL'):
            recovery='LOCAL_SELECTED'
            stages[-1]['detail']='Writer đã chuyển sang Ollama local. Lỗi Gemini thuộc lượt cũ; bấm START ALL để chạy lượt mới.'
        if not running and not pending and mode=='RUNNING' and (provider_issue or recovery):headline=provider_issue.get('message') or stages[-1]['detail']
    waiting=qa_waiting(db,proposal)
    if waiting and proposal.get('status') in ('NOT_VERIFIED','PARTIAL','BLOCKED','FAILED') and not running and not pending and not provider_issue:
        message=f"Đã lưu {waiting['drafts_saved']} bản thảo; {waiting['pending']} bài đang chờ QA xác minh."
        codes={r['reason'] for r in waiting['items']}
        if codes=={'HTTP_413','BUDGET_EXCEEDED'}:message+=' Gói phúc khảo quá lớn và ngân sách token chưa đủ.'
        elif len(codes)==1:message+=' '+waiting['items'][0]['message']
        stages[-1]['detail']=message
        rows[-1]['Đang làm / Kết quả']=message
        if mode=='RUNNING':headline=message;severity='warning'
    usage=db.fetch_one("SELECT COALESCE(SUM(total_tokens),0) AS tokens,COALESCE(SUM(cost_usd),0) AS cost FROM token_usage_log WHERE SUBSTR(created_at,1,10)=SUBSTR(?,1,10)",(now,))
    approvals=db.fetch_one("SELECT COUNT(*) AS n FROM approval_queue WHERE status='PENDING'")['n']
    return {'headline':safe_text(headline,3000),'severity':severity,'mode':mode,'scheduler_enabled':bool(control.get('scheduler_enabled')),'scheduler_heartbeat':local_time(scheduler.get('heartbeat_at')),'scheduler_alive':bool(scheduler.get('expires_at','')>now),'rows':rows,'stages':stages,'provider_issue':provider_issue,'gemini_recovery':recovery,'qa_waiting':waiting,'usage':usage,'approval_count':approvals,'running':running,'stale':stale,'events':events[:20],'sources':sources,'refreshed':local_time(now)}
