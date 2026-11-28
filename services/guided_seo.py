"""One explicit read workflow; no content generation or CMS writes."""
import json
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from core.config import settings
from core.db import utc_now_iso
from core.automation_runtime import RuntimeStore
from core.workflow_progress import emit_progress
from services.keyword_intelligence import KeywordIntelligence, SCOPES

JOB_TYPE = 'guided_seo_audit'


def _parent(db, request_id):
    from services.seo_agent import detail
    row = detail(db, request_id)
    if not row or row['status'] != 'COMPLETED':
        raise ValueError('GUIDED_SYNC_NOT_COMPLETED')
    scope = json.loads(row['context_json']).get('keyword_scope')
    if scope not in SCOPES or {s['tool'] for s in row['plan']['steps']} != {'sync_google'}:
        raise ValueError('GUIDED_SCOPE_NOT_VERIFIED')
    return row, scope


def latest(db, request_id):
    row = db.fetch_one("SELECT * FROM workflow_jobs WHERE job_type=? AND json_extract(input_json,'$.parent_request_id')=? ORDER BY id DESC LIMIT 1",
                       (JOB_TYPE, request_id))
    return dict(row, result=json.loads(row['result_json'] or '{}')) if row else None


def request_audit(db, request_id, *, actor='operator', retry=False):
    row, scope = _parent(db, request_id)
    parsed = urlsplit(settings.target_sitemap_url)
    if (parsed.scheme != 'https' or parsed.hostname not in ('htd.net.vn', 'www.htd.net.vn')
            or parsed.username or parsed.password or parsed.port not in (None, 443)):
        raise ValueError('GUIDED_SITEMAP_NOT_ALLOWED')
    if (RuntimeStore(db).state() or {}).get('mode') != 'RUNNING' or RuntimeStore(db).emergency_active():
        raise ValueError('GUIDED_SESSION_NOT_RUNNING')
    data = {'parent_request_id': request_id, 'parent_plan_hash': row['plan_hash'],
            'scope': scope, 'sitemap_url': settings.target_sitemap_url}
    with db.connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        old = conn.execute("SELECT job_id,status FROM workflow_jobs WHERE job_type=? AND json_extract(input_json,'$.parent_request_id')=? ORDER BY id DESC LIMIT 1",
                           (JOB_TYPE, request_id)).fetchone()
        if old and (not retry or old['status'] in ('PENDING', 'QUEUED', 'RUNNING', 'PAUSED')):
            return old['job_id']
        job_id, now = 'guided-seo:' + uuid.uuid4().hex, utc_now_iso()
        conn.execute("INSERT INTO workflow_jobs (job_id,job_type,status,priority,input_json,max_attempts,created_at,updated_at) VALUES (?,?,'PENDING',4,?,1,?,?)",
                     (job_id, JOB_TYPE, json.dumps(data, ensure_ascii=False), now, now))
        conn.execute("INSERT INTO audit_logs (actor,action_type,entity_type,entity_id,details_json,status,created_at) VALUES (?,'REQUEST_GUIDED_SEO_AUDIT','workflow',?,?,'SUCCESS',?)",
                     (actor, job_id, json.dumps({'scope': scope, 'cms_writes': False}), now))
    return job_id


