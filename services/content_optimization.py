"""Daily local proposals, checkpointed by meaningful URL input fingerprint.

This service never calls WordPress. Generation and QA are resumable; terminal
fingerprints do not spend AI tokens again until URL metrics/issues change.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from core.config import settings
from core.db import utc_now_iso
from core.workflow_progress import emit_progress
from core.normalization import normalize_url
from core.token_budget import TokenBudgetManager
from services.incremental_sync import active_gsc_rows, gsc_scope
from services.writer_provider import local_writer


class BudgetBlocked(RuntimeError):
    pass


class DailyContentOptimization:
    def __init__(self, db, generator, qa):
        self.db, self.generator, self.qa = db, generator, qa
        self.budget = TokenBudgetManager()
        self.budget.db = db

    def _signals(self, url):
        from connectors.gsc import GSCConnector
        scope = gsc_scope(GSCConnector(self.db)._resolve_active_site_url())
        metrics = []
        # A recent import timestamp alone must not turn historical DEMO into LIVE.
        for label in ('LIVE', 'IMPORTED', 'MOCK', 'DEMO'):
            watermark = self.db.fetch_one("SELECT last_success_at FROM sync_watermarks WHERE source='GSC' AND scope=? AND data_label=?", (scope,label))
            if not watermark or watermark['last_success_at'] < (datetime.now(timezone.utc)-timedelta(hours=48)).strftime('%Y-%m-%d %H:%M:%S UTC'):
                continue
            rows = active_gsc_rows(self.db, label) or []
            cutoff=(datetime.now(timezone.utc)-timedelta(days=7)).date().isoformat()
            metrics = [dict(r, data_label=label) for r in rows if normalize_url(r['page_url']) == url and r['metric_date']>=cutoff]
            if metrics:
                break
        issues = self.db.fetch_all("SELECT issue_code,severity,evidence FROM crawl_issues WHERE page_url IN (?,?) AND status='OPEN' AND severity IN ('Critical','High','BLOCKER','HIGH') ORDER BY issue_code,severity,evidence", (url, url.rstrip('/')))
        return {'metrics': sorted(metrics, key=lambda r:json.dumps(r,sort_keys=True)), 'issues': issues}

    def _reserve(self, run_key, job_id, candidate, url, signals):
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            old = conn.execute('SELECT * FROM content_optimization_runs WHERE run_key=?', (run_key,)).fetchone()
            if old:
                return dict(old), False
            task=candidate.get('planned_task_id')
            if not task:
                task = conn.execute("INSERT INTO seo_tasks (phase_week,task_title,task_type,recommended_action,target_keyword,target_url,priority,opportunity_score,kanban_status,baseline_metrics_json,created_at,updated_at) VALUES ('Daily Optimization',?,'CONTENT_OPTIMIZATION',?,?,?,?,?,'Backlog',?,?,?)",
                                    ('Review optimization: '+candidate['target_keyword'],candidate['recommended_action'],candidate['target_keyword'],url,candidate['priority_tier'],candidate['opportunity_score'],json.dumps(signals,ensure_ascii=False),now,now)).lastrowid
            conn.execute("INSERT INTO content_optimization_runs (run_key,stt,target_url,input_hash,job_id,task_id,status,checkpoint_json,created_at,updated_at) VALUES (?,?,?,?,?,?,'PENDING',?,?,?)",
                         (run_key,candidate['stt'],url,run_key,job_id,task,json.dumps({'stage':'RESERVED','signals':signals},ensure_ascii=False),now,now))
            return dict(conn.execute('SELECT * FROM content_optimization_runs WHERE run_key=?',(run_key,)).fetchone()), True

    def _checkpoint(self, record, status, stage, draft_id=None, error=''):
        labels={'DRAFT_SAVED':'Đã lưu bản thảo tại máy.','QA_01_14':'Đang kiểm tra QA 01–14 trước khi cho phép duyệt.','HUMAN_APPROVAL':'Bài đã qua QA 01–14; chờ bạn duyệt, chưa gửi WordPress.','NOT_VERIFIED':'QA chưa được xác minh; chưa chuyển bài sang hàng duyệt.','QA_REJECTED':'Bài chưa đạt QA; không chuyển sang hàng duyệt.','BUDGET':'Chưa xử lý tiếp vì giới hạn ngân sách.','PRECONDITION':'Chưa đủ điều kiện URL hoặc Post ID để viết bài.','ERROR':'Tác vụ gặp lỗi, đã lưu checkpoint.'}
        emit_progress(stage,labels.get(stage,stage),target=record.get('target_url',''))
        key = 'optimization:'+record['run_key']
        usage = self.db.fetch_one('SELECT COALESCE(SUM(total_tokens),0) AS tokens,COALESCE(SUM(cost_usd),0) AS cost FROM token_usage_log WHERE job_id=?',(key,))
        checkpoint = {'stage':stage,'draft_id':draft_id,'usage_key':key,'cost_basis':'RESERVED_NOT_BILLED'}
        with self.db.connect() as conn:
            conn.execute("UPDATE content_optimization_runs SET status=?,draft_id=COALESCE(?,draft_id),checkpoint_json=?,tokens_reserved=?,reserved_cost_usd=?,error=?,updated_at=? WHERE run_key=?",
                         (status,draft_id,json.dumps(checkpoint),usage['tokens'],usage['cost'],error,utc_now_iso(),record['run_key']))
            kanban = 'Review' if status=='APPROVAL_PENDING' else 'In Progress' if status in ('GENERATED','QA_PENDING') else 'Backlog'
            if status in ('QA_FAILED','FAILED') and conn.execute('SELECT 1 FROM autonomous_plan_items WHERE task_id=?',(record['task_id'],)).fetchone():
                kanban='Blocked'
            conn.execute('UPDATE seo_tasks SET kanban_status=?,change_log=?,updated_at=? WHERE id=?',(kanban,json.dumps(dict(checkpoint,status=status,error=error)),utc_now_iso(),record['task_id']))

    def _meter_generation(self, usage_key):
        llm = getattr(self.generator, 'llm', None)
        if local_writer(llm):
            old_job,old_module=llm.job_id,llm.module
            llm.job_id, llm.module=usage_key,'CONTENT_GENERATION'
            def restore_local():llm.job_id,llm.module=old_job,old_module
            return restore_local  # Connector reserves tokens atomically; local API cost is zero.
        if llm is None or not isinstance(getattr(llm,'api_key',None),str) or not llm.api_key:
            return lambda:None
        original = llm.generate_with_evidence
        def generate(*args, **kwargs):
            text = str(kwargs.get('system_instruction',''))+str(kwargs.get('user_prompt',''))
            tokens = len(text.encode('utf-8'))+settings.gemini_max_output_tokens
            cost = max(0.0, settings.qa_reviewer_call_cost_reserve_usd)
            with self.db.connect() as conn:
                conn.execute('BEGIN IMMEDIATE')
                used = conn.execute("SELECT COALESCE(SUM(total_tokens),0),COALESCE(SUM(cost_usd),0) FROM token_usage_log WHERE SUBSTR(created_at,1,10)=SUBSTR(?,1,10)",(utc_now_iso(),)).fetchone()
                if used[0]+tokens > settings.daily_token_budget or used[1]+cost > settings.daily_api_cost_limit_usd:
                    raise BudgetBlocked('DAILY_GENERATION_BUDGET')
                conn.execute("INSERT INTO token_usage_log (job_id,module,model_name,prompt_tokens,total_tokens,cost_usd,created_at) VALUES (?,'DAILY_CONTENT_GENERATION_RESERVED',?,?,?,?,?)",(usage_key,str(getattr(llm,'model_name','configured-writer')),tokens,tokens,cost,utc_now_iso()))
            return original(*args,**kwargs)
        llm.generate_with_evidence = generate
        return lambda:setattr(llm,'generate_with_evidence',original)

    def run(self, job_id, max_proposals=5, planned_items=None):
        local_identity=''
        if local_writer(getattr(self.generator,'llm',None)):
            from connectors.ollama_llm import OllamaError
            try:local_identity=self.generator.llm.cache_identity()
            except OllamaError as exc:
                self.generator.llm.record(str(exc))
                return {'status':'NOT_VERIFIED','reason':str(exc),'human_approval_gate':'NO_DEPLOYMENT'}
        candidates = self.db.fetch_all("SELECT o.*,km.primary_matched_url,m.search_intent FROM opportunities o JOIN keyword_url_matches km ON o.stt=km.stt JOIN content_master m ON m.stt=o.stt WHERE o.recommended_action IN ('UPDATE','NEW') ORDER BY CASE WHEN o.recommended_action='UPDATE' THEN 0 ELSE 1 END,o.opportunity_score DESC,o.id")
        planned={item['stt']:item for item in (planned_items or [])}
        if planned_items is not None:
            candidates=[c for c in candidates if c['stt'] in planned]
            candidates.sort(key=lambda c:list(planned).index(c['stt']))
        counts = {'proposals_created':0,'skipped_unchanged':0,'skipped_no_signal':0,'qa_failed':0,'not_verified':0,'blocked':0,'errors':0}
        processed, seen = 0, set()
        for candidate in candidates:
            item=planned.get(candidate['stt'])
            verified_plan=False
            if item:
                verified_plan=bool(self.db.fetch_one("SELECT 1 AS ok FROM autonomous_plan_items p JOIN autonomous_plan_runs r ON r.plan_key=p.plan_key WHERE p.item_key=? AND p.stt=? AND p.action=? AND p.target_url=? AND r.status='VERIFIED'",(item['item_key'],candidate['stt'],candidate['recommended_action'],item['target_url'])))
                if not verified_plan:continue
                candidate=dict(candidate,primary_matched_url=item['target_url'],planned_task_id=item['task_id'])
            url = normalize_url(candidate.get('primary_matched_url') or candidate.get('target_url') or '')
            if url in seen or urlparse(url).scheme!='https' or urlparse(url).hostname not in ('htd.net.vn','www.htd.net.vn'):
                continue
            seen.add(url)
            signals = self._signals(url)
            if local_identity:signals['writer_identity']=local_identity
            if verified_plan:
                from services.autonomous_planner import evidence_version,page_version
                signals['plan']={'item_key':item['item_key'],'evidence_version':evidence_version(self.db),'page_version':page_version(self.db,url)}
            if not signals['metrics'] and not signals['issues'] and not (verified_plan and candidate['recommended_action']=='NEW'):
                counts['skipped_no_signal']+=1
                continue
            run_key=hashlib.sha256(json.dumps([url,signals],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            existing = self.db.fetch_one('SELECT * FROM content_optimization_runs WHERE run_key=?',(run_key,))
            if existing and existing['status'] in ('APPROVAL_PENDING','DRAFT_DELIVERED','LOCAL_APPROVED','QA_FAILED','FAILED'):
                counts['skipped_unchanged']+=1
                continue
            if processed >= max(0,min(100,max_proposals)):
                break
            record, created = self._reserve(run_key,job_id,candidate,url,signals)
            if not created and record['job_id'] != job_id:
                with self.db.connect() as conn:
                    conn.execute('BEGIN IMMEDIATE')
                    current=conn.execute('SELECT * FROM content_optimization_runs WHERE run_key=?',(run_key,)).fetchone()
                    active=conn.execute("SELECT 1 FROM automation_leases WHERE resource=? AND expires_at>?",('job:'+current['job_id'],utc_now_iso())).fetchone()
                    busy=current['status'] in ('APPROVAL_PENDING','DRAFT_DELIVERED','LOCAL_APPROVED','QA_FAILED','FAILED') or (bool(active) and current['job_id'] != job_id)
                    if not busy:
                        conn.execute('UPDATE content_optimization_runs SET job_id=? WHERE run_key=?',(job_id,run_key))
                if busy:
                    counts['skipped_unchanged']+=1
                    continue
            processed+=1
            draft_id = record.get('draft_id')
            usage_key='optimization:'+run_key
            try:
                page=self.db.fetch_one('SELECT http_status FROM crawled_pages WHERE normalized_url IN (?,?)',(url,url.rstrip('/')))
                post=self.db.fetch_one('SELECT * FROM wordpress_posts WHERE url IN (?,?) AND is_mock=0 ORDER BY last_synced_at DESC LIMIT 1',(url,url.rstrip('/')))
                expected_status=404 if verified_plan and candidate['recommended_action']=='NEW' else 200
                if not page or int(page['http_status'] or 0)!=expected_status or (candidate['recommended_action']=='UPDATE' and not post) or (expected_status==404 and post):
                    self._checkpoint(record,'BLOCKED_BY_CONFIGURATION','PRECONDITION',draft_id,'URL_SNAPSHOT_OR_UPDATE_POST_ID_MISSING')
                    counts['blocked']+=1
                    continue
                if not draft_id:
                    if not self.budget.can_proceed(estimated_tokens=2500):
                        self._checkpoint(record,'QA_PENDING','BUDGET',error='DAILY_BUDGET_EXCEEDED')
                        counts['blocked']+=1
                        continue
                    restore=self._meter_generation(usage_key)
                    try:
                        emit_progress('CONTENT_WRITING','Đang tạo bản thảo: '+candidate['target_keyword'],target=url)
                        generated=self.generator.generate_html_draft(stt=candidate['stt'],omit_h1_for_wp_theme=False)
                    finally:
                        restore()
                    if generated.get('status')=='NOT_VERIFIED':
                        self._checkpoint(record,'QA_PENDING','NOT_VERIFIED',error=generated.get('reason','AI_OUTPUT_NOT_VERIFIED'))
                        counts['not_verified']+=1
                        continue
                    draft_id=generated['draft_id']
                    self._checkpoint(record,'GENERATED','DRAFT_SAVED',draft_id)
                if verified_plan and post and not self.db.fetch_one("SELECT 1 AS ok FROM article_versions WHERE draft_id=? AND created_by='AUTONOMOUS_BASELINE'",(draft_id,)):
                    meta=json.loads(post.get('seo_meta_json') or '{}')
                    baseline={'post_id':post['wp_post_id'],'url':url,'basis':meta.get('content_basis','rendered'),'modified_gmt':meta.get('modified_gmt',''),'hash':hashlib.sha256((post.get('content_html') or '').encode()).hexdigest()}
                    with self.db.connect() as conn:
                        version=conn.execute('SELECT COALESCE(MAX(version_number),0)+1 FROM article_versions WHERE draft_id=?',(draft_id,)).fetchone()[0]
                        conn.execute("INSERT INTO article_versions (draft_id,version_number,html_content,change_reason,created_by) VALUES (?,?,?,?,'AUTONOMOUS_BASELINE')",(draft_id,version,post.get('content_html') or '',json.dumps(baseline)))
                draft=self.db.fetch_one('SELECT * FROM article_drafts WHERE id=?',(draft_id,))
                if not draft or draft['recommended_action']!=candidate['recommended_action']:
                    raise ValueError('Draft action does not match candidate')
                if post and candidate['recommended_action']=='UPDATE':
                    self.db.execute('UPDATE article_drafts SET wp_post_id=?,target_existing_url=? WHERE id=?',(post['wp_post_id'],url,draft_id))
                self._checkpoint(record,'QA_PENDING','QA_01_14',draft_id)
                if getattr(self.qa,'reviewer',None) is not None:
                    self.qa.reviewer.job_id=usage_key
                report=self.qa.evaluate_15_layers(html_content=draft['html_content'],primary_keyword=candidate['target_keyword'],target_url=url,search_intent=candidate['search_intent'],stt=candidate['stt'],draft_id=draft_id,wp_theme_renders_h1=False,is_post_deployment=False,rec_action=candidate['recommended_action'],live_post_id=post['wp_post_id'] if post else draft.get('wp_post_id'))
                if report.can_deploy_or_approve:
                    with self.db.connect() as conn:
                        if not conn.execute("SELECT 1 FROM approval_queue WHERE draft_id=? AND status IN ('PENDING','APPROVED')",(draft_id,)).fetchone():
                            conn.execute("INSERT INTO approval_queue (draft_id,job_id,status,requested_by,notes,created_at) VALUES (?,?,'PENDING','daily_content_optimization',?,?)",(draft_id,job_id,'QA 01-14 passed; human approval required',utc_now_iso()))
                    self._checkpoint(record,'APPROVAL_PENDING','HUMAN_APPROVAL',draft_id)
                    counts['proposals_created']+=1
                elif report.overall_status=='PENDING':
                    self._checkpoint(record,'QA_PENDING','NOT_VERIFIED',draft_id)
                    counts['not_verified']+=1
                else:
                    self._checkpoint(record,'QA_FAILED','QA_REJECTED',draft_id)
                    counts['qa_failed']+=1
            except BudgetBlocked as exc:
                self._checkpoint(record,'QA_PENDING','BUDGET',draft_id,str(exc))
                counts['blocked']+=1
            except Exception as exc:
                self._checkpoint(record,'QA_PENDING' if draft_id else 'FAILED','ERROR',draft_id,type(exc).__name__)
                counts['errors']+=1
        unsuccessful=counts['blocked']+counts['qa_failed']+counts['not_verified']+counts['errors']
        status=('PARTIAL' if unsuccessful else 'APPROVAL_PENDING') if counts['proposals_created'] else 'BLOCKED_BY_CONFIGURATION' if counts['blocked'] else 'NOT_VERIFIED' if counts['not_verified'] or counts['errors'] else 'FAILED' if counts['qa_failed'] else 'SKIPPED'
        return dict(counts,status=status,candidates_reviewed=processed,human_approval_gate='WAITING_HUMAN_APPROVAL' if counts['proposals_created'] else 'NO_DEPLOYMENT')
