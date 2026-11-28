"""Explicit standing authorization for NEW WP drafts / UPDATE autosaves only.

This is not a human article approval or public publishing permission. Full QA
is revalidated against the exact payload and destination before every write.
"""
import hashlib
import json
import uuid
from urllib.parse import urlparse

from core.config import settings
from core.db import utc_now_iso
from core.approvals import binding, payload_hash, validate_qa
from core.automation_runtime import RuntimeStore
from services.human_wp_delivery import HumanDraftDelivery

SERVICE = 'agent_draft_policy'


def validate_full_qa(db, draft):
    if not settings.qa_independent_review_required or not settings.qa_independent_review_enabled:
        raise ValueError('AUTO_DRAFT_REQUIRES_INDEPENDENT_QA')
    validate_qa(draft, db)
    report = json.loads(draft['qa_report_json'])
    if report.get('can_deploy_or_approve') is not True: raise ValueError('FULL_QA_PERMISSION_MISSING')
    from services.qa_pipeline import RULESET_VERSION
    evaluation = db.fetch_one("SELECT id FROM qa_evaluations WHERE draft_id=? AND content_hash=? AND ruleset_version=? AND blocker_count=0 AND high_count=0 AND composite_score>=65 AND overall_status IN ('READY_FOR_APPROVAL','PASS','WARNING') ORDER BY id DESC LIMIT 1", (draft['id'], report['content_hash'], RULESET_VERSION))
    if not evaluation: raise ValueError('FULL_QA_EVALUATION_MISSING')
    layers = db.fetch_all('SELECT layer_num,status FROM qa_layer_results WHERE evaluation_id=?', (evaluation['id'],))
    before = [r for r in layers if 1 <= r['layer_num'] <= 14]
    if len(before) != 14 or {r['layer_num'] for r in before} != set(range(1, 15)) or any(r['status'] not in ('PASS', 'WARNING') or (r['layer_num'] == 14 and r['status'] != 'PASS') for r in before):
        raise ValueError('QA_01_14_NOT_COMPLETE')
    deployment = [r for r in layers if r['layer_num'] == 15]
    if len(deployment) != 1 or deployment[0]['status'] != 'NOT_APPLICABLE':
        raise ValueError('QA15_MUST_NOT_PASS_BEFORE_DEPLOYMENT')


class AgentDraftPolicy:
    def __init__(self, db): self.db = db

    def current(self):
        row = self.db.fetch_one('SELECT config_json FROM integration_settings WHERE service_name=?', (SERVICE,)) or {}
        try: result = json.loads(row.get('config_json') or '{}')
        except (ValueError, TypeError): return {}
        return result if isinstance(result, dict) else {}

    def enabled(self):
        if settings.manual_review_only:
            return False
        value = self.current()
        return value.get('enabled') is True and value.get('mode') == 'DRAFT_ONLY'

    def configure(self, enabled, *, actor, user_confirmed=False):
        if not user_confirmed: raise PermissionError('EXPLICIT_DRAFT_POLICY_AUTHORIZATION_REQUIRED')
        if type(enabled) is not bool: raise ValueError('INVALID_DRAFT_POLICY')
        if enabled and settings.manual_review_only:
            raise PermissionError('MANUAL_REVIEW_MODE_NO_AUTOMATIC_DELIVERY')
        if enabled and (settings.allow_autopublish or settings.wp_allow_direct_publish):
            raise PermissionError('PUBLIC_PUBLISH_FLAGS_MUST_REMAIN_DISABLED')
        parsed = urlparse(settings.wp_base_url)
        if enabled and (parsed.scheme != 'https' or parsed.hostname not in ('htd.net.vn', 'www.htd.net.vn') or parsed.username or parsed.password or parsed.port not in (None, 443)):
            raise PermissionError('WORDPRESS_DESTINATION_NOT_ALLOWED')
        now = utc_now_iso()
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            cutoff = conn.execute('SELECT COALESCE(MAX(id),0) FROM article_drafts').fetchone()[0]
            config = {'policy_id': uuid.uuid4().hex, 'enabled': enabled, 'mode': 'DRAFT_ONLY',
                      'site_url': settings.wp_base_url.rstrip('/'), 'after_draft_id': cutoff,
                      'authorized_by': actor, 'authorized_at': now}
            conn.execute("INSERT INTO integration_settings (service_name,status,data_mode,config_json,updated_at) VALUES (?,?,'LOCAL',?,?) ON CONFLICT(service_name) DO UPDATE SET status=excluded.status,config_json=excluded.config_json,updated_at=excluded.updated_at", (SERVICE, 'ENABLED' if enabled else 'DISABLED', json.dumps(config), now))
            conn.execute("INSERT INTO audit_logs (actor,action_type,entity_type,entity_id,details_json,status,created_at) VALUES (?,'CONFIGURE_AGENT_DRAFT_POLICY','policy',?,?,'SUCCESS',?)", (actor, SERVICE, json.dumps(config), now))
        return config

    def require(self, draft=None):
        value = self.current()
        if not self.enabled(): raise PermissionError('AGENT_DRAFT_POLICY_DISABLED')
        if value.get('site_url') != settings.wp_base_url.rstrip('/'): raise PermissionError('AGENT_DRAFT_DESTINATION_CHANGED')
        if settings.allow_autopublish or settings.wp_allow_direct_publish: raise PermissionError('PUBLIC_PUBLISH_FLAGS_MUST_REMAIN_DISABLED')
        if (RuntimeStore(self.db).state() or {}).get('mode') != 'RUNNING': raise PermissionError('AUTOMATION_NOT_RUNNING')
        if draft and (draft['id'] <= value['after_draft_id'] or draft['recommended_action'] not in ('NEW', 'UPDATE')):
            raise PermissionError('DRAFT_NOT_IN_FORWARD_ONLY_POLICY')
        if draft:
            from services.seo_campaign import current, relevant
            campaign = current(self.db)
            if campaign and not relevant(campaign, draft['primary_keyword']):
                raise PermissionError('DRAFT_OUTSIDE_CURRENT_PRIORITY')
        return value