def run(db, data, job_id, engine):
    if not isinstance(data, dict) or set(data) != {'parent_request_id', 'parent_plan_hash', 'scope', 'sitemap_url'}:
        return {'status': 'BLOCKED', 'reason': 'GUIDED_INPUT_INVALID'}
    row, scope = _parent(db, data['parent_request_id'])
    if row['plan_hash'] != data['parent_plan_hash'] or scope != data['scope'] or settings.target_sitemap_url != data['sitemap_url']:
        return {'status': 'BLOCKED', 'reason': 'GUIDED_TARGET_CHANGED'}
    owner = getattr(engine._execution, 'owner', None)
    store = RuntimeStore(db)

    def current():
        return (bool(owner and store.job_owned(job_id, owner)) and not store.emergency_active()
                and (db.fetch_one('SELECT plan_hash FROM agent_requests WHERE request_id=?', (data['parent_request_id'],)) or {}).get('plan_hash') == data['parent_plan_hash'])

    stages = []

    def record(name, state, message):
        stages.append({'name': name, 'status': state, 'message': message})
        emit_progress('GUIDED_SEO', message, target=scope, completed=len(stages), total=4)

    if not current():
        return {'status': 'BLOCKED', 'reason': 'GUIDED_JOB_NOT_OWNED'}
    emit_progress('GUIDED_SEO', 'Đang đọc sitemap hiện tại của HTD.', target=data['sitemap_url'], completed=0, total=4)
    from services.sitemap_crawler import LiveSitemapCrawler
    try:
        sitemap = LiveSitemapCrawler(db).sync_live_sitemap(sitemap_url=data['sitemap_url'], max_depth=2)
    except Exception as exc:
        sitemap = {'status': 'NOT_VERIFIED', 'reason': type(exc).__name__, 'urls_synced': 0}
    sitemap_ok = sitemap.get('status') == 'SUCCESS' and int(sitemap.get('urls_synced') or 0) > 0
    record('Kiểm kê URL website', 'DONE' if sitemap_ok else 'NOT_VERIFIED',
           'Đã đọc ' + str(sitemap.get('urls_synced') or 0) + ' URL từ sitemap.' if sitemap_ok else 'Chưa đọc được sitemap; vẫn tiếp tục kiểm tra trang đích.')
    if not current():
        return {'status': 'STOPPED', 'stages': stages}
    emit_progress('GUIDED_SEO', 'Đang kiểm tra trang đích chính.', target=scope, completed=1, total=4)
    from services.page_auditor import PageAuditorService
    try:
        landing = PageAuditorService(db).crawl_live_url(scope, in_sitemap=False)
    except Exception as exc:
        landing = {'url': scope, 'http_status': 0, 'error': type(exc).__name__}
    landing_ok = landing.get('http_status') == 200 and not landing.get('error')
    record('Kiểm tra trang đích', 'DONE' if landing_ok else 'NOT_VERIFIED',
           'Đã kiểm tra trang đích và ghi nhận các lỗi cần xem xét.' if landing_ok else 'Chưa xác minh được trang đích. Không kết luận website đã đạt yêu cầu.')
    if not current():
        return {'status': 'STOPPED', 'stages': stages}
    emit_progress('GUIDED_SEO', 'Đang phân tích từ khóa và lập danh sách sửa.', target=scope, completed=2, total=4)
    intelligence = KeywordIntelligence(db)
    report = intelligence.build(scope, 'LIVE')
    google_ok = report['sources']['gsc']['status'] == 'CURRENT'
    record('Phân tích từ khóa', 'DONE' if google_ok else 'NOT_VERIFIED',
           'Đã lập báo cáo ' + str(len(report['opportunities'])) + ' dòng từ khóa.' if google_ok else 'Dữ liệu Google cần được đồng bộ lại trước khi kết luận.')
    if not current():
        return {'status': 'STOPPED', 'stages': stages}
    plan = intelligence.roadmap(report['run_id'], 30, datetime.now(timezone(timedelta(hours=7))).date().isoformat())
    facts = db.fetch_one("SELECT COUNT(*) AS n FROM product_facts WHERE verification_status='VERIFIED'")['n']
    missing = []
    if not facts:
        missing.append({'code': 'PRODUCT_FACTS', 'message': 'Cần thông số, giá và bảo hành đã xác minh để chuẩn bị nội dung sản phẩm.'})
    if not landing_ok:
        missing.append({'code': 'LANDING', 'message': 'Cần đọc được trang đích trước khi chuẩn bị bản sửa.'})
    if not sitemap_ok:
        missing.append({'code': 'SITEMAP', 'message': 'Chưa kiểm kê được sitemap; cần xác minh các URL cùng chủ đề trước khi tạo bài.'})
    if not google_ok:
        missing.append({'code': 'GOOGLE', 'message': 'Cần làm mới dữ liệu GSC đúng property.'})
    record('Lập việc cần sửa', 'DONE', 'Đã lập danh sách việc cần sửa và chỉ rõ đầu vào còn thiếu.')
    return {'status': 'SUCCESS' if sitemap_ok and landing_ok and google_ok else 'PARTIAL',
            'scope': scope, 'stages': stages, 'sitemap': sitemap, 'landing': landing,
            'report_id': report['run_id'], 'roadmap_id': plan['id'], 'missing_inputs': missing,
            'product_fact_count': facts, 'cms_writes': 0, 'ai_calls': 0,
            'content_generated': False, 'content_approved': False, 'ranking_verified': False}