class AgentDraftDelivery(HumanDraftDelivery):
    receipt_table = 'agent_wp_deliveries'

    def __init__(self, db, http_session=None):
        super().__init__(db, http_session)
        self.policy = AgentDraftPolicy(db)

    @property
    def key_scope(self): return 'AGENT_DRAFT_ONLY:' + self.policy.current().get('policy_id', '')

    def _check_grant(self, user_confirmed): self.policy.require()

    def _authorize(self, draft_id, post_id, actor):
        draft = self.db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft_id,))
        policy = self.policy.require(draft)
        validate_full_qa(self.db, draft)
        grant = dict(binding(draft, post_id, False, self.wp.base_url), purpose='DRAFT_ONLY', policy_id=policy['policy_id'])
        with self.db.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            old = conn.execute('SELECT binding_json FROM agent_draft_grants WHERE draft_id=? AND policy_id=?', (draft_id, policy['policy_id'])).fetchone()
            if old and json.loads(old['binding_json']) != grant: raise ValueError('DRAFT_CHANGED_AFTER_POLICY_BINDING')
            conn.execute('INSERT OR IGNORE INTO agent_draft_grants VALUES (?,?,?,?)', (draft_id, policy['policy_id'], json.dumps(grant, sort_keys=True), utc_now_iso()))
            key = self.delivery_key(draft)
            receipt = conn.execute('SELECT status,reconcile_checks FROM agent_wp_deliveries WHERE delivery_key=?', (key,)).fetchone()
            if receipt and receipt['status'] in ('SENDING', 'UNKNOWN'):
                if receipt['reconcile_checks'] >= 3: raise ValueError('RECONCILIATION_LIMIT_REACHED_NO_REPOST')
                conn.execute('UPDATE agent_wp_deliveries SET reconcile_checks=reconcile_checks+1 WHERE delivery_key=?', (key,))

    def _require(self, draft, post_id):
        policy = self.policy.require(draft)
        validate_full_qa(self.db, draft)
        row = self.db.fetch_one('SELECT binding_json FROM agent_draft_grants WHERE draft_id=? AND policy_id=?', (draft['id'], policy['policy_id']))
        expected = dict(binding(draft, post_id, False, self.wp.base_url), purpose='DRAFT_ONLY', policy_id=policy['policy_id'])
        if not row or json.loads(row['binding_json']) != expected: raise PermissionError('AGENT_DRAFT_GRANT_CHANGED')

    def delivery_key(self, draft):
        post = draft.get('wp_post_id') if draft['recommended_action'] == 'UPDATE' else None
        return hashlib.sha256(json.dumps([draft['id'], payload_hash(draft), post, self.wp.base_url, self.key_scope]).encode()).hexdigest()

    def send(self, draft_id): return self._deliver(draft_id, actor='agent-draft-policy', user_confirmed=False)

    def _finish(self, key, draft_id, remote_id, kind):
        current = self.db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft_id,))
        self._require(current, current.get('wp_post_id') if current['recommended_action'] == 'UPDATE' else None)
        with self.db.connect() as conn:
            now = utc_now_iso()
            conn.execute("UPDATE agent_wp_deliveries SET status='DELIVERED',remote_id=?,delivery_type=?,error='',updated_at=? WHERE delivery_key=?", (remote_id, kind, now, key))
            conn.execute("UPDATE approval_queue SET status='DELIVERED',decided_by='agent-draft-policy',decided_at=?,notes=? WHERE draft_id=? AND status='PENDING'", (now, json.dumps({'authorization': 'DRAFT_ONLY_POLICY', 'policy_id': self.policy.current()['policy_id'], 'public_post_changed': False}), draft_id))
            conn.execute("UPDATE article_drafts SET approval_status='AGENT_WP_DRAFT_DELIVERED',updated_at=? WHERE id=?", (now, draft_id))
            if kind == 'DRAFT': conn.execute('UPDATE article_drafts SET wp_post_id=? WHERE id=?', (remote_id, draft_id))
            conn.execute("UPDATE content_optimization_runs SET status='DRAFT_DELIVERED',updated_at=? WHERE draft_id=?", (now, draft_id))
            conn.execute("UPDATE seo_tasks SET kanban_status='Done',updated_at=? WHERE id IN (SELECT task_id FROM content_optimization_runs WHERE draft_id=?)", (now, draft_id))
            conn.execute("UPDATE workflow_jobs SET status='COMPLETED',updated_at=? WHERE status='APPROVAL_PENDING' AND job_id IN (SELECT job_id FROM approval_queue WHERE draft_id=?) AND NOT EXISTS (SELECT 1 FROM approval_queue a WHERE a.job_id=workflow_jobs.job_id AND a.status IN ('PENDING','APPROVED')) AND NOT EXISTS (SELECT 1 FROM content_optimization_runs r WHERE r.job_id=workflow_jobs.job_id AND r.status IN ('PENDING','GENERATED','QA_PENDING'))", (now, draft_id))
            conn.execute("INSERT INTO audit_logs (actor,action_type,entity_type,entity_id,details_json,status,created_at) VALUES ('agent-draft-policy','STAGE_WP_DRAFT','article',?,?,'DELIVERED',?)", (str(draft_id), json.dumps({'remote_id': remote_id, 'type': kind, 'policy_id': self.policy.current()['policy_id'], 'public_post_changed': False}), now))
        return {'status': 'DELIVERED', 'remote_id': remote_id, 'delivery_type': kind, 'public_post_changed': False, 'authorization': 'DRAFT_ONLY_POLICY'}


def candidates(db):
    policy = AgentDraftPolicy(db)
    if not policy.enabled(): return []
    value = policy.current(); service = AgentDraftDelivery(db)
    from services.seo_campaign import current, relevant
    campaign = current(db)
    params = [value['after_draft_id']]; scope = ''
    if campaign:
        keywords = sorted(set(campaign['keywords'] + [r['primary_keyword'] for r in db.fetch_all('SELECT primary_keyword FROM content_master') if relevant(campaign, r['primary_keyword'])]))
        scope = ' AND d.primary_keyword IN (' + ','.join('?' for _ in keywords) + ')'
        params.extend(keywords)
    rows = db.fetch_all("SELECT d.* FROM article_drafts d WHERE d.id>? AND EXISTS (SELECT 1 FROM approval_queue q WHERE q.draft_id=d.id AND q.status='PENDING') AND EXISTS (SELECT 1 FROM content_optimization_runs r WHERE r.draft_id=d.id AND r.status='APPROVAL_PENDING')" + scope + " ORDER BY d.id LIMIT 50", tuple(params))
    output = []
    for draft in rows:
        old = db.fetch_one('SELECT status,reconcile_checks FROM agent_wp_deliveries WHERE delivery_key=?', (service.delivery_key(draft),))
        if old and (old['status'] in ('DELIVERED', 'FAILED') or old['reconcile_checks'] >= 3): continue
        output.append(draft)
    return output


def due(db):
    if not settings.wp_username or not settings.wp_app_password: return False
    try: AgentDraftPolicy(db).require()
    except PermissionError: return False
    return bool(candidates(db))


def run(db, job_id, service=None, owner=None):
    if not due(db): return {'status': 'SKIPPED', 'reason': 'NO_ELIGIBLE_AUTHORIZED_DRAFT'}
    draft = candidates(db)[0]
    delivery=service or AgentDraftDelivery(db)
    if db.fetch_one('SELECT 1 FROM workflow_jobs WHERE job_id=?',(job_id,)):
        job=db.fetch_one('SELECT result_json FROM workflow_jobs WHERE job_id=?',(job_id,))
        checkpoint=json.loads(job['result_json'] or '{}')
        checkpoint['external_write']={'kind':'WORDPRESS_DRAFT','draft_id':draft['id'],
            'delivery_key':delivery.delivery_key(draft),'phase':'PREPARED'}
        if not owner or not RuntimeStore(db).checkpoint_job(job_id,owner,checkpoint):
            return {'status':'NOT_VERIFIED','reason':'DELIVERY_JOB_LEASE_NOT_OWNED'}
        delivery.job_guard=lambda:RuntimeStore(db).job_owned(job_id,owner)
    try: result = delivery.send(draft['id'])
    except (PermissionError, ValueError): return {'status': 'BLOCKED_BY_CONFIGURATION', 'reason': 'DRAFT_POLICY_OR_CONFIGURATION_NOT_VALID'}
    state='SUCCESS' if result['status']=='DELIVERED' else 'NEEDS_RECONCILIATION' if result.get('write_outcome') in ('UNKNOWN','SENDING') or result.get('reason')=='DELIVERY_JOB_LEASE_LOST' else 'NOT_VERIFIED'
    return dict(result,status=state,draft_id=draft['id'],public_post_changed=False)
